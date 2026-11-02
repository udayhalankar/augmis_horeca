"""Dispatch plans reference canonical orders; attempts and evidence retain their original run."""
import uuid
from datetime import date, datetime
from decimal import Decimal
from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, LargeBinary, Numeric, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from app.db.models import Base, utcnow
from app.sales.models import Owned


class Run(Owned, Base):
    __tablename__ = 'logistics_runs'
    __table_args__ = (UniqueConstraint('company_id', 'code'),)
    code: Mapped[str] = mapped_column(String(60))
    name: Mapped[str] = mapped_column(String(160))
    run_date: Mapped[date] = mapped_column(Date, index=True)
    warehouse_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('warehouses.id'))
    driver_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('drivers.id'))
    vehicle_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('vehicles.id'))
    transporter_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('transporters.id'))
    status: Mapped[str] = mapped_column(String(24), default='planned')
    version: Mapped[int] = mapped_column(default=1)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    start_position: Mapped[dict | None] = mapped_column(JSONB)
    note: Mapped[str] = mapped_column(Text, default='')


class Delivery(Owned, Base):
    __tablename__ = 'logistics_deliveries'
    __table_args__ = (UniqueConstraint('company_id', 'code'), UniqueConstraint('order_id'),
                     CheckConstraint('cod_due >= 0 AND cod_collected >= 0 AND cod_collected <= cod_due', name='ck_delivery_cod'))
    code: Mapped[str] = mapped_column(String(60))
    order_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('sales_orders.id'), index=True)
    run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('logistics_runs.id'), index=True)
    planned_date: Mapped[date] = mapped_column(Date, index=True)
    promised_date: Mapped[date] = mapped_column(Date)
    sequence: Mapped[int] = mapped_column(default=0)
    status: Mapped[str] = mapped_column(String(24), default='draft')
    version: Mapped[int] = mapped_column(default=1)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    latitude: Mapped[float]
    longitude: Mapped[float]
    radius_m: Mapped[int] = mapped_column(default=200)
    cod_due: Mapped[Decimal] = mapped_column(Numeric(28, 4), default=0)
    cod_collected: Mapped[Decimal] = mapped_column(Numeric(28, 4), default=0)
    data: Mapped[dict] = mapped_column(JSONB)
    arrived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Attempt(Owned, Base):
    __tablename__ = 'logistics_pod_attempts'
    __table_args__ = (UniqueConstraint('delivery_id', 'run_id'),)
    delivery_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('logistics_deliveries.id'), index=True)
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('logistics_runs.id'), index=True)
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    outcome: Mapped[str] = mapped_column(String(20))
    receiver: Mapped[str] = mapped_column(String(150))
    reason: Mapped[str] = mapped_column(Text)
    position: Mapped[dict] = mapped_column(JSONB)
    lines: Mapped[list] = mapped_column(JSONB)
    evidence_ids: Mapped[list] = mapped_column(JSONB)


class Evidence(Owned, Base):
    __tablename__ = 'logistics_pod_evidence'
    delivery_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('logistics_deliveries.id'), index=True)
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    filename: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(12))
    content_type: Mapped[str] = mapped_column(String(40))
    sha256: Mapped[str] = mapped_column(String(64))
    encrypted: Mapped[bytes] = mapped_column(LargeBinary)


class Collection(Owned, Base):
    __tablename__ = 'logistics_cod_collections'
    __table_args__ = (UniqueConstraint('attempt_id'), CheckConstraint('amount > 0', name='ck_cod_positive'))
    attempt_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('logistics_pod_attempts.id'))
    delivery_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('logistics_deliveries.id'), index=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(28, 4))
    method: Mapped[str] = mapped_column(String(20))
    reference: Mapped[str] = mapped_column(String(160))
    collected_by: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    status: Mapped[str] = mapped_column(String(20), default='unreconciled')
    version: Mapped[int] = mapped_column(default=1)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('users.id'))
    review_reference: Mapped[str] = mapped_column(String(200), default='')


class Freight(Owned, Base):
    __tablename__ = 'logistics_freight_bills'
    __table_args__ = (UniqueConstraint('company_id', 'transporter_id', 'invoice_number'),
                     UniqueConstraint('run_id'), CheckConstraint('amount >= 0 AND tax >= 0', name='ck_freight_nonnegative'))
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('logistics_runs.id'))
    transporter_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('transporters.id'))
    invoice_number: Mapped[str] = mapped_column(String(100))
    amount: Mapped[Decimal] = mapped_column(Numeric(28, 4))
    tax: Mapped[Decimal] = mapped_column(Numeric(28, 4))
    reference: Mapped[str] = mapped_column(String(200))
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    status: Mapped[str] = mapped_column(String(20), default='pending')
    version: Mapped[int] = mapped_column(default=1)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('users.id'))


class Event(Owned, Base):
    __tablename__ = 'logistics_events'
    __table_args__ = (UniqueConstraint('company_id', 'event_key'),)
    event_key: Mapped[str] = mapped_column(String(160))
    kind: Mapped[str] = mapped_column(String(50), index=True)
    delivery_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('logistics_deliveries.id'), index=True)
    run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('logistics_runs.id'), index=True)
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    data: Mapped[dict] = mapped_column(JSONB)
