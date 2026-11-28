"""Configuration and capacity commitments; transaction masters remain canonical."""
import uuid
from datetime import datetime
from decimal import Decimal
from sqlalchemy import DateTime,ForeignKey,Numeric,String,Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped,mapped_column
from app.db.models import Base
from app.sales.models import Owned

class CapacityReservation(Owned,Base):
    __tablename__='storage_capacity_reservations'
    bin_id:Mapped[uuid.UUID]=mapped_column(ForeignKey('warehouse_bins.id'),index=True)
    product_id:Mapped[uuid.UUID]=mapped_column(ForeignKey('products.id'))
    quantity:Mapped[Decimal]=mapped_column(Numeric(30,6))
    consumed:Mapped[Decimal]=mapped_column(Numeric(30,6),default=0)
    source_kind:Mapped[str]=mapped_column(String(30))
    source_id:Mapped[uuid.UUID]
    status:Mapped[str]=mapped_column(String(20),default='reserved')
    expires_at:Mapped[datetime]=mapped_column(DateTime(timezone=True))
    created_by:Mapped[uuid.UUID]=mapped_column(ForeignKey('users.id'))
    version:Mapped[int]=mapped_column(default=1)
    note:Mapped[str]=mapped_column(Text)

class Policy(Base):
    __tablename__='operations_policies'
    company_id:Mapped[uuid.UUID]=mapped_column(ForeignKey('companies.id'),primary_key=True)
    version:Mapped[int]=mapped_column(default=1)
    data:Mapped[dict]=mapped_column(JSONB,default=dict)
