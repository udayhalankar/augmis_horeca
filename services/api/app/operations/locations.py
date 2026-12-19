"""Explicit, cached address search and immutable user-confirmed location evidence.

Map selections are planning data, never proof of physical attendance.
"""
import hashlib
import json
import uuid
from datetime import datetime, timedelta
from typing import Literal
from urllib.parse import urlparse
import httpx
from fastapi import APIRouter, Depends, Query, Request
from pydantic import Field, model_validator
from sqlalchemy import DateTime, ForeignKey, String, Text, select, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, Session
from app.api.dependencies import current_user
from app.core.config import get_settings
from app.core.security import fail
from app.db.models import Base, utcnow
from app.db.session import get_db
from app.documents.sources import external
from app.masters.schemas import Input
from app.masters.service import audit, company_record
from app.sales import common as c
from app.sales.models import Owned


class Selection(Owned, Base):
    __tablename__ = 'location_selections'
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    latitude: Mapped[float | None]
    longitude: Mapped[float | None]
    address: Mapped[str] = mapped_column(Text)
    address_parts: Mapped[dict] = mapped_column(JSONB,default=dict,server_default='{}')
    source: Mapped[str] = mapped_column(String(30))
    accuracy_m: Mapped[float | None]
    reason: Mapped[str] = mapped_column(Text)
    provider_reference: Mapped[str] = mapped_column(String(200), default='')


class SearchCache(Base):
    __tablename__ = 'map_search_cache'
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    results: Mapped[list] = mapped_column(JSONB)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class SearchGate(Base):
    __tablename__ = 'map_search_gate'
    key: Mapped[str] = mapped_column(String(30), primary_key=True)
    next_allowed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


def internal(user=Depends(current_user)):
    if external(user):
        fail(403, 'map_access', 'Internal application access is required for master location selection.')
    return user


class AddressParts(Input):
    line1: str = Field(default='',max_length=200)
    line2: str = Field(default='',max_length=200)
    city: str = Field(default='',max_length=100)
    state: str = Field(default='',max_length=100)
    postal_code: str = Field(default='',max_length=20)
    country: str = Field(default='',max_length=100)

class ConfirmLocation(Input):
    address_parts: AddressParts = Field(default_factory=AddressParts)
    command_id: uuid.UUID
    latitude: float | None = Field(default=None, ge=-90, le=90, allow_inf_nan=False)
    longitude: float | None = Field(default=None, ge=-180, le=180, allow_inf_nan=False)
    address: str = Field(min_length=5, max_length=2000)
    source: Literal['map_pin', 'address_search', 'device_fix', 'manual_address']
    accuracy_m: float | None = Field(default=None, gt=0, le=100000, allow_inf_nan=False)
    reason: str = Field(min_length=5, max_length=2000)
    provider_reference: str = Field(default='', max_length=200)

    @model_validator(mode='after')
    def coordinates(self):
        if self.source == 'manual_address':
            if self.latitude is not None or self.longitude is not None:
                raise ValueError('Manual address fallback must not claim coordinates.')
        elif self.latitude is None or self.longitude is None:
            raise ValueError('Confirm a map pin before saving this location.')
        if self.source == 'device_fix' and self.accuracy_m is None:
            raise ValueError('A device fix must include its measured accuracy.')
        return self


router = APIRouter(prefix='/api/v1/locations', tags=['Shared location selection'])


@router.get('/config')
def config(user=Depends(internal)):
    settings = get_settings()
    return {'tile_url': settings.maps_tile_url, 'search_enabled': settings.maps_search_enabled,
            'attribution': '© OpenStreetMap contributors', 'provider': 'OSM',
            'search_policy': 'Explicit public-address search only. No autocomplete, bulk search or offline tile downloads.',
            'gps_basis': 'A selected pin is planning data, not verified attendance.'}


def search_address(db, query):
    settings = get_settings()
    if not settings.maps_search_enabled:
        fail(503, 'map_search_disabled', 'Address search is disabled. Select a pin or use the manual address fallback.')
    endpoint = settings.maps_geocoder_url
    if urlparse(endpoint).scheme != 'https':
        fail(503, 'map_provider_configuration', 'Configure an HTTPS geocoding endpoint.')
    normalized = ' '.join(query.casefold().split())
    key = hashlib.sha256((endpoint + '\n' + normalized).encode()).hexdigest()
    # One global DB lock across companies/workers, including errors; no per-user
    # loophole around the public provider's application-wide one request/second.
    db.execute(text("SELECT pg_advisory_xact_lock(782419035)"))
    cached = db.get(SearchCache, key)
    now = utcnow()
    if cached and cached.expires_at > now:
        return {'items': cached.results, 'cached': True, 'attribution': '© OpenStreetMap contributors'}
    gate = db.get(SearchGate, 'interactive')
    if gate and gate.next_allowed_at > now:
        db.commit()
        fail(429, 'map_search_busy', 'Address search is busy. Wait a moment and click Search again.')
    if not gate:
        gate = SearchGate(key='interactive'); db.add(gate)
    gate.next_allowed_at = now + timedelta(seconds=1.1)
    db.flush()
    try:
        response = httpx.get(endpoint, params={'q': query, 'format': 'jsonv2', 'limit': 5, 'addressdetails': 1},
                             headers={'User-Agent': settings.maps_user_agent}, timeout=8, follow_redirects=False)
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, list): raise ValueError('Unexpected provider response')
        results = []
        for row in payload[:5]:
            lat, lon = float(row['lat']), float(row['lon'])
            if not (-90 <= lat <= 90 and -180 <= lon <= 180): continue
            parts=row.get('address',{})
            structured={'line1':' '.join(str(parts.get(k,'')) for k in ('house_number','road')).strip()[:200],'line2':str(parts.get('suburb',''))[:200],'city':str(parts.get('city') or parts.get('town') or parts.get('village') or '')[:100],'state':str(parts.get('state',''))[:100],'postal_code':str(parts.get('postcode',''))[:20],'country':str(parts.get('country',''))[:100]}
            results.append({'address_parts':structured,'latitude': lat, 'longitude': lon, 'address': str(row.get('display_name', ''))[:2000],
                            'provider_reference': 'osm:' + str(row.get('osm_type', '')) + ':' + str(row.get('osm_id', ''))})
        if not cached:
            cached = SearchCache(key=key); db.add(cached)
        cached.results, cached.expires_at = results, now + timedelta(days=7)
        # Keep a gap after the response as well as between request starts.
        gate.next_allowed_at = utcnow() + timedelta(seconds=1.1)
        db.commit()
        return {'items': results, 'cached': False, 'attribution': '© OpenStreetMap contributors'}
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        gate.next_allowed_at = utcnow() + timedelta(seconds=2)
        db.commit()
        fail(503, 'map_search_unavailable', 'Address search is unavailable. Try a map pin or save a manual address pending location confirmation.')


@router.get('/search')
def search(q: str = Query(min_length=3, max_length=200), user=Depends(internal), db: Session = Depends(get_db)):
    return search_address(db, q)


@router.post('/confirm')
def confirm(data: ConfirmLocation, request: Request, user=Depends(internal), db: Session = Depends(get_db)):
    def execute():
        row = Selection(company_id=user.company_id, actor_id=user.id, **data.model_dump(exclude={'command_id'}))
        db.add(row); db.flush()
        return selection_output(row)
    return c.command(db, user, request.state.request_id, 'locations.confirm', data, execute)


def selection_output(row):
    return c.encode({k: getattr(row, k) for k in ('id', 'latitude', 'longitude', 'address', 'address_parts', 'source', 'accuracy_m', 'reason', 'actor_id', 'created_at', 'provider_reference')})


@router.get('/selections/{ident}')
def detail(ident: uuid.UUID, user=Depends(internal), db: Session = Depends(get_db)):
    return selection_output(company_record(db, Selection, ident, user.company_id))


def selected(db, user, ident, coordinates_required=False):
    row = company_record(db, Selection, ident, user.company_id)
    if coordinates_required and row.latitude is None:
        fail(422, 'location_confirmation_required', 'This workflow needs a confirmed pin. A manual address is still unverified.')
    return row


@router.get('/target')
def target_location(prospect_id: uuid.UUID | None = None, customer_id: uuid.UUID | None = None,
                    user=Depends(internal), db: Session=Depends(get_db)):
    if not c.permitted(user,'crm.view'):
        fail(403,'crm_access','CRM access is required.')
    from app.crm.service import target
    from app.crm.models import CustomerLocation
    subject=target(db,prospect_id,customer_id,user)
    row=subject if prospect_id else db.scalar(select(CustomerLocation).where(CustomerLocation.company_id==user.company_id,CustomerLocation.customer_id==customer_id))
    if not row:return {'latitude':None,'longitude':None,'location_id':None}
    return {'latitude':row.latitude,'longitude':row.longitude,'location_id':row.location_id}


class EvidenceException(Input):
    command_id: uuid.UUID
    delivery_id: uuid.UUID
    location_id: uuid.UUID | None = None
    reason: str = Field(min_length=5,max_length=2000)


@router.post('/evidence-exceptions')
def evidence_exception(data: EvidenceException,request: Request,user=Depends(current_user),db: Session=Depends(get_db)):
    # External assigned drivers may request review but never move a master pin
    # or use a manual planning point as a physically verified POD.
    if not c.permitted(user,'logistics.drive'):
        fail(403,'evidence_access','Delivery execution access is required.')
    from app.logistics.service import delivery,event
    from app.work.service import integration_task
    def execute():
        row=delivery(db,data.delivery_id,user)
        if data.location_id:selected(db,user,data.location_id)
        ev=event(db,user,'delivery.unverified_evidence',row,data={'verification_status':'manual_unverified','reason':data.reason,'planning_location_id':str(data.location_id) if data.location_id else None})
        task=integration_task(db,user,'delivery-location-exception:'+str(ev.id),'Review unverified delivery evidence',
            row.code+': '+data.reason+'. Delivery and invoicing remain controlled by the POD workflow; task completion does not create GPS evidence.',path='/logistics',permission='logistics.manage')
        return {'id':ev.id,'verification_status':'manual_unverified','review_task_id':task.id,'delivery_status':row.status}
    return c.command(db,user,request.state.request_id,'locations.evidence_exception',data,execute)


@router.get('/map-assets/{filename}')
def map_asset(filename: str):
    from pathlib import Path
    from fastapi.responses import FileResponse
    # Fixed public renderer assets carry no credentials or business data.
    if filename not in {'picker.html','territories.html','leaflet.js','leaflet.css','LICENSE'}:
        fail(404,'asset_missing','Unknown map asset.')
    return FileResponse(Path(__file__).parent/'map_assets'/filename,headers={'Cache-Control':'public, max-age=604800'})
