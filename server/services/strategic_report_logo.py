"""Resolve a report logo from the tenant's existing library, never arbitrary URLs."""
from io import BytesIO
import re
from urllib.parse import urlsplit
import httpx
from .ig_supabase import sb_select

MAX_BYTES=4*1024*1024
MAX_PIXELS=12_000_000
TYPES={"image/png":"png","image/jpeg":"jpg","image/webp":"webp"}

def trusted_url(url,cid,base,bucket,mime):
    if mime not in TYPES or not re.fullmatch(r"[A-Za-z0-9_-]+",cid) or len(cid)>80:
        return None
    if not re.fullmatch(r"[A-Za-z0-9_-]+",bucket):
        return None
    try:
        u,b=urlsplit(url),urlsplit(base)
        prefix=f"/storage/v1/object/public/{bucket}/studio-library/{cid}/"
        if (u.scheme!="https" or b.scheme!="https" or u.netloc!=b.netloc or u.username or u.password
            or u.query or u.fragment or not u.path.startswith(prefix)):
            return None
        name=u.path[len(prefix):]
        if not re.fullmatch(r"[0-9a-f]{32}\."+TYPES[mime],name):
            return None
        return base.rstrip("/")+prefix+name
    except (TypeError,ValueError):
        return None

def normalize_logo(raw):
    from PIL import Image
    try:
        if len(raw)>MAX_BYTES:return None
        with Image.open(BytesIO(raw)) as img:
            if img.format not in {"PNG","JPEG","WEBP"} or img.width*img.height>MAX_PIXELS:return None
            img.load()
            img=img.convert("RGBA")
            img.thumbnail((1600,1600),Image.Resampling.LANCZOS)
            out=BytesIO();img.save(out,format="PNG")
            return out.getvalue() if out.tell()<=MAX_BYTES else None
    except Exception:
        return None

async def load_logo(cid):
    from .studio_library import _storage,_bucket
    from starlette.concurrency import run_in_threadpool
    try:
        base,_=_storage()
        rows=await sb_select("studio_library",select="client_id,url,mime_type,kind,category",filters={
            "client_id":f"eq.{cid}","kind":"eq.arquivo","category":"eq.logo"},
            order="created_at.desc,id.asc",limit=20)
        # Existing library convention: newest usable uploaded logo.
        async with httpx.AsyncClient(timeout=8,follow_redirects=False) as client:
            attempts=0
            for row in rows:
                if row.get("client_id")!=cid or row.get("kind")!="arquivo" or row.get("category")!="logo":continue
                mime=row.get("mime_type")
                url=trusted_url(row.get("url"),cid,base,_bucket(),mime)
                if not url:continue
                attempts+=1
                if attempts>3:break
                try:
                    async with client.stream("GET",url) as response:
                        if response.status_code!=200:continue
                        if response.headers.get("content-type","").split(";")[0].lower()!=mime:continue
                        data=bytearray()
                        async for chunk in response.aiter_bytes():
                            data.extend(chunk)
                            if len(data)>MAX_BYTES:break
                        if len(data)>MAX_BYTES:continue
                    logo=await run_in_threadpool(normalize_logo,bytes(data))
                    if logo:return logo
                except (httpx.HTTPError,ValueError):
                    continue
    except Exception:
        pass
    return None
