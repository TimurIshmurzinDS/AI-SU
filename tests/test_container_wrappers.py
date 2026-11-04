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


def test_launchers_preserve_explicit_registration_setting():
    shell = _text("up.sh")
    ubuntu = _text("install_ubuntu.sh")
    windows = _text("install_windows.ps1")
    assert 'export REGISTRATION_ENABLED="false"' not in shell
    assert 'set_env_if_empty "$env_path" REGISTRATION_ENABLED true' in ubuntu
    assert 'Set-EnvValueIfEmpty $envPath "REGISTRATION_ENABLED" "true"' in windows


def test_local_compose_override_is_used_by_app_and_admin_provisioning():
    shell = _text("up.sh")
    deployer = _text("bundle_deploy_linux.sh")
    assert 'compose.local.yml' in shell
    assert 'compose.local.yml' in deployer
    override = (ROOT / "compose.local.yml").read_text(encoding="utf-8")
    assert "--edge-ip-version" in override and "--protocol, http2" in override
    assert "graphdb.health.minimal.free.storage.warn=5" in override
    assert "${SNAPSHOT_ROOT}/gis/qgis-data" in override


def test_private_bundle_deployer_has_one_command_local_demo_and_gpu_bootstrap():
    deployer = _text("bundle_deploy_linux.sh")
    starter = _text("bundle_start.sh")

    assert "--local-demo" in deployer
    assert 'export AI_SU_PORT="8000"' in deployer
    assert 'export FRONTEND_URL="http://localhost:8000"' in deployer
    assert 'export CORS_ORIGINS="http://localhost:8000"' in deployer
    assert 'export SESSION_COOKIE_SECURE="false"' in deployer
    assert "https://nvidia.github.io/libnvidia-container/gpgkey" in deployer
    assert "nvidia-container-toolkit.list" in deployer
    assert "apt-get install -y --no-install-recommends nvidia-container-toolkit" in deployer
    assert "nvidia-ctk runtime configure --runtime=docker" in deployer
    assert "NVIDIA driver is unavailable" in deployer
    assert "NVIDIA GPU / Container Toolkit is required for aisu-local" in starter
    assert "Install or repair NVIDIA Container Toolkit" in starter
    assert deployer.index('python3 "$bundle_root/verify.py"') < deployer.rindex(
        "\nensure_nvidia_container_runtime\n"
    )


def test_up_shell_prefers_explicit_runtime_port_over_env_file_for_readiness():
    shell = _text("up.sh")

    assert "runtime_value()" in shell
    assert 'value="$(runtime_value "$name")"' in shell
    assert 'app_port="$(runtime_value AI_SU_PORT)"' in shell
