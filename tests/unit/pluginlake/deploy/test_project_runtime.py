"""Unit and contract tests for the hardened project code-location runtime."""

import logging
import re
import sys
from collections.abc import Mapping
from pathlib import Path
from types import ModuleType

import pytest
import yaml

from pluginlake.deploy.project_runtime import (
    IMMUTABLE_CODE_WORKDIR,
    PreflightError,
    PreflightProbes,
    ProjectRuntimeSettings,
    build_grpc_command,
    build_runtime_environ,
    main,
    run_preflight,
)
from pluginlake.plugins.manifest import CodeLocationSpec, ProjectManifest

REPO_ROOT = Path(__file__).resolve().parents[4]
DOCKERFILE_PATH = REPO_ROOT / "deploy" / "docker" / "pluginlake.Dockerfile"
EXAMPLE_DIR = REPO_ROOT / "examples" / "project-code-location"
EXAMPLE_COMPOSE_PATH = EXAMPLE_DIR / "docker-compose.project.yaml"
EXAMPLE_WORKSPACE_PATH = EXAMPLE_DIR / "workspace.yaml"


def _register_dummy_code_location(monkeypatch: pytest.MonkeyPatch, module_name: str = "dummy_proj_defs") -> None:
    module = ModuleType(module_name)
    module.__dict__["defs"] = object()
    monkeypatch.setitem(sys.modules, module_name, module)


def _valid_manifest(
    project_id: str = "sample-project",
    modules: tuple[str, ...] = ("dummy_proj_defs",),
    requires_core: str = ">=0.0.0",
) -> ProjectManifest:
    return ProjectManifest(
        id=project_id,
        catalog=project_id.replace("-", "_"),
        namespace=project_id.replace("-", "_"),
        config_prefix="SAMPLE_PROJECT",
        requires_core=requires_core,
        code_locations=[CodeLocationSpec(module=m) for m in modules],
    )


def _settings(
    tmp_path: Path,
    *,
    project_id: str = "sample-project",
    module: str | None = None,
    grpc_host: str = "127.0.0.1",
    grpc_port: int = 4000,
) -> ProjectRuntimeSettings:
    return ProjectRuntimeSettings(
        id=project_id,
        module=module,
        workdir=tmp_path,
        grpc_host=grpc_host,
        grpc_port=grpc_port,
    )


def _probes(
    *,
    uid: int = 65532,
    euid: int = 65532,
    readonly: bool = True,
    readonly_paths: set[Path] | None = None,
    manifests: list[ProjectManifest] | None = None,
) -> PreflightProbes:
    resolved = [_valid_manifest()] if manifests is None else manifests

    def check_ro(path: Path) -> bool:
        if readonly_paths is not None:
            return path in readonly_paths
        return readonly

    return PreflightProbes(
        get_uid=lambda: uid,
        get_euid=lambda: euid,
        is_readonly=check_ro,
        discover=lambda: resolved,
    )


def test_preflight_passes_with_valid_nonroot_readonly_workdir_and_plugin(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    _register_dummy_code_location(monkeypatch)

    found_manifest, spec, workdir = run_preflight(_settings(tmp_path), probes=_probes())

    assert found_manifest.id == "sample-project"
    assert spec == CodeLocationSpec(module="dummy_proj_defs", attribute="defs")
    assert workdir == tmp_path.resolve()


@pytest.mark.parametrize(("uid", "euid"), [(0, 0), (0, 65532), (65532, 0)])
def test_preflight_fails_closed_on_root(tmp_path: Path, uid: int, euid: int):
    with pytest.raises(PreflightError, match="root"):
        run_preflight(_settings(tmp_path), probes=_probes(uid=uid, euid=euid))


def test_preflight_fails_closed_on_writable_rootfs_and_cannot_be_bypassed_via_env(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setenv("PLUGINLAKE_PROJECT_REQUIRE_READONLY_ROOTFS", "false")
    with pytest.raises(PreflightError, match="writable filesystem"):
        run_preflight(_settings(tmp_path), probes=_probes(readonly=False))


def test_preflight_fails_closed_when_code_workdir_is_writable(tmp_path: Path):
    with pytest.raises(PreflightError, match=re.escape(str(IMMUTABLE_CODE_WORKDIR))):
        run_preflight(_settings(tmp_path), probes=_probes(readonly_paths={Path("/")}))


def test_preflight_fails_closed_when_expected_plugin_missing(tmp_path: Path):
    with pytest.raises(PreflightError, match="is not installed"):
        run_preflight(_settings(tmp_path, project_id="missing-project"), probes=_probes(manifests=[]))


def test_preflight_fails_closed_on_conformance_failure(tmp_path: Path):
    broken = _valid_manifest(modules=("nonexistent_module_xyz",))
    with pytest.raises(PreflightError, match="Conformance failed"):
        run_preflight(_settings(tmp_path), probes=_probes(manifests=[broken]))


def test_preflight_fails_closed_when_project_has_no_code_locations(tmp_path: Path):
    no_locations = _valid_manifest(modules=())
    with pytest.raises(PreflightError, match="declares no Dagster code locations"):
        run_preflight(_settings(tmp_path), probes=_probes(manifests=[no_locations]))


def test_preflight_fails_closed_on_undeclared_requested_module(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    _register_dummy_code_location(monkeypatch)
    with pytest.raises(PreflightError, match="is not declared"):
        run_preflight(_settings(tmp_path, module="evil.module"), probes=_probes())


def test_preflight_requires_explicit_module_when_multiple_code_locations(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    _register_dummy_code_location(monkeypatch, "mod_a")
    _register_dummy_code_location(monkeypatch, "mod_b")
    manifest = _valid_manifest(modules=("mod_a", "mod_b"))

    with pytest.raises(PreflightError, match="multiple code locations"):
        run_preflight(_settings(tmp_path), probes=_probes(manifests=[manifest]))

    _, spec, _ = run_preflight(_settings(tmp_path, module="mod_b"), probes=_probes(manifests=[manifest]))
    assert spec.module == "mod_b"


def test_preflight_fails_closed_on_missing_relative_symlink_or_unwritable_workdir(tmp_path: Path):
    missing = tmp_path / "does-not-exist"
    with pytest.raises(PreflightError, match="does not exist"):
        run_preflight(_settings(missing), probes=_probes())

    with pytest.raises(PreflightError, match="absolute path"):
        run_preflight(_settings(Path("relative/workdir")), probes=_probes())

    target = tmp_path / "real"
    target.mkdir()
    link = tmp_path / "link"
    link.symlink_to(target)
    with pytest.raises(PreflightError, match="symlink"):
        run_preflight(_settings(link), probes=_probes())

    readonly_dir = tmp_path / "ro"
    readonly_dir.mkdir()
    readonly_dir.chmod(0o555)
    try:
        with pytest.raises(PreflightError, match="not writable"):
            run_preflight(_settings(readonly_dir), probes=_probes())
    finally:
        readonly_dir.chmod(0o755)


def test_main_rejects_freehand_command_arguments_without_logging_raw_values(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
):
    monkeypatch.setenv("PLUGINLAKE_PROJECT_ID", "sample-project")
    executed: list[object] = []

    with caplog.at_level(logging.ERROR):
        rc = main(
            argv=["unexpected-token-secret"],
            exec_fn=lambda *args: executed.append(args),
        )

    assert rc == 2
    assert executed == []
    assert "unexpected-token-secret" not in caplog.text


def test_main_execs_fixed_grpc_command_with_immutable_working_directory(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    _register_dummy_code_location(monkeypatch)
    monkeypatch.setenv("PLUGINLAKE_PROJECT_ID", "sample-project")
    monkeypatch.setenv("PLUGINLAKE_PROJECT_WORKDIR", str(tmp_path))
    monkeypatch.setenv("PLUGINLAKE_PROJECT_GRPC_HOST", "127.0.0.1")
    monkeypatch.setenv("PLUGINLAKE_PROJECT_GRPC_PORT", "4123")
    monkeypatch.delenv("DAGSTER_HOME", raising=False)
    monkeypatch.delenv("DAGSTER_PG_USER", raising=False)

    captured: list[tuple[str, list[str], dict[str, str]]] = []

    def fake_exec(exe: str, argv: list[str], env: Mapping[str, str]) -> None:
        captured.append((exe, argv, dict(env)))

    rc = main(
        argv=[],
        environ={"PATH": "/usr/bin"},
        probes=_probes(),
        exec_fn=fake_exec,
    )

    assert rc == 0
    assert len(captured) == 1
    exe, cmd, env = captured[0]
    assert exe == sys.executable
    assert cmd == [
        sys.executable,
        "-m",
        "dagster",
        "code-server",
        "start",
        "--host",
        "127.0.0.1",
        "--port",
        "4123",
        "--module-name",
        "dummy_proj_defs",
        "--attribute",
        "defs",
        "--working-directory",
        str(IMMUTABLE_CODE_WORKDIR),
        "--location-name",
        "sample-project",
    ]
    assert str(tmp_path) not in cmd
    assert env["DAGSTER_HOME"] == str(tmp_path.resolve() / "dagster_home")
    assert Path(env["DAGSTER_HOME"]).is_dir()


def test_build_runtime_environ_fails_closed_when_pg_user_set_without_password(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.delenv("DAGSTER_PG_PASSWORD", raising=False)
    monkeypatch.setenv("DAGSTER_PG_USER", "dagster")

    with pytest.raises(PreflightError, match="DAGSTER_PG_PASSWORD"):
        build_runtime_environ(tmp_path, {"DAGSTER_PG_USER": "dagster"})


def test_build_grpc_command_uses_fixed_immutable_working_directory(tmp_path: Path):
    settings = _settings(tmp_path, grpc_host="127.0.0.1", grpc_port=4001)
    manifest = _valid_manifest()
    spec = manifest.code_locations[0]

    cmd = build_grpc_command(settings, manifest, spec, python_executable="/app/.venv/bin/python")

    assert cmd[:5] == ["/app/.venv/bin/python", "-m", "dagster", "code-server", "start"]
    wd_index = cmd.index("--working-directory")
    assert cmd[wd_index + 1] == str(IMMUTABLE_CODE_WORKDIR)
    assert cmd[wd_index + 1] != str(tmp_path)


def test_dockerfile_exposes_project_code_location_target_without_changing_default_stage():
    text = DOCKERFILE_PATH.read_text(encoding="utf-8")
    stages = re.findall(r"^FROM\s+\S+\s+AS\s+(\S+)", text, flags=re.MULTILINE)

    assert "project-code-location" in stages
    assert stages[-1] == "runtime"

    target_block = text.split("AS project-code-location", 1)[1].split("FROM runtime-base AS runtime", 1)[0]
    assert 'ENTRYPOINT ["python", "-m", "pluginlake.deploy.project_runtime"]' in target_block
    assert "CMD []" in target_block
    assert "USER 65532:65532" in target_block
    assert "PLUGINLAKE_PROJECT_REQUIRE_READONLY_ROOTFS" not in target_block


def test_registry_only_project_compose_overlay_enforces_hardening_and_core_wiring():
    compose = yaml.safe_load(EXAMPLE_COMPOSE_PATH.read_text(encoding="utf-8"))
    services = compose["services"]
    assert set(services) == {"project-code-location", "dagster-webserver", "dagster-daemon"}

    service = services["project-code-location"]
    assert "build" not in service
    assert "ports" not in service
    assert "command" not in service
    assert "@" in service["image"]
    assert "PROJECT_IMAGE_DIGEST" in service["image"]
    assert service["pull_policy"] == "always"
    assert service["read_only"] is True
    assert service["cap_drop"] == ["ALL"]
    assert "no-new-privileges:true" in service["security_opt"]
    assert "PLUGINLAKE_UID" in service["user"]
    assert "PLUGINLAKE_GID" in service["user"]

    env = service["environment"]
    assert env["DAGSTER_PG_HOST"] == "postgres"
    assert env["DAGSTER_PG_USER"] == "dagster"
    assert env["DAGSTER_PG_DB"] == "dagster"
    assert "PLUGINLAKE_PROJECT_REQUIRE_READONLY_ROOTFS" not in env
    assert service["secrets"] == ["dagster_pg_password"]
    assert service["depends_on"]["pluginlake-db-init"]["condition"] == "service_completed_successfully"
    assert service["networks"] == ["app-net", "db-net"]

    volumes = [str(v) for v in service["volumes"]]
    assert len(volumes) == 2
    assert any(v.endswith(":/var/lib/pluginlake/project") for v in volumes)
    assert any(v.endswith(":/app/.data/dagster") for v in volumes)
    assert not any(
        "docker.sock" in v or v.endswith(":/app") or "/release" in v or "PLUGINLAKE_HOME" in v for v in volumes
    )

    expected_workspace_mount = "../../examples/project-code-location/workspace.yaml:/app/config/dagster/workspace.yaml:ro"
    resolved_workspace = (REPO_ROOT / "deploy" / "compose" / "../../examples/project-code-location/workspace.yaml").resolve()
    assert resolved_workspace == EXAMPLE_WORKSPACE_PATH.resolve()
    assert resolved_workspace.is_file()

    for core_service_name in ("dagster-webserver", "dagster-daemon"):
        core_service = services[core_service_name]
        assert expected_workspace_mount in core_service["volumes"]
        assert core_service["depends_on"]["project-code-location"]["condition"] == "service_healthy"

    env_example = (EXAMPLE_DIR / ".env.example").read_text(encoding="utf-8")
    assert "PLUGINLAKE_UID=" not in env_example
    assert "PLUGINLAKE_GID=" not in env_example

    workspace = yaml.safe_load(EXAMPLE_WORKSPACE_PATH.read_text(encoding="utf-8"))
    grpc_hosts = [(entry["grpc_server"]["host"], entry["grpc_server"]["port"]) for entry in workspace["load_from"]]
    assert grpc_hosts == [("dagster-code-server", 4000), ("project-code-location", 4000)]
