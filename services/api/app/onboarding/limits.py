"""Bound multipart ingress before Starlette spools public compliance uploads."""
import re
from fastapi import HTTPException
from fastapi.responses import JSONResponse

class SupplierUploadLimit:
    def __init__(self,app):self.app = app
    async def __call__(self,scope,receive,send):
        if scope['type'] != 'http' or scope['method'] != 'POST' or not re.fullmatch(r'/api/v1/(?:documents/(?:upload|records/[^/]+/versions)|service/cases/[^/]+/attachments|public/suppliers/[^/]+/documents|logistics/deliveries/[^/]+/evidence|migration/projects/[^/]+/preview/[a-z-]+|reclaim/portal/documents)',scope['path']):
            return await self.app(scope,receive,send)
        limit = (6 if '/logistics/' in scope['path'] else 11)*1024*1024
        detail = {'code':'request_too_large','message':'The submitted document upload is too large.'}
        try:length = int(dict(scope.get('headers',[])).get(b'content-length',b'0'))
        except ValueError:length = limit+1
        if length > limit:
            response = JSONResponse({'error':detail},status_code=413)
            return await response(scope,receive,send)
        size = 0
        async def bounded():
            nonlocal size
            message = await receive()
            if message['type'] == 'http.request':
                size += len(message.get('body',b''))
                if size > limit:raise HTTPException(413,detail=detail)
            return message
        return await self.app(scope,bounded,send)
