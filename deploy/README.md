# Deployment

This folder holds two kinds of deployment files.
The platform part is maintained together with pluginlake and is what every node runs.
The reference deployments are examples of how one organisation runs pluginlake on its own infrastructure, and they are not part of the core platform.

## Platform

These files define a pluginlake node and change together with the code.

- The [packaged stack](../src/pluginlake/deploy/stack/) contains the single production `docker-compose.yaml`, the image lock and the bundled `traefik/`, `monitoring/` and `marquez/` configuration.
- [compose](compose/) contains the checkout's `docker-compose.build.yaml` override, the separate `docker-compose.dev.yaml` and the smoke-test override `docker-compose.smoke.yaml`.
- [docker](docker/) contains the Dockerfiles of the pluginlake images.

With a released package, run `pluginlake setup` before `pluginlake up`: setup generates `.pluginlake/compose.env` and secrets, and `up` uses digest-locked images. Stop with `pluginlake down`.
From a checkout `just up` runs `just setup` (including mkcert for a local domain) and adds the build override; `just down` uses the same stack. Use `pluginlake up --dev` for config-selected dev profiles.
See [Deploying a station](../docs/guides/deploying-a-station.md) for production TLS and sign-in.

## Reference deployments

These deployments run the platform somewhere specific.
They depend on a provider, a network setup or a demo project, and they are maintained on a best-effort basis.

- [infra](infra/) creates an Azure container registry and storage account with OpenTofu.
- [infra/scaleway-demo](infra/scaleway-demo/README.md) creates the Scaleway VM for the private demo, with its OpenTofu state encrypted in Object Storage.
- [demo](demo/README.md) runs the platform with the ehds-demo project on that VM, reachable only through a Tailscale tailnet.

A reference deployment uses the platform files as they are and adds its own files next to them, such as a compose override, so the platform stays free of provider-specific choices.
