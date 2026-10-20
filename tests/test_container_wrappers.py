from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def _text(name: str) -> str:
    return (ROOT / "scripts" / name).read_text(encoding="utf-8")


def test_up_wrappers_validate_configuration_ports_and_prerequisites():
    powershell = _text("up.ps1")
    shell = _text("up.sh")
    for content in (powershell, shell):
        assert "CHANGE_ME" in content
        assert "APP_DB_PASSWORD" in content
        assert "DWH_DB_PASSWORD" in content
        assert "JWT_SECRET_KEY" in content
        assert "CREDENTIAL_ENCRYPTION_KEY" in content
        assert "GRAPHDB_LICENSE_PATH" in content
        assert "ai-energy-deployment-snapshot.json" in content
        assert "docker" in content and "compose" in content
        assert "core" in content and "full" in content
        assert "live-data" in content
        assert "DryRun" in content or "dry-run" in content
        assert "port" in content.lower()


def test_wrappers_preserve_quoted_paths_and_wait_for_readiness():
    powershell = _text("up.ps1")
    shell = _text("up.sh")
    assert "@composeArguments" in powershell
    assert '"${compose_args[@]}"' in shell
    assert "/api/ready" in powershell
    assert "/api/ready" in shell


def test_live_data_is_an_explicit_overlay_on_core_or_full_profile():
    powershell = _text("up.ps1")
    shell = _text("up.sh")
    assert "[switch]$LiveData" in powershell
    assert '$composeArguments += @("--profile", "live-data")' in powershell
    assert "--live-data" in shell
    assert 'compose_args+=(--profile live-data)' in shell


def test_linux_wrapper_can_publish_aisu_space_through_cloudflare_tunnel():
    shell = _text("up.sh")
    bundle = _text("bundle_start.sh")
    for content in (shell, bundle):
        assert "--cloudflare" in content
    assert "CLOUDFLARE_TUNNEL_TOKEN" in shell
    assert 'compose_args+=(--profile cloudflare)' in shell
    assert 'public_domain="aisu.space"' in shell
    assert 'CORS_ORIGINS="https://$public_domain,https://www.$public_domain"' in shell
    assert 'ALLOWED_HOSTS="$public_domain,www.$public_domain,localhost,127.0.0.1"' in shell


def test_down_is_nondestructive_by_default():
    for name in ("down.ps1", "down.sh"):
        content = _text(name)
        assert " compose" in content or '"compose"' in content
        assert " down" in content or '"down"' in content
        assert "--volumes" not in content
        assert "-v" not in content


def test_legacy_installers_offer_delegation_to_canonical_wrapper():
    assert "up.ps1" in _text("install_windows.ps1")
    assert "up.sh" in _text("install_ubuntu.sh")
