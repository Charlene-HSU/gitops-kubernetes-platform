# status — cluster status page deployment contract

Status: **registered** (`applications/app-status.yaml`). Not yet verified in the
cluster. Public at <https://status.wowkfccc.link>; the internal dashboard is at
<https://ops.wowkfccc.link> behind Cloudflare Access. Both hosts go through the
Cloudflare Tunnel in [apps/cloudflared](../cloudflared/README.md). Hostnames come
from the `status` and `status-ops` keys in
[components/hostnames](../../components/hostnames/README.md).

## Facts from the source project

Source: repository `https://github.com/Charlene-HSU/Status-Web.git`. Its
`verify-and-release.yml` builds three images on every push to `main` and publishes
them as `ghcr.io/charlene-hsu/status-{backend,public,internal}:<full-sha>` (private
packages, amd64 and arm64), pulled with the host `registries.yaml` token.

| Image | Contents |
| --- | --- |
| `status-backend` | One Go binary (distroless, non-root `65532`); `--role` selects `collector`, `public-api` or `internal-api` |
| `status-public` | Public status page, prerendered Vite build in `nginx-unprivileged` on `8080`; `/api/` returns 404 there |
| `status-internal` | Internal dashboard SPA in `nginx-unprivileged` on `8080`; `no-store`, `noindex` |

## Runtime contract

| Item | Contract |
| --- | --- |
| Workloads | `status-collector` (1 replica, `Recreate`), `status-public-api` (`:8081`), `status-internal-api` (`:8082`), `status` (public web) and `status-ops` (internal web), each with its own Service on port 80 |
| Routes | Ingress `status`: `/api/` → `status-public-api`, `/` → `status`. Ingress `status-ops`: `/api/` → `status-internal-api`, `/` → `status-ops` |
| Kubernetes access | Only `status-collector` has a token: ClusterRole `status-collector` reads nodes, pods, events, deployments, statefulsets, daemonsets and `metrics.k8s.io` nodes. Every other Pod uses ServiceAccount `status-api`, with no bindings and no mounted token |
| Configuration | `services.yaml` (logical services, their workloads and HTTP/TCP checks) through `configMapGenerator` as `status-services`, mounted at `/config` |
| Secret | SealedSecret `status-access` (sealed 2026-12-03; see below) with keys `team-domain`, `aud` and `allowed-emails`, read by `status-internal-api` only |
| Health | `public-api`: `GET /healthz`. `internal-api`: TCP only, because every HTTP request needs an Access JWT. Web servers: `GET /`. The collector has no endpoint |
| Resources | APIs 10m / 32Mi requests, 500m / 128Mi limits; collector 20m / 64Mi, 500m / 256Mi; web servers as `apps/web`. Read-only root filesystems |
| Storage | PVC `status-data` (`local-path`, 1Gi, ReadWriteOnce) holds one SQLite file shared by the collector and both APIs; all of them run on the single node |
| Smoke test | `https://status.wowkfccc.link/` returns 200 and `/api/v1/summary` returns JSON (not `awaiting_collector`) once the collector has run. `https://ops.wowkfccc.link/` redirects to the Access login; after login the overview loads and the live stream connects |
| Rollback | `git revert` of the image change. A revert does not roll back the SQLite file; check the Status-Web history for schema changes first |

## Data and backups

The SQLite file is **disposable for now** (owner decision, 2026-12-03), an
exception to the rule that persistent services need a tested off-host backup
first. Losing the PVC loses uptime history and incidents; the collector starts
again from empty. Add a backup and a restore drill before relying on the history.
Because prune is disabled, removing the PVC from Git never deletes it; deleting it
is an approved manual step.

## Sealing `status-access`

Without this Secret `status-internal-api` stays in `CreateContainerConfigError`. Repeat these steps to rotate any of the three values; the Pod picks up new values only after a restart, so change the Pod template in the same commit.

1. In the Cloudflare dashboard, create a self-hosted Access application for
   `ops.wowkfccc.link` with a policy that allows only the owner's email. Copy its
   *Application Audience (AUD) tag*. The team domain is
   `<team>.cloudflareaccess.com`.
2. On a machine with cluster access, without leaving values in shell history:

   ```sh
   read -rs TEAM_DOMAIN; read -rs AUD; read -rs EMAILS
   kubectl create secret generic status-access -n status \
     --from-literal=team-domain="$TEAM_DOMAIN" --from-literal=aud="$AUD" \
     --from-literal=allowed-emails="$EMAILS" --dry-run=client -o yaml \
     | kubeseal --format yaml > apps/status/sealedsecret-status-access.yaml
   unset TEAM_DOMAIN AUD EMAILS
   ```

3. Add `sealedsecret-status-access.yaml` to `resources` in `kustomization.yaml`,
   right after `namespace.yaml`, and commit only that file and the kustomization.

## Releasing a new version

Automatic once the Status-Web repository has the `GITOPS_TOKEN` secret: its
`gitops` job runs `kustomize edit set image` in this directory for each image and
commits `chore(status): deploy <short-sha>`. Until then, update the `images:`
entries in `kustomization.yaml` by hand from the CI `pin-*` artifacts. Only
`status-backend` is digest-pinned in the first version; the web images use the
full commit SHA tag until the first automatic release adds their digests.
