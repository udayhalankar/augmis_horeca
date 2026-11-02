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
from app.pricing.routes import router as pricing_router, channel_router
from app.crm.routes import router as crm_router
from app.sales.routes import router as sales_router, channel_router as sales_channel_router
from app.commerce.routes import router as commerce_router
from app.wms.routes import router as wms_router
from app.procurement.routes import router as procurement_router
from app.onboarding.routes import router as onboarding_router
from app.logistics.routes import router as logistics_router
from app.finance.routes import router as finance_router
from app.customer_service.routes import router as service_router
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


@asynccontextmanager
async def lifespan(application):
    task = asyncio.create_task(repeat_loop()) if settings.repeat_scheduler_enabled else None
    service_task = asyncio.create_task(service_loop()) if settings.service_scheduler_enabled else None
    try:
        yield
    finally:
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
    response = await call_next(request)
    response.headers['X-Request-ID'] = request.state.request_id
    response.headers['X-Content-Type-Options'] = 'nosniff'
    if request.url.path.startswith('/api/v1/'):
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
app.include_router(master_router)
app.include_router(admin_router)
app.include_router(pricing_router)
app.include_router(channel_router)

app.include_router(crm_router)


app.include_router(sales_router)
app.include_router(sales_channel_router)


app.include_router(commerce_router)
app.include_router(wms_router)
app.include_router(procurement_router)
app.include_router(onboarding_router)


app.include_router(logistics_router)

app.include_router(finance_router)
app.include_router(service_router)

from app.finance.portal import router as finance_portal_router
app.include_router(finance_portal_router)
from app.migration.routes import router as migration_router
app.include_router(migration_router)
