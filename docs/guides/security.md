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
| Vulnerabilities | Trivy on every pull request, on `main` and daily; `uv audit` daily | `images.yaml`, `security.yaml` |
| Runtime | Read-only root filesystem, capabilities dropped by default, `no-new-privileges`; exceptions below | Production Compose definition |
| Network | Traefik, oauth2-proxy and Zitadel protect the public application hosts. Databases and code server have no host ports | Edge routes and Compose networks |
| Secrets | Owner-readable files are mounted only where needed, not passed in Compose environment variables | `pluginlake setup`, Compose |
| Package | PyPI trusted publishing (OIDC), provenance attestations | `release.yaml` |

## Release pipeline

A release starts with a tag `v<version>` on `main` that equals `project.version` in `pyproject.toml`; the workflow refuses a tag that is not on `main` or differs from the version.
GitHub runs the workflow from the tagged commit, so someone who can create a `v*` tag could change that check in the tagged commit; a tag ruleset that lets only maintainers create `v*` tags is what makes "only from `main`" hold (see [one-time setup](../development/develop-guidelines.md#one-time-setup)).
The workflow creates a draft GitHub Release with the changelog section as notes; a maintainer publishes it.
Publishing runs these jobs, see [release process](../development/develop-guidelines.md#release-process):

1. Each image is built from the tagged commit for `linux/amd64` and pushed **by digest only** to `ghcr.io/plugin-healthcare/pluginlake/<image>` (`api`, `dagster-webserver`, `ui-datastation`).
2. Trivy scans the pushed digest; a CRITICAL vulnerability with an available fix stops the release.
3. The digest is signed with cosign, keyless: the certificate binds the signature to `release.yaml` at that tag through GitHub's OIDC token, recorded in the public Sigstore transparency log.
4. An SPDX SBOM (Syft) and a SLSA build provenance attestation are attached to the digest in the registry, also signed through Sigstore.
5. Only when every image passed, the promote job verifies each signature and tags the digest with the version. A tag that already exists must point at the same digest; the workflow never moves a tag. A re-run reuses tagged images instead of rebuilding them.
6. The digests are written into the images lock of the package, and the wheel and sdist are built, attested and published to PyPI with trusted publishing: no API token exists that could leak.

Every action in these jobs is pinned to a commit SHA, so a moved tag of an action cannot run code in the jobs that sign, attest or publish.

`pluginlake up` gets the three pluginlake image references from the installed release's lock; the third-party digests are in the packaged Compose file. The digest decides what runs, not the tag.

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

## Vulnerability scanning

- Pull requests build all three release images and fail on a CRITICAL vulnerability with a fix (Trivy, `--ignore-unfixed`).
- On `main` and daily at 05:30 UTC, the same build reports fixable HIGH and CRITICAL findings to the Security tab (code scanning), so new CVEs in unchanged images show up there.
- `uv audit` checks the locked Python dependencies daily.
- Dependabot proposes updates for Python dependencies, the action versions, the base image digests and the compose image digests.

## Runtime hardening

Services of the production stack (`src/pluginlake/deploy/stack/docker-compose.yaml`) use a shared hardening block:

```yaml
x-hardening: &hardening
  read_only: true                         # read-only root filesystem
  cap_drop: [ALL]                         # no Linux capabilities
  security_opt: ["no-new-privileges:true"] # no setuid escalation
  tmpfs:
    - /tmp
```

Application services run with the operator's UID/GID. Persistent service data is bind-mounted under `.pluginlake/`; temporary writes use tmpfs.
Traefik adds `NET_BIND_SERVICE` to listen on 80/443. cAdvisor and its allowlisted socket proxy use root for host metadata and socket access, respectively.

The images are built for this: dependencies and bytecode are installed at build time, and the DuckDB extensions (`ducklake`, `postgres`) are part of the `api` image, so nothing is downloaded at runtime.
Container logs are rotated (5 × 10 MB per container).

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

These are known gaps; they are documented here rather than hidden.

- **Authentication is at the edge.** Application roles control access to a host, not individual datasets or API operations. Do not publish backends directly. Dataspace authorization and node-to-node authentication (ADR-006, ADR-008) are separate from browser SSO.
- **Container monitoring needs host access.** cAdvisor reads cgroups, Docker image metadata and `/dev/kmsg`. Only the socket proxy mounts the Docker socket; it allows cAdvisor a small set of read-only calls. Disable both with `[monitoring] cadvisor = false` and rerun setup and `up` when not needed.
- **Some applications require secrets in the process environment.** Dagster, Marquez and the Zitadel login UI read values exported by their launchers, not from the container configuration. These values can still be visible to the same user inside that container.
- **Compose secret files are not encrypted at rest.** The station operator and host root can read them. Protect backups of the full data directory, including the non-rotatable Zitadel master key.
- **Tags in GHCR are not immutable at the registry level.** The release workflow never moves a tag, and stations run by digest, but a maintainer with write access to the packages could. Restrict package write access to the release workflow and maintainers.
- **Actions are pinned to commit SHAs**, so a moved tag (as happened with `aquasecurity/trivy-action` in March 2026) does not change what runs. A pinned commit can still contain a vulnerability or malicious code; Dependabot proposes new versions, and an update is reviewed like any other change.
- **"Only from `main`" depends on the tag ruleset.** The workflow checks that the tag is on `main`, but it runs from the tagged commit, so someone who can create `v*` tags could remove that check. Restrict `v*` tag creation to maintainers.
- **Trivy fails only on CRITICAL vulnerabilities that have a fix.** Unfixed and lower-severity findings are reported (HIGH on `main` and daily) but do not block a release.
- **Only `linux/amd64`** images are built.
- **Projects** cannot be installed in the production stack yet; it runs the core only. The dev stack (`pluginlake up --dev`) installs projects at start and is not hardened in the same way: it keeps a writable filesystem and runs some services as root (it does drop all capabilities and sets `no-new-privileges`).
- **Third-party images**, including the edge, database and monitoring services, are pinned by digest but not rebuilt, signed or scanned by our release pipeline. Trivy in CI scans the three pluginlake images.
- The **Postgres base image requires a Docker account** (`dhi.io`) on every station.
