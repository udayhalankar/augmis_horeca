"""Resumable catalogue/photo enrichment confined to the existing India demo.

Commands: python -m app.migration.expand_catalogue products|photos|verify
Photo originals/prompts and a lightweight progress manifest live in ignored var/.
No opening stock, customer, supplier or financial transactions are fabricated.
"""
import argparse
import hashlib
import json
import time
import uuid
from decimal import Decimal as D
from pathlib import Path

import httpx
import jwt
from sqlalchemy import select,func

from app.db.models import Company
from app.db.session import SessionLocal
from app.masters import models as m,service as masters
from app.commerce import models as commerce
from app.migration.models import DemoRun
from app.pricing.models import PriceListItem
from .catalogue_products import EXPANSION,new_products,photo_jobs

ROOT=Path(__file__).resolve().parents[4]
FOLDER=ROOT/'var/demo-india-v1/photography'
NAMESPACE=uuid.UUID('d6967b64-d21b-4f66-8d73-6fd9d82b9100')


class Enrichment:
    def __init__(self):
        with SessionLocal() as db:
            run=db.scalar(select(DemoRun).where(DemoRun.dataset_version=='india-v1'))
            if not run or db.get(Company,run.company_id).name!='NexaHORECA India Demo':
                raise ValueError('Only the explicitly provisioned fictional India demo can receive catalogue enrichment.')
            self.company=run.company_id
            self.owner=next(r for r in json.loads(masters.cipher().decrypt(run.credentials_encrypted.encode())) if r['email'].startswith('ananya.rao@'))
        FOLDER.mkdir(parents=True,exist_ok=True)
        self.client=httpx.Client(base_url='http://127.0.0.1:9001/api/v1/',timeout=90)
        self.token=None

    def request(self,method,path,**kwargs):
        if not self.token or jwt.decode(self.token,options={'verify_signature':False})['exp']<time.time()+60:
            r=self.client.post('auth/login',json={'email':self.owner['email'],'password':self.owner['password']});r.raise_for_status()
            identity=r.json()
            if identity['user']['company_id']!=str(self.company):raise ValueError('Demo identity crossed company scope.')
            self.token=identity['access_token']
        r=self.client.request(method,path,headers={'Authorization':'Bearer '+self.token},**kwargs)
        if not r.is_success:raise ValueError(f'{method} {path}: {r.status_code}: {r.text[:700]}')
        return r.json()

    def command(self,path,key,**body):
        return self.request('POST',path,json={'command_id':str(uuid.uuid5(NAMESPACE,key)),**body})

    def masters(self,model):
        with SessionLocal() as db:return {row.code:row for row in db.scalars(select(model).where(model.company_id==self.company))}

    def products(self):
        uoms=self.masters(m.Uom)
        if 'PACK' not in uoms:
            self.request('POST','masters/uoms',json={'code':'PACK','name':'Pack / Bundle / Crate','decimal_places':0})
            uoms=self.masters(m.Uom)
        categories=self.masters(m.ProductCategory);families=self.masters(m.ProductFamily)
        for cat,name,*_ in EXPANSION:
            if cat not in categories:raise ValueError('Install the approved category list first: '+cat)
            if cat not in families:
                self.request('POST','masters/product-families',json={'code':cat,'name':name,'description':'Fictional India demo product family. Four specification/pack variations; AI-generated representative photography.'})
        families=self.masters(m.ProductFamily);products=self.masters(m.Product);lists=self.masters(m.PriceList)
        prices={'STANDARD':D(1),'WHOLESALE':D('.95'),'KEY_ACCOUNT':D('.92'),'ECOMMERCE':D('1.04')}
        added=0
        for spec in new_products():
            item=products.get(spec['code'])
            if item is None:
                body={k:v for k,v in spec.items() if k not in ('category_code','family_key','uom_code')}
                body.update(category_id=str(categories[spec['category_code']].id),family_id=str(families[spec['family_key']].id),uom_id=str(uoms[spec['uom_code']].id),purchase_uom_id=str(uoms[spec['uom_code']].id),sales_uom_id=str(uoms[spec['uom_code']].id),conversion_factor=1,sales_conversion_factor=1)
                row=self.request('POST','masters/products',json=body)
                with SessionLocal() as db:item=db.get(m.Product,uuid.UUID(row['id']))
                products[item.code]=item;added+=1
            for code,factor in prices.items():
                if code not in lists:raise ValueError('Required demo price list is missing: '+code)
                with SessionLocal() as db:
                    exists=db.scalar(select(PriceListItem.id).where(PriceListItem.company_id==self.company,PriceListItem.price_list_id==lists[code].id,PriceListItem.product_id==item.id,PriceListItem.uom_id==item.sales_uom_id))
                if not exists:self.request('POST','pricing/price-items',json={'price_list_id':str(lists[code].id),'product_id':str(item.id),'uom_id':str(item.sales_uom_id),'unit_price':str((D(spec['standard_selling_price'])*factor).quantize(D('.01')))})
            print('Catalogue and four price lists ready: '+spec['code'],flush=True)
        print(f'Created {added} products; preserved all existing product assignments, stock and transactions.',flush=True)

    def photos(self,allow_partial=False):
        products=self.masters(m.Product);done=0;missing=[]
        for item in products.values():
            key='-'.join(item.code.split('-')[:2]) if item.code.startswith('NH-') else item.code.removeprefix('DEMO-').rsplit('-',1)[0] if item.code.startswith('DEMO-HC-') else None
            if key is None:continue
            path=FOLDER/'web'/(key+'.webp')
            if not path.is_file():missing.append(key);continue
            raw=path.read_bytes();digest=hashlib.sha256(raw).hexdigest()
            with SessionLocal() as db:
                attachment=db.scalar(select(m.ProductAttachment).where(m.ProductAttachment.company_id==self.company,m.ProductAttachment.product_id==item.id,m.ProductAttachment.sha256==digest,m.ProductAttachment.is_active))
                ident=str(attachment.id) if attachment else None
            if ident is None:
                ident=self.request('POST',f'masters/products/{item.id}/files',files={'file':(key+'-AI-demo-photo.webp',raw,'image/webp')})['id']
            media=self.request('GET','commerce/admin/media',params={'product_id':str(item.id)})
            for previous in media:
                if str(previous['attachment_id'])==str(ident) and previous['is_published']:continue
                # Preserve old files/history; replace only their storefront publication.
                if previous['is_published'] and str(previous['attachment_id'])!=str(ident):
                    self.command('commerce/admin/media',f'unpublish:{item.id}:{previous["attachment_id"]}:{previous["version"]}',attachment_id=previous['attachment_id'],version=previous['version'],is_published=False,sort_order=previous['sort_order'])
            current=next((r for r in media if str(r['attachment_id'])==str(ident)),None)
            if not current or not current['is_published']:
                self.command('commerce/admin/media',f'photo:{item.id}:{digest}:{current["version"] if current else 0}',attachment_id=ident,version=current['version'] if current else None,is_published=True,sort_order=0)
            done+=1
            if done%20==0:print(f'{done} demo products now use photographic imagery.',flush=True)
        state={'company':'NexaHORECA India Demo','illustrative':True,'photos_applied_to_products':done,'missing_family_photos':sorted(set(missing)),'photo_families':len(photo_jobs()),'new_skus':len(list(new_products()))}
        (FOLDER/'publication.json').write_text(json.dumps(state,indent=2),encoding='utf-8')
        print(json.dumps(state),flush=True)
        if missing and not allow_partial:raise ValueError('Generate/prepare all missing family images, then resume this command.')

    def verify(self):
        from app.commerce.service import catalogue
        from app.commerce.routes import categories
        with SessionLocal() as db:
            store=db.get(commerce.Store,self.company)
            visible=categories(store.slug,db)
            products=list(db.scalars(select(m.Product).where(m.Product.company_id==self.company)))
            assert len(products)==300,f'Expected 300 demo products; found {len(products)}.'
            assert len(visible)==34,f'Expected 34 visible categories; found {len(visible)}.'
            missing=[]
            from app.core.config import get_settings
            for item in products:
                images=list(db.execute(select(commerce.ProductMedia,m.ProductAttachment).join(m.ProductAttachment,m.ProductAttachment.id==commerce.ProductMedia.attachment_id).where(commerce.ProductMedia.company_id==self.company,m.ProductAttachment.product_id==item.id,commerce.ProductMedia.is_published,m.ProductAttachment.is_active)))
                if len(images)!=1 or not images[0][1].filename.endswith('-AI-demo-photo.webp') or not (get_settings().upload_dir/images[0][1].storage_key).is_file():missing.append(item.code)
            assert not missing,'Products without the intended photographic image: '+', '.join(missing)
            result={'company':'NexaHORECA India Demo','products':len(products),'visible_categories':len(visible),'visible_products':catalogue(db,store)['total'],'photographic_products':len(products),'new_skus':100,'fictional_demo':True,'new_opening_stock_posted':False}
            (FOLDER/'verification.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
            print(json.dumps(result),flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('action',choices=['products','photos','verify']);parser.add_argument('--partial',action='store_true',help='Publish available photos while remaining family images generate.');args=parser.parse_args()
    job=Enrichment()
    try:
        if args.action=='photos':job.photos(args.partial)
        else:getattr(job,args.action)()
    finally:job.client.close()


if __name__=='__main__':main()
