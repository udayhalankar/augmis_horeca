"""Project-only encrypted PostgreSQL/upload backup and isolated restore rehearsal."""
import argparse
import hashlib
import io
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import tempfile
import uuid
import zipfile
from datetime import datetime,timezone
from cryptography.fernet import Fernet
from sqlalchemy import create_engine,text
from sqlalchemy.engine import make_url
from app.core.config import get_settings,ROOT

DIRECTORY=ROOT/'var'/'backups'

def database_prefix():
    return re.sub(r'[^a-zA-Z0-9_-]','_',make_url(get_settings().database_url).database)+'-'


def latest_backup():
    return max((p.stat().st_mtime for p in DIRECTORY.glob(database_prefix()+'*.nexabackup')),default=None)


def binary(name):
    found=shutil.which(name)
    if found:return found
    candidates=sorted(Path('C:/Program Files/PostgreSQL').glob('*/bin/'+name+'.exe'),reverse=True)
    if not candidates and os.name=='nt':
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,r'SOFTWARE\PostgreSQL\Installations') as registry:
                for index in range(winreg.QueryInfoKey(registry)[0]):
                    with winreg.OpenKey(registry,winreg.EnumKey(registry,index)) as entry:
                        folder=Path(winreg.QueryValueEx(entry,'Base Directory')[0])/'bin'/(name+'.exe')
                        if folder.is_file():candidates.append(folder)
        except FileNotFoundError:pass
    if not candidates:raise SystemExit('Install PostgreSQL client tools or add their bin directory to PATH.')
    return str(candidates[0])

def cipher():
    key=get_settings().backup_encryption_key
    if not key:raise SystemExit('Set BACKUP_ENCRYPTION_KEY in this project’s local .env before backing up.')
    return Fernet(key.encode())

def connection(database=None):
    url=make_url(get_settings().database_url)
    env=os.environ.copy();env.update(PGHOST=url.host or 'localhost',PGPORT=str(url.port or 5432),PGUSER=url.username or '',PGPASSWORD=url.password or '',PGDATABASE=database or url.database,PGCONNECT_TIMEOUT='10')
    return url,env

def run(command,env):
    result=subprocess.run(command,env=env,capture_output=True)
    if result.returncode:raise RuntimeError('PostgreSQL backup/restore command failed. Check tool version, server access and local credentials.')
    return result.stdout

def create():
    DIRECTORY.mkdir(parents=True,exist_ok=True)
    crypt=cipher();url,env=connection()
    # pg_dump emits a consistent custom-format snapshot; credentials are only in
    # the child environment and never in command arguments or the manifest.
    dump=run([binary('pg_dump'),'--format=custom','--no-owner','--no-privileges'],env)
    manifest={'created_at':datetime.now(timezone.utc).isoformat(),'database':url.database,'database_sha256':hashlib.sha256(dump).hexdigest(),'uploads':[]}
    archive=io.BytesIO()
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as bundle:
        bundle.writestr('database.dump',dump)
        uploads=get_settings().upload_dir.resolve()
        if not uploads.is_relative_to(ROOT.resolve()):raise RuntimeError('Backup uploads must remain inside this project.')
        for file in sorted(uploads.rglob('*')):
            if file.is_file() and not file.is_symlink() and file.resolve().is_relative_to(uploads):
                raw=file.read_bytes();relative=file.relative_to(uploads).as_posix()
                bundle.writestr('uploads/'+relative,raw);manifest['uploads'].append({'path':relative,'sha256':hashlib.sha256(raw).hexdigest()})
        bundle.writestr('manifest.json',json.dumps(manifest,indent=2))
    destination=DIRECTORY/(database_prefix()+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:8]+'.nexabackup')
    destination.write_bytes(crypt.encrypt(archive.getvalue()))
    verify(destination)
    print('Encrypted database + attachment backup created: '+str(destination.relative_to(ROOT)))
    return destination

def verify(path):
    path=Path(path).resolve()
    if not path.is_relative_to(DIRECTORY.resolve()):raise SystemExit('Backup must be inside this project’s var/backups directory.')
    with zipfile.ZipFile(io.BytesIO(cipher().decrypt(path.read_bytes()))) as bundle:
        manifest=json.loads(bundle.read('manifest.json'));dump=bundle.read('database.dump')
        if hashlib.sha256(dump).hexdigest()!=manifest['database_sha256']:raise RuntimeError('Backup database checksum failed.')
        for file in manifest['uploads']:
            if hashlib.sha256(bundle.read('uploads/'+file['path'])).hexdigest()!=file['sha256']:raise RuntimeError('Attachment checksum failed.')
    return manifest,dump

def restore_check(path):
    manifest,dump=verify(path);url,env=connection();target='nexa_restore_check_'+uuid.uuid4().hex[:12]
    admin=create_engine(url.set(database='postgres'),isolation_level='AUTOCOMMIT');created=False
    try:
        with admin.connect() as db:db.execute(text('CREATE DATABASE '+target));created=True
        with tempfile.TemporaryDirectory(dir=DIRECTORY) as temporary:
            file=Path(temporary)/'database.dump';file.write_bytes(dump)
            _,restore_env=connection(target)
            run([binary('pg_restore'),'--exit-on-error','--no-owner','--no-privileges','--dbname='+target,str(file)],restore_env)
        restored=create_engine(url.set(database=target))
        try:
            with restored.connect() as db:
                revision=db.scalar(text('SELECT version_num FROM alembic_version'))
                companies=db.scalar(text('SELECT count(*) FROM companies'))
                db.scalar(text('SELECT count(*) FROM audit_events'))
            print(f'Isolated restore passed: schema {revision}, {companies} companies; {len(manifest["uploads"])} attachment checksums verified.')
        finally:restored.dispose()
    finally:
        if created:
            with admin.connect() as db:db.execute(text('DROP DATABASE '+target+' WITH (FORCE)'))
        admin.dispose()

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('action',choices=['create','verify','restore-check']);parser.add_argument('file',nargs='?');args=parser.parse_args()
    if args.action=='create':create()
    elif not args.file:parser.error('Choose a project backup file.')
    elif args.action=='verify':verify(args.file);print('Encrypted backup and all checksums verified.')
    else:restore_check(args.file)
