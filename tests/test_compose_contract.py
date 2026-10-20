from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[1]


def compose():
    return yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))


def test_core_services_have_health_ordering_and_restart_policy():
    data = compose()
    services = data["services"]
    assert {"app", "app-migrate", "app-postgres", "dwh-postgres", "dwh-init"} <= set(services)
    assert services["app"]["depends_on"]["app-migrate"]["condition"] == "service_completed_successfully"
    assert services["app"]["depends_on"]["dwh-init"]["condition"] == "service_completed_successfully"
    for name in ("app", "app-postgres", "dwh-postgres"):
        assert services[name]["healthcheck"]
        assert services[name]["restart"] == "unless-stopped"


def test_optional_services_and_named_volumes_are_explicit():
    data = compose()
    services = data["services"]
    for name in ("graphdb", "graph-init", "qgis-server", "qgis-nginx"):
        assert "full" in services[name]["profiles"]
    assert services["forecast-sync"]["profiles"] == ["live-data"]
    assert services["forecast-sync"]["depends_on"]["dwh-init"]["condition"] == "service_completed_successfully"
    assert services["graphdb"]["volumes"]
    assert services["qgis-server"]["volumes"]
    for name, definition in data["volumes"].items():
        assert definition.get("external") is not True, name


def test_images_are_major_pinned_ports_are_configurable_and_unique():
    data = compose()
    services = data["services"]
    assert services["app-postgres"]["image"].startswith("postgres:17")
    assert services["dwh-postgres"]["image"].startswith("postgres:16")
    assert services["graphdb"]["image"].startswith("ontotext/graphdb:11")
    rendered_ports = [str(port) for service in services.values() for port in service.get("ports", [])]
    assert len(rendered_ports) == len(set(rendered_ports))
    assert all("${" in port for port in rendered_ports)


def test_compatibility_compose_files_delegate_to_root():
    for relative in (
        "docker-compose.qgis.yml",
        "AI-For-Energy-parser/docker-compose.dwh.yml",
        "AI-For-Energy-parser/docker-compose.graphdb.yml",
    ):
        text = (ROOT / relative).read_text(encoding="utf-8")
        assert "include:" in text
        assert "docker-compose.yml" in text


def test_container_reads_national_gis_assets_from_the_verified_snapshot():
    environment = compose()["x-app-environment"]
    assert environment["KZ_BASIN_BOUNDARIES_PATH"] == "/snapshot/gis/basin_boundaries.geojson"
    assert environment["KZ_ADMIN_BOUNDARIES_PATH"] == "/snapshot/gis/administrative_boundaries.geojson"
    assert environment["KZ_REFERENCE_HYDROGRAPHY_ROOT"].endswith(
        "/storage/bronze/derived/hydro_kazakhstan"
    )
    assert environment["KZ_HYDROPOWER_PUBLICATION_PATH"].endswith(
        "/backend/resources/kazakhstan-national-hydropower.geojson"
    )


def test_cloudflare_tunnel_is_outbound_only_and_waits_for_the_app():
    service = compose()["services"]["cloudflared"]
    assert service["profiles"] == ["cloudflare"]
    assert service["image"] == "cloudflare/cloudflared:2026.10.0"
    assert service["depends_on"]["app"]["condition"] == "service_healthy"
    assert service["environment"]["TUNNEL_TOKEN"] == "${CLOUDFLARE_TUNNEL_TOKEN:-}"
    assert service["command"] == ["tunnel", "--no-autoupdate", "run"]
    assert "ports" not in service
    assert service["networks"] == ["ai-su-internal"]
