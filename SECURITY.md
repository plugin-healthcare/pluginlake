# Security policy

## Reporting a vulnerability

Do not open a public issue for a security problem.
Report it privately through GitHub: on the repository's **Security** tab, choose **Report a vulnerability**.
We acknowledge a report within five working days and keep you informed about the fix and its release.

Please include the affected version, the steps to reproduce, and the impact you expect.

## Supported versions

pluginlake is in early development (0.x).
Security fixes are made on `main` and released as a new version; only the latest release is supported.

## Security measures

The measures, how operators can verify them, and their known limitations are described in the documentation: [docs/guides/security.md](docs/guides/security.md).
In short:

- Releases come from a `v*` tag that matches the package version. The release workflow refuses tags that are not on `main`; because it runs from the tagged commit, this relies on a tag ruleset that lets only maintainers create `v*` tags. The workflow builds the container images, scans them with Trivy, signs them with cosign (keyless) and attaches an SBOM and build provenance. Only after every check passes do the images get their version tag, and an existing tag is never moved.
- Stations run the images pinned by digest, from the images lock in the installed package. The Python package is published to PyPI with trusted publishing and provenance attestations.
- GitHub Actions are pinned to commit SHAs and run with minimal permissions. Images are scanned on same-repository pull requests, on `main` and daily. Fork PRs run Python CI without registry credentials.
- Production containers have read-only root filesystems, drop capabilities by default and set `no-new-privileges`. Traefik adds the capability to bind low ports; cAdvisor and its socket proxy need root. Only the proxy mounts the Docker socket.
- Traefik serves the API and web applications through oauth2-proxy and Zitadel on HTTPS, with a role per application. Databases and code servers have no published ports. The separate Prometheus endpoint for scrapers binds to loopback by default and must not be exposed publicly.
- `pluginlake setup` generates per-service secret files in `.pluginlake/secrets/`; protect that directory, the TLS private key and backups of the node.

Edge sign-in is not dataset-level authorization or node-to-node authentication. Do not expose development services, which lack the production edge, as a station.
