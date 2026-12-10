"""Local reverse proxy: /auth/v1 -> GoTrue, /rest/v1 -> PostgREST. Homologation only."""
import os
import httpx
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route

AUTH = os.environ["HOMOLOG_AUTH_URL"]
REST = os.environ["HOMOLOG_REST_URL"]
client = httpx.AsyncClient(timeout=30)


async def proxy(request: Request) -> Response:
    path = request.url.path
    if path.startswith("/auth/v1"):
        target = AUTH + path[len("/auth/v1"):]
    elif path.startswith("/rest/v1"):
        target = REST + path[len("/rest/v1"):]
    else:
        return Response(status_code=404)
    headers = {k: v for k, v in request.headers.items() if k.lower() not in {"host", "content-length"}}
    upstream = await client.request(request.method, target, params=request.query_params,
                                    headers=headers, content=await request.body())
    excluded = {"content-encoding", "transfer-encoding", "connection", "content-length"}
    return Response(upstream.content, status_code=upstream.status_code,
                    headers={k: v for k, v in upstream.headers.items() if k.lower() not in excluded})


app = Starlette(routes=[Route("/{path:path}", proxy, methods=["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"])])
