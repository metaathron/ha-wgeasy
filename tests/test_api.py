"""Tests for wg-easy API helpers, clients and version probing."""

from __future__ import annotations

import aiohttp
from aiohttp import web
from aiohttp.test_utils import TestServer
import pytest

from custom_components.wg_easy.api import (
    WGEasyApiError,
    WGEasyAuthError,
    WGEasyForbiddenError,
    WGEasyNotDetectedError,
    WGEasyV14Client,
    WGEasyV15Client,
    _strip_known_endpoint_suffix,
    async_probe_wg_easy_version,
)
from custom_components.wg_easy.const import API_VERSION_V14, API_VERSION_V15

# These tests talk to a real local aiohttp server; the HA test plugin blocks
# sockets unless explicitly enabled.
pytestmark = pytest.mark.usefixtures("socket_enabled")


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        ("https://h", "https://h"),
        ("https://h/", "https://h"),
        ("https://h/metrics/json", "https://h"),
        ("https://h/api/release", "https://h"),
        ("https://h/api", "https://h"),
        ("https://h/wg/metrics/json/", "https://h/wg"),
        ("https://h/wg", "https://h/wg"),
        ("", ""),
    ],
)
def test_strip_known_endpoint_suffix(given, expected):
    assert _strip_known_endpoint_suffix(given) == expected


def test_v15_client_builds_metrics_url():
    assert WGEasyV15Client(None, "https://h/api", "t")._url == "https://h/metrics/json"
    assert WGEasyV15Client(None, "https://h/", "t")._url == "https://h/metrics/json"


async def _serve(app: web.Application) -> TestServer:
    server = TestServer(app)
    await server.start_server()
    return server


def _v15_app(status: int = 401) -> web.Application:
    async def metrics(request: web.Request) -> web.Response:
        if status == 200:
            return web.json_response({"clients": []})
        return web.json_response({"statusCode": status}, status=status)

    async def catch_all(request: web.Request) -> web.Response:
        return web.Response(status=404, text="nope")

    app = web.Application()
    app.router.add_get("/metrics/json", metrics)
    app.router.add_get("/{tail:.*}", catch_all)
    return app


def _v14_app() -> web.Application:
    async def release(request):
        return web.json_response("14.0.0")

    async def login(request):
        body = await request.json()
        if body.get("password") != "good":
            return web.json_response({"error": "bad"}, status=401)
        resp = web.json_response({"success": True})
        resp.set_cookie("connect.sid", "abc")
        return resp

    async def clients(request):
        if request.cookies.get("connect.sid") != "abc":
            return web.Response(status=401)
        return web.json_response([{"id": "k1", "name": "a"}])

    app = web.Application()
    app.router.add_get("/api/release", release)
    app.router.add_post("/api/session", login)
    app.router.add_get("/api/wireguard/client", clients)
    return app


def _spa_app() -> web.Application:
    async def index(request):
        return web.Response(text="<html></html>", content_type="text/html")

    app = web.Application()
    app.router.add_get("/{tail:.*}", index)
    return app


def _login_redirect_app() -> web.Application:
    async def login(request):
        return web.Response(text="<html>login</html>", content_type="text/html")

    async def metrics(request):
        raise web.HTTPFound("/login")

    app = web.Application()
    app.router.add_get("/login", login)
    app.router.add_get("/metrics/json", metrics)
    return app


@pytest.mark.parametrize("status", [200, 401, 403])
async def test_probe_detects_v15(status):
    server = await _serve(_v15_app(status))
    try:
        async with aiohttp.ClientSession() as session:
            assert (
                await async_probe_wg_easy_version(session, str(server.make_url("/")))
                == API_VERSION_V15
            )
            # Pasting a full endpoint URL must work too.
            assert (
                await async_probe_wg_easy_version(
                    session, str(server.make_url("/metrics/json"))
                )
                == API_VERSION_V15
            )
    finally:
        await server.close()


async def test_probe_detects_v14():
    server = await _serve(_v14_app())
    try:
        async with aiohttp.ClientSession() as session:
            assert (
                await async_probe_wg_easy_version(session, str(server.make_url("/api")))
                == API_VERSION_V14
            )
    finally:
        await server.close()


@pytest.mark.parametrize("factory", [_spa_app, _login_redirect_app])
async def test_probe_rejects_non_wg_easy(factory):
    server = await _serve(factory())
    try:
        async with aiohttp.ClientSession() as session:
            with pytest.raises(WGEasyNotDetectedError):
                await async_probe_wg_easy_version(session, str(server.make_url("/")))
    finally:
        await server.close()


async def test_probe_connection_error():
    async with aiohttp.ClientSession() as session:
        with pytest.raises(WGEasyApiError) as err:
            await async_probe_wg_easy_version(session, "http://127.0.0.1:1")
    assert not isinstance(err.value, WGEasyNotDetectedError)


async def test_v15_client_auth_and_data():
    server = await _serve(_v15_app(401))
    try:
        async with aiohttp.ClientSession() as session:
            client = WGEasyV15Client(session, str(server.make_url("/")), "tok")
            with pytest.raises(WGEasyAuthError):
                await client.async_fetch_raw()
            with pytest.raises(WGEasyApiError):
                await WGEasyV15Client(
                    session, str(server.make_url("/")), None
                ).async_fetch_raw()
    finally:
        await server.close()

    server = await _serve(_v15_app(200))
    try:
        async with aiohttp.ClientSession() as session:
            client = WGEasyV15Client(session, str(server.make_url("/")), "tok")
            assert b"clients" in await client.async_fetch_raw()
    finally:
        await server.close()


async def test_v14_client_login_and_data():
    server = await _serve(_v14_app())
    try:
        async with aiohttp.ClientSession() as session:
            good = WGEasyV14Client(session, str(server.make_url("/")), "good")
            assert b"k1" in await good.async_fetch_raw()
            bad = WGEasyV14Client(session, str(server.make_url("/")), "wrong")
            with pytest.raises(WGEasyAuthError):
                await bad.async_fetch_raw()
            with pytest.raises(WGEasyApiError):
                await WGEasyV14Client(
                    session, str(server.make_url("/")), None
                ).async_fetch_raw()
    finally:
        await server.close()


async def test_v14_expired_session_logs_in_again():
    """A restart of wg-easy must not look like a wrong password."""
    server = await _serve(_v14_app())
    try:
        async with aiohttp.ClientSession() as session:
            client = WGEasyV14Client(session, str(server.make_url("/")), "good")
            client._session_cookie = "stale"
            assert b"k1" in await client.async_fetch_raw()
    finally:
        await server.close()


# --- peer enable/disable (v14 + v15) -------------------------------------


def _v15_admin_app(calls: list) -> web.Application:
    import base64

    def authed(request: web.Request) -> bool:
        expected = "Basic " + base64.b64encode(b"admin:secret").decode()
        return request.headers.get("Authorization") == expected

    async def list_clients(request):
        if not authed(request):
            return web.json_response({"statusMessage": "Session failed"}, status=401)
        return web.json_response([{"id": 7, "publicKey": "PK7", "name": "a"}])

    async def toggle(request):
        if not authed(request):
            return web.json_response({"statusMessage": "Session failed"}, status=401)
        calls.append((request.match_info["id"], request.match_info["action"]))
        return web.json_response({"success": True})

    app = web.Application()
    app.router.add_get("/api/client", list_clients)
    app.router.add_post("/api/client/{id}/{action:enable|disable}", toggle)
    return app


async def test_v15_admin_toggle_uses_basic_auth_and_resolves_id():
    calls: list = []
    server = await _serve(_v15_admin_app(calls))
    try:
        async with aiohttp.ClientSession() as session:
            client = WGEasyV15Client(
                session,
                str(server.make_url("/")),
                None,
                admin_username="admin",
                admin_password="secret",
            )
            assert client.has_admin
            await client.async_set_client_enabled("PK7", False)
            await client.async_set_client_enabled("PK7", True)
            with pytest.raises(WGEasyApiError):
                await client.async_set_client_enabled("UNKNOWN", True)
    finally:
        await server.close()
    assert calls == [("7", "disable"), ("7", "enable")]


async def test_v15_admin_wrong_password_and_missing_credentials():
    server = await _serve(_v15_admin_app([]))
    try:
        async with aiohttp.ClientSession() as session:
            bad = WGEasyV15Client(
                session,
                str(server.make_url("/")),
                None,
                admin_username="admin",
                admin_password="nope",
            )
            with pytest.raises(WGEasyAuthError):
                await bad.async_check_admin_credentials()
            none = WGEasyV15Client(session, str(server.make_url("/")), "t")
            assert not none.has_admin
            with pytest.raises(WGEasyApiError):
                await none.async_set_client_enabled("PK7", True)
    finally:
        await server.close()


async def test_v15_admin_forbidden():
    async def forbidden(request):
        return web.json_response({"statusMessage": "disabled"}, status=403)

    app = web.Application()
    app.router.add_get("/api/client", forbidden)
    server = await _serve(app)
    try:
        async with aiohttp.ClientSession() as session:
            client = WGEasyV15Client(
                session,
                str(server.make_url("/")),
                None,
                admin_username="admin",
                admin_password="secret",
            )
            with pytest.raises(WGEasyForbiddenError):
                await client.async_check_admin_credentials()
    finally:
        await server.close()


async def test_v14_toggle_with_relogin_on_expired_session():
    calls: list = []
    state = {"valid": "abc"}

    async def login(request):
        body = await request.json()
        if body.get("password") != "good":
            return web.json_response({"error": "bad"}, status=401)
        state["valid"] = "fresh"
        resp = web.json_response({"success": True})
        resp.set_cookie("connect.sid", "fresh")
        return resp

    async def toggle(request):
        if request.cookies.get("connect.sid") != state["valid"]:
            return web.Response(status=401)
        calls.append((request.match_info["id"], request.match_info["action"]))
        return web.json_response({"success": True})

    app = web.Application()
    app.router.add_post("/api/session", login)
    app.router.add_post("/api/wireguard/client/{id}/{action:enable|disable}", toggle)
    server = await _serve(app)
    try:
        async with aiohttp.ClientSession() as session:
            client = WGEasyV14Client(session, str(server.make_url("/")), "good")
            client._session_cookie = "stale"  # simulates an expired session
            await client.async_set_client_enabled("uuid-1", False)
            await client.async_set_client_enabled("uuid-1", True)
    finally:
        await server.close()
    assert calls == [("uuid-1", "disable"), ("uuid-1", "enable")]
