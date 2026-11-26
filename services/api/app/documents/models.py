import uuid
from datetime import date, datetime
from sqlalchemy import Boolean, Date, DateTime, ForeignKey, String, Text, UniqueConstraint, CheckConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from app.db.models import Base, utcnow
from app.sales.models import Owned

class Category(Owned,Base):
    __tablename__='document_categories'
    __table_args__=(UniqueConstraint('company_id','code'),)
    code:Mapped[str]=mapped_column(String(50))
    name:Mapped[str]=mapped_column(String(150))
    requires_expiry:Mapped[bool]=mapped_column(Boolean,default=False)
    is_active:Mapped[bool]=mapped_column(Boolean,default=True)
    version:Mapped[int]=mapped_column(default=1)

class Document(Owned,Base):
    __tablename__='managed_documents'
    __table_args__=(CheckConstraint("classification IN ('standard','restricted')",name='ck_document_classification'),)
    title:Mapped[str]=mapped_column(String(200))
    description:Mapped[str]=mapped_column(Text,default='')
    category_id:Mapped[uuid.UUID]=mapped_column(ForeignKey('document_categories.id'))
    entity_type:Mapped[str]=mapped_column(String(40),index=True)
    entity_id:Mapped[uuid.UUID]=mapped_column(index=True)
    classification:Mapped[str]=mapped_column(String(20),default='standard')
    shared:Mapped[bool]=mapped_column(Boolean,default=False)
    is_active:Mapped[bool]=mapped_column(Boolean,default=True)
    current_revision:Mapped[int]=mapped_column(default=1)
    version:Mapped[int]=mapped_column(default=1)
    created_by:Mapped[uuid.UUID]=mapped_column(ForeignKey('users.id'))
    updated_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=utcnow)

class Revision(Owned,Base):
    __tablename__='document_revisions'
    __table_args__=(UniqueConstraint('document_id','number'),CheckConstraint('size_bytes>0 AND number>0',name='ck_document_revision_size'))
    document_id:Mapped[uuid.UUID]=mapped_column(ForeignKey('managed_documents.id'),index=True)
    number:Mapped[int]
    filename:Mapped[str]=mapped_column(String(200))
    content_type:Mapped[str]=mapped_column(String(100))
    size_bytes:Mapped[int]
    sha256:Mapped[str]=mapped_column(String(64))
    storage_key:Mapped[str]=mapped_column(String(160))
    issued_on:Mapped[date|None]=mapped_column(Date)
    expires_on:Mapped[date|None]=mapped_column(Date,index=True)
    reference:Mapped[str]=mapped_column(String(160),default='')
    note:Mapped[str]=mapped_column(Text)
    uploaded_by:Mapped[uuid.UUID]=mapped_column(ForeignKey('users.id'))

class Event(Owned,Base):
    __tablename__='document_events'
    document_id:Mapped[uuid.UUID]=mapped_column(ForeignKey('managed_documents.id'),index=True)
    actor_id:Mapped[uuid.UUID]=mapped_column(ForeignKey('users.id'))
    action:Mapped[str]=mapped_column(String(40))
    note:Mapped[str]=mapped_column(Text)
    data:Mapped[dict]=mapped_column(JSONB,default=dict)
