# simweb — Kibo-RPC team test bench

Status: **prepared 2026-12-19, not yet registered or verified.** Public at <https://sim.wowkfccc.link> through the
Cloudflare Tunnel once synced (the tunnel route exists already).

| Item | Contract |
| --- | --- |
| Source | private repo `simweb` (from `~/Desktop/KIBO/simweb`); its `deploy.yml` pushes `ghcr.io/charlene-hsu/simweb:<short-sha>` (amd64) |
| Runtime | FastAPI + built SPA in one container, port 8000, user 65532, read-only root, `/tmp` emptyDir |
| Storage | PVC `simweb-data` (local-path, 5 Gi): SQLite `simweb.db`, uploads, results, logs |
| Replicas | 1, `Recreate` (SQLite on a ReadWriteOnce volume) |
| Secrets | SealedSecret `simweb-secrets` (`SIMWEB_USER`, `SIMWEB_PASSWORD_HASH`, `SIMWEB_SESSION_KEY`, `SIMWEB_RUNNER_TOKEN`); the private ghcr image is pulled with the host `registries.yaml` credentials (no `imagePullSecrets`, repo rule). Made by `simweb/deploy/setup-secrets.sh`; plain values are never committed |
| Health | `GET /api/me` (200 without a session) |
| Exposure | Shared team login; `/api/runner/*` needs the runner token (the runner is a systemd --user unit on the simulation laptop, outside the cluster) |
| Rollback | `git revert`; data stays on the PVC |
