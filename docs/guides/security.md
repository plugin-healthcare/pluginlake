# Security

This page describes how pluginlake protects a station and its release pipeline, and where those measures stop.
To report a vulnerability, see [SECURITY.md](https://github.com/plugin-healthcare/pluginlake/blob/main/SECURITY.md).

## Summary

| Area | Measure | Enforced by |
|------|---------|-------------|
| Source of images | Our images are built, scanned, signed and attested only by the release workflow, from a tag on `main` | `release.yaml`, tag ruleset for `v*` |
| Image references | Every image a station runs is pinned by digest | Images lock, `test_compose_hardening.py` |
| Base images | `dhi.io` hardened images, pinned by digest | `test_compose_hardening.py`, Dependabot |
| CI | Actions pinned to commit SHAs (version as comment), `permissions: {}` by default | `test_workflows.py`, zizmor/actionlint locally |
| Vulnerabilities | Trivy on same-repository pull requests, on `main` and daily; `uv audit` daily | `images.yaml`, `security.yaml` |
| Runtime | Read-only root filesystem, capabilities dropped by default, `no-new-privileges`; exceptions below | Production Compose definition |
| Network | Traefik, oauth2-proxy and Zitadel protect the public application hosts. Databases and code server have no host ports | Edge routes and Compose networks |
| Secrets | Owner-readable files are mounted only where needed, not passed in Compose environment variables | `pluginlake setup`, Compose |
| Package | PyPI trusted publishing (OIDC), provenance attestations | `release.yaml` |

## Release pipeline

See the [release process](../development/develop-guidelines.md#release-process). Stations run the digests in the installed package, not whatever a registry tag points to today.

### Verify an image

Operators can check that an image comes from this pipeline before running it:

```bash
VERSION=<version from images.json>
IMAGE=ghcr.io/plugin-healthcare/pluginlake/api@sha256:<digest from images.json>
cosign verify "$IMAGE" \
  --certificate-identity "https://github.com/plugin-healthcare/pluginlake/.github/workflows/release.yaml@refs/tags/v${VERSION}" \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com
gh attestation verify "oci://$IMAGE" --repo plugin-healthcare/pluginlake                     # provenance
gh attestation verify "oci://$IMAGE" --repo plugin-healthcare/pluginlake --predicate-type https://spdx.dev/Document/v2.3   # SBOM
```

The images lock of the installed package is `pluginlake/deploy/stack/images.json`.
The wheel can be verified the same way with `gh attestation verify <wheel> --repo plugin-healthcare/pluginlake`.

### Registries

The following registries can require operator credentials; the stack also uses upstream images from registries including Docker Hub and Quay:

- `ghcr.io/plugin-healthcare/pluginlake/*`: our images. When the packages are public, no login is needed. While they are private, every node logs in with a GitHub account that can read the packages and a personal access token (classic) with only `read:packages`: `docker login ghcr.io -u <user>` with the token as password. Use a dedicated machine account per node and revoke its token when the node leaves.
- `dhi.io`: the Postgres image (and the base images at build time). Docker Hardened Images need a Docker account: `docker login dhi.io` with a read-only access token.

## Runtime hardening

cAdvisor and its socket proxy run as root to read host metadata. Only the proxy mounts the Docker socket, and it allows a limited set of read-only calls.
If you do not need container metrics, set `[monitoring] cadvisor = false`, rerun setup and restart the stack.

### Resource limits

Every DuckDB connection is limited to 2 GB of memory and 10 GB of spill space on the data volume (`DUCKLAKE_MEMORY_LIMIT`, `DUCKLAKE_MAX_TEMP_DIRECTORY_SIZE`; see [DuckLake](../reference/ducklake.md#resource-limits)).
A query over the limits fails with a clear error (HTTP 507 in the API) instead of exhausting the host, and the API container has a memory cap of 4 GB (`PLUGINLAKE_API_MEM_LIMIT`) as a backstop.
The Dagster code server has no container cap: Polars work in assets is not covered by the DuckDB limits, and a cap could kill valid runs.

### Ports

| Port | Service | Bound to |
|------|---------|----------|
| 80, 443 | Traefik, including the sign-in and protected application hosts | public |
| 9090 by default | Prometheus for a local agent | `127.0.0.1` by default; configurable via `[monitoring] publish` |
| — | Application backends, PostgreSQL, Dagster code server, Marquez API and exporters | not published directly |

Use `https://console.<domain>` to sign in. Traefik checks a Zitadel role per application via oauth2-proxy, including the API.
The separate Prometheus host binding has **no authentication** and must not be exposed publicly. See [Edge](docker.md#edge) and [Monitoring](monitoring.md).

### Secrets

`pluginlake setup` generates passwords in `.pluginlake/secrets/` (directory `0700`, files `0400`), mounted read-only at `/run/secrets/<name>`; see [secrets](docker.md#secrets).
They are not part of any container's configuration (`docker inspect`) or environment file.
pluginlake reads them through its settings; Postgres and the exporter through `*_FILE` variables.

## Limitations

- **Authentication is at the edge.** Application roles control access to a host, not individual datasets or API operations. Do not publish backends directly. Dataspace authorization and node-to-node authentication (ADR-006, ADR-008) are separate from browser SSO.
- **Some applications require secrets in the process environment.** Dagster, Marquez and the Zitadel login UI read values exported by their launchers, not from the container configuration. These values can still be visible to the same user inside that container.
- **Compose secret files are not encrypted at rest.** The station operator and host root can read them. Protect backups of the full data directory, including the non-rotatable Zitadel master key.
- **Third-party images** are pinned but not scanned or signed by pluginlake. Review upstream advisories for the edge, database and monitoring services.
