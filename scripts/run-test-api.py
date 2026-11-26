"""Explicit, local-only API server for a separately managed browser test run."""
import os
import sys
from pathlib import Path
from dotenv import dotenv_values
from sqlalchemy.engine import make_url

root=Path(__file__).resolve().parents[1]
values=dotenv_values(root/'.env',encoding='utf-8-sig')
url=values.get('TEST_DATABASE_URL')
if not url or not make_url(url).database.endswith('_test') or url==values.get('DATABASE_URL'):
    raise RuntimeError('A separate _test database is required.')
os.environ.update(DATABASE_URL=url,AUCTION_SCHEDULER_ENABLED='false',REPEAT_SCHEDULER_ENABLED='false',SERVICE_SCHEDULER_ENABLED='false',
    APPROVAL_SCHEDULER_ENABLED='false',WORK_SCHEDULER_ENABLED='false',MAIL_ENABLED='false',BACKUP_SCHEDULER_ENABLED='false',BUSINESS_EVENTS_SCHEDULER_ENABLED='false',SECURITY_RATE_LIMIT='10000',UPLOAD_DIR=str(root/'artifacts/e2e-uploads'))
sys.path.insert(0,str(root/'services/api'))
import uvicorn
if __name__=='__main__':uvicorn.run('app.main:app',host='127.0.0.1',port=8011)
