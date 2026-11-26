"""Idempotent, visibly fictional documents for the approved India demo company."""
import json
import uuid
from datetime import timedelta
import jwt
from sqlalchemy import select
from app.core.config import get_settings
from app.db.models import User,AuthSession,utcnow
from app.db.session import SessionLocal
from app.migration.scenarios import Runner
from app.seed import seed_roles
from app.sales import common as c
from . import sources as sources,service as v

def pdf(lines):
    # A small valid PDF with readable text and an explicit fictional-data mark.
    escape=lambda value:str(value).encode('ascii','replace').decode().replace('\\','\\\\').replace('(','\\(').replace(')','\\)')
    stream='BT /F1 11 Tf 45 790 Td 15 TL '+ ' '.join('('+escape(line)+') Tj T*' for line in lines)+' ET'
    bodies=[b'<< /Type /Catalog /Pages 2 0 R >>',b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
        b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>',
        b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',b'<< /Length '+str(len(stream.encode())).encode()+b' >>\nstream\n'+stream.encode()+b'\nendstream']
    raw=b'%PDF-1.4\n';offsets=[0]
    for i,body in enumerate(bodies,1):offsets.append(len(raw));raw+=str(i).encode()+b' 0 obj\n'+body+b'\nendobj\n'
    start=len(raw);raw+=b'xref\n0 6\n0000000000 65535 f \n'+b''.join(f'{n:010d} 00000 n \n'.encode() for n in offsets[1:])
    return raw+b'trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n'+str(start).encode()+b'\n%%EOF\n'

def main():
    runner=Runner();prefix='documents15-'
    try:
        with SessionLocal() as db:
            seed_roles(db);db.commit();owner=db.get(User,uuid.UUID(runner.users['ananya.rao']));day=c.today(db,owner)
            choices=[]
            for kind in ('customer','supplier','quotation','so','rfq','po','grn','invoice','supplier_invoice','pod','rma'):
                model=sources.model_for(kind)
                row=next((r for r in db.scalars(select(model).where(model.company_id==runner.company).order_by(model.created_at,model.id)) if sources.readable(db,kind,r.id,owner,True)),None)
                if row:choices.append((kind,row.id,getattr(row,'name',getattr(row,'code',kind))))
        response=runner.client.get('/api/v1/documents/catalog',headers=runner.headers('ananya.rao'));response.raise_for_status()
        categories={r['code']:r['id'] for r in response.json()['categories']}
        for kind,ident,name in choices:
            checkpoint=prefix+kind
            if checkpoint in runner.state:continue
            category='CUSTOMER_AGREEMENT' if kind=='customer' else 'SUPPLIER_CERTIFICATE' if kind=='supplier' else 'GENERAL'
            title=('Annual packaging supply agreement - ' if kind=='customer' else 'Packaging material compliance certificate - ' if kind=='supplier' else 'Supporting evidence - ')+name
            body={'command_id':str(uuid.uuid5(runner.ident,checkpoint)),'title':title[:200],'description':'Fictional India demo evidence. Not a real contract, certificate or tax document.',
                'category_id':categories[category],'entity_type':kind,'entity_id':str(ident),'classification':'restricted' if kind=='customer' else 'standard',
                'shared':False,'issued_on':str(day-timedelta(days=30)),'expires_on':str(day+timedelta(days=7 if kind=='supplier' else 90)) if kind in ('customer','supplier') else None,
                'reference':'DEMO-DOC15-'+kind.upper(),'note':'Initial fictional evidence retained against the canonical business record.'}
            content=pdf(['NexaHORECA India Demo','DEMO - NOT VALID FOR BUSINESS USE','',title,'Related record: '+name,
                'Document reference: '+body['reference'],'Business location: India','Issued: '+body['issued_on'],'Expiry: '+str(body['expires_on'] or 'Not applicable'),'',
                'Packaging specification: paper and foodservice consumables.','Evidence retained for training and document-control demonstrations.','No supplier verification, order, stock or accounting change is implied.'])
            response=runner.client.post('/api/v1/documents/upload',headers=runner.headers('ananya.rao'),data={'metadata':json.dumps(body)},files={'file':('demo-'+kind+'.pdf',content,'application/pdf')})
            if not response.is_success:raise ValueError(f'Demo {kind} document failed ({response.status_code}).')
            runner.checkpoint(checkpoint,{'id':response.json()['id']})
        # Show a retained first revision and a controlled renewal.
        if prefix+'customer' in runner.state and prefix+'customer-revision' not in runner.state:
            ident=runner.state[prefix+'customer']['id'];response=runner.client.get('/api/v1/documents/records/'+ident,headers=runner.headers('ananya.rao'));response.raise_for_status();row=response.json()
            body={'command_id':str(uuid.uuid5(runner.ident,prefix+'customer-revision')),'version':row['version'],'issued_on':str(day),'expires_on':str(day+timedelta(days=365)),
                'reference':'DEMO-AGREEMENT-RENEWAL','note':'Fictional annual renewal; original agreement remains downloadable as revision 1.'}
            response=runner.client.post('/api/v1/documents/records/'+ident+'/versions',headers=runner.headers('ananya.rao'),data={'metadata':json.dumps(body)},files={'file':('demo-agreement-renewal.pdf',pdf(['NexaHORECA India Demo','DEMO - NOT VALID FOR BUSINESS USE','Annual packaging agreement renewal','Valid until: '+body['expires_on']]),'application/pdf')})
            if not response.is_success:raise ValueError('Demo agreement renewal failed.')
            runner.checkpoint(prefix+'customer-revision',{'id':ident})
        print(f'Step 15 sample documents are ready for {len(choices)} record types in NexaHORECA India Demo only. No business balances changed.')
    finally:
        settings=get_settings()
        with SessionLocal() as db:
            for token in runner.tokens.values():
                claims=jwt.decode(token,settings.jwt_secret,algorithms=['HS256'],issuer=settings.jwt_issuer,audience=settings.jwt_audience,options={'verify_exp':False})
                session=db.get(AuthSession,uuid.UUID(claims['sid']))
                if session:session.revoked_at=utcnow()
            db.commit()
        runner.client.close()

if __name__=='__main__':main()
