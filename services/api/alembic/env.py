from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine

from app.core.config import get_settings
from app.db.models import Base
from app.masters import models as master_models
from app.admin import models as admin_models
from app.pricing import models as pricing_models
from app.crm import models as crm_models
from app.sales import models as sales_models
from app.commerce import models as commerce_models
from app.commerce import engagement as commerce_engagement  # noqa: F401 - registers review/wishlist tables
from app.competitor_watch import models as competitor_models  # noqa: F401
from app.supplier_finder import models as supplier_finder_models  # noqa: F401
from app.reclaim import models as reclaim_models  # noqa: F401
from app.market_data import models as market_data_models  # noqa: F401
from app.bidnet import models as bidnet_models  # noqa: F401
from app.wms import models as wms_models
from app.procurement import models as procurement_models
from app.onboarding import models as onboarding_models
from app.logistics import models as logistics_models
from app.finance import models as finance_models
from app.migration import models as migration_models
from app.customer_service import models as service_models
from app.approvals import models as approval_models
from app.work import models as work_models
from app.auto_sourcing import models as auto_sourcing_models
from app.marketplace import models as marketplace_models
from app.documents import models as document_models
from app.business_events import models as business_event_models
from app.auctions import models as auction_models

from app.crm import discovery as discovery_models
from app.operations import models as operations_models
from app.operations import locations as location_models

config = context.config
if config.config_file_name:
    fileConfig(config.config_file_name)
target_metadata = Base.metadata

if context.is_offline_mode():
    context.configure(url=get_settings().database_url, target_metadata=target_metadata,
                      literal_binds=True, dialect_opts={'paramstyle': 'named'})
    with context.begin_transaction():
        context.run_migrations()
else:
    engine = create_engine(get_settings().database_url)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata, compare_type=True)
        with context.begin_transaction():
            context.run_migrations()




