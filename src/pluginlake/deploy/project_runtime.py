"""Hardened startup preflight and fixed gRPC launcher for project code locations.

Every project code-location image uses this module as its fixed container
``ENTRYPOINT``. Before launching ``dagster code-server start``, it fails closed
on:

- running as root (UID 0 or EUID 0);
- a writable root filesystem (checked via ``os.statvfs`` ``ST_RDONLY``);
- freehand command-line arguments (no arbitrary command execution);
- a missing or non-conformant expected project plugin (``PLUGINLAKE_PROJECT_ID``);
- an absent, non-absolute, symlinked, or unwritable private working directory.

When all checks pass, the process replaces itself with a fixed
``dagster code-server start`` invocation for the verified project code location.
"""

import os
import sys
import tempfile
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

from pydantic import Field, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict

from pluginlake.deploy.dagster_env import DagsterPostgresSettings, dagster_environ
from pluginlake.plugins.conformance import verify_all
from pluginlake.plugins.discovery import discover_manifests
from pluginlake.plugins.manifest import CodeLocationSpec, ProjectManifest
from pluginlake.utils.logger import get_logger, setup_logging

logger = get_logger(__name__)

IMMUTABLE_CODE_WORKDIR = Path("/app")
_DEFAULT_WORKDIR = Path("/var/lib/pluginlake/project")
_FORBIDDEN_WORKDIR_PREFIXES = (Path("/app"), Path("/etc"), Path("/usr"), Path("/bin"), Path("/lib"), Path("/opt"))


class PreflightError(RuntimeError):
    """Raised when a mandatory runtime safety or conformance check fails."""


class ProjectRuntimeSettings(BaseSettings):
    """Runtime settings for a hardened project code-location container."""

    model_config = SettingsConfigDict(
        env_prefix="PLUGINLAKE_PROJECT_",
        extra="ignore",
    )

    id: str = Field(min_length=1, description="Expected installed project manifest id.")
    module: str | None = Field(
        default=None,
        description="Optional declared code-location module to serve when the project exposes more than one.",
    )
    workdir: Path = Field(
        default=_DEFAULT_WORKDIR,
        description="Private writable working directory mounted exclusively for this project.",
    )
    grpc_host: str = Field(default="0.0.0.0", description="Bind host for the Dagster gRPC code server.")  # noqa: S104
    grpc_port: int = Field(default=4000, ge=1, le=65535, description="Bind port for the Dagster gRPC code server.")


def _is_path_readonly(path: Path) -> bool:
    """Return ``True`` if the filesystem backing ``path`` is mounted read-only."""
    return bool(os.statvfs(path).f_flag & os.ST_RDONLY)


def _check_non_root(
    get_uid: Callable[[], int] = os.getuid,
    get_euid: Callable[[], int] = os.geteuid,
) -> None:
    """Fail closed if the process is running as UID 0 or EUID 0."""
    uid = get_uid()
    euid = get_euid()
    if uid == 0 or euid == 0:
        msg = f"Refusing to start as root (uid={uid}, euid={euid}). Run as a non-root user."
        raise PreflightError(msg)


def _check_readonly_rootfs(
    is_readonly: Callable[[Path], bool] = _is_path_readonly,
) -> None:
    """Fail closed unless both ``/`` and the immutable code directory are mounted read-only."""
    for target in (Path("/"), IMMUTABLE_CODE_WORKDIR):
        try:
            readonly = is_readonly(target)
        except OSError as exc:
            msg = f"Unable to verify read-only filesystem for '{target}': {exc}"
            raise PreflightError(msg) from exc
        if not readonly:
            msg = f"Refusing to start on a writable filesystem at '{target}'. Start the container with read_only: true."
            raise PreflightError(msg)


def _check_private_workdir(workdir: Path) -> Path:
    """Verify the private working directory is absolute, safe, and writable."""
    if not workdir.is_absolute():
        msg = f"Project workdir must be an absolute path, got '{workdir}'."
        raise PreflightError(msg)

    if workdir == Path("/"):
        msg = "Project workdir must not be '/'."
        raise PreflightError(msg)

    if workdir.is_symlink():
        msg = f"Project workdir '{workdir}' must not be a symlink."
        raise PreflightError(msg)

    resolved = workdir.resolve()
    if resolved == Path("/") or any(resolved == p or p in resolved.parents for p in _FORBIDDEN_WORKDIR_PREFIXES):
        msg = f"Project workdir '{resolved}' overlaps a protected system or application path."
        raise PreflightError(msg)

    if not resolved.exists() or not resolved.is_dir():
        msg = f"Project workdir '{resolved}' does not exist or is not a directory."
        raise PreflightError(msg)

    try:
        with tempfile.TemporaryFile(dir=resolved, mode="w+b") as probe:
            probe.write(b"ok")
            probe.flush()
            probe.seek(0)
            if probe.read() != b"ok":
                msg = f"Project workdir '{resolved}' failed read-back verification."
                raise PreflightError(msg)
    except OSError as exc:
        msg = f"Project workdir '{resolved}' is not writable: {exc}"
        raise PreflightError(msg) from exc

    return resolved


def _select_code_location(manifest: ProjectManifest, requested_module: str | None) -> CodeLocationSpec:
    """Select and validate the Dagster code location to serve for ``manifest``."""
    if not manifest.code_locations:
        msg = f"Project '{manifest.id}' declares no Dagster code locations."
        raise PreflightError(msg)

    if requested_module is not None:
        for spec in manifest.code_locations:
            if spec.module == requested_module:
                return spec
        declared = ", ".join(spec.module for spec in manifest.code_locations)
        msg = (
            f"Requested module '{requested_module}' is not declared by project '{manifest.id}' "
            f"(declared: {declared})."
        )
        raise PreflightError(msg)

    if len(manifest.code_locations) > 1:
        declared = ", ".join(spec.module for spec in manifest.code_locations)
        msg = (
            f"Project '{manifest.id}' declares multiple code locations ({declared}); "
            "set PLUGINLAKE_PROJECT_MODULE to select one."
        )
        raise PreflightError(msg)

    return manifest.code_locations[0]


def _check_installed_project(
    project_id: str,
    requested_module: str | None,
    discover: Callable[[], list[ProjectManifest]] = discover_manifests,
) -> tuple[ProjectManifest, CodeLocationSpec]:
    """Verify the expected project is installed, conformant, and has a valid code location."""
    try:
        manifests = discover()
    except Exception as exc:
        msg = f"Failed to discover installed project plugins: {exc}"
        raise PreflightError(msg) from exc

    matching = [manifest for manifest in manifests if manifest.id == project_id]
    if not matching:
        found = ", ".join(m.id for m in manifests) or "none"
        msg = f"Expected project '{project_id}' is not installed (discovered: {found})."
        raise PreflightError(msg)

    report = verify_all(manifests)
    if not report.ok:
        raise PreflightError(report.format())

    manifest = matching[0]
    spec = _select_code_location(manifest, requested_module)
    return manifest, spec


def build_grpc_command(
    settings: ProjectRuntimeSettings,
    manifest: ProjectManifest,
    spec: CodeLocationSpec,
    *,
    python_executable: str = sys.executable,
) -> list[str]:
    """Build the fixed ``dagster code-server start`` command for a verified project.

    Always pins ``--working-directory`` to the immutable image-owned directory
    (``/app``) so the writable project mount is never placed on Python's import
    path.
    """
    return [
        python_executable,
        "-m",
        "dagster",
        "code-server",
        "start",
        "--host",
        settings.grpc_host,
        "--port",
        str(settings.grpc_port),
        "--module-name",
        spec.module,
        "--attribute",
        spec.attribute,
        "--working-directory",
        str(IMMUTABLE_CODE_WORKDIR),
        "--location-name",
        manifest.id,
    ]


def build_runtime_environ(workdir: Path, environ: Mapping[str, str]) -> dict[str, str]:
    """Build the child process environment for the Dagster code server.

    Ensures ``DAGSTER_HOME`` points inside the verified private workdir when not
    explicitly configured, and injects ``DAGSTER_PG_PASSWORD`` from the Docker
    secret when ``DAGSTER_PG_USER`` is configured.
    """
    env = dict(environ)
    if not env.get("DAGSTER_HOME"):
        dagster_home = workdir / "dagster_home"
        try:
            dagster_home.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            msg = f"Unable to prepare DAGSTER_HOME at '{dagster_home}': {exc}"
            raise PreflightError(msg) from exc
        env["DAGSTER_HOME"] = str(dagster_home)

    if env.get("DAGSTER_PG_USER"):
        try:
            pg_settings = DagsterPostgresSettings()  # type: ignore[missing-argument]
        except ValidationError as exc:
            missing = ", ".join(f"DAGSTER_PG_{'_'.join(map(str, e['loc'])).upper()}" for e in exc.errors())
            msg = f"Dagster Postgres settings incomplete: {missing}"
            raise PreflightError(msg) from exc
        env = dagster_environ(pg_settings, env)

    return env


@dataclass(frozen=True)
class PreflightProbes:
    """Injectable system probes used by :func:`run_preflight` and :func:`main`."""

    get_uid: Callable[[], int] = os.getuid
    get_euid: Callable[[], int] = os.geteuid
    is_readonly: Callable[[Path], bool] = _is_path_readonly
    discover: Callable[[], list[ProjectManifest]] = discover_manifests


def run_preflight(
    settings: ProjectRuntimeSettings,
    *,
    probes: PreflightProbes | None = None,
) -> tuple[ProjectManifest, CodeLocationSpec, Path]:
    """Run all mandatory fail-closed preflight checks before server startup."""
    active = probes or PreflightProbes()
    _check_non_root(get_uid=active.get_uid, get_euid=active.get_euid)
    _check_readonly_rootfs(is_readonly=active.is_readonly)
    workdir = _check_private_workdir(settings.workdir)
    manifest, spec = _check_installed_project(settings.id, settings.module, discover=active.discover)
    return manifest, spec, workdir


def main(
    argv: list[str] | None = None,
    *,
    environ: Mapping[str, str] | None = None,
    probes: PreflightProbes | None = None,
    exec_fn: Callable[[str, list[str], Mapping[str, str]], object] = os.execvpe,
) -> int:
    """Validate runtime boundaries and launch the fixed Dagster gRPC code server.

    Args:
        argv: CLI arguments; any non-empty argument list is rejected to prevent
            freehand command execution.
        environ: Process environment mapping (defaults to ``os.environ``).
        probes: Optional system probe overrides for testing.
        exec_fn: Injectable ``os.execvpe`` replacement for testing.

    Returns:
        Non-zero exit code on preflight failure; on success, replaces the
        current process via ``exec_fn``.
    """
    setup_logging()
    cli_args = sys.argv[1:] if argv is None else argv
    if cli_args:
        logger.error("Refusing freehand command arguments (count=%d).", len(cli_args))
        return 2

    try:
        settings = ProjectRuntimeSettings()  # type: ignore[missing-argument]
    except ValidationError as exc:
        missing = ", ".join(f"PLUGINLAKE_PROJECT_{'_'.join(map(str, e['loc'])).upper()}" for e in exc.errors())
        logger.error("Project runtime settings invalid or incomplete: %s", missing)  # noqa: TRY400
        return 1

    try:
        manifest, spec, workdir = run_preflight(settings, probes=probes)
        runtime_env = build_runtime_environ(workdir, os.environ if environ is None else environ)
    except PreflightError as exc:
        logger.error("Project runtime preflight failed: %s", exc)  # noqa: TRY400
        return 1

    command = build_grpc_command(settings, manifest, spec)
    logger.info(
        "Preflight passed for project '%s' (%s); starting gRPC server on %s:%s.",
        manifest.id,
        spec,
        settings.grpc_host,
        settings.grpc_port,
    )
    exec_fn(command[0], command, runtime_env)
    return 0


if __name__ == "__main__":
    sys.exit(main())
