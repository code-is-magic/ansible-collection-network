<!--
Copyright: (c) 2026, Richard Lynch
SPDX-License-Identifier: GPL-3.0-or-later
-->

# richard_lynch.network

Network service roles: BIND 9 authoritative and recursive DNS with dynamic updates, Kea DHCP with per-host reservations, DNS service registration, Pi-hole, Headscale and Tailscale, WireGuard peers, UniFi networks, DHCP options and WLANs through the controller API, a multi-VLAN probe, and the edge: Traefik, Cloudflare Tunnel and Access (mTLS, wildcard hosting), published endpoints, an frp relay and the Hetzner Cloud firewall.

## Roles

| Role | Description |
| ---- | ----------- |
| `cloudflare_access_mtls` | Cloudflare Access mTLS CA and client-certificate lifecycle |
| [`cloudflare_access_service_token`](roles/cloudflare_access_service_token/README.md) | Ensure Access service tokens in 1Password and rotate by separate request |
| `cloudflare_hosting_edge` | Wildcard tunnel route, DNS record and Access app per hosting tier |
| `config_vlan_probe` | Configure a multi-homed probe guest with one interface per VLAN, and prove each leg landed on the VLAN it was asked for, so layer-2 traffic such as Wake-on-LAN can be sent from the target's own segment. |
| `dns_service_registrar` | Reconcile a svc.* zone against the services a host runs |
| `hetzner_cloud_firewall` | Reconcile a Hetzner Cloud firewall to a declared rule set |
| `kea_reservations` | Merge and validate per-host Kea DHCP reservations |
| `service_bind9_dns` | Authoritative bind9 DNS (optionally forwarding) + record task interface |
| `service_cloudflared` | Deploy a Cloudflare Tunnel client (cloudflared) |
| `service_frp_relay` | Deploy an frps TCP relay on a public host (dashboard off or loopback-only) |
| `service_headscale` | Headscale control server + embedded DERP behind a TLS-terminating traefik |
| `service_kea_dhcp` | Deploys kea for DHCP and DDNS |
| `service_pihole` | Pi-hole ad-block/forwarding DNS |
| `service_public_endpoint` | Publish one service: internal DNS, traefik, optional Cloudflare |
| `service_tailscale` | Install Tailscale and join a node, optionally as subnet router/exit node |
| `service_traefik` | Deploy Traefik as a reverse proxy with Cloudflare DNS-01 certificates |
| `service_wireguard_peer` | Configure one end of a WireGuard site-to-site link |
| [`traefik_route_file`](roles/traefik_route_file/README.md) | Own one route file of a running Traefik, and wait until the proxy serves it |
| `unifi_network` | Create or update a network (VLAN) on the UniFi controller |
| `unifi_network_dhcp` | Reconcile per-network DHCP settings on a UniFi controller |
| `unifi_wlan` | Create or update a WLAN (SSID) on the UniFi controller |

## Install

Use ansible-core 2.19 or newer. In the estate, select the approved OpenArtifact
Galaxy v3 group as the only server. Use read-only access and keep credentials
out of the project. Run this command once the release is available there.

```sh
ansible-galaxy collection install richard_lynch.network:1.5.0
```

To pin the collection in `requirements.yml`, use

```yaml
collections:
  - name: richard_lynch.network
    version: "1.5.0"
```

To use public Ansible Galaxy instead, choose it explicitly as the only server.
Check that the version and all dependencies are available before running the
same command. Publication to Galaxy can lag behind an internal release.
Stop on a checksum mismatch.

### Recover from GitHub Releases

From the GitHub release tagged `v1.5.0`, download `richard_lynch-network-1.5.0.tar.gz`
and `SHA256SUMS` into an empty directory. Use the collection asset, never a source
archive. Compare the SHA-256 with your independently reviewed release pin.
The checksum file alone only checks the download.

For a complete offline install, put these dependency archives in the same directory.
Obtain the original packages from a trusted snapshot and verify every digest against
`ansible/collections.lock.json` from the reviewed release commit. The lock records
the versions used for testing. Other versions allowed by `galaxy.yml` may also work.
With an empty collection path, run

```sh
sha256sum --check --strict SHA256SUMS &&
ansible-galaxy collection install --offline -p ./collections \
  ./richard_lynch-network-1.5.0.tar.gz \
  ./ansible-posix-2.1.0.tar.gz \
  ./ansible-utils-6.0.0.tar.gz \
  ./community-docker-5.0.3.tar.gz \
  ./community-general-13.5.2.tar.gz \
  ./community-library_inventory_filtering_v1-1.1.5.tar.gz \
  ./richard_lynch-common-1.2.0.tar.gz &&
ansible-galaxy collection list -p ./collections
```

Check every installed name and version before using `./collections`.

## Development

```sh
make check                          # every check CI runs, in the devcontainer
make ansible-sanity ansible-test    # ansible-test on its own
make ansible-build                  # the tarball a release publishes: tracked files only, into ansible/dist
```

CI, the disclosure gate and releases are the Ansible stack of
[template-core](https://github.com/Richard-Lynch/template-core)
([docs/template/ansible.md](docs/template/ansible.md)). A release is a merged pull
request that bumps `version` in `galaxy.yml` and adds the matching
`CHANGELOG.md` section.

On a trusted checkout, `make check` uses OpenArtifact by default. The host
verifies original dependency archives against `ansible/collections.lock.json`
before the devcontainer installs them offline. Set `OPENARTIFACT_READ_VAULT` and
`OPENARTIFACT_READ_ITEM` to the approved 1Password vault and item title. Never supply registry credentials to a pull request.
CI uses a separate reader on the default branch for same-repository changes.
After changing locked versions, a writer runs `make ansible-refresh PR=123`
with the open PR number and reruns the check. See the
[shared reader instructions](docs/template/ansible.md#a-shared-private-reader).

To recover from a registry outage, put only the dependency archives listed
above in `logs/registry-github/` and run `ANSIBLE_LOCK_SOURCE=github make check`.
This verifies local files and makes no GitHub download. To verify the same
locked versions and digests from public Galaxy instead, run `ANSIBLE_LOCK_SOURCE=galaxy make check`.
Neither path is selected automatically. Return to the default with `make check`
after unsetting `ANSIBLE_LOCK_SOURCE`.

## Licence

GPL-3.0-or-later. See [LICENSE](LICENSE).
