"""Locations RECLAIM keeps: where a phone was at registration and when a request was posted (staff only, for fraud checks),
and where the provider is while doing the work (see during.py)."""
from decimal import Decimal
from pydantic import Field
from sqlalchemy import func, select
from app.db.models import utcnow
from app.masters.schemas import Input
from . import models as m


class Place(Input):
    lat: Decimal = Field(ge=-90, le=90, max_digits=9, decimal_places=6)
    lng: Decimal = Field(ge=-180, le=180, max_digits=9, decimal_places=6)
    accuracy: int = Field(default=0, ge=0, le=100_000)     # metres, as the phone reports it


def place(p: Place | None) -> dict:
    return {'lat': str(p.lat), 'lng': str(p.lng), 'accuracy': p.accuracy, 'at': utcnow().isoformat()} if p else {}


def map_link(lat, lng) -> str: return f'https://www.openstreetmap.org/?mlat={lat}&mlon={lng}#map=17/{lat}/{lng}'


def place_out(d: dict | None):
    return {**d, 'map': map_link(d['lat'], d['lng'])} if d and d.get('lat') is not None else None


def last_location(db, case_id):
    return db.scalar(select(m.CaseLocation).where(m.CaseLocation.case_id == case_id).order_by(m.CaseLocation.created_at.desc()).limit(1))


def location_out(row):
    return {'lat': str(row.lat), 'lng': str(row.lng), 'accuracy': row.accuracy, 'at': row.created_at, 'map': map_link(row.lat, row.lng)} if row else None


def staff_places(db, case):
    """Everything about places for staff: where the request was posted from, and the provider's trail during the service."""
    return {'posted_from': place_out(case.submitted_at_place), 'service_started_at': case.service_started_at,
            'provider_last': location_out(last_location(db, case.id)),
            'provider_points': db.scalar(select(func.count()).select_from(m.CaseLocation).where(m.CaseLocation.case_id == case.id))}
