# web — personal website deployment contract

Status: **pending, not deployable.** No manifests or Application exist yet.
The name `web` is reused for namespace, Deployment, Service, Ingress and the
`web` key in [components/hostnames](../../components/hostnames/README.md).

## Facts from the source project

Source: local checkout `~/Desktop/Personal Web`, remote
`https://github.com/Charlene-HSU/charlene-hsu.github.io.git` (not publicly
readable). Currently published to GitHub Pages at
<https://charlene-hsu.github.io/> (documentation only; the deployed hostname
comes from `components/hostnames`).

| Item | Observed |
| --- | --- |
| Stack | Vite 6, React 19, TanStack Router, Tailwind 4; pnpm 10, Node 22 (`.nvmrc`) |
| Build | `pnpm build`: fetch OG data, client build, SSR build, `scripts/prerender.mjs`, sitemap. Output: static files in `dist/` |
| Output shape | `<path>/index.html` per page, `/en/` and `/zh-TW/` trees, hashed `/assets/*`, `404.html`, `robots.txt`, `sitemap.xml`, `.well-known/discord` |
| Routing | No SPA fallback. Unknown paths must return `404.html` with status 404. `/` redirects to `/en/` or `/zh-TW/` in the browser |
| Base path | `BASE_PATH` env at build time; `/` for a root domain |
| Canonical origin | `site.meta.url` in the site's `site.yaml`, baked into canonical/og URLs and `sitemap.xml` at build time |
| Security headers | CSP is a `<meta>` tag because GitHub Pages cannot set headers |
| Build-time network | `scripts/fetch-og.mjs` fetches link previews (falls back to cache on failure) |
| Runtime | Static files only; no server code, Secrets or storage |

## Proposed runtime contract

| Item | Contract |
| --- | --- |
| Image | `dist/` copied into an unprivileged static web server image; built by the site's CI and published to `ghcr.io` |
| Server behavior | Serve `$uri`, then `$uri/index.html`; otherwise `404.html` with status 404; never fall back to `/index.html`; serve `/.well-known/` |
| Ports | `http` 8080, non-root |
| Probes | readiness and liveness `GET /en/` |
| Resources | Small (static files); size after observing the image |
| Access | Public; hostname from `hostnames.yaml` key `web`; exposure method and TLS pending |
| Storage | Stateless |
| Smoke test | `/` returns 200, `/en/about/` and `/zh-TW/about/` return 200, `/does-not-exist/` returns 404 with the bilingual page, `/.well-known/discord` returns 200 |
| Rollback | `git revert` of the image digest change |

The canonical origin in `site.yaml` and the `web` hostname in
`components/hostnames/hostnames.yaml` must name the same domain. Changing the
domain therefore needs a site rebuild as well as the hostname change.
