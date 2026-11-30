import base64
import json
import httpx
import unittest
from starlette.requests import Request

import main


def make_access_token(subject, signature):
    header = base64.urlsafe_b64encode(b'{"alg":"none"}').decode().rstrip("=")
    payload = base64.urlsafe_b64encode(
        json.dumps({"sub": subject, "type": "access"}).encode()
    ).decode().rstrip("=")
    return f"{header}.{payload}.{signature}"


def make_request(path, token):
    return Request(
        {
            "type": "http",
            "http_version": "1.1",
            "method": "GET",
            "scheme": "http",
            "path": path,
            "raw_path": path.encode(),
            "query_string": b"",
            "headers": [(b"authorization", f"Bearer {token}".encode())],
            "client": ("127.0.0.1", 12345),
            "server": ("localhost", 8080),
        }
    )


class UploadCacheProbe:
    async def get(self, key):
        raise AssertionError("Document uploads must not read the cache")

    async def clear(self):
        raise AssertionError("Document uploads must not clear the cache")

    async def set(self, *args, **kwargs):
        raise AssertionError("Document uploads must not write the cache")


class DocumentUploadProxyTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.original_cache = main.cache
        self.original_backends = main.BACKEND_URLS
        self.original_backend_index = main.current_backend_index
        main.cache = UploadCacheProbe()
        main.BACKEND_URLS = ["http://backend-a", "http://backend-b"]
        main.current_backend_index = 0

    async def asyncTearDown(self):
        main.cache = self.original_cache
        main.BACKEND_URLS = self.original_backends
        main.current_backend_index = self.original_backend_index
        client = getattr(main.app.state, "http_client", None)
        if client is not None:
            await client.aclose()

    async def test_upload_streams_without_cache_and_replays_on_failover(self):
        payload = b"--boundary\r\nfile-content\r\n--boundary--\r\n"
        received = []

        async def upstream(request):
            received.append(
                (
                    request.url.host,
                    await request.aread(),
                    request.headers.get("content-length"),
                    request.headers.get("transfer-encoding"),
                )
            )
            if len(received) == 1:
                return httpx.Response(404)
            return httpx.Response(
                201,
                content=b'{"uploaded":true}',
                headers={"content-type": "application/json"},
            )

        main.app.state.http_client = httpx.AsyncClient(
            transport=httpx.MockTransport(upstream)
        )

        chunks = [payload[:9], payload[9:23], payload[23:]]
        next_chunk = 0

        async def receive():
            nonlocal next_chunk
            if next_chunk < len(chunks):
                chunk = chunks[next_chunk]
                next_chunk += 1
                return {
                    "type": "http.request",
                    "body": chunk,
                    "more_body": next_chunk < len(chunks),
                }
            return {"type": "http.request", "body": b"", "more_body": False}

        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": "/api/documents",
            "raw_path": b"/api/documents",
            "query_string": b"",
            "headers": [
                (b"content-type", b"multipart/form-data; boundary=boundary"),
                (b"content-length", str(len(payload)).encode()),
                (b"transfer-encoding", b"chunked"),
            ],
            "client": ("127.0.0.1", 12345),
            "server": ("localhost", 8080),
            "app": main.app,
        }

        with self.assertLogs("KALI-LB", level="WARNING") as captured_logs:
            response = await main.load_balancer(
                Request(scope, receive),
                "api/documents",
            )
        log_output = "\n".join(captured_logs.output)

        self.assertEqual(response.status_code, 201)
        self.assertIn("returned 404; checking next backend", log_output)
        self.assertIn("[FAILOVER][", log_output)
        self.assertNotIn("[BACKEND ERROR][", log_output)
        self.assertEqual(len(received), 2)
        self.assertTrue(all(item[1] == payload for item in received))
        self.assertTrue(
            all(item[2] == str(len(payload)) for item in received)
        )
        self.assertTrue(all(item[3] is None for item in received))
        self.assertTrue(response.headers["cache-control"].startswith("no-store"))

    async def test_document_requests_stick_to_backend_by_user_across_token_refresh(self):
        first_token = make_access_token("stable-user-id", "signature-one")
        refreshed_token = make_access_token("stable-user-id", "signature-two")
        upload_request = make_request("/api/documents", first_token)
        document_status_request = make_request(
            "/api/documents/document-id",
            refreshed_token,
        )

        upload_affinity = main.get_document_affinity_key(upload_request)
        status_affinity = main.get_document_affinity_key(document_status_request)

        self.assertEqual(upload_affinity, "stable-user-id")
        self.assertEqual(status_affinity, upload_affinity)
        self.assertEqual(
            await main.get_ordered_backends(
                upload_affinity,
                document_request=True,
            ),
            await main.get_ordered_backends(
                status_affinity,
                document_request=True,
            ),
        )

    async def test_non_document_requests_keep_round_robin_routing(self):
        request = make_request("/api/chat/sessions", make_access_token("user", "sig"))

        self.assertIsNone(main.get_document_affinity_key(request))
        first_order = await main.get_ordered_backends()
        second_order = await main.get_ordered_backends()
        self.assertNotEqual(first_order, second_order)

    async def test_incompatible_backends_are_excluded_from_routing(self):
        main.incompatible_backends.add("http://backend-a")
        try:
            backends = await main.get_ordered_backends(document_request=False)
            self.assertEqual(backends, ["http://backend-b"])

            doc_backends = await main.get_ordered_backends(
                affinity_key="test-user",
                document_request=True,
            )
            self.assertEqual(doc_backends, ["http://backend-b"])
        finally:
            main.incompatible_backends.clear()

    async def test_all_incompatible_falls_back_to_all_backends(self):
        main.incompatible_backends.add("http://backend-a")
        main.incompatible_backends.add("http://backend-b")
        try:
            backends = await main.get_ordered_backends(document_request=False)
            self.assertEqual(len(backends), 2)
        finally:
            main.incompatible_backends.clear()

    async def test_check_backend_compatibility_detects_missing_chat(self):
        async def mock_transport(req):
            if req.url.path == "/openapi.json":
                # Missing /api/chat/sessions
                return httpx.Response(200, json={"paths": {"/api/documents": {}}})
            return httpx.Response(404)

        async with httpx.AsyncClient(transport=httpx.MockTransport(mock_transport)) as client:
            is_compat = await main.check_backend_compatibility(client, "http://outdated-server")
            self.assertFalse(is_compat)

    async def test_check_backend_compatibility_accepts_valid_backend(self):
        async def mock_transport(req):
            if req.url.path == "/openapi.json":
                return httpx.Response(
                    200,
                    json={"paths": {"/api/documents": {}, "/api/chat/sessions": {}}},
                )
            return httpx.Response(404)

        async with httpx.AsyncClient(transport=httpx.MockTransport(mock_transport)) as client:
            is_compat = await main.check_backend_compatibility(client, "http://valid-server")
            self.assertTrue(is_compat)

    def test_missing_backend_urls_falls_back_only_outside_render(self):
        self.assertEqual(
            main.parse_backend_urls("", is_render=False),
            ["http://localhost:8000"],
        )
        with self.assertRaisesRegex(RuntimeError, "BACKEND_URLS must be set"):
            main.parse_backend_urls("", is_render=True)

    def test_render_rejects_loopback_backend_urls(self):
        with self.assertRaisesRegex(RuntimeError, "localhost address on Render"):
            main.parse_backend_urls(
                "http://127.0.0.1:8000",
                is_render=True,
            )


if __name__ == "__main__":
    unittest.main()
