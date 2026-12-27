# NepFleet templates

[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/Serraniel/nepfleet-templates/badge)](https://scorecard.dev/viewer/?uri=github.com/Serraniel/nepfleet-templates)

The official catalogue of [NepFleet](https://github.com/Serraniel/nepfleet) templates. The format is described in the [template spec](https://github.com/Serraniel/nepfleet/blob/main/docs/spec/template.md).

- `system/`: services NepFleet itself builds on, such as ingress, logs, uptime and tunnels. All of them are opt-in.
- `apps/`: services you run.
- `images/`: images this repository builds, published as `ghcr.io/serraniel/nepfleet-<name>`.

> In CI every template is validated, every image tag is checked, swarm templates pass `docker stack config`, and every template is installed with test values through `nepfleet apply` and must become healthy (except the few `_skip_deploy` lists in `scripts/test-values.json`, each with its reason). Integrations such as TLS and SSO are not exercised end to end yet. Review templates before production use.

## Catalogue

<!-- catalogue:start -->

Legend: 🌐 ingress · 📈 monitoring · 📊 statusPage · 🏠 dashboard · 🐝 swarm · 💾 backup · 🔑 sso · 🦾 arm64

| Template | Project | Tier | Integrations |
|---|---|---|---|
| [authelia](system/authelia) | [Authelia](https://www.authelia.com) · [source](https://github.com/authelia/authelia) | system | 🌐 📈 🏠 💾 🦾 |
| [backrest](system/backrest) | [Backrest (restic)](https://github.com/garethgeorge/backrest) | system | 🌐 📈 🏠 💾 🦾 |
| [beszel](system/beszel) | [Beszel](https://beszel.dev) · [source](https://github.com/henrygd/beszel) | system | 🌐 📈 🏠 💾 🦾 |
| [beszel-agent](system/beszel-agent) | [Beszel agent](https://beszel.dev) · [source](https://github.com/henrygd/beszel) | system | 📈 🦾 |
| [binfmt](system/binfmt) | [Foreign-architecture emulation](https://github.com/tonistiigi/binfmt) | system | 🦾 |
| [caddy](system/caddy) | [Caddy ingress](https://github.com/lucaslorentz/caddy-docker-proxy) | system | 🐝 💾 🦾 |
| [dozzle](system/dozzle) | [Dozzle](https://dozzle.dev) · [source](https://github.com/amir20/dozzle) | system | 🌐 📈 🏠 🐝 🦾 |
| [fail2ban](system/fail2ban) | [fail2ban](https://github.com/fail2ban/fail2ban) · [source](https://github.com/crazy-max/docker-fail2ban) | system | 🦾 |
| [frpc](system/frpc) | [frp client (home side)](https://github.com/fatedier/frp) | system | 🦾 |
| [frps](system/frps) | [frp server (public side)](https://github.com/fatedier/frp) | system | 🌐 🦾 |
| [grafana](system/grafana) | [Grafana](https://grafana.com/oss/grafana) · [source](https://github.com/grafana/grafana) | system | 🌐 📈 🏠 💾 🦾 |
| [homepage](system/homepage) | [Homepage](https://gethomepage.dev) · [source](https://github.com/gethomepage/homepage) | system | 🌐 📈 🐝 💾 🦾 |
| [loki](system/loki) | [Loki](https://grafana.com/oss/loki/) · [source](https://github.com/grafana/loki) | system | 📈 💾 🦾 |
| [neptide](system/neptide) | [neptide image updates](https://github.com/Serraniel/neptide) | system | 🐝 🦾 |
| [pocket-id](system/pocket-id) | [Pocket ID](https://pocket-id.org) · [source](https://github.com/pocket-id/pocket-id) | system | 🌐 📈 🏠 🐝 💾 🦾 |
| [prometheus](system/prometheus) | [Prometheus](https://prometheus.io) · [source](https://github.com/prometheus/prometheus) | system | 🦾 |
| [uptime-kuma](system/uptime-kuma) | [Uptime Kuma + AutoKuma](https://github.com/louislam/uptime-kuma) | system | 🌐 📈 📊 🏠 🐝 💾 🦾 |
| [volume-backup](system/volume-backup) | [Volume backups (docker-volume-backup)](https://offen.github.io/docker-volume-backup/) · [source](https://github.com/offen/docker-volume-backup) | system | 🦾 |
| [watchtower](system/watchtower) | [Watchtower (maintained fork)](https://github.com/nicholas-fedor/watchtower) | system | 🦾 |
| [actual](apps/actual) | [Actual Budget](https://actualbudget.org) · [source](https://github.com/actualbudget/actual) | app | 🌐 📈 🏠 🐝 💾 🦾 |
| [adguard-home](apps/adguard-home) | [AdGuard Home](https://adguard.com/adguard-home) · [source](https://github.com/AdguardTeam/AdGuardHome) | app | 🌐 📈 🏠 💾 🦾 |
| [audiobookshelf](apps/audiobookshelf) | [Audiobookshelf](https://www.audiobookshelf.org) · [source](https://github.com/advplyr/audiobookshelf) | app | 🌐 📈 🏠 🐝 💾 🦾 |
| [bookstack](apps/bookstack) | [BookStack](https://www.bookstackapp.com) · [source](https://github.com/BookStackApp/BookStack) | app | 🌐 📈 🏠 🐝 💾 🦾 |
| [forgejo](apps/forgejo) | [Forgejo + Actions runner](https://forgejo.org) · [source](https://codeberg.org/forgejo/forgejo) | app | 🌐 📈 🏠 💾 🔑 🦾 |
| [garage](apps/garage) | [Garage](https://garagehq.deuxfleurs.fr) · [source](https://git.deuxfleurs.fr/Deuxfleurs/garage) | app | 🌐 📈 🐝 💾 🦾 |
| [hermes-agent](apps/hermes-agent) | [Hermes Agent](https://github.com/NousResearch/hermes-agent) | app | 💾 |
| [homeassistant](apps/homeassistant) | [Home Assistant](https://www.home-assistant.io) · [source](https://github.com/home-assistant/core) | app | 🌐 📈 🏠 💾 🦾 |
| [homebox](apps/homebox) | [Homebox](https://homebox.software) · [source](https://github.com/sysadminsmedia/homebox) | app | 🌐 📈 🏠 🐝 💾 🔑 🦾 |
| [imgproxy](apps/imgproxy) | [imgproxy](https://imgproxy.net) · [source](https://github.com/imgproxy/imgproxy) | app | 🌐 📈 🐝 🦾 |
| [immich](apps/immich) | [Immich (+ Power Tools)](https://immich.app) · [source](https://github.com/immich-app/immich) | app | 🌐 📈 🏠 🐝 💾 🦾 |
| [jellyfin](apps/jellyfin) | [Jellyfin](https://jellyfin.org) · [source](https://github.com/jellyfin/jellyfin) | app | 🌐 📈 🏠 💾 🦾 |
| [kutt](apps/kutt) | [Kutt](https://github.com/thedevs-network/kutt) | app | 🌐 📈 🏠 🐝 💾 🦾 |
| [mastodon](apps/mastodon) | [Mastodon](https://joinmastodon.org) · [source](https://github.com/mastodon/mastodon) | app | 🌐 📈 🏠 🐝 💾 🔑 🦾 |
| [matrix](apps/matrix) | [Matrix](https://matrix.org) · [source](https://github.com/element-hq/synapse) | app | 🌐 📈 🏠 🐝 💾 🔑 🦾 |
| [mealie](apps/mealie) | [Mealie](https://mealie.io) · [source](https://github.com/mealie-recipes/mealie) | app | 🌐 📈 🏠 🐝 💾 🔑 🦾 |
| [metamcp](apps/metamcp) | [MetaMCP](https://github.com/Umbrella-IT-Group/metamcp) | app | 🌐 📈 🏠 🐝 💾 🔑 |
| [metube](apps/metube) | [MeTube (yt-dlp web UI)](https://github.com/alexta69/metube) | app | 🌐 📈 🏠 🐝 🦾 |
| [n8n](apps/n8n) | [n8n](https://n8n.io) · [source](https://github.com/n8n-io/n8n) | app | 🌐 📈 🏠 🐝 💾 🦾 |
| [navidrome](apps/navidrome) | [Navidrome](https://www.navidrome.org) · [source](https://github.com/navidrome/navidrome) | app | 🌐 📈 🏠 🐝 💾 🦾 |
| [netbird](apps/netbird) | [NetBird](https://netbird.io) · [source](https://github.com/netbirdio/netbird) | app | 🌐 📈 🏠 💾 🦾 |
| [ntfy](apps/ntfy) | [ntfy](https://ntfy.sh) · [source](https://github.com/binwiederhier/ntfy) | app | 🌐 📈 🏠 🐝 💾 🦾 |
| [open-webui](apps/open-webui) | [Open WebUI (+ Ollama, LiteLLM)](https://openwebui.com) · [source](https://github.com/open-webui/open-webui) | app | 🌐 📈 🏠 🐝 💾 🔑 |
| [openbao](apps/openbao) | [OpenBao](https://openbao.org) · [source](https://github.com/openbao/openbao) | app | 🌐 📈 🏠 💾 🦾 |
| [openclaw](apps/openclaw) | [OpenClaw](https://openclaw.ai) · [source](https://github.com/openclaw/openclaw) | app | 🐝 💾 |
| [opencloud](apps/opencloud) | [OpenCloud](https://opencloud.eu) · [source](https://github.com/opencloud-eu/opencloud) | app | 🌐 📈 🏠 🐝 💾 🦾 |
| [owncast](apps/owncast) | [Owncast](https://owncast.online) · [source](https://github.com/owncast/owncast) | app | 🌐 📈 🏠 🐝 💾 🦾 |
| [pangolin](apps/pangolin) | [Pangolin](https://pangolin.net) · [source](https://github.com/fosrl/pangolin) | app | 🌐 📈 🏠 💾 🦾 |
| [paperless](apps/paperless) | [Paperless-ngx](https://docs.paperless-ngx.com) · [source](https://github.com/paperless-ngx/paperless-ngx) | app | 🌐 📈 🏠 🐝 💾 🔑 🦾 |
| [pihole](apps/pihole) | [Pi-hole](https://pi-hole.net) · [source](https://github.com/pi-hole/docker-pi-hole) | app | 🌐 📈 🏠 💾 🦾 |
| [rabbitmq](apps/rabbitmq) | [RabbitMQ](https://www.rabbitmq.com) · [source](https://github.com/rabbitmq/rabbitmq-server) | app | 🌐 📈 🏠 💾 🦾 |
| [rclone](apps/rclone) | [rclone](https://rclone.org) · [source](https://github.com/rclone/rclone) | app | 🌐 📈 🏠 🦾 |
| [registry](apps/registry) | [Container registry](https://distribution.github.io/distribution/) · [source](https://github.com/distribution/distribution) | app | 🌐 📈 🐝 💾 🦾 |
| [sendan](apps/sendan) | [Sendan](https://github.com/Serraniel/sendan) | app | 🌐 📈 🏠 💾 🦾 |
| [stirling-pdf](apps/stirling-pdf) | [Stirling-PDF](https://www.stirlingpdf.com) · [source](https://github.com/Stirling-Tools/Stirling-PDF) | app | 🌐 📈 🏠 🐝 💾 🔑 🦾 |
| [sure](apps/sure) | [Sure](https://sure.am) · [source](https://github.com/we-promise/sure) | app | 🌐 📈 🏠 🐝 💾 🔑 🦾 |
| [sweetcaptcha](apps/sweetcaptcha) | [SweetCaptcha](https://github.com/Serraniel/SweetCaptcha) | app | 🌐 📈 🐝 🦾 |
| [sweetfolio](apps/sweetfolio) | [Sweetfolio](https://github.com/Serraniel/Sweetfolio) | app | 🌐 📈 🏠 🐝 🦾 |
| [syncthing](apps/syncthing) | [Syncthing](https://syncthing.net) · [source](https://github.com/syncthing/syncthing) | app | 🌐 📈 🏠 💾 🦾 |
| [tdarr](apps/tdarr) | [Tdarr](https://home.tdarr.io) · [source](https://github.com/HaveAGitGat/Tdarr) | app | 🌐 📈 🏠 💾 🦾 |
| [tdarr-node](apps/tdarr-node) | [Tdarr node](https://home.tdarr.io) · [source](https://github.com/HaveAGitGat/Tdarr) | app | 🦾 |
| [vaultwarden](apps/vaultwarden) | [Vaultwarden](https://github.com/dani-garcia/vaultwarden) | app | 🌐 📈 🏠 🐝 💾 🔑 🦾 |
| [vpn-egress](apps/vpn-egress) | [VPN egress (gluetun)](https://github.com/qdm12/gluetun-wiki) · [source](https://github.com/qdm12/gluetun) | app | 🦾 |
| [wireguard](apps/wireguard) | [WireGuard (wg-easy)](https://wg-easy.github.io/wg-easy/) · [source](https://github.com/wg-easy/wg-easy) | app | 🌐 📈 🏠 💾 🦾 |
| [wokko](apps/wokko) | [Wokko](https://github.com/Serraniel/Wokko) | app | 🌐 📈 🏠 💾 🦾 |

<!-- catalogue:end -->

The table is generated from the templates (`scripts/catalogue.py`); CI keeps it current.

## Monitoring

Templates declare Uptime Kuma monitors as AutoKuma labels (`kuma.<id>.<type>.<setting>`), which the `uptime-kuma` system stack turns into monitors:

- **Web UI:** an `http` monitor on the app's health URL.
- **Sub-services:** databases, caches and workers get `docker` monitors. They check that the container is running and healthy through Kuma's Docker host `nepfleet-docker`, the read-only socket proxy of the `uptime-kuma` stack, so no database credentials are needed. The container is `${NEPFLEET_STACK}-<service>-1`.
- **Groups:** a stack with sub-services gets a group (`<template>-stack`) that holds all of its monitors.

## Log alerts

The `dozzle` system stack sends log lines that look like a crash to NepFleet's alerts (`POST /api/v1/alerts`): `panic`, `fatal` and out-of-memory lines from every container, except routine ones such as Postgres's failed-login and restart `FATAL`s. Errors that a runtime prints in a shape of its own need the service to say what it runs, with the label `nepfleet.log-alerts`:

- `python`: `Traceback (most recent call last)`.
- `node`: unhandled promise rejections and uncaught exceptions.
- `java`: `Exception in thread "…"`, `OutOfMemoryError` and `StackOverflowError`.

Set it on the app's own service, not on its database or cache.

## Access modes

Templates write links and app base URLs as `${NEPFLEET_URL}`, never `https://${DOMAIN}`. A stack can then also run on a LAN port of its host instead of behind Caddy (`nepfleet new <template> --access port`); `${NEPFLEET_URL}` is `http://<host>:<port>` there. Templates whose web UI works over plain HTTP declare it as `spec.web`. Apps that need HTTPS stay domain-only: Vaultwarden, Actual, OpenCloud, n8n, wg-easy and the registry need it for browser crypto, secure cookies or clients. Home Assistant uses the host's network, so it stays domain-only too.

## Automation

- **Validate** runs on every PR. It runs NepFleet's own validator and `docker compose config`, and checks that every pinned tag exists.
- **Validate** also installs templates the way a user does (`scripts/test-templates.py`): `nepfleet new` with test values from each input's type or `scripts/test-values.json`, then a health-gated `nepfleet apply`, then teardown. Pull requests install the templates they change (all of them when the test script or the workflow changes); a daily run installs every template. A template's own checks after the install go in `scripts/checks/<template>.py` (`after_deploy()`, and `after_deploy_swarm()` for Swarm), so changing them tests that template only.
- **`index.json`** is the catalogue frontends read (`nepfleet template index .`); CI fails when it is stale.
- **Image updates** runs weekly. It opens an issue when an image publishes a release beyond its template's `track`, usually a new major version.
- **Images** builds `images/*` on change and weekly to pick up base-image fixes, then checks that the image can be pulled without logging in.

## Images

Images built here are published as `ghcr.io/serraniel/nepfleet-<name>`. They are public, so hosts pull them without credentials, and they come with SBOMs and cosign signatures like every NepFleet image. `nepfleet-caddy` is Caddy with caddy-docker-proxy and the DNS-01 providers the `caddy` template offers.

GHCR creates a new package as **private** on its first push, and there is no API to change that. When you add an image under `images/`:

1. Let the **Images** workflow push it once. Its last step fails while the package is private.
2. On GitHub, open the package (profile → Packages → `nepfleet-<name>`) → **Package settings** → **Change visibility** → **Public**. This cannot be undone: GitHub does not let a public package become private again.
3. Re-run the workflow. The anonymous-pull check then passes, and so does the tag check in **Validate**.

The `org.opencontainers.image.source` label links the package to this repository, so it shows up under the repository's packages.

## Using other catalogues

Any git repository with the same layout works. Add it to `fleet.yaml` under `spec.templateSources`.

## Contributing

1. Copy a similar template and change it.
2. Run `nepfleet template validate apps/<name>` and `./scripts/compose-check.sh`.
3. Pin real tags (never `:latest`), add integration labels and set the matching `supports` flags.
4. If the change is breaking for existing installs, bump `spec.version` to the next major version and add a `migrations` entry.
5. If the template uses something only newer NepFleet releases have (a built-in, `spec.oidc`, a `generate` kind), validate asks for `spec.requires.nepfleet` and says the value. Older releases then skip that template version instead of failing on it.

License: AGPL-3.0-or-later.
