from starlette.concurrency import run_in_threadpool
import phone_guard
from fastapi import FastAPI,Request
from fastapi.responses import FileResponse,Response
from fastapi.staticfiles import StaticFiles
app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None)
@app.middleware('http')
async def private(request:Request,call_next):
    if (request.headers.get('host')!='192.0.2.10:3000' or
        (request.client.host!='192.0.2.14' and not await run_in_threadpool(phone_guard.allowed,request.client.host))):
        return Response(status_code=403)
    r=await call_next(request)
    r.headers['Cache-Control']='no-store'
    r.headers['X-Frame-Options']='DENY'
    r.headers['Referrer-Policy']='no-referrer'
    r.headers['Content-Security-Policy']="default-src 'self'; connect-src http://192.0.2.10:8000; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'"
    return r
@app.get('/')
def index():
    return FileResponse('dist/index.html')
app.mount('/assets',StaticFiles(directory='dist/assets'))
