"""Private encrypted blobs; never expose a filesystem path or trust a supplied key."""
import hashlib
import io
import re
import uuid
import zipfile
from pathlib import Path
from PIL import Image, UnidentifiedImageError
from cryptography.fernet import InvalidToken
from app.core.config import get_settings
from app.core.security import fail
from app.masters.service import cipher

LIMIT=10*1024*1024

def validate(filename,raw):
    if not raw or len(raw)>LIMIT:fail(413,'document_size','Choose a nonempty document up to 10 MB.')
    name=re.sub(r'[^\w .()-]','_',str(filename or 'document').replace('\\','/').rsplit('/',1)[-1])[:200]
    ext=Path(name).suffix.lower();mime=None
    if ext=='.pdf' and raw.startswith(b'%PDF-'):mime='application/pdf'
    elif ext=='.txt':
        try:
            raw.decode('utf-8')
            if b'\x00' in raw:raise ValueError()
            mime='text/plain'
        except (ValueError,UnicodeDecodeError):pass
    elif ext in ('.png','.jpg','.jpeg','.webp'):
        try:
            with Image.open(io.BytesIO(raw)) as picture:
                expected={'.png':'PNG','.jpg':'JPEG','.jpeg':'JPEG','.webp':'WEBP'}[ext]
                if picture.format!=expected or picture.width*picture.height>20000000:raise ValueError()
                picture.verify();mime={'PNG':'image/png','JPEG':'image/jpeg','WEBP':'image/webp'}[expected]
        except (ValueError,OSError,UnidentifiedImageError,Image.DecompressionBombError):pass
    elif ext in ('.docx','.xlsx'):
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                files=archive.infolist();names={f.filename for f in files}
                if len(files)>2000 or sum(f.file_size for f in files)>50*1024*1024:raise ValueError()
                if any(f.flag_bits&1 or '..' in Path(f.filename.replace('\\','/')).parts or f.filename.startswith(('/','\\')) or 'vbaproject' in f.filename.lower() for f in files):raise ValueError()
                required='word/document.xml' if ext=='.docx' else 'xl/workbook.xml'
                if '[Content_Types].xml' not in names or required not in names or archive.testzip():raise ValueError()
                mime='application/vnd.openxmlformats-officedocument.'+('wordprocessingml.document' if ext=='.docx' else 'spreadsheetml.sheet')
        except (ValueError,OSError,zipfile.BadZipFile,RuntimeError):pass
    if not mime:fail(415,'document_type','Use a valid PDF, PNG, JPEG, WEBP, UTF-8 text, DOCX or XLSX document without macros.')
    return name,mime,hashlib.sha256(raw).hexdigest()

def root():return get_settings().upload_dir.resolve()
def path(key):
    target=(root()/key).resolve()
    if not target.is_relative_to(root()):fail(404,'document_file','This document file is unavailable.')
    return target

def write(company,raw):
    key=f'documents/{company}/{uuid.uuid4().hex}'
    target=path(key);target.parent.mkdir(parents=True,exist_ok=True)
    encrypted=cipher().encrypt(raw)
    try:
        with target.open('xb') as handle:handle.write(encrypted)
    except Exception:
        target.unlink(missing_ok=True)
        raise
    return key

def read(key,encrypted=True,sha=None):
    target=path(key)
    if not target.is_file():fail(404,'document_file','This document file is unavailable. Contact the document administrator.')
    try:raw=cipher().decrypt(target.read_bytes()) if encrypted else target.read_bytes()
    except (InvalidToken,OSError):fail(503,'document_file','This document cannot be read. Contact the document administrator.')
    if sha and hashlib.sha256(raw).hexdigest()!=sha:fail(503,'document_integrity','The stored document failed its integrity check.')
    return raw
