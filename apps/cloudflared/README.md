# cloudflared — Cloudflare Tunnel connector

Status: **registered** (`applications/app-cloudflared.yaml`). Not yet verified
in the cluster. Publishes the personal website (`wowkfccc.link`) without opening
a router port. Decided 2026-12-01.

| Item | Contract |
| --- | --- |
| Image | `docker.io/cloudflare/cloudflared:<version>@sha256:…` (multi-arch), pinned in `deployment.yaml` |
| Tunnel type | Remotely managed: public hostnames and their origins live in the Cloudflare dashboard (Zero Trust → Networks → Tunnels) |
| Origin | Every public hostname points at `http://traefik.traefik.svc.cluster.local:80`; Traefik routes by Host header to the matching Ingress |
| Exposure scope | Only hostnames published on the tunnel are reachable from the internet. Never publish a wildcard or an MCP / management hostname |
| TLS | Ends at Cloudflare; the tunnel is encrypted from cloudflared to the edge, and the hop to Traefik stays inside the cluster. Turn on *Always Use HTTPS* for the zone |
| Secret | SealedSecret `cloudflared-tunnel`, key `token` (the tunnel token). Never commit the token itself |
| Runtime | 2 replicas, non-root `65532`, read-only root filesystem, metrics on `:2000` |
| Health | readiness and liveness `GET /ready` on the metrics port (200 once a connection to the edge is up) |
| Storage | Stateless |
| Smoke test | Tunnel shows *Healthy* in the dashboard; `curl -I https://wowkfccc.link/` returns 200 from outside the LAN |
| Rollback | `git revert`; deleting the public hostname in the dashboard takes the site offline immediately |

## Creating the tunnel and sealing its token

1. Cloudflare dashboard → Zero Trust → Networks → Tunnels → *Create a tunnel*
   → Cloudflared. The existing tunnel is named `personal web`; this connector
   runs its token, so every public hostname must be added to that tunnel. A
   hostname routed to another tunnel returns error 1033. Copy the token shown in
   the install command (the long string after `--token`). Skip the connector
   install step.
2. In the tunnel's *Published application routes* (formerly *Public Hostname*)
   tab add `wowkfccc.link`, `status.wowkfccc.link` and `ops.wowkfccc.link`, path
   empty, service `http://traefik.traefik.svc.cluster.local:80`. The dashboard creates
   the proxied DNS record. Remove any old A/CNAME record for the apex first.
3. Seal the token on a machine with cluster access (the controller must be
   running), without leaving it in shell history:

   ```sh
   read -rs TUNNEL_TOKEN
   kubectl create secret generic cloudflared-tunnel -n cloudflared \
     --from-literal=token="$TUNNEL_TOKEN" --dry-run=client -o yaml \
     | kubeseal --format yaml > apps/cloudflared/sealedsecret-cloudflared-tunnel.yaml
   unset TUNNEL_TOKEN
   ```

4. Commit only the SealedSecret file. To rotate, refresh the token in the
   dashboard and repeat step 3.
