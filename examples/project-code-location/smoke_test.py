#!/usr/bin/env python3
"""Local Docker smoke test for the project-code-location base image and child wheel project.

Builds the ``project-code-location`` target from ``deploy/docker/pluginlake.Dockerfile``,
builds the minimal wheel-installed child image in ``smoke-project/``, verifies all
fail-closed startup preflight checks, and verifies that a hardened container serves the
loaded project repository and asset over Dagster gRPC while enforcing read-only vs.
private-storage boundaries.

Inspects the selected Docker context endpoint before running any Docker build/run
commands and refuses any non-local (non-``unix://``) daemon endpoint.
"""

import argparse
import json
import os
import subprocess
import sys
import time
import uuid
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SMOKE_PROJECT_DIR = Path(__file__).resolve().parent / "smoke-project"
WORKDIR_MOUNT = "/var/lib/pluginlake/project:rw,uid=65532,gid=65532,mode=0700,noexec,nosuid,nodev"
WORKDIR_MOUNT_RO = "/var/lib/pluginlake/project:ro,uid=65532,gid=65532,mode=0700,noexec,nosuid,nodev"
ARTIFACT_MOUNT = "/app/.data/dagster:rw,uid=65532,gid=65532,mode=0700,noexec,nosuid,nodev"


def _docker_env(context: str | None) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k != "DOCKER_HOST"}
    if context:
        env["DOCKER_CONTEXT"] = context
    return env


def _docker(args: list[str], *, context: str | None, check: bool = True) -> subprocess.CompletedProcess[str]:
    cmd = ["docker", *args]
    res = subprocess.run(cmd, env=_docker_env(context), text=True, capture_output=True, check=False)
    if check and res.returncode != 0:
        msg = f"Command failed (rc={res.returncode}): {' '.join(cmd)}\nstdout:\n{res.stdout}\nstderr:\n{res.stderr}"
        raise RuntimeError(msg)
    return res


def _verify_local_docker_endpoint(context: str | None) -> str:
    """Inspect the selected Docker context locally and refuse any remote endpoint."""
    inspect_args = ["context", "inspect"]
    if context:
        inspect_args.append(context)
    res = _docker(inspect_args, context=context)
    entries = json.loads(res.stdout)
    if not isinstance(entries, list) or len(entries) != 1:
        msg = f"Unexpected docker context inspect output: {res.stdout!r}"
        raise RuntimeError(msg)
    endpoint = entries[0].get("Endpoints", {}).get("docker", {}).get("Host", "")
    if not isinstance(endpoint, str) or not endpoint.startswith("unix://"):
        msg = f"Refusing non-local Docker endpoint {endpoint!r}; only local unix:// sockets are permitted."
        raise RuntimeError(msg)
    return endpoint


def _assert_fails(label: str, run_args: list[str], expected_substring: str, *, context: str | None) -> None:
    res = _docker(["run", "--rm", *run_args], context=context, check=False)
    combined = f"{res.stdout}\n{res.stderr}"
    if res.returncode == 0:
        msg = f"[{label}] expected non-zero exit, got 0. Output:\n{combined}"
        raise AssertionError(msg)
    if expected_substring.lower() not in combined.lower():
        msg = f"[{label}] expected {expected_substring!r} in output (rc={res.returncode}), got:\n{combined}"
        raise AssertionError(msg)
    print(f"PASS fail-closed: {label} (rc={res.returncode})")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run local Docker smoke for project-code-location.")
    parser.add_argument("--context", default=None, help="Explicit local Docker context to use.")
    args = parser.parse_args(argv)
    context: str | None = args.context

    endpoint = _verify_local_docker_endpoint(context)
    info = _docker(["info", "--format", "{{.Name}} {{.OSType}}/{{.Architecture}}"], context=context)
    print(f"Using verified local Docker daemon: {info.stdout.strip()} ({endpoint})")

    run_id = uuid.uuid4().hex[:12]
    base_tag = f"pluginlake-project-code-location:smoke-{run_id}"
    child_tag = f"pluginlake-smoke-project:smoke-{run_id}"
    container_name = f"pluginlake-project-runtime-smoke-{run_id}"
    container_started = False

    try:
        print("Building project-code-location base target...")
        _docker(
            [
                "build",
                "-f",
                str(REPO_ROOT / "deploy" / "docker" / "pluginlake.Dockerfile"),
                "--target",
                "project-code-location",
                "-t",
                base_tag,
                str(REPO_ROOT),
            ],
            context=context,
        )

        print("Building wheel-installed smoke-project child image...")
        _docker(
            [
                "build",
                "--build-arg",
                f"BASE_IMAGE={base_tag}",
                "-t",
                child_tag,
                str(SMOKE_PROJECT_DIR),
            ],
            context=context,
        )

        # 1. Fail closed on root user.
        _assert_fails(
            "root user rejected",
            ["--user", "0:0", "--read-only", "--tmpfs", WORKDIR_MOUNT, child_tag],
            "root",
            context=context,
        )

        # 2. Fail closed on writable root filesystem (cannot be bypassed by env).
        _assert_fails(
            "writable rootfs rejected",
            [
                "--user",
                "65532:65532",
                "-e",
                "PLUGINLAKE_PROJECT_REQUIRE_READONLY_ROOTFS=false",
                "--tmpfs",
                WORKDIR_MOUNT,
                child_tag,
            ],
            "writable filesystem",
            context=context,
        )

        # 3. Fail closed on missing private workdir.
        _assert_fails(
            "missing workdir rejected",
            ["--user", "65532:65532", "--read-only", child_tag],
            "does not exist",
            context=context,
        )

        # 4. Fail closed on read-only (unwritable) private workdir.
        _assert_fails(
            "readonly workdir rejected",
            ["--user", "65532:65532", "--read-only", "--tmpfs", WORKDIR_MOUNT_RO, child_tag],
            "not writable",
            context=context,
        )

        # 5. Fail closed on missing expected project plugin.
        _assert_fails(
            "missing expected project rejected",
            [
                "--user",
                "65532:65532",
                "--read-only",
                "-e",
                "PLUGINLAKE_PROJECT_ID=does-not-exist",
                "--tmpfs",
                WORKDIR_MOUNT,
                child_tag,
            ],
            "is not installed",
            context=context,
        )

        # 6. Fail closed on freehand command arguments.
        _assert_fails(
            "freehand command rejected",
            [
                "--user",
                "65532:65532",
                "--read-only",
                "--tmpfs",
                WORKDIR_MOUNT,
                child_tag,
                "sh",
                "-c",
                "id",
            ],
            "freehand command",
            context=context,
        )

        # 7. Positive hardened runtime + gRPC repository/asset inspection + isolation boundaries.
        _docker(
            [
                "run",
                "-d",
                "--name",
                container_name,
                "--user",
                "65532:65532",
                "--read-only",
                "--cap-drop",
                "ALL",
                "--security-opt",
                "no-new-privileges:true",
                "--tmpfs",
                "/tmp:rw,noexec,nosuid,nodev",
                "--tmpfs",
                WORKDIR_MOUNT,
                "--tmpfs",
                ARTIFACT_MOUNT,
                child_tag,
            ],
            context=context,
        )
        container_started = True

        healthy = False
        for _ in range(30):
            hc = _docker(
                ["exec", container_name, "dagster", "api", "grpc-health-check", "-p", "4000"],
                context=context,
                check=False,
            )
            if hc.returncode == 0:
                healthy = True
                break
            time.sleep(1)

        if not healthy:
            logs = _docker(["logs", container_name], context=context, check=False)
            msg = f"gRPC health check did not pass. Logs:\n{logs.stdout}\n{logs.stderr}"
            raise AssertionError(msg)
        print("PASS hardened runtime: Dagster gRPC health check succeeded")

        # Verify actual loaded repository and smoke_ping asset over gRPC.
        grpc_check = "\n".join(
            [
                "from dagster._core.remote_origin import GrpcServerCodeLocationOrigin, RemoteRepositoryOrigin",
                "from dagster._core.remote_representation.external_data import RepositorySnap",
                "from dagster._grpc.client import DagsterGrpcClient",
                "from dagster._grpc.types import ListRepositoriesResponse",
                "from dagster._serdes import deserialize_value",
                "client = DagsterGrpcClient(host='127.0.0.1', port=4000)",
                "listed = deserialize_value(client.list_repositories(), ListRepositoriesResponse)",
                "assert listed.repository_symbols, f'No repositories loaded: {listed}'",
                "repo_name = listed.repository_symbols[0].repository_name",
                "origin = RemoteRepositoryOrigin(",
                "    code_location_origin=GrpcServerCodeLocationOrigin(host='127.0.0.1', port=4000, location_name='smoke-project'),",
                "    repository_name=repo_name,",
                ")",
                "repo_snap = deserialize_value(client.external_repository(origin), RepositorySnap)",
                "asset_keys = [a.asset_key.path for a in repo_snap.asset_nodes]",
                "assert ['smoke_ping'] in asset_keys, f'Expected smoke_ping in {asset_keys}'",
                "print(f'GRPC_REPO_OK repo={repo_name} assets={asset_keys}')",
            ]
        )
        grpc_res = _docker(["exec", container_name, "python", "-c", grpc_check], context=context)
        assert "GRPC_REPO_OK" in grpc_res.stdout, grpc_res.stdout
        print(f"PASS gRPC code location: {grpc_res.stdout.strip()}")

        # Verify read-only image boundary and allowed private-storage write boundaries.
        boundary_check = "\n".join(
            [
                "import errno",
                "from pathlib import Path",
                "for blocked in (Path('/app/blocked.txt'), Path('/opt/pluginlake/project-packages/blocked.txt')):",
                "    try:",
                "        blocked.write_text('x')",
                "        raise SystemExit(f'unexpectedly wrote {blocked}')",
                "    except OSError as e:",
                "        assert e.errno in (errno.EROFS, errno.EACCES), f'{blocked}: {e}'",
                "for allowed in (Path('/var/lib/pluginlake/project/boundary-check.txt'), Path('/app/.data/dagster/boundary-check.txt')):",
                "    allowed.write_text('ok', encoding='utf-8')",
                "    assert allowed.read_text(encoding='utf-8') == 'ok'",
                "print('BOUNDARY_OK')",
            ]
        )
        res = _docker(["exec", container_name, "python", "-c", boundary_check], context=context)
        assert "BOUNDARY_OK" in res.stdout, res.stdout
        print("PASS boundaries: image paths read-only, private workdir and artifact storage writable")

    finally:
        if container_started:
            _docker(["rm", "-f", container_name], context=context, check=False)
        _docker(["rmi", "-f", child_tag, base_tag], context=context, check=False)

    print("All project-code-location smoke checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
