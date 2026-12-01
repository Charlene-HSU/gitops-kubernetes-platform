# web — personal website deployment contract

Status: **registered** (`applications/app-web.yaml`), public at
<https://wowkfccc.link> through the Cloudflare Tunnel in
[apps/cloudflared](../cloudflared/README.md). Not yet verified in the cluster.
The name `web` is reused for namespace, Deployment, Service, Ingress and the
`web` key in [components/hostnames](../../components/hostnames/README.md).

## Facts from the source project

Source: repository `https://github.com/Charlene-HSU/Personal-Website.git`
(renamed from `charlene-hsu.github.io` on 2026-12-01). Its `deploy.yml`
builds `dist/` into an `nginx-unprivileged` image on every push to `main` and
publishes `ghcr.io/charlene-hsu/portfolio:<short-sha>` (public package, amd64
and arm64). The deployed hostname comes from `components/hostnames`.

| Item | Observed |
| --- | --- |
| Stack | Vite 6, React 19, TanStack Router, Tailwind 4; pnpm 10, Node 22 (`.nvmrc`) |
| Build | `pnpm build`: fetch OG data, client build, SSR build, `scripts/prerender.mjs`, sitemap. Output: static files in `dist/` |
| Output shape | `<path>/index.html` per page, `/en/` and `/zh-TW/` trees, hashed `/assets/*`, `404.html`, `robots.txt`, `sitemap.xml`, `.well-known/discord` |
| Routing | No SPA fallback. Unknown paths must return `404.html` with status 404. `/` redirects to `/en/` or `/zh-TW/` in the browser |
| Base path | `BASE_PATH` env at build time; `/` for a root domain |
| Canonical origin | `site.meta.url` in the site's `site.yaml`, baked into canonical/og URLs and `sitemap.xml` at build time |
| Security headers | CSP is a `<meta>` tag (kept so the build stays host-independent) |
| Build-time network | `scripts/fetch-og.mjs` fetches link previews (falls back to cache on failure) |
| Runtime | Static files only; no server code, Secrets or storage |

## Runtime contract

| Item | Contract |
| --- | --- |
| Image | `ghcr.io/charlene-hsu/portfolio:<short-sha>@sha256:…`, pinned in `deployment.yaml` |
| Server behavior | Serve `$uri`, then `$uri/index.html`; otherwise `404.html` with status 404; never fall back to `/index.html`; serve `/.well-known/` |
| Ports | `http` 8080, non-root |
| Probes | readiness and liveness `GET /en/` |
| Resources | 2 replicas, requests 10m / 16Mi, limits 250m / 64Mi; read-only root filesystem with an `emptyDir` on `/tmp` |
| Access | Public; hostname from `hostnames.yaml` key `web` (`wowkfccc.link`); Cloudflare Tunnel → Traefik → Service `web`; TLS ends at Cloudflare |
| Storage | Stateless |
| Smoke test | `/` returns 200, `/en/about/` and `/zh-TW/about/` return 200, `/does-not-exist/` returns 404 with the bilingual page, `/.well-known/discord` returns 200 |
| Rollback | `git revert` of the image digest change |

## Releasing a new site version

Automatic: the site's `deploy.yml` `release` job commits `chore(web): deploy <short-sha>`
here after publishing the image, pinning `<short-sha>@sha256:<digest>` in
`deployment.yaml` (it authenticates with the site repository secret `GITOPS_TOKEN`, a
fine-grained token for this repository only, Contents read and write). Argo CD then
rolls it out. Roll back with `git revert` of that commit.

By hand (if the secret is missing): read the index digest of
`ghcr.io/charlene-hsu/portfolio:<short-sha>`, update the `image:` line, run the offline
checks, commit `chore(web): deploy <short-sha>` and push.
