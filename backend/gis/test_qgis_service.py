from __future__ import annotations

import asyncio

import httpx
import pytest
from fastapi import FastAPI

from backend.gis import qgis_service
from backend.gis.routes import router


CAPABILITIES = b"""<?xml version="1.0" encoding="UTF-8"?>
<WMS_Capabilities xmlns="http://www.opengis.net/wms" version="1.3.0">
  <Capability>
    <Layer>
      <Title>AI Energy</Title>
      <Layer><Name>hydropower</Name><Title>Hydropower</Title></Layer>
      <Layer><Name>stations</Name><Title>Stations</Title></Layer>
    </Layer>
  </Capability>
</WMS_Capabilities>
"""


def _run(coroutine):
    return asyncio.run(coroutine)


def test_parse_capabilities_is_namespace_safe_and_returns_only_named_layers():
    version, layers = qgis_service.parse_capabilities(CAPABILITIES, "1.1.1")

    assert version == "1.3.0"
    assert layers == [
        {"name": "hydropower", "title": "Hydropower"},
        {"name": "stations", "title": "Stations"},
    ]


def test_parse_capabilities_rejects_wms_exception_document():
    with pytest.raises(ValueError):
        qgis_service.parse_capabilities(
            (
                b"<ServiceExceptionReport><ServiceException>failure"
                b"</ServiceException></ServiceExceptionReport>"
            ),
            "1.3.0",
        )


@pytest.mark.parametrize(
    "query",
    [
        [("SERVICE", "WFS"), ("REQUEST", "GetCapabilities")],
        [("SERVICE", "WMS"), ("REQUEST", "Transaction")],
        [("SERVICE", "WMS"), ("REQUEST", "GetMap"), ("mAp", "C:/private.qgz")],
        [("SERVICE", "WMS"), ("service", "WMS"), ("REQUEST", "GetMap")],
        [("SERVICE", "WMS"), ("REQUEST", "GetMap"), ("WIDTH", "4097")],
        [("SERVICE", "WMS"), ("REQUEST", "GetMap"), ("HEIGHT", "0")],
    ],
)
def test_validate_wms_query_rejects_unsafe_requests(query):
    with pytest.raises(qgis_service.WmsRequestError):
        qgis_service.validate_wms_query(query)


def test_proxy_preserves_binary_body_status_and_content_type(monkeypatch):
    monkeypatch.setenv("QGIS_WMS_INTERNAL_URL", "http://qgis.test/qgis-server/")
    observed_request = None

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal observed_request
        observed_request = request
        return httpx.Response(
            206,
            content=b"\x89PNG\r\n",
            headers={"Content-Type": "image/png"},
        )

    async def exercise():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await qgis_service.proxy_wms(
                [("SERVICE", "WMS"), ("REQUEST", "getmap")],
                client,
            )

    result = _run(exercise())

    assert result.status_code == 206
    assert result.content == b"\x89PNG\r\n"
    assert result.content_type == "image/png"
    assert observed_request is not None
    assert observed_request.url.host == "qgis.test"
    assert observed_request.headers.get("authorization") is None
    assert observed_request.headers.get("cookie") is None
    assert observed_request.url.params["VERSION"] == "1.3.0"


def test_status_parses_real_layers(monkeypatch):
    monkeypatch.setenv("QGIS_WMS_INTERNAL_URL", "http://qgis.test/qgis-server/")

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.params["REQUEST"] == "GetCapabilities"
        return httpx.Response(200, content=CAPABILITIES)

    async def exercise():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await qgis_service.qgis_status(client)

    status = _run(exercise())

    assert status["ok"] is True
    assert status["available"] is True
    assert [item["name"] for item in status["layers"]] == ["hydropower", "stations"]
    assert status["error"] is None


def test_status_sanitizes_transport_errors(monkeypatch):
    monkeypatch.setenv("QGIS_WMS_INTERNAL_URL", "http://secret-host/private/project.qgz")

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("C:/secret/project.qgz password=hunter2", request=request)

    async def exercise():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await qgis_service.qgis_status(client)

    status = _run(exercise())

    assert status["available"] is False
    assert status["error"] == "QGIS Server is unreachable."
    assert "secret" not in status["error"].casefold()


def test_public_wms_route_returns_upstream_bytes_without_auth(monkeypatch):
    observed_query = None

    async def fake_proxy(query, client=None):
        nonlocal observed_query
        observed_query = query
        return qgis_service.UpstreamResponse(
            content=b"map-image",
            status_code=201,
            content_type="image/png",
        )

    monkeypatch.setattr(qgis_service, "proxy_wms", fake_proxy)
    app = FastAPI()
    app.include_router(router)

    async def exercise():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://application.test",
        ) as client:
            return await client.get(
                "/api/gis/qgis/wms",
                params={"SERVICE": "wms", "REQUEST": "GetLegendGraphic"},
            )

    response = _run(exercise())

    assert response.status_code == 201
    assert response.content == b"map-image"
    assert response.headers["content-type"] == "image/png"
    assert observed_query == [("SERVICE", "wms"), ("REQUEST", "GetLegendGraphic")]
