# weekscope — weekly planner deployment contract

Status: **prepared**, not yet synced. Public at <https://scope.wowkfccc.link>
through the Cloudflare Tunnel in [apps/cloudflared](../cloudflared/README.md)
once the launch checklist below is complete. The name `weekscope` is reused for
namespace, Deployment, Service, Ingress and the `weekscope` key in
[components/hostnames](../../components/hostnames/README.md).

## Facts from the source project

Source: `https://github.com/Charlene-HSU/weekscope.git`. Its CI tests the frontend,
backend, Alembic migrations and both native images, then on `main` publishes
`ghcr.io/charlene-hsu/weekscope:sha-<commit>` as a linux/amd64 + linux/arm64
index. The run summary records the index digest. The node is amd64.

| Item | Observed |
| --- | --- |
| Process | One Uvicorn/FastAPI process serves the Vite SPA and `/api` on TCP 8000; unknown `/api/*` returns an API 404, other routes serve the SPA entry |
| User | UID/GID 10001; writes nothing outside `/tmp` |
| Health | `/health/live` (process), `/health/ready` (database reachable) |
| Migrations | `alembic upgrade head`, expand/contract, compatible with the previous image |
| State | PostgreSQL only (sessions, settings, estimates, encrypted Google grants); no PVC |
| Outbound | HTTPS to `accounts.google.com`, `oauth2.googleapis.com`, `www.googleapis.com`, `github.com`, `api.github.com`, and the PostgreSQL host |

## Runtime contract

| Item | Contract |
| --- | --- |
| Image | `ghcr.io/charlene-hsu/weekscope:sha-<commit>@sha256:<index digest>`, pinned in `kustomization.yaml` `images:` (tag also in `deployment.yaml` and `job-migrate.yaml`) |
| Ports | `http` 8000 on container, Service port 80 → `http`, probes on `http` |
| Order | Namespace + SealedSecrets (wave -1) → `weekscope-migrate` Job, Argo CD Sync hook (wave 0) → Deployment (wave 1) |
| Resources | 1 replica, requests 50m / 160Mi, limits 1 CPU / 512Mi; migration Job 50m / 128Mi, limits 500m / 256Mi. Revisit after observing real use |
| Config | ConfigMap `weekscope-config`: `PUBLIC_ORIGIN=https://<hostnames key weekscope>` (filled by a replacement) |
| Access | Public; Cloudflare Tunnel → Traefik → Service `weekscope`; TLS ends at Cloudflare, so the app sets `Secure` cookies from the HTTPS origin |
| Smoke test | `/` and `/settings` return the SPA, `/health/ready` 200, `/api/session` 401 without a cookie, `/api/missing` 404; both sign-in callbacks complete from an external network |

## Secrets (key names only)

Strict-scope SealedSecrets in namespace `weekscope`. Seal them with
`python3 apps/weekscope/seal-secrets.py db oauth token-keys` (hidden prompts,
kubeseal on stdin; only ciphertext is written here).

| Secret | Keys | Env var |
| --- | --- | --- |
| `weekscope-db` | `database-url` | `DATABASE_URL` (`postgresql+psycopg://…?sslmode=require`) |
| `weekscope-oauth` | `google-client-id`, `google-client-secret` | Google sign-in (OIDC) |
| | `github-client-id`, `github-client-secret` | GitHub OAuth App (sign-in only) |
| | `google-data-client-id`, `google-data-client-secret` | Google Calendar/Tasks data grant (separate project) |
| `weekscope-token-keys` | `token-encryption-keys` | `TOKEN_ENCRYPTION_KEYS`, comma-separated Fernet keys, newest first |

Back up the token encryption keys outside the database and outside this
cluster: a restored database is unreadable for Google grants without them.
After rotating any of these, change the Pod template (for example a
`kubectl.kubernetes.io/restartedAt` annotation in Git) so Pods restart.

## Launch checklist

1. Managed PostgreSQL provisioned with automated backups/PITR, an empty
   `weekscope` database and role; restore rehearsed into an isolated instance.
2. Production OAuth apps registered with these callbacks:
   `/api/auth/google/callback`, `/api/auth/github/callback`,
   `/api/connections/google/callback` on `https://scope.wowkfccc.link`.
3. Secrets sealed; the image digest from the Weekscope CI summary written into
   `kustomization.yaml`; the GHCR package pullable by the node (public package
   or the host `registries.yaml` token).
4. `python3 scripts/validate.py`, `python3 -m unittest discover -s tests -v`,
   `python3 scripts/validate.py --render` pass; commit `feat(weekscope): …` and push.
5. Cloudflare dashboard: add public hostname `scope.wowkfccc.link` →
   `http://traefik.traefik.svc.cluster.local:80` on the existing tunnel.
6. Verify: Application Synced/Healthy, Job succeeded, Pod ready, smoke test from
   outside the LAN, settings survive a Pod replacement. Record a verification note.

## Rollback

Revert the digest change in Git. Only roll back to an image compatible with the
current schema; a Git revert never reverts a migration. Database recovery uses
the provider's restore into an isolated instance, verified before switching
`weekscope-db`.
