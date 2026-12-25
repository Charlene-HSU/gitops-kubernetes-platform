# stocks — personal stock dashboard deployment contract

Status: **live** since 2026-12-25 at <https://stock.wowkfccc.link> through the
Cloudflare Tunnel in [apps/cloudflared](../cloudflared/README.md). Only accounts on
an allowlist can sign in. The name `stocks` is reused for namespace, main Deployment,
Service, Ingress and the `stocks` key in
[components/hostnames](../../components/hostnames/README.md).

These files are generated from `deploy/gitops/` in the source project by
`deploy/apply_to_gitops.py`; only the SealedSecrets are created here. After the
source project's tests pass on its `main`, its CI applies them, requires
`scripts/validate.py` to pass and `tests/` to show no new failures, and pushes one
`chore(stocks): deploy <sha>` commit as `github-actions[bot]`. Change these files in
the source project: an edit made here is overwritten by the next deploy.

## Runtime contract

| Item | Contract |
| --- | --- |
| Image | `ghcr.io/charlene-hsu/stocks:sha-<commit>@sha256:<digest>`, linux/amd64, built and smoke-tested by the source project's CI; pinned in `kustomization.yaml` `images:` |
| Web | Deployment `stocks`, `python -m app.web`, HTTP on 8000; Service port 80 → `http`. Sign-in, API and static site. Never fetches market data |
| Updater | Deployment `stocks-updater`, `python -m app.updater`; outbound only, no port, no Secret, no access to holdings. Updates at 07:30, 16:30 and 21:00 Asia/Taipei, backtest once a week |
| Backup | CronJob `stocks-backup`, daily 03:00 Asia/Taipei |
| Sell alerts | CronJob `stocks-notify`, daily 08:30 and 17:30 Asia/Taipei; mounts holdings and market data read-only |
| User | UID/GID 10001, read-only root filesystem, no capabilities, no ServiceAccount token; writes only to the volumes and `/tmp` |
| Health | `/health/live` (process), `/health/ready` (user.db readable). Missing or old market data does not fail either; the site shows it |
| Config | ConfigMap `stocks-config` (web, sell alerts): `PUBLIC_ORIGIN=https://<hostnames key stocks>` (replacement). ConfigMap `stocks-backup`: `R2_ENDPOINT`, `R2_BUCKET` |
| Resources | Web 20m / 96Mi, limits 1 CPU / 384Mi. Updater 50m / 128Mi, limits 1 CPU / 1Gi. Backup and sell alerts 20m / 48Mi, limits 500m / 192Mi. Revisit after observing real use |
| Outbound | Web: `oauth2.googleapis.com`, `github.com`, `api.github.com`. Updater: `www.twse.com.tw`, `openapi.twse.com.tw`, `mopsov.twse.com.tw`, `www.tpex.org.tw`, `api.finmindtrade.com`, `query1.finance.yahoo.com`, `data.sec.gov`, `en.wikipedia.org`. Backup: the R2 endpoint. Sell alerts: `discord.com`. All HTTPS |
| Smoke test | `/health/ready` 200; `/` redirects to `/login`; `/api/me` 401 without a cookie; both sign-ins complete from an external network; an account outside the allowlist is refused |

## Data

| Volume | Content | If lost |
| --- | --- | --- |
| `stocks-market` (2Gi) | Downloaded prices, filings, scores | Rebuilt by the updater; about two hours until the site has data |
| `stocks-user` (100Mi) | `user.db` (holdings, watchlist, sessions), 14 local daily backups | Restore from R2; sessions are lost and everyone signs in again |
| `stocks-queue` (10Mi) | Symbols the web app asks the updater to download | Recreated when the web Pod starts |
| `stocks-notify` (10Mi) | Result of the last sell-alert check, reasons already sent | Recreated by the next check, which sends every reason that still applies again |

The updater writes `stocks-market`; the web Pod and the sell alerts mount it read-only.
Only the web Pod, the backup and the sell alerts mount `stocks-user`, the last one
read-only. The web Pod mounts `stocks-notify` read-only. Exactly one replica of each
Deployment (SQLite).

Backup: each run exports the holdings, rehearses a restore into an empty database,
keeps the file under `backups/` and uploads it to the private R2 bucket
`stocks-backups` as `daily-<1-7>.json` and `monthly-<YYYY-MM>.json`, then reads both
back. The export contains holdings, watchlist and total capital, never sessions or
Secrets. A failed backup is shown on the site.

Sell alerts: each run checks the holdings with the same code as the site and posts to one
Discord channel. The message holds stock names, symbols, the sell conditions met and the
site address; never quantities, prices or amounts. A reason is sent once per holding and
again only after it cleared and came back. The first run, and the first after a new token
or channel, posts a confirmation. Runs with nothing to say still check the token and the
channel. A failed or overdue check is shown on the site. Nothing is sent while the host
is off or offline.

Restore: sign in, open **持股**, choose **匯入** and select a downloaded backup file.
It replaces the current holdings after validating the whole file.

## Secrets (key names only)

Strict-scope SealedSecrets in namespace `stocks`. Seal them with
`python3 apps/stocks/seal-secrets.py oauth access r2 discord`.

| Secret | Keys | Use |
| --- | --- | --- |
| `stocks-oauth` | `google-client-id`, `google-client-secret`, `github-client-id`, `github-client-secret` | Google and GitHub sign-in |
| `stocks-access` | `allowed-google-emails`, `allowed-github-users` | Allowlist, comma-separated. Prefer the numeric GitHub ID: user names can be renamed and reused |
| `stocks-r2` | `access-key-id`, `secret-access-key` | R2 API token, Object Read & Write on `stocks-backups` only |
| `stocks-discord` | `bot-token`, `channel-id` | Discord bot for sell alerts, View Channel and Send Messages only. Both blank turns alerts off |

The app checks the allowlist on every request and refuses to start when it or a
sign-in setting is missing. Environment variables are read at start, so after
resealing `stocks-oauth` or `stocks-access` raise `secrets-revision` in the source
project's `deploy/gitops/apps/stocks/deployment.yaml` and push it, so the next deploy
restarts the Pod. The CronJobs read theirs on every run.

## Launch checklist

1. Cloudflare R2: private bucket `stocks-backups` and an API token with Object Read &
   Write limited to it.
2. OAuth clients with exactly these callbacks on `https://stock.wowkfccc.link`:
   `/api/auth/google/callback` and `/api/auth/github/callback`. Google: publish the
   consent screen or add the account as a test user; scopes `openid email` only.
3. Discord: a private server, a bot that only this account can add, invited with View
   Channel and Send Messages; its token and the channel ID. Skip it to run without alerts.
4. Secrets sealed; image digest applied; the GHCR package pullable by the node (public
   package or the host `registries.yaml` token).
5. `python3 scripts/validate.py`, `python3 -m unittest discover -s tests -v` and
   `python3 scripts/validate.py --render` pass; push.
6. Cloudflare dashboard: add `stock.wowkfccc.link` →
   `http://traefik.traefik.svc.cluster.local:80` to the existing tunnel `personal web`.
7. Verify the smoke test from outside the LAN. The first download takes about two
   hours; the site shows its progress after sign-in. The first backtest follows and
   takes about another two and a half hours.
8. Off-host backup before real use: add one holding, run
   `kubectl -n stocks create job --from=cronjob/stocks-backup stocks-backup-test` (asks
   for approval: it creates an object outside Git), check that the site reports the
   upload, download the file from R2 and import it once. Delete the test Job.
9. Sell alerts: do the same with `--from=cronjob/stocks-notify stocks-notify-test`; the
   confirmation arrives in the Discord channel and the **持股** page shows the check.

## Options left open

- Listing on the status page: off. To enable, add the `status.wowkfccc.link/*` label and
  annotations used by [weekscope](../weekscope/deployment.yaml) to `deployment.yaml`.
- NetworkPolicy is an open platform decision. A reviewed example is in the source
  project, `deploy/networkpolicy.yaml.example`.

## Rollback

Revert the image change in Git. `user.db` and the export format have a version-1 schema
that every released image reads. `market.db` can be deleted at any time.
