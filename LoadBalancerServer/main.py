import os
import sys
import httpx
import logging
import asyncio
import time
import json
import tempfile
import base64
import binascii
import hashlib
import uuid

from contextlib import asynccontextmanager
from typing import BinaryIO, Optional, Union

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from aiocache import Cache
from aiocache.serializers import MsgPackSerializer
from dotenv import load_dotenv


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

load_dotenv(dotenv_path=os.path.join(os.path.dirname(__file__), ".env"), override=True)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("KALI-LB")

GREEN = "\033[92m"
YELLOW = "\033[93m"
RED = "\033[91m"
BLUE = "\033[94m"
CYAN = "\033[96m"
RESET = "\033[0m"

def parse_backend_urls(raw_value: str, is_render: bool) -> list[str]:
    backend_urls = [
        url.strip().rstrip("/")
        for url in raw_value.split(",")
        if url.strip()
    ]

    if not backend_urls:
        if is_render:
            raise RuntimeError(
                "BACKEND_URLS must be set in the Load Balancer Render service environment."
            )
        return ["http://localhost:8000"]

    if is_render:
        loopback_hosts = {"localhost", "127.0.0.1", "::1"}
        invalid_urls = [
            url for url in backend_urls
            if httpx.URL(url).host in loopback_hosts
        ]
        if invalid_urls:
            raise RuntimeError(
                "BACKEND_URLS contains a localhost address on Render; configure "
                "the hosted backend URL in the Load Balancer service environment."
            )

    return backend_urls


IS_RENDER = (
    os.getenv("RENDER", "").strip().lower() == "true"
    or bool(os.getenv("RENDER_SERVICE_ID"))
)
BACKEND_URLS = parse_backend_urls(
    os.getenv("BACKEND_URLS", ""),
    is_render=IS_RENDER,
)

CACHE_TTL = int(os.getenv("CACHE_TTL", "60"))

ALLOW_ORIGINS = [
    origin.strip()
    for origin in os.getenv("ALLOW_ORIGINS", "").split(",")
    if origin.strip()
]

if not ALLOW_ORIGINS:
    ALLOW_ORIGINS = [
        "https://kali-ai.onrender.com",
        "http://localhost:5173",
        "http://localhost:3000",
        "https://upolabdhi-cxhw.onrender.com",
        "https://www.upolabdhi.com",
    ]

if not BACKEND_URLS:
    BACKEND_URLS = ["http://localhost:8000"]

# Normal APIs retain the previous timeout behavior.
NORMAL_TIMEOUT_SECONDS = float(os.getenv("NORMAL_TIMEOUT_SECONDS", "30"))
NORMAL_CONNECT_TIMEOUT_SECONDS = float(
    os.getenv("NORMAL_CONNECT_TIMEOUT_SECONDS", "10")
)

# Document APIs get a much longer timeout.
# Default: 30 minutes. Override in Render environment variables if needed.
DOCUMENT_TIMEOUT_SECONDS = float(
    os.getenv("DOCUMENT_TIMEOUT_SECONDS", "1800")
)
DOCUMENT_CONNECT_TIMEOUT_SECONDS = float(
    os.getenv("DOCUMENT_CONNECT_TIMEOUT_SECONDS", "30")
)

# Temporary-file upload streaming chunk size.
UPLOAD_CHUNK_SIZE = int(os.getenv("UPLOAD_CHUNK_SIZE", str(1024 * 1024)))


# ---------------------------------------------------------------------------
# Backend Capability Verification
# ---------------------------------------------------------------------------

incompatible_backends: set[str] = set()


async def check_backend_compatibility(
    client: httpx.AsyncClient,
    backend_url: str,
) -> bool:
    """
    Check if a backend provides the required endpoints and capabilities.
    If it returns 404 for core RAG/chat endpoints, it is outdated and must not be used.
    """
    try:
        res = await client.get(
            f"{backend_url}/openapi.json",
            timeout=httpx.Timeout(6.0, connect=3.0),
        )
        if res.status_code == 200:
            openapi_data = res.json()
            paths = openapi_data.get("paths", {})
            if "/api/chat/sessions" not in paths:
                logger.warning(
                    "%s[BACKEND INCOMPATIBLE] %s is missing /api/chat/sessions in OpenAPI; "
                    "backend is running an outdated version without RAG/chat. Excluding from active routing.%s",
                    RED,
                    backend_url,
                    RESET,
                )
                return False
            return True
    except Exception as exc:
        logger.debug("[COMPATIBILITY CHECK] %s: %s", backend_url, exc)
    return True


# ---------------------------------------------------------------------------
# HTTP client lifecycle
# ---------------------------------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Suppress noisy Windows Proactor connection reset errors from client disconnects
    if sys.platform == "win32":
        try:
            loop = asyncio.get_running_loop()

            def handle_asyncio_exception(loop_instance, context):
                exc = context.get("exception")
                if isinstance(exc, ConnectionResetError) or (
                    isinstance(exc, OSError)
                    and getattr(exc, "winerror", None) == 10054
                ):
                    return
                loop_instance.default_exception_handler(context)

            loop.set_exception_handler(handle_asyncio_exception)
        except RuntimeError:
            pass

    app.state.http_client = httpx.AsyncClient(
        # Default timeout for all non-document APIs: same as old code.
        timeout=httpx.Timeout(
            NORMAL_TIMEOUT_SECONDS,
            connect=NORMAL_CONNECT_TIMEOUT_SECONDS,
        ),
        limits=httpx.Limits(
            max_connections=200,
            max_keepalive_connections=50,
        ),
        follow_redirects=True,
    )

    # Initial capability check across configured backends
    for url in BACKEND_URLS:
        if not await check_backend_compatibility(app.state.http_client, url):
            incompatible_backends.add(url)

    logger.info(
        "%s[INIT] Load Balancer ready | backends=%s (active=%s) | normal_timeout=%ss | "
        "document_timeout=%ss | backend_hosts=%s%s",
        GREEN,
        len(BACKEND_URLS),
        len(BACKEND_URLS) - len(incompatible_backends),
        NORMAL_TIMEOUT_SECONDS,
        DOCUMENT_TIMEOUT_SECONDS,
        [httpx.URL(url).host for url in BACKEND_URLS],
        RESET,
    )

    async def run_periodic_health_check():
        while True:
            try:
                await asyncio.sleep(60)
                for url in BACKEND_URLS:
                    is_compat = await check_backend_compatibility(
                        app.state.http_client, url
                    )
                    if not is_compat:
                        incompatible_backends.add(url)
                    else:
                        incompatible_backends.discard(url)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.debug("Health check loop error: %s", exc)

    health_task = asyncio.create_task(run_periodic_health_check())

    yield
    health_task.cancel()
    await app.state.http_client.aclose()


app = FastAPI(
    title="KALI AI Smart Load Balancer",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOW_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------------------
# Backend selection and document routing
# ---------------------------------------------------------------------------

current_backend_index = 0
index_lock = asyncio.Lock()


def is_document_request(request: Request) -> bool:
    """
    Match the complete documents API namespace:
      /api/documents
      /api/documents/
      /api/documents/{document_id}
      /api/documents/{document_id}/status
      /api/documents/{document_id}/raw
    """
    path = request.url.path.rstrip("/")
    return path == "/api/documents" or path.startswith("/api/documents/")


def is_document_upload(request: Request) -> bool:
    return (
        request.method in {"POST", "PUT", "PATCH"}
        and request.url.path.rstrip("/") == "/api/documents"
    )


def get_document_affinity_key(request: Request) -> Optional[str]:
    """
    Extract the JWT subject only to provide stable routing affinity.
    This does NOT validate the token. The application backend must validate it.
    """
    if not is_document_request(request):
        return None

    authorization = request.headers.get("authorization", "")
    scheme, separator, token = authorization.partition(" ")

    if not separator or scheme.lower() != "bearer":
        return None

    token_parts = token.split(".")
    if len(token_parts) != 3:
        return None

    try:
        payload = base64.urlsafe_b64decode(
            token_parts[1] + "=" * (-len(token_parts[1]) % 4)
        )
        claims = json.loads(payload)
    except (binascii.Error, UnicodeDecodeError, ValueError, TypeError):
        return None

    if not isinstance(claims, dict):
        return None

    if claims.get("type") != "access":
        return None

    subject = claims.get("sub")
    return subject if isinstance(subject, str) and subject else None


async def get_ordered_backends(
    affinity_key: Optional[str] = None,
    document_request: bool = False,
):
    """
    Document routes use stable routing:
      - authenticated user: same deterministic backend order for that user
      - no usable JWT: first configured backend is the stable primary

    Other routes retain round-robin ordering.
    Incompatible backends are filtered out unless all backends are marked incompatible.
    """
    global current_backend_index

    usable_backends = [b for b in BACKEND_URLS if b not in incompatible_backends]
    if not usable_backends:
        usable_backends = BACKEND_URLS

    if not usable_backends:
        return []

    if document_request:
        if affinity_key:
            start_index = int.from_bytes(
                hashlib.sha256(affinity_key.encode("utf-8")).digest()[:8],
                byteorder="big",
            ) % len(usable_backends)
        else:
            start_index = 0

        return [
            usable_backends[(start_index + offset) % len(usable_backends)]
            for offset in range(len(usable_backends))
        ]

    async with index_lock:
        count = len(usable_backends)
        ordered = [
            usable_backends[(current_backend_index + offset) % count]
            for offset in range(count)
        ]
        current_backend_index = (current_backend_index + 1) % count

    return ordered


# ---------------------------------------------------------------------------
# Request body streaming
# ---------------------------------------------------------------------------

async def iter_file_chunks(
    file: BinaryIO,
    chunk_size: int = UPLOAD_CHUNK_SIZE,
):
    while True:
        chunk = await asyncio.to_thread(file.read, chunk_size)
        if not chunk:
            break
        yield chunk


# ---------------------------------------------------------------------------
# Proxy request
# ---------------------------------------------------------------------------

def get_request_timeout(request: Request) -> httpx.Timeout:
    """
    Long timeout applies to every endpoint under /api/documents.
    All other APIs keep the previous 30s total / 10s connect timeout.
    """
    if is_document_request(request):
        return httpx.Timeout(
            timeout=DOCUMENT_TIMEOUT_SECONDS,
            connect=DOCUMENT_CONNECT_TIMEOUT_SECONDS,
            read=DOCUMENT_TIMEOUT_SECONDS,
            write=DOCUMENT_TIMEOUT_SECONDS,
            pool=30.0,
        )

    return httpx.Timeout(
        timeout=NORMAL_TIMEOUT_SECONDS,
        connect=NORMAL_CONNECT_TIMEOUT_SECONDS,
    )


async def proxy_request(
    request: Request,
    backend_url: str,
    body: Union[bytes, BinaryIO],
    request_id: str,
    body_length: Optional[int] = None,
):
    # Backward compatibility for the older frontend route.
    upstream_path = request.url.path

    if upstream_path == "/api/auth/verify-otp":
        upstream_path = "/api/auth/verify-reset-otp"
        logger.warning(
            "[REWRITE][%s] /api/auth/verify-otp -> %s",
            request_id,
            upstream_path,
        )

    query_string = request.url.query
    url = f"{backend_url}{upstream_path}"
    if query_string:
        url = f"{url}?{query_string}"

    headers = dict(request.headers)

    # Let httpx calculate content-length for normal requests.
    # For streamed file bodies, set the exact length below.
    headers_to_remove = {
        "host",
        "content-length",
        "transfer-encoding",
        "connection",
        "keep-alive",
        "proxy-authenticate",
        "proxy-authorization",
        "te",
        "trailer",
        "upgrade",
        "accept-encoding",
        "x-forwarded-for",
        "x-forwarded-proto",
        "x-forwarded-host",
        "x-render-host",
    }

    for header in headers_to_remove:
        headers.pop(header, None)

    headers["accept-encoding"] = "identity"

    content = body

    if body_length is not None:
        # Each failover attempt must replay the exact same multipart body.
        body.seek(0)
        headers["content-length"] = str(body_length)
        content = iter_file_chunks(body)

    try:
        start_time = time.monotonic()

        upstream_response = await request.app.state.http_client.request(
            method=request.method,
            url=url,
            headers=headers,
            content=content,
            timeout=get_request_timeout(request),
        )

        elapsed_ms = (time.monotonic() - start_time) * 1000

        return upstream_response, elapsed_ms, None

    except httpx.TimeoutException as exc:
        logger.error(
            "[TIMEOUT][%s] %s | %s | %s",
            request_id,
            backend_url,
            type(exc).__name__,
            str(exc)[:300],
        )
        return None, 0, "timeout"

    except httpx.RequestError as exc:
        logger.error(
            "[CONNECTION ERROR][%s] %s | %s | %s",
            request_id,
            backend_url,
            type(exc).__name__,
            str(exc)[:300],
        )
        return None, 0, "connection"

    except Exception:
        logger.exception(
            "[UNEXPECTED PROXY ERROR][%s] %s",
            request_id,
            backend_url,
        )
        return None, 0, "unexpected"


# ---------------------------------------------------------------------------
# Cache helpers
# ---------------------------------------------------------------------------

cache = Cache(
    Cache.MEMORY,
    serializer=MsgPackSerializer(),
)


def should_cache_get(request: Request) -> bool:
    # Preserve the original conservative policy.
    # Authenticated, document and dynamic API responses are never cached.
    if request.method != "GET":
        return False

    if is_document_request(request):
        return False

    if request.headers.get("authorization"):
        return False

    return request.url.path == "/health"


def add_cache_control_header(
    headers: dict,
    cacheable: bool,
) -> dict:
    updated_headers = dict(headers)

    if not cacheable:
        updated_headers["cache-control"] = "no-store, no-cache, must-revalidate"
        updated_headers["pragma"] = "no-cache"

    return updated_headers


def normalize_auth_token_response(
    path: str,
    content: bytes,
    content_type: str,
) -> bytes:
    if path not in {"/api/auth/login", "/api/auth/refresh"}:
        return content

    if "json" not in content_type.lower():
        return content

    try:
        payload = json.loads(content)

        if not isinstance(payload, dict):
            return content

        for wrapper_key in ("data", "result", "tokens"):
            wrapped = payload.get(wrapper_key)

            if isinstance(wrapped, dict) and any(
                wrapped.get(key)
                for key in (
                    "access_token",
                    "accessToken",
                    "access",
                    "token",
                )
            ):
                return json.dumps(
                    wrapped,
                    separators=(",", ":"),
                ).encode("utf-8")

    except (TypeError, ValueError, UnicodeDecodeError):
        logger.warning("Unable to inspect auth response from upstream")

    return content


# ---------------------------------------------------------------------------
# Health endpoint
# ---------------------------------------------------------------------------

@app.get("/health")
async def health():
    usable = [b for b in BACKEND_URLS if b not in incompatible_backends]
    return {
        "status": "online",
        "backends_total": len(BACKEND_URLS),
        "backends_active": len(usable),
        "incompatible_backends": list(incompatible_backends),
        "normal_timeout_seconds": NORMAL_TIMEOUT_SECONDS,
        "document_timeout_seconds": DOCUMENT_TIMEOUT_SECONDS,
    }


# ---------------------------------------------------------------------------
# Main reverse proxy
# ---------------------------------------------------------------------------

@app.api_route(
    "/{path:path}",
    methods=[
        "GET",
        "POST",
        "PUT",
        "DELETE",
        "PATCH",
        "OPTIONS",
        "HEAD",
    ],
)
async def load_balancer(request: Request, path: str):
    request_id = uuid.uuid4().hex[:8]

    if request.method == "OPTIONS":
        return Response(status_code=200)

    document_request = is_document_request(request)
    document_upload = is_document_upload(request)

    is_cacheable = should_cache_get(request)
    cache_key = (
        f"{request.method}:{request.url.path}:{request.url.query}"
    )

    if is_cacheable:
        cached = await cache.get(cache_key)
        if cached:
            logger.info("[CACHE HIT][%s] %s", request_id, path)
            return Response(
                content=cached["content"],
                status_code=cached["status_code"],
                headers=cached["headers"],
            )

    # Stream the multipart upload to a temporary file instead of keeping
    # the complete upload in application memory.
    body_file = None
    body_length = None

    try:
        if document_upload:
            body_file = tempfile.TemporaryFile(mode="w+b")

            async for chunk in request.stream():
                await asyncio.to_thread(body_file.write, chunk)

            body_length = body_file.tell()
            body_file.seek(0)
            body = body_file

            logger.info(
                "[DOCUMENT UPLOAD][%s] Received %s bytes",
                request_id,
                body_length,
            )

        else:
            body = await request.body()

        affinity_key = get_document_affinity_key(request)

        backends = await get_ordered_backends(
            affinity_key=affinity_key,
            document_request=document_request,
        )

        if not backends:
            return JSONResponse(
                status_code=503,
                content={"error": "No backend servers configured"},
            )

        logger.info(
            "%s[INCOMING][%s] %s /%s | document=%s | upload=%s%s",
            CYAN,
            request_id,
            request.method,
            path,
            document_request,
            document_upload,
            RESET,
        )

        proxy_response = None
        last_error = None

        for backend_index, backend in enumerate(backends):
            logger.info(
                "%s[ROUTE][%s] Forwarding to %s%s",
                YELLOW,
                request_id,
                backend,
                RESET,
            )

            proxy_response, latency_ms, error_kind = await proxy_request(
                request=request,
                backend_url=backend,
                body=body,
                request_id=request_id,
                body_length=body_length,
            )

            if proxy_response is None:
                last_error = error_kind

                # A timed-out or disconnected document mutation may already
                # have reached the backend. Retrying could create duplicates.
                if document_request and request.method in {
                    "POST",
                    "PUT",
                    "PATCH",
                    "DELETE",
                }:
                    logger.error(
                        "[NO RETRY][%s] Document mutation had %s; "
                        "not replaying it on another backend.",
                        request_id,
                        error_kind,
                    )
                    break

                continue

            status = proxy_response.status_code

            if status == 404:
                logger.warning(
                    "[FAILOVER][%s] %s returned 404; checking next backend",
                    request_id,
                    backend,
                )
                await proxy_response.aclose()
                proxy_response = None
                continue

            # For document mutations, do not replay a request after a 502/503:
            # the backend may have started processing before returning the error.
            if status in {502, 503}:
                if document_request and request.method in {
                    "POST",
                    "PUT",
                    "PATCH",
                    "DELETE",
                }:
                    logger.error(
                        "[NO RETRY][%s] Document mutation returned %s; "
                        "not replaying to avoid duplicate processing.",
                        request_id,
                        status,
                    )
                    break

                logger.warning(
                    "[FAILOVER][%s] %s returned %s; checking next backend",
                    request_id,
                    backend,
                    status,
                )
                await proxy_response.aclose()
                proxy_response = None
                continue

            if status >= 400:
                logger.error(
                    "[BACKEND ERROR][%s] %s returned %s: %s",
                    request_id,
                    backend,
                    status,
                    proxy_response.text[:500],
                )
            else:
                logger.info(
                    "%s[OK][%s] %s completed in %.1fms%s",
                    GREEN,
                    request_id,
                    backend,
                    latency_ms,
                    RESET,
                )

            # A valid application response (including 4xx other than 404)
            # is returned to the frontend; do not hide it with another server.
            break

        if proxy_response is None:
            return JSONResponse(
                status_code=503,
                content={
                    "error": "Backend unavailable or request timed out",
                    "request_id": request_id,
                    "details": last_error,
                },
            )

        # httpx automatically decompresses upstream responses. Do not forward
        # content-encoding or the old content-length.
        excluded_response_headers = {
            "content-encoding",
            "content-length",
            "transfer-encoding",
            "connection",
            "keep-alive",
            "access-control-allow-origin",
            "access-control-allow-credentials",
            "access-control-allow-methods",
            "access-control-allow-headers",
        }

        response_headers = {
            key: value
            for key, value in proxy_response.headers.items()
            if key.lower() not in excluded_response_headers
        }

        response_headers = add_cache_control_header(
            response_headers,
            is_cacheable,
        )

        response_content = normalize_auth_token_response(
            request.url.path,
            proxy_response.content,
            proxy_response.headers.get("content-type", ""),
        )

        if (
            request.method != "GET"
            and not document_request
            and proxy_response.status_code < 400
        ):
            await cache.clear()
            logger.info(
                "[CACHE INVALIDATED][%s] Successful %s mutation",
                request_id,
                request.method,
            )

        if is_cacheable and proxy_response.status_code == 200:
            await cache.set(
                cache_key,
                {
                    "content": response_content,
                    "status_code": proxy_response.status_code,
                    "headers": response_headers,
                },
                ttl=CACHE_TTL,
            )

        return Response(
            content=response_content,
            status_code=proxy_response.status_code,
            headers=response_headers,
        )

    except Exception:
        logger.exception("[REQUEST FAILED][%s]", request_id)
        return JSONResponse(
            status_code=500,
            content={
                "error": "Load balancer request failed",
                "request_id": request_id,
            },
        )

    finally:
        if body_file is not None:
            body_file.close()
