# Private demo on a tailnet

This overlays the [shared production stack](../../src/pluginlake/deploy/stack/docker-compose.yaml) with [docker-compose.demo.yaml](docker-compose.demo.yaml) on the Scaleway VM from [deploy/infra/scaleway-demo](../infra/scaleway-demo/README.md).
Unlike a standard station, the demo uses a custom image with the ehds-demo project built in; it does not install projects into the released images at startup.
Only devices in the tailnet can reach it, and nobody needs to install a certificate or own a domain.

## How it works

The station uses the tailnet's own domain (for example `example.ts.net`) as `[node].domain`.
Each subdomain the station serves (`auth`, `api`, `console`, `dagster`, `lineage` and `prometheus`) is a [Tailscale Service](https://tailscale.com/kb/1552/tailscale-services) with that name.
Tailscale gives every Service a trusted certificate and forwards HTTPS to Traefik on the VM's loopback interface, keeping the original Host header.
Traefik serves a certificate from a CA that exists only on the VM, which oauth2-proxy trusts for its internal call to the identity provider.
The images come from `ghcr.io/plugin-healthcare`, so the VM does not build anything.
The session cookie is valid for the whole tailnet domain, so a signed-in browser also sends it to other HTTPS hosts in the tailnet; use a tailnet dedicated to the demo, without other HTTPS services, so the cookie cannot reach a host outside the demo.

## Set up the tailnet once

In the Tailscale admin console, on the Services page, define the six Services `svc:auth`, `svc:api`, `svc:console`, `svc:dagster`, `svc:lineage` and `svc:prometheus` with endpoint `tcp:443`.
Add the following to the [tailnet policy](https://tailscale.com/kb/1337/policy-syntax), and remove or narrow any allow-all rule, because grants add up.

```json
"tagOwners": {"tag:pluginlake-demo": ["autogroup:admin"]},
"grants": [
  {"src": ["autogroup:member"], "dst": ["svc:auth", "svc:api", "svc:console", "svc:dagster", "svc:lineage", "svc:prometheus"], "ip": ["tcp:443"]},
  {"src": ["<maintainer login>"], "dst": ["tag:pluginlake-demo"], "ip": ["*"]}
],
"ssh": [
  {"action": "accept", "src": ["<maintainer login>"], "dst": ["tag:pluginlake-demo"], "users": ["demo-admin"]}
],
"autoApprovers": {
  "services": {
    "svc:auth": ["tag:pluginlake-demo"], "svc:api": ["tag:pluginlake-demo"], "svc:console": ["tag:pluginlake-demo"],
    "svc:dagster": ["tag:pluginlake-demo"], "svc:lineage": ["tag:pluginlake-demo"], "svc:prometheus": ["tag:pluginlake-demo"]
  }
}
```

Invite colleagues as members on the Users page; they install the Tailscale client and log in.
Members can only reach the Services on port 443, and only the maintainer can SSH into the VM.
On the VM, join the tailnet with `sudo tailscale up --advertise-tags=tag:pluginlake-demo --ssh` from the serial console (`scw instance server console <server id> zone=<zone>`), logging in as `demo-admin` with the console password.

## Run it

Copy `.env.example` to `.env` in this folder and fill in the SSH target, the tailnet domain and `DEMO_REF`.
Every `just demo-vm` command checks out `DEMO_REF` from GitHub in `~/pluginlake` on the VM, then runs [vm.sh](vm.sh) there and logs to `~/.local/state/pluginlake-demo` on the VM.
The VM therefore only runs what is pushed, and it needs nothing besides Docker and git: `pluginlake setup` runs from the ehds-demo image.

```bash
just demo-vm-power start
just demo-vm bootstrap   # once: joins the docker group and becomes Tailscale operator, asks for the sudo password
just demo-vm serve       # once: advertises the Tailscale Services
just demo-images-copy    # copies the images over SSH, so the VM needs no registry login
DEMO_PULL=0 just demo-vm up
just demo-vm data        # once: loads the Synthea test data
```

Define the Services in the admin console before `serve`.
When a Service page still says it has no hosts, restart Tailscale on the VM with `sudo systemctl restart tailscaled` so it advertises them again.

Open `https://console.<tailnet domain>` on a tailnet device.
The first administrator signs in as `admin@zitadel.auth.<tailnet domain>` with the password in `.pluginlake/secrets/zitadel_admin_password` on the VM and changes it when asked.
Afterwards, `just demo-vm ps`, `just demo-vm logs <service>` and `just demo-vm down` help, and `just demo-vm-power stop` stops the VM.
The VM also stops every evening, and after `just demo-vm-power start` the whole stack and the Tailscale Services come back by themselves.

## Run it locally

`just demo-local` runs the same stack on your own machine at `pluginlake.localhost`, with the mkcert certificate that `just setup` also uses.
It needs no tailnet and no VM, and it uses the images from `just demo-images`, so nothing is pulled from the registry.

```bash
just demo-images
just demo-local up
just demo-local data     # once: loads the Synthea test data
```

Open `https://console.pluginlake.localhost` and sign in as `admin@zitadel.auth.pluginlake.localhost` with the password in `.pluginlake/secrets/zitadel_admin_password`.
The local demo uses the same `.pluginlake` folder and Compose project as `just up`, so stop one with `just demo-local down` or `just down` before starting the other.

## Images

`just demo-images` builds the images for `linux/amd64` and tags them `demo` and with the commit; `just demo-images push` also pushes them.
Building needs a Docker login to `dhi.io`, and pushing needs a GitHub token with `write:packages`.
These demo builds include the project-specific image in addition to the platform images; they are separate from the three official release images (`api`, `dagster-webserver`, `ui-datastation`).
New GHCR packages are private, so either make the demo packages public in their package settings and run `just demo-vm up`, or copy the images with `just demo-images-copy` and run `DEMO_PULL=0 just demo-vm up`.
Without the copy, the VM also needs `docker login dhi.io` for Postgres.
The ehds-demo image is built from a local `pluginlake-ehds-demo` checkout next to this repository, or from `DEMO_EHDS_DIR`.
When a dependency pin of that project cannot be fetched, put a wheel and an `overrides.txt` with `name @ file:///wheels/<wheel>` in `DEMO_WHEELS_DIR` to replace it.
