"""Immutable event envelopes and attempts; mutable per-consumer delivery state."""
import uuid
from datetime import datetime
from sqlalchemy import ForeignKey,String,Text,DateTime,Boolean,UniqueConstraint,CheckConstraint,Index
from sqlalchemy.dialects.postgresql import JSONB,UUID
from sqlalchemy.orm import Mapped,mapped_column
from app.db.models import Base,utcnow

class Event(Base):
    __tablename__='business_events'
    __table_args__=(UniqueConstraint('company_id','source_key'),)
    id:Mapped[uuid.UUID]=mapped_column(UUID(as_uuid=True),primary_key=True,default=uuid.uuid4)
    company_id:Mapped[uuid.UUID]=mapped_column(ForeignKey('companies.id'),index=True)
    event_type:Mapped[str]=mapped_column(String(80),index=True)
    schema_version:Mapped[int]=mapped_column(default=1)
    aggregate_type:Mapped[str]=mapped_column(String(60))
    aggregate_id:Mapped[uuid.UUID]=mapped_column(UUID(as_uuid=True),index=True)
    source_key:Mapped[str]=mapped_column(String(240))
    payload:Mapped[dict]=mapped_column(JSONB)
    fingerprint:Mapped[str]=mapped_column(String(64))
    actor_id:Mapped[uuid.UUID|None]=mapped_column(ForeignKey('users.id'))
    request_id:Mapped[str]=mapped_column(String(100))
    causation_id:Mapped[uuid.UUID|None]=mapped_column(ForeignKey('business_events.id'))
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=utcnow)

class Delivery(Base):
    __tablename__='business_event_deliveries'
    __table_args__=(UniqueConstraint('event_id','consumer'),CheckConstraint("status IN ('pending','processing','blocked','retry','processed','dead_letter')",name='ck_business_delivery_status'),Index('ix_business_delivery_due','status','next_attempt'))
    id:Mapped[uuid.UUID]=mapped_column(UUID(as_uuid=True),primary_key=True,default=uuid.uuid4)
    company_id:Mapped[uuid.UUID]=mapped_column(ForeignKey('companies.id'),index=True)
    event_id:Mapped[uuid.UUID]=mapped_column(ForeignKey('business_events.id'),index=True)
    consumer:Mapped[str]=mapped_column(String(80))
    status:Mapped[str]=mapped_column(String(20),default='pending')
    attempts:Mapped[int]=mapped_column(default=0)
    next_attempt:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=utcnow)
    last_code:Mapped[str]=mapped_column(String(80),default='')
    last_message:Mapped[str]=mapped_column(String(500),default='')
    result:Mapped[dict]=mapped_column(JSONB,default=dict)
    processed_at:Mapped[datetime|None]=mapped_column(DateTime(timezone=True))
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=utcnow)
    version:Mapped[int]=mapped_column(default=1)

class Attempt(Base):
    __tablename__='business_event_attempts'
    id:Mapped[uuid.UUID]=mapped_column(UUID(as_uuid=True),primary_key=True,default=uuid.uuid4)
    company_id:Mapped[uuid.UUID]=mapped_column(ForeignKey('companies.id'),index=True)
    delivery_id:Mapped[uuid.UUID]=mapped_column(ForeignKey('business_event_deliveries.id'),index=True)
    status:Mapped[str]=mapped_column(String(20))
    actor_id:Mapped[uuid.UUID|None]=mapped_column(ForeignKey('users.id'))
    code:Mapped[str]=mapped_column(String(80),default='')
    message:Mapped[str]=mapped_column(String(500),default='')
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=utcnow)

class Policy(Base):
    __tablename__='business_event_policies'
    company_id:Mapped[uuid.UUID]=mapped_column(ForeignKey('companies.id'),primary_key=True)
    warehouse_id:Mapped[uuid.UUID|None]=mapped_column(ForeignKey('warehouses.id'))
    reserve_on_confirmation:Mapped[bool]=mapped_column(Boolean,default=True)
    delivery_on_packing:Mapped[bool]=mapped_column(Boolean,default=True)
    version:Mapped[int]=mapped_column(default=1)
