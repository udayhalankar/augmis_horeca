"""Explicit, bounded OSM business discovery, distinct from address geocoding."""
import hashlib,math,time,uuid,re,unicodedata
from datetime import timedelta
from difflib import SequenceMatcher
from urllib.parse import urlparse
import httpx
from fastapi import APIRouter,Depends,Request
from pydantic import Field
from sqlalchemy import ForeignKey,select,text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped,mapped_column,Session
from app.db.models import Base,User,utcnow
from app.db.session import get_db
from app.api.dependencies import require_permission
from app.core.config import get_settings
from app.core.security import fail
from app.masters.schemas import Input
from app.masters.service import company_record,check_version,audit
from app.masters import models as master
from app.operations.locations import Selection,SearchCache,SearchGate
from app.sales import common as c
from . import models as m,service as crm

class DiscoveryPolicy(Base):
    __tablename__='crm_discovery_policies'
    company_id:Mapped[uuid.UUID]=mapped_column(ForeignKey('companies.id'),primary_key=True)
    version:Mapped[int]=mapped_column(default=1)
    config:Mapped[dict]=mapped_column(JSONB)

class Area(Input):
    territory_id:uuid.UUID=Field(json_schema_extra={'reference':'territories'})
    location_id:uuid.UUID=Field(json_schema_extra={'location_picker':True})
    radius_metres:int=Field(ge=100,le=100000)

class Policy(Input):
    command_id:uuid.UUID
    version:int|None=Field(default=None,ge=1)
    enabled:bool=False
    provider_terms_acknowledged:bool=False
    maximum_radius_metres:int=Field(default=1000,ge=100,le=3000)
    areas:list[Area]=Field(default_factory=list,max_length=100)
    reason:str=Field(min_length=5,max_length=2000)

class Search(Input):
    location_id:uuid.UUID=Field(json_schema_extra={'location_picker':True})
    territory_id:uuid.UUID=Field(json_schema_extra={'reference':'territories'})
    radius_metres:int=Field(default=500,ge=100,le=3000)
    category:str=Field(default='all',pattern='^(all|restaurant|cafe|hotel|caterer)$')

def distance(a,b,c1,d):
    lat=math.radians(c1-a);lon=math.radians(d-b)
    value=math.sin(lat/2)**2+math.cos(math.radians(a))*math.cos(math.radians(c1))*math.sin(lon/2)**2
    return 6371000*2*math.asin(min(1,math.sqrt(value)))

def normalize(value):return re.sub(r'[^\w]','',unicodedata.normalize('NFKC',value).casefold())

def duplicate_matches(db,user,name,phone,address):
    result=[];normal=normalize(name);number=re.sub(r'\D','',phone)[-10:]
    for model in (m.Prospect,master.Customer):
        for row in db.scalars(select(model).where(model.company_id==user.company_id)):
            other=normalize(row.name);row_phone=re.sub(r'\D','',getattr(row,'phone',''))[-10:]
            score=SequenceMatcher(None,normal,other).ratio()
            if not (normal==other or number and number==row_phone or score>=.88):continue
            executive=getattr(row,'executive_id',getattr(row,'sales_executive_id',None));owner=db.get(User,executive) if executive else None
            visible=crm.manager(user) or 'crm.all.view' in __import__('app.services.access',fromlist=['permission_codes']).permission_codes(user) or executive==user.id
            result.append({'kind':'prospect' if model is m.Prospect else 'customer','id':str(row.id) if visible else None,'name':row.name if visible else 'Existing record outside your assignment','owner':owner.full_name if owner else 'Unassigned','status':row.status if visible else 'Contact manager','match':'phone' if number and number==row_phone else 'exact_name' if normal==other else 'similar_name'})
    return result[:10]

def policy_output(db,user):
    row=db.get(DiscoveryPolicy,user.company_id)
    allocations=list(db.scalars(select(m.TerritoryAllocation).where(m.TerritoryAllocation.company_id==user.company_id,m.TerritoryAllocation.executive_id==user.id,m.TerritoryAllocation.is_active)))
    cfg=row.config if row else {'enabled':False,'maximum_radius_metres':1000,'areas':[],'provider_terms_acknowledged':False}
    areas=[a for a in cfg['areas'] if crm.manager(user) or a['territory_id'] in {str(r.territory_id) for r in allocations}]
    return {**cfg,'areas':[{**a,'territory':company_record(db,master.Territory,uuid.UUID(a['territory_id']),user.company_id).name} for a in areas],'version':row.version if row else None,'can_manage':crm.manager(user),'provider':'OSM / Overpass','attribution':'© OpenStreetMap contributors (ODbL)','coverage':'Community mapped businesses; coverage and contact details may be incomplete. No forecast revenue is inferred.','schema':Policy.model_json_schema() if crm.manager(user) else None}

def search_provider(db,data,pin):
    settings=get_settings();endpoint=settings.maps_discovery_url
    if not settings.maps_discovery_enabled or urlparse(endpoint).scheme!='https':fail(503,'discovery_disabled','Configure an approved HTTPS discovery provider.')
    key=hashlib.sha256(('discovery:'+endpoint+f':{pin.latitude:.5f}:{pin.longitude:.5f}:{data.radius_metres}:{data.category}').encode()).hexdigest()
    db.execute(text('SELECT pg_advisory_xact_lock(782419036)'));now=utcnow();cached=db.get(SearchCache,key)
    if cached and cached.expires_at>now:return cached.results,True,now
    gate=db.get(SearchGate,'discovery')
    if gate and gate.next_allowed_at>now:db.commit();fail(429,'discovery_busy','Discovery is busy. Wait before explicitly searching again.')
    if not gate:gate=SearchGate(key='discovery',next_allowed_at=now+timedelta(seconds=10));db.add(gate)
    budget_key='discovery-budget:'+now.date().isoformat();budget=db.get(SearchCache,budget_key)
    if not budget:budget=SearchCache(key=budget_key,results=[{'requests':0,'bytes':0,'seconds':0}],expires_at=now+timedelta(days=2));db.add(budget)
    usage=dict(budget.results[0])
    if usage['requests']>=100 or usage['bytes']>=20000000 or usage['seconds']>=300:db.commit();fail(429,'discovery_daily_limit','Application discovery allowance reached. Use existing results or configure dedicated hosting.')
    usage['requests']+=1;gate.next_allowed_at=now+timedelta(seconds=10);budget.results=[usage];db.flush()
    categories={'restaurant':[('amenity','restaurant'),('amenity','fast_food')],'cafe':[('amenity','cafe')],'hotel':[('tourism','hotel')],'caterer':[('craft','caterer')]}
    tags=sum(categories.values(),[]) if data.category=='all' else categories[data.category]
    clauses=''.join(f'nwr["{k}"="{v}"]["name"](around:{data.radius_metres},{pin.latitude:.6f},{pin.longitude:.6f});' for k,v in tags)
    query='[out:json][timeout:15][maxsize:16777216];('+clauses+');out center tags 100;'
    started=time.monotonic();error=None;items=[]
    try:
        with httpx.stream('POST',endpoint,data={'data':query},headers={'User-Agent':settings.maps_user_agent},timeout=20,follow_redirects=False) as response:
            response.raise_for_status();raw=bytearray()
            for chunk in response.iter_bytes():
                raw.extend(chunk)
                if len(raw)>1000000:raise ValueError('Discovery response limit')
        usage['bytes']+=len(raw)
        import json
        payload=json.loads(raw)
        if payload.get('remark'):raise ValueError('Incomplete provider result')
        for row in payload.get('elements',[])[:100]:
            tags=row.get('tags',{});center=row.get('center',row);lat=float(center['lat']);lon=float(center['lon'])
            if not math.isfinite(lat) or not math.isfinite(lon) or not -90<=lat<=90 or not -180<=lon<=180:continue
            metres=distance(pin.latitude,pin.longitude,lat,lon)
            if metres>data.radius_metres:continue
            address=', '.join(str(tags.get('addr:'+k,'')) for k in ('housenumber','street','suburb','city','postcode') if tags.get('addr:'+k))
            items.append({'provider_id':'osm:'+str(row['type'])+':'+str(row['id']),'name':str(tags.get('name','Unnamed establishment'))[:200],'latitude':lat,'longitude':lon,'category':tags.get('amenity') or tags.get('tourism') or tags.get('craft'),'address':address or 'Address not mapped','phone':str(tags.get('contact:phone') or tags.get('phone') or '')[:100],'distance_metres':round(metres),'source':'OpenStreetMap / Overpass','source_as_of':payload.get('osm3s',{}).get('timestamp_osm_base'),'fetched_at':now.isoformat()})
    except (httpx.HTTPError,ValueError,KeyError,TypeError):error=True
    usage['seconds']+=math.ceil(time.monotonic()-started);budget.results=[usage];gate.next_allowed_at=utcnow()+timedelta(seconds=10)
    if not error:
        cached=SearchCache(key=key,results=items,expires_at=now+timedelta(minutes=15)) if not cached else cached
        cached.results=items;cached.expires_at=now+timedelta(minutes=15);db.add(cached)
    db.commit()
    if error:fail(503,'discovery_unavailable','Nearby business search is unavailable. Retry later; no prospect was created.')
    return items,False,now

router=APIRouter(prefix='/api/v1/crm/discovery',tags=['External business discovery'],dependencies=[Depends(require_permission('crm.view'))])
@router.get('/policy')
def policy(user=Depends(require_permission('crm.view')),db:Session=Depends(get_db)):return policy_output(db,user)
@router.put('/policy')
def save(data:Policy,request:Request,user=Depends(require_permission('crm.manage')),db:Session=Depends(get_db)):
    def execute():
        row=db.get(DiscoveryPolicy,user.company_id)
        if row:check_version(row,data.version)
        elif data.version is not None:fail(409,'discovery_version','Reload discovery settings.')
        if data.enabled and (not data.areas or not data.provider_terms_acknowledged):fail(422,'discovery_policy','Configure permitted territory areas and acknowledge provider terms before enabling discovery.')
        for area in data.areas:
            company_record(db,master.Territory,area.territory_id,user.company_id);pin=company_record(db,Selection,area.location_id,user.company_id)
            if pin.latitude is None:fail(422,'discovery_area_pin','A discovery area requires a confirmed map pin.')
        before=row.config if row else None
        if not row:row=DiscoveryPolicy(company_id=user.company_id,version=0);db.add(row)
        row.config=data.model_dump(mode='json',exclude={'command_id','version'});row.version+=1;db.flush();audit(db,user,request.state.request_id,'discovery.policy.changed','crm_discovery_policies',user.company_id,before,row.config)
        return policy_output(db,user)
    return c.command(db,user,request.state.request_id,'crm.discovery.policy',data,execute)
@router.post('/search')
def search(data:Search,request:Request,user=Depends(require_permission('crm.view')),db:Session=Depends(get_db)):
    policy=policy_output(db,user)
    if not policy['enabled']:fail(409,'discovery_not_configured','A CRM manager must configure territory areas and enable nearby-business discovery.')
    if data.radius_metres>policy['maximum_radius_metres']:fail(422,'discovery_radius','Use the configured discovery radius limit.')
    pin=company_record(db,Selection,data.location_id,user.company_id)
    if pin.latitude is None:fail(422,'discovery_pin','Select and confirm a map search centre.')
    permitted=False
    for area in policy['areas']:
        if area['territory_id']!=str(data.territory_id):continue
        center=company_record(db,Selection,uuid.UUID(area['location_id']),user.company_id)
        if distance(center.latitude,center.longitude,pin.latitude,pin.longitude)+data.radius_metres<=area['radius_metres']:permitted=True
    if not permitted:fail(403,'discovery_area','The entire search circle must lie within an assigned, approved territory area.')
    items,cached,now=search_provider(db,data,pin)
    result=[{**r,'existing_matches':duplicate_matches(db,user,r['name'],r['phone'],r['address'])} for r in sorted(items,key=lambda r:r['distance_metres'])]
    audit(db,user,request.state.request_id,'discovery.searched','crm_discovery_policies',user.company_id,None,{'territory_id':str(data.territory_id),'radius_metres':data.radius_metres,'category':data.category,'results':len(items),'cached':cached});db.commit()
    return {'items':result,'cached':cached,'as_of':now,'attribution':policy['attribution'],'coverage':policy['coverage'],'truncated':len(items)>=100,'capture':'Discovery results are external references, not saved prospects. Duplicate hints require independent review before master creation.'}
