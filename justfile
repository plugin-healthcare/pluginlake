set dotenv-load := true
set positional-arguments

# Default recipe: show available commands
default:
    @just --list

init:
    uv sync --all-groups --all-extras
    uv run pre-commit install
    mkdir -p .data

test:
    uv run pytest --cov=pluginlake

# Same checks as CI: no auto-fix, formatting checked, ty warnings fail
lint:
    uv run ruff check --no-fix .
    uv run ruff format --check .
    uv run ty check .

secure:
    uv audit --locked --preview-features audit-command

ci: lint test secure

docs port='8100': docs-openapi
    uv run zensical serve -a localhost:{{ port }}

# Build docs to site/ (for CI/deployment)
docs-build: docs-openapi
    uv run zensical build

# Export OpenAPI schema to docs/openapi.json
docs-openapi:
    uv run python scripts/export_openapi.py

# Serve the docs locally (docs only, no OpenAPI export)
serve port='8100':
    uv run zensical serve -a localhost:{{ port }}

# Lint markdown (no line-length rule: one sentence per line)
docs-lint *args='':
    uv run rumdl check docs README.md CONTRIBUTING.md AGENTS.md SECURITY.md {{ args }}

# Auto-fix markdown lint issues
docs-lint-fix:
    uv run rumdl fmt docs README.md CONTRIBUTING.md AGENTS.md SECURITY.md

pre-commit:
    uv run pre-commit run --all-files

# --- Docker ---

_compose := "docker compose -f deploy/compose/docker-compose.dev.yaml"

# Start dev environment (all services including dashboards)
dev-up *args='':
    {{ _compose }} --profile ui up --build {{ args }}

# Start dev environment without dashboards
dev-up-headless *args='':
    {{ _compose }} up --build {{ args }}

# Stop dev environment (all profiles)
dev-down *args='':
    {{ _compose }} --profile ui --profile lineage --profile monitoring down {{ args }}

_smoke-compose := 'env -i HOME="$HOME" PATH="$PATH" PLUGINLAKE_ENV_FILE=smoke.env docker compose --env-file deploy/compose/smoke.env --env-file deploy/compose/smoke.secrets.env -f deploy/compose/docker-compose.dev.yaml -f deploy/compose/docker-compose.smoke.yaml'

# Run smoke test against running stack
smoke-test:
    uv run python scripts/smoke_test.py

# Start isolated stack, run smoke test, tear down (clean volumes)
smoke-test-full:
    {{ _smoke-compose }} up -d postgres dagster pluginlake
    uv run python scripts/smoke_test.py; rc=$?; {{ _smoke-compose }} down -v; exit $rc

# Start local dev with titanic example (no Docker)
dev-local:
    uv run dg dev -f examples/titanic.py

# Production uses the packaged stack, with local builds instead of the release image lock.
home := absolute_path(env_var_or_default("PLUGINLAKE_HOME", justfile_directory() / ".pluginlake"))
_stack := justfile_directory() / "src/pluginlake/deploy/stack"
_prod_env := "PLUGINLAKE_STACK_DIR=" + quote(_stack) + " PLUGINLAKE_IMAGE_API=pluginlake/api:local PLUGINLAKE_IMAGE_DAGSTER_WEBSERVER=pluginlake/dagster-webserver:local PLUGINLAKE_IMAGE_UI_DATASTATION=pluginlake/ui-datastation:local"
_compose_prod := _prod_env + " docker compose --project-directory . --env-file " + quote(home / "compose.env") + " -f src/pluginlake/deploy/stack/docker-compose.yaml -f deploy/compose/docker-compose.build.yaml"

# Prepare the node as the host user; .localhost nodes also get an mkcert certificate.
setup *args='':
    #!/usr/bin/env bash
    set -euo pipefail
    case "$(realpath -m "{{ home }}")/" in
        "$(realpath "{{ justfile_directory() }}")/.pluginlake/") ;;
        "$(realpath "{{ justfile_directory() }}")"/*) echo "PLUGINLAKE_HOME must be .pluginlake or outside the checkout, so no image can contain its secrets" >&2; exit 1 ;;
    esac
    mkdir -p "{{ home }}"
    chmod 700 "{{ home }}"
    image="${PLUGINLAKE_SETUP_IMAGE:-}"
    if [[ -n "$image" ]]; then
        docker pull --quiet "$image" > /dev/null
    else
        image=pluginlake/api:local
        docker build --quiet -f deploy/docker/api.Dockerfile -t "$image" . > /dev/null
    fi
    domain="$(docker run --rm --user "$(id -u):$(id -g)" --network none --cap-drop ALL --read-only \
        -v "{{ justfile_directory() }}/pluginlake.toml:/pluginlake.toml:ro" "$image" \
        python -c 'import tomllib; print(tomllib.load(open("/pluginlake.toml", "rb")).get("node", {}).get("domain") or "")')"
    just _local-cert "$domain"
    docker run --rm --user "$(id -u):$(id -g)" --network none --cap-drop ALL --read-only \
        -v "{{ home }}:/pluginlake-home" -v "{{ justfile_directory() }}/pluginlake.toml:/pluginlake.toml:ro" \
        "$image" pluginlake setup --config /pluginlake.toml --home /pluginlake-home --host-home "{{ home }}" {{ args }}

# Create the mkcert certificate for a domain below .localhost; other domains are skipped.
_local-cert domain:
    #!/usr/bin/env bash
    set -euo pipefail
    [[ "{{ domain }}" == "localhost" || "{{ domain }}" == *.localhost ]] || exit 0
    command -v mkcert > /dev/null || { echo "mkcert is required for a .localhost domain: https://github.com/FiloSottile/mkcert" >&2; exit 1; }
    command -v flock > /dev/null || { echo "flock (util-linux) is required for just setup" >&2; exit 1; }
    mkdir -p "{{ home }}"
    chmod 700 "{{ home }}"
    exec 9>> "{{ home }}/.setup.lock"
    flock 9
    mkdir -p "{{ home }}/tls" "{{ home }}/ca"
    chmod 700 "{{ home }}/tls"
    if [[ ! -f "{{ home }}/tls/cert.pem" || ! -f "{{ home }}/tls/key.pem" || ! -f "{{ home }}/ca/ca.pem" || "$(cat "{{ home }}/tls/cert.domain" 2>/dev/null)" != "{{ domain }}" ]]; then
        mkcert -install
        mkcert -cert-file "{{ home }}/tls/cert.pem" -key-file "{{ home }}/tls/key.pem" "{{ domain }}" "*.{{ domain }}"
        cp "$(mkcert -CAROOT)/rootCA.pem" "{{ home }}/ca/ca.pem"
        echo "{{ domain }}" > "{{ home }}/tls/cert.domain"
    fi

# Start production environment
up *args='':
    just setup
    {{ _compose_prod }} up --build {{ args }}

# Stop the production stack
# Variables added after a node's last setup are set here, so its older compose.env can still stop the stack.
down *args='':
    CADVISOR_REPLICAS="${CADVISOR_REPLICAS:-0}" PLUGINLAKE_SECRETS_REVISION="${PLUGINLAKE_SECRETS_REVISION:-down}" PLUGINLAKE_API_MEM_LIMIT="${PLUGINLAKE_API_MEM_LIMIT:-4g}" {{ _compose_prod }} down {{ args }}

# Build the three release images locally.
images:
    docker build -f deploy/docker/api.Dockerfile -t pluginlake/api:local .
    docker build -f deploy/docker/dagster-webserver.Dockerfile -t pluginlake/dagster-webserver:local .
    docker build -f deploy/docker/ui.Dockerfile -t pluginlake/ui-datastation:local .

# --- Infrastructure (OpenTofu) ---

infra_dir := "deploy/infra"

# Install OpenTofu on Ubuntu
infra-install:
    #!/usr/bin/env bash
    set -euo pipefail
    if command -v tofu &>/dev/null; then
        echo "OpenTofu already installed: $(tofu version | head -1)"
        exit 0
    fi
    echo "Installing OpenTofu via apt..."
    sudo install -m 0755 -d /etc/apt/keyrings
    curl -fsSL https://get.opentofu.org/opentofu.gpg \
        | sudo tee /etc/apt/keyrings/opentofu.gpg >/dev/null
    curl -fsSL https://packages.opentofu.org/opentofu/tofu/gpgkey \
        | sudo gpg --dearmor -o /etc/apt/keyrings/opentofu-repo.gpg 2>/dev/null
    echo "deb [signed-by=/etc/apt/keyrings/opentofu.gpg,/etc/apt/keyrings/opentofu-repo.gpg] https://packages.opentofu.org/opentofu/tofu/any/ any main" \
        | sudo tee /etc/apt/sources.list.d/opentofu.list >/dev/null
    sudo apt-get update -qq
    sudo apt-get install -y -qq tofu
    echo "Installed: $(tofu version | head -1)"

# Initialise OpenTofu (download providers)
infra-init:
    cd {{ infra_dir }} && tofu init

# Show planned infrastructure changes
infra-plan:
    cd {{ infra_dir }} && tofu plan

# Apply infrastructure changes
infra-apply:
    cd {{ infra_dir }} && tofu apply

# Destroy all managed infrastructure (CAUTION: All resources (containers, images, blobs, etc.) will be deleted without confirmation!)
infra-destroy:
    cd {{ infra_dir }} && tofu destroy

# Validate configuration files
infra-validate:
    cd {{ infra_dir }} && tofu validate

# Show current infrastructure state
infra-show:
    cd {{ infra_dir }} && tofu show

# Format all .tf files
infra-fmt:
    cd {{ infra_dir }} && tofu fmt -recursive

# --- Scaleway demo VM (OpenTofu, state encrypted in Scaleway Object Storage) ---

demo_infra_dir := "deploy/infra/scaleway-demo"

# Run tofu for the demo VM, e.g. `just demo-tofu plan`. Reads deploy/infra/scaleway-demo/.env and the scw CLI profile
demo-tofu *args:
    #!/usr/bin/env bash
    set -euo pipefail
    cd "{{ demo_infra_dir }}"
    [[ -f .env ]] || { echo "Copy {{ demo_infra_dir }}/.env.example to .env and fill it in" >&2; exit 1; }
    set -a; source ./.env; set +a
    # The S3 backend reads AWS variables; the Scaleway API key works for Object Storage.
    export AWS_ACCESS_KEY_ID="$(scw config get access-key)"
    export AWS_SECRET_ACCESS_KEY="$(scw config get secret-key)"
    if [[ "${1:-}" == "init" ]]; then
        tofu "$@" -backend-config="bucket=${TOFU_STATE_BUCKET:?set TOFU_STATE_BUCKET in .env}"
    else
        tofu "$@"
    fi

# Build the demo images for linux/amd64 and tag them `demo` and with the commit; `just demo-images push` also pushes them. Reads deploy/demo/.env when present
demo-images mode="load":
    #!/usr/bin/env bash
    set -euo pipefail
    [[ "{{ mode }}" == load || "{{ mode }}" == push ]] || { echo "mode must be load or push" >&2; exit 1; }
    if [[ -f deploy/demo/.env ]]; then set -a; source deploy/demo/.env; set +a; fi
    reg="${DEMO_REGISTRY:-ghcr.io/plugin-healthcare}" ehds_dir="${DEMO_EHDS_DIR:-../pluginlake-ehds-demo}" wheels_dir="${DEMO_WHEELS_DIR:-.cache/demo-wheels}"
    sha="$(git rev-parse --short HEAD)$([[ -z "$(git status --porcelain -- src pyproject.toml uv.lock deploy/docker deploy/demo)" ]] || echo -dirty)"
    ehds_sha="$(git -C "$ehds_dir" rev-parse --short HEAD)"
    mkdir -p .agents/logs "$wheels_dir"; log=".agents/logs/demo-images-$(date +%Y%m%dT%H%M%S).log"
    echo "pluginlake ${sha}, ehds-demo ${ehds_sha}, log ${log}"
    build() {
        local name="$1"; shift
        echo "== ${name}" | tee -a "$log"
        docker buildx build --platform linux/amd64 --"{{ mode }}" \
            --label org.opencontainers.image.source=https://github.com/plugin-healthcare/pluginlake \
            -t "${reg}/${name}:demo" -t "${reg}/${name}:${sha}" "$@" . >>"$log" 2>&1 \
            || { echo "build of ${name} failed, see ${log}" >&2; tail -20 "$log" >&2; exit 1; }
    }
    build pluginlake -f deploy/docker/api.Dockerfile
    build pluginlake-dagster-webserver -f deploy/docker/dagster-webserver.Dockerfile
    build pluginlake-ui -f deploy/docker/ui.Dockerfile
    build pluginlake-ehds-demo -f deploy/demo/ehds-demo.Dockerfile --build-context ehds="$ehds_dir" \
        --build-context wheels="$wheels_dir" --label "org.pluginlake.ehds-demo.revision=${ehds_sha}"
    echo "done: ${reg}/*:demo and :${sha}"

# --- Demo VM operations from a workstation (reads deploy/demo/.env, reaches the VM over Tailscale) ---

_demo_env := 'set -a; source deploy/demo/.env 2>/dev/null || { echo "Copy deploy/demo/.env.example to deploy/demo/.env and fill it in" >&2; exit 1; }; set +a'

# Start, stop or show the demo VM: `just demo-vm-power start|stop|status`
demo-vm-power action="status":
    #!/usr/bin/env bash
    set -euo pipefail
    {{ _demo_env }}
    zone="${DEMO_ZONE:-fr-par-1}"
    name="${DEMO_VM_NAME:-pluginlake-demo}"
    # The name filter of scw matches partially, so select the exact name and require a single server.
    ids="$(scw instance server list name="$name" zone="$zone" -o json | jq -r --arg n "$name" '.[] | select(.name == $n) | .id')"
    [[ -n "$ids" && "$(wc -l <<< "$ids")" -eq 1 ]] || { echo "expected 1 server named $name in $zone, found: ${ids:-none}" >&2; exit 1; }
    id="$ids"
    case "{{ action }}" in
        start) scw instance server start "$id" zone="$zone" --wait > /dev/null ;;
        stop) scw instance server stop "$id" zone="$zone" --wait > /dev/null ;;
        status) ;;
        *) echo "action must be start, stop or status" >&2; exit 1 ;;
    esac
    scw instance server get "$id" zone="$zone" -o json | jq -r '"\(.name): \(.state)"'

# Copy the demo images and Postgres (dhi.io needs a login) to the VM over SSH, for use with DEMO_PULL=0
demo-images-copy:
    #!/usr/bin/env bash
    set -euo pipefail
    {{ _demo_env }}
    mkdir -p .agents/logs
    log=".agents/logs/demo-images-copy-$(date +%Y%m%dT%H%M%S).log"
    tag="${DEMO_TAG:-demo}" reg="${DEMO_REGISTRY:-ghcr.io/plugin-healthcare}" pg="$(grep -o -m1 'dhi.io/postgres:[^ "]*' src/pluginlake/deploy/stack/docker-compose.yaml)"
    # A docker-save archive of a digest alone has no RepoTags; docker load would leave it unnamed.
    pg_copy="pluginlake-demo/postgres:${pg##*@sha256:}"
    {
        docker pull --quiet --platform linux/amd64 "$pg"
        docker tag "$pg" "$pg_copy"
        docker save --platform linux/amd64 "$reg/pluginlake:$tag" "$reg/pluginlake-dagster-webserver:$tag" "$reg/pluginlake-ui:$tag" \
            "$reg/pluginlake-ehds-demo:$tag" "$pg_copy" | gzip -1 | ssh "${DEMO_SSH:?set DEMO_SSH}" 'gunzip | docker load'
        # Restore the image for this machine's own architecture.
        docker pull --quiet "$pg" > /dev/null
    } 2>&1 | tee "$log"

# Check out DEMO_REF (a pushed branch or tag) on the VM and run deploy/demo/vm.sh there, e.g. `just demo-vm up` (bootstrap, certs, serve, up, data, down, ps, logs)
demo-vm *args:
    #!/usr/bin/env bash
    set -euo pipefail
    {{ _demo_env }}
    repo="${DEMO_REPO:-https://github.com/plugin-healthcare/pluginlake.git}" ref="${DEMO_REF:?set DEMO_REF to a pushed branch or tag that contains deploy/demo}"
    # The VM only gets what is pushed, so warn when the local commit is not on the remote ref.
    git fetch --quiet origin "$ref" 2>/dev/null && [[ "$(git rev-parse HEAD)" == "$(git rev-parse FETCH_HEAD)" ]] \
        || echo "Note: the VM runs origin/$ref, which differs from your local HEAD." >&2
    ssh -t "${DEMO_SSH:?set DEMO_SSH}" "set -e
        [ -d pluginlake/.git ] || git clone --quiet $(printf %q "$repo") pluginlake
        cd pluginlake
        git fetch --quiet origin $(printf %q "$ref")
        git checkout --quiet --detach FETCH_HEAD
        echo \"pluginlake $(printf %q "$ref") at \$(git rev-parse --short HEAD)\"
        DEMO_DOMAIN=$(printf %q "${DEMO_DOMAIN:?set DEMO_DOMAIN}") DEMO_REGISTRY=$(printf %q "${DEMO_REGISTRY:-ghcr.io/plugin-healthcare}") DEMO_TAG=$(printf %q "${DEMO_TAG:-demo}") DEMO_PULL=$(printf %q "${DEMO_PULL:-1}") DEMO_FHIR_PATIENTS=$(printf %q "${DEMO_FHIR_PATIENTS:-1000}") deploy/demo/vm.sh $(printf '%q ' "$@")"

# Run the demo on this machine at pluginlake.localhost with the images from `just demo-images`: `just demo-local up|data|down|ps|logs`
demo-local *args:
    #!/usr/bin/env bash
    set -euo pipefail
    case "${1:-}" in up|data|down|ps|logs) ;; *) echo "usage: just demo-local up|data|down|ps|logs [service]" >&2; exit 1 ;; esac
    if [[ -f deploy/demo/.env ]]; then set -a; source deploy/demo/.env; set +a; fi
    [[ "$1" != up ]] || just _local-cert pluginlake.localhost
    PLUGINLAKE_HOME="{{ home }}" DEMO_DOMAIN=pluginlake.localhost DEMO_PULL=0 deploy/demo/vm.sh "$@"
