# Hostnames component

All Ingress hostnames live in [hostnames.yaml](hostnames.yaml). Services never
write a real hostname in their own `ingress.yaml`.

| Key | Service | Exposure |
| --- | --- | --- |
| `web` | personal website (`apps/web/`) | public; Cloudflare Tunnel (`apps/cloudflared/`) |
| `status` | public status page (`apps/status/`) | public; Cloudflare Tunnel |
| `status-ops` | internal status dashboard (`apps/status/`) | Cloudflare Access in front; Cloudflare Tunnel |
| `weekscope` | Weekscope planner (`apps/weekscope/`) | public; Cloudflare Tunnel |
| `stocks` | personal stock dashboard (`apps/stocks/`) | public, allowlisted sign-in; Cloudflare Tunnel |
| `mcp` | MCP server (`apps/mcp/`) | LAN only; enforcement pending |

A service owns the key equal to its name and any `<name>-<suffix>` keys, so one
Application can serve several hosts (`status` serves `status` and `status-ops`).
`scripts/validate.py` rejects a route to a host owned by another service.

## Adding a service hostname

1. Add `<name>: <hostname>` under `data` in `hostnames.yaml`. For a second host
   of the same service, use the key `<name>-<suffix>` and name its Ingress the same.
2. Add a replacement in `kustomization.yaml` whose source is `data.<name>` and
   whose target is the Ingress named `<name>`, field `spec.rules.0.host`.
3. In the service, name the Ingress exactly `<name>`, give it exactly one rule
   with `host: hostname.set-by-components-hostnames.invalid`, and add
   `../../components/hostnames` under `components:` in its kustomization.

Keep a hostname as `*.invalid` until its domain is chosen. `scripts/validate.py
--render` refuses to render a registered Application whose route still uses an
`.invalid` name or a host missing from `hostnames.yaml`.

When TLS is adopted, add `spec.tls.0.hosts.0` to the same replacement targets
in the same change that adds the `tls` block to the Ingress; a replacement into
a missing field fails the render.

`scripts/validate.py` enforces the placeholder before rendering and the real
hostnames after rendering. `tests/test_repository.py` checks the component
wiring (one key, one replacement, exact DNS names).
