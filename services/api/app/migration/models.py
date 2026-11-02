"""Reviewed import batches and one controlled opening cutover per company."""
import uuid
from datetime import date,datetime
from sqlalchemy import ForeignKey,String,Date,DateTime,Text,UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped,mapped_column
from app.db.models import Base
from app.sales.models import Owned
class Project(Owned,Base):
    __tablename__='migration_projects'
    __table_args__=(UniqueConstraint('company_id','reference'),)
    name:Mapped[str]=mapped_column(String(160))
    reference:Mapped[str]=mapped_column(String(160))
    cutover_on:Mapped[date]=mapped_column(Date)
    status:Mapped[str]=mapped_column(String(24),default='draft')
    version:Mapped[int]=mapped_column(default=1)
    created_by:Mapped[uuid.UUID]=mapped_column(ForeignKey('users.id'))
    approved_by:Mapped[uuid.UUID|None]=mapped_column(ForeignKey('users.id'))
    approved_at:Mapped[datetime|None]=mapped_column(DateTime(timezone=True))
    expected:Mapped[dict]=mapped_column(JSONB,default=dict)
    report:Mapped[dict]=mapped_column(JSONB,default=dict)
class Batch(Owned,Base):
    __tablename__='migration_batches'
    __table_args__=(UniqueConstraint('company_id','project_id','resource','sha256'),)
    project_id:Mapped[uuid.UUID]=mapped_column(ForeignKey('migration_projects.id'),index=True)
    resource:Mapped[str]=mapped_column(String(50))
    filename:Mapped[str]=mapped_column(String(200))
    sha256:Mapped[str]=mapped_column(String(64))
    status:Mapped[str]=mapped_column(String(24),default='preview')
    version:Mapped[int]=mapped_column(default=1)
    created_by:Mapped[uuid.UUID]=mapped_column(ForeignKey('users.id'))
    committed_by:Mapped[uuid.UUID|None]=mapped_column(ForeignKey('users.id'))
    rows:Mapped[list]=mapped_column(JSONB,default=list)
    report:Mapped[dict]=mapped_column(JSONB,default=dict)
class Link(Owned,Base):
    __tablename__='migration_source_links'
    __table_args__=(UniqueConstraint('company_id','resource','external_id'),)
    batch_id:Mapped[uuid.UUID]=mapped_column(ForeignKey('migration_batches.id'))
    resource:Mapped[str]=mapped_column(String(50))
    external_id:Mapped[str]=mapped_column(String(200))
    fingerprint:Mapped[str]=mapped_column(String(64))
    target_id:Mapped[uuid.UUID]
class Event(Owned,Base):
    __tablename__='migration_events'
    project_id:Mapped[uuid.UUID|None]=mapped_column(ForeignKey('migration_projects.id'))
    batch_id:Mapped[uuid.UUID|None]=mapped_column(ForeignKey('migration_batches.id'))
    actor_id:Mapped[uuid.UUID]=mapped_column(ForeignKey('users.id'))
    kind:Mapped[str]=mapped_column(String(60))
    data:Mapped[dict]=mapped_column(JSONB,default=dict)
class DemoRun(Owned,Base):
    __tablename__='migration_demo_runs'
    __table_args__=(UniqueConstraint('company_id','dataset_version'),)
    dataset_version:Mapped[str]=mapped_column(String(40))
    status:Mapped[str]=mapped_column(String(24),default='building')
    created_by:Mapped[uuid.UUID]=mapped_column(ForeignKey('users.id'))
    manifest:Mapped[dict]=mapped_column(JSONB,default=dict)
    credentials_encrypted:Mapped[str]=mapped_column(Text,default='')
