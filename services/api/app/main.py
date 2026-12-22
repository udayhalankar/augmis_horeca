import asyncio
from contextlib import asynccontextmanager, suppress
import logging
import time
import uuid

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError, IntegrityError

from app.api.routes import router
from app.masters.routes import router as master_router
from app.admin.routes import router as admin_router
from app.admin.organisation import router as organisation_router
from app.pricing.routes import router as pricing_router, channel_router
from app.crm.routes import router as crm_router
from app.sales.routes import router as sales_router, channel_router as sales_channel_router
from app.commerce.routes import router as commerce_router
from app.commerce.catalog import router as catalog_router
from app.commerce.engagement import router as engagement_router
from app.wms.routes import router as wms_router
from app.procurement.routes import router as procurement_router
from app.onboarding.routes import router as onboarding_router
from app.logistics.routes import router as logistics_router
from app.finance.routes import router as finance_router
from app.customer_service.routes import router as service_router
from app.approvals.routes import router as approval_router
from app.work.routes import router as work_router
from app.documents.routes import router as document_router
from app.onboarding.limits import SupplierUploadLimit
from app.core.config import get_settings

logger = logging.getLogger('nexahoreca')
settings = get_settings()
async def repeat_loop():
    from app.sales.repeat import scheduled_sweep
    while True:
        await asyncio.sleep(settings.repeat_scheduler_interval_seconds)
        try:
            await asyncio.to_thread(scheduled_sweep)
        except Exception:
            logger.warning('Repeat-order scheduler will retry on the next interval.')

async def service_loop():
    from app.customer_service.notifications import sweep
    while True:
        await asyncio.sleep(30)
        try:await asyncio.to_thread(sweep)
        except Exception:logger.warning('Customer service notification worker will retry.')

async def approval_loop():
    from app.approvals.service import scheduled_sweep
    while True:
        await asyncio.sleep(60)
        try:await asyncio.to_thread(scheduled_sweep)
        except Exception:logger.warning('Approval escalation worker will retry.')

async def work_loop():
    from app.work.service import scheduled_sweep
    while True:
        await asyncio.sleep(settings.work_scheduler_interval_seconds)
        try:await asyncio.to_thread(scheduled_sweep)
        except Exception:logger.warning('Task and exception worker will retry.')

async def work_mail_loop():
    from app.work.mail import sweep
    while True:
        await asyncio.sleep(30)
        try:await asyncio.to_thread(sweep)
        except Exception:logger.warning('Work notification email worker will retry.')


async def business_events_loop():
    from app.business_events.service import sweep
    while True:
        await asyncio.sleep(15)
        try:await asyncio.to_thread(sweep)
        except Exception:logger.warning('Business-event dispatch failed; durable pending work will retry.')


async def backup_loop():
    from app.business_controls.backup import latest_backup,create
    while True:
        try:
            newest=latest_backup() or 0
            if time.time()-newest>=86400:await asyncio.to_thread(create)
        except Exception:logger.warning('Encrypted database backup failed; check local backup configuration and retry.')
        await asyncio.sleep(3600)


async def auction_loop():
    from app.auctions.live import sweep
    while True:
        await asyncio.sleep(2)
        try:await asyncio.to_thread(sweep)
        except Exception:logger.warning('Auction clock worker will retry; bids and closure recheck server time.')


async def bidnet_loop():
    from app.bidnet.commitment import sweep
    while True:
        await asyncio.sleep(60)
        try:await asyncio.to_thread(sweep)
        except Exception:logger.warning('BIDNET reminder and deadline worker will retry on the next interval.')


async def auto_sourcing_loop():
    from app.auto_sourcing.service import sweep
    while True:
        await asyncio.sleep(30)
        try:await asyncio.to_thread(sweep)
        except Exception:logger.warning('Auto-sourcing worker will retry on the next interval.')


async def supplier_finder_loop():
    from app.supplier_finder.service import run_due
    while True:
        await asyncio.sleep(30)
        try: await asyncio.to_thread(run_due)
        except Exception: logger.warning('Supplier finder will retry on the next interval.')


async def competitor_watch_loop():
    from app.competitor_watch.service import run_due
    while True:
        await asyncio.sleep(60)
        try: await asyncio.to_thread(run_due)
        except Exception: logger.warning('Competitor watch will retry on the next interval.')


async def reclaim_notify_loop():
    from app.reclaim.notify import sweep
    while True:
        await asyncio.sleep(20)
        try:await asyncio.to_thread(sweep)
        except Exception:logger.warning('RECLAIM notifications will retry.')

@asynccontextmanager
async def lifespan(application):
    competitor_task=asyncio.create_task(competitor_watch_loop()) if settings.competitor_watch_scheduler_enabled else None
    supplier_task=asyncio.create_task(supplier_finder_loop()) if settings.supplier_finder_scheduler_enabled else None
    auction_task=asyncio.create_task(auction_loop()) if settings.auction_scheduler_enabled else None
    bidnet_task=asyncio.create_task(bidnet_loop()) if settings.auction_scheduler_enabled else None
    auto_sourcing_task=asyncio.create_task(auto_sourcing_loop()) if settings.auto_sourcing_scheduler_enabled else None
    events_task=asyncio.create_task(business_events_loop()) if settings.business_events_scheduler_enabled else None
    backup_task=asyncio.create_task(backup_loop()) if settings.backup_scheduler_enabled and settings.backup_encryption_key else None
    task = asyncio.create_task(repeat_loop()) if settings.repeat_scheduler_enabled else None
    service_task = asyncio.create_task(service_loop()) if settings.service_scheduler_enabled else None
    approval_task = asyncio.create_task(approval_loop()) if settings.approval_scheduler_enabled else None
    work_task = asyncio.create_task(work_loop()) if settings.work_scheduler_enabled else None
    work_mail_task = asyncio.create_task(work_mail_loop()) if settings.work_scheduler_enabled else None
    reclaim_notify_task = asyncio.create_task(reclaim_notify_loop()) if settings.reclaim_notify_scheduler_enabled else None
    try:
        yield
    finally:
        if bidnet_task:
            bidnet_task.cancel()
            with suppress(asyncio.CancelledError):await bidnet_task
        if reclaim_notify_task:
            reclaim_notify_task.cancel()
            with suppress(asyncio.CancelledError):await reclaim_notify_task
        if supplier_task:
            supplier_task.cancel()
            with suppress(asyncio.CancelledError):await supplier_task
        if competitor_task:
            competitor_task.cancel()
            with suppress(asyncio.CancelledError):await competitor_task
        if auto_sourcing_task:
            auto_sourcing_task.cancel()
            with suppress(asyncio.CancelledError):await auto_sourcing_task
        if auction_task:
            auction_task.cancel()
            with suppress(asyncio.CancelledError):await auction_task
        if events_task:
            events_task.cancel()
            with suppress(asyncio.CancelledError):await events_task
        if backup_task:
            backup_task.cancel()
            with suppress(asyncio.CancelledError):await backup_task
        if work_mail_task:
            work_mail_task.cancel()
            with suppress(asyncio.CancelledError):await work_mail_task
        if work_task:
            work_task.cancel()
            with suppress(asyncio.CancelledError):await work_task
        if approval_task:
            approval_task.cancel()
            with suppress(asyncio.CancelledError):await approval_task
        if service_task:
            service_task.cancel()
            with suppress(asyncio.CancelledError):await service_task
        if task:
            task.cancel()
            with suppress(asyncio.CancelledError): await task


app = FastAPI(lifespan=lifespan, title='NexaHORECA API', version='0.2.0',
              description='Shared browser and mobile platform API. Permissions are enforced on the server.')
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins,
                   allow_methods=['GET', 'POST', 'PUT', 'DELETE'], allow_headers=['Authorization', 'Content-Type', 'X-Onboarding-Key','X-Service-Key'],
                   expose_headers=['X-Request-ID'])
app.add_middleware(SupplierUploadLimit)


@app.middleware('http')
async def request_context(request: Request, call_next):
    request.state.request_id = str(uuid.uuid4())
    start = time.monotonic()
    path=request.url.path
    sensitive=path.startswith('/api/v1/auth/') and request.method=='POST'
    expensive=('/reports/export/' in path or path.startswith('/api/v1/operations/dashboard/') and path.endswith('/export')) or path.startswith('/api/v1/security/') and request.method=='POST'
    if sensitive or expensive:
        from app.business_controls.limits import consume
        identity=(request.client.host if request.client else 'unknown')+(':password' if path.endswith('/security/password') else ':auth' if sensitive else ':protected')
        allowed=await asyncio.to_thread(consume,identity,min(settings.security_rate_limit,10) if path.endswith('/security/password') else settings.security_rate_limit)
        if not allowed:
            return JSONResponse(status_code=429,content={'error':{'code':'rate_limited','message':'Too many requests. Please try again shortly.','request_id':request.state.request_id}},headers={'Retry-After':'60','Cache-Control':'no-store','X-Request-ID':request.state.request_id})
    response = await call_next(request)
    response.headers['X-Request-ID'] = request.state.request_id
    response.headers['X-Content-Type-Options'] = 'nosniff'
    if request.url.path.startswith('/api/v1/') and not request.url.path.startswith('/api/v1/locations/map-assets/'):
        response.headers['Cache-Control'] = 'no-store'
    logger.info('%s %s %s %.3fs request_id=%s', request.method, request.url.path,
                response.status_code, time.monotonic() - start, request.state.request_id)
    return response


@app.exception_handler(HTTPException)
async def http_error(request: Request, exc: HTTPException):
    detail = exc.detail if isinstance(exc.detail, dict) else {'code': 'request_failed', 'message': str(exc.detail)}
    return JSONResponse(status_code=exc.status_code,
                        content={'error': {**detail, 'request_id': request.state.request_id}}, headers=exc.headers)


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    return JSONResponse(status_code=422, content={'error': {'code': 'validation_error',
        'message': 'Please check the submitted fields.', 'request_id': request.state.request_id,
        'fields': [{'field': '.'.join(map(str, error['loc'])), 'message': error['msg']} for error in exc.errors()]}})


@app.exception_handler(SQLAlchemyError)
async def database_error(request: Request, exc: SQLAlchemyError):
    logger.error('Database request failed: %s request_id=%s', type(exc).__name__, request.state.request_id)
    return JSONResponse(status_code=503, content={'error': {'code': 'database_unavailable',
        'message': 'The database is unavailable. Please try again shortly.', 'request_id': request.state.request_id}})


@app.exception_handler(IntegrityError)
async def integrity_error(request: Request, exc: IntegrityError):
    return JSONResponse(status_code=409, content={'error': {'code': 'record_conflict',
        'message': 'A record with this code, email or name already exists, or a referenced record changed. Review the fields and reload if needed.',
        'request_id': request.state.request_id}})


app.include_router(router)
from app.auctions.routes import router as auction_router
app.include_router(auction_router)
from app.auctions.participant_routes import router as auction_participant_router, portal as auction_portal_router
app.include_router(auction_participant_router)
app.include_router(auction_portal_router)
from app.auctions.live_routes import router as auction_live_router
app.include_router(auction_live_router)
from app.bidnet.routes import router as bidnet_router, portal as bidnet_portal_router
app.include_router(bidnet_router)
app.include_router(bidnet_portal_router)
from app.auto_sourcing.routes import router as auto_sourcing_router, public as auto_sourcing_public_router, account as auto_sourcing_account_router
app.include_router(auto_sourcing_account_router)
app.include_router(auto_sourcing_router)
app.include_router(auto_sourcing_public_router)
from app.marketplace.routes import portal as marketplace_portal_router, staff as marketplace_staff_router
app.include_router(marketplace_portal_router)
app.include_router(marketplace_staff_router)
app.include_router(master_router)
app.include_router(admin_router)
app.include_router(organisation_router)
app.include_router(pricing_router)
app.include_router(channel_router)

from app.crm.discovery import router as discovery_router
app.include_router(discovery_router)
app.include_router(crm_router)


app.include_router(sales_router)
app.include_router(sales_channel_router)


app.include_router(commerce_router)
app.include_router(catalog_router)
app.include_router(engagement_router)
from app.insights import router as insights_router  # noqa: E402
app.include_router(insights_router)
from app.competitor_watch.routes import router as competitor_router  # noqa: E402
app.include_router(competitor_router)
from app.supplier_finder.routes import router as supplier_finder_router, public as supplier_invite_public  # noqa: E402
app.include_router(supplier_finder_router)
app.include_router(supplier_invite_public)
from app.reclaim.routes import router as reclaim_router  # noqa: E402
app.include_router(reclaim_router)
from app.reclaim.accounts import router as reclaim_accounts_router  # noqa: E402
app.include_router(reclaim_accounts_router)
from app.reclaim.cases import router as reclaim_cases_router  # noqa: E402
app.include_router(reclaim_cases_router)
from app.reclaim.completion import router as reclaim_completion_router  # noqa: E402
app.include_router(reclaim_completion_router)
from app.reclaim.updates import router as reclaim_updates_router  # noqa: E402
app.include_router(reclaim_updates_router)
from app.reclaim.phone import router as reclaim_phone_router  # noqa: E402
app.include_router(reclaim_phone_router)
from app.reclaim.during import router as reclaim_during_router  # noqa: E402
app.include_router(reclaim_during_router)
from app.reclaim.profiles import router as reclaim_profiles_router  # noqa: E402
app.include_router(reclaim_profiles_router)
from app.services.password_reset import router as password_reset_router  # noqa: E402
app.include_router(password_reset_router)
app.include_router(wms_router)
from app.procurement.agreements import router as agreements_router
app.include_router(agreements_router)
app.include_router(procurement_router)
app.include_router(onboarding_router)


app.include_router(logistics_router)

app.include_router(finance_router)
app.include_router(service_router)
app.include_router(approval_router)
app.include_router(work_router)

from app.finance.portal import router as finance_portal_router
app.include_router(finance_portal_router)
from app.migration.routes import router as migration_router
app.include_router(migration_router)

app.include_router(document_router)

from app.control_tower.routes import router as control_tower_router
app.include_router(control_tower_router)

from app.reporting.routes import router as reporting_router
app.include_router(reporting_router)

from app.business_controls.routes import router as security_router
app.include_router(security_router)

from app.business_events.routes import router as business_events_router
app.include_router(business_events_router)

from app.operations.routes import router as operations_router
app.include_router(operations_router)

from app.operations.locations import router as locations_router
app.include_router(locations_router)
from app.market_data.routes import router as market_data_router  # noqa: E402
app.include_router(market_data_router)
from app.market_data.contacts import public as market_public_router, router as market_contacts_router  # noqa: E402
app.include_router(market_contacts_router)
app.include_router(market_public_router)
from app.procurement.product_history import router as product_history_router  # noqa: E402
app.include_router(product_history_router)
from app.commerce.approvals import router as catalogue_approvals_router  # noqa: E402
app.include_router(catalogue_approvals_router)
from app.commerce.catalog_import import router as catalogue_import_router  # noqa: E402
app.include_router(catalogue_import_router)
