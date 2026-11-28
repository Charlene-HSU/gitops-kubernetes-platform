# mcp — MCP server deployment contract

Status: **draft, not deployable.** The `*.yaml.example` files here are reviewed
drafts, not active resources: no Application is registered, the image digest is
not yet published, and no SealedSecret exists. The platform itself (K3s, Argo CD,
Sealed Secrets) is not installed yet.

The name `mcp` is reused for namespace, Deployment, Service and Application.
Its only caller, the Discord bot, will also run in K3s (decided 2026-11-28), so
this service has **no Ingress** and callers use the Service directly. LAN-only
enforcement stays open and matters only if a client outside the cluster is added.

## Facts from the source project

Source: local checkout `~/GitHub/MCP-arch` (Python 3.14, `uv`, `mcp-home`
entry point). This repository owns deployment only; the image is built from
that project's `Dockerfile`.

| Item | Observed |
| --- | --- |
| Transport | MCP streamable HTTP, stateless, path `/mcp` |
| Port | `MCP_PORT`, default `8000`; image `EXPOSE 8000` |
| Bind address | `MCP_HOST`, default `0.0.0.0` (the systemd unit forces `127.0.0.1`; the cluster must not) |
| Health | `GET /healthz` returns `{"status":"ok"}`, no auth; it does not check upstream APIs |
| Auth | Every path except `/healthz` needs `Authorization: Bearer <MCP_AUTH_TOKEN>` |
| User | Image runs as `65532:65532` |
| State | None on disk; Google access tokens are refreshed in memory |
| Optional tools | Google, GitHub and HackMD tools register only when their credentials are set |

## Runtime contract (draft)

| Item | Contract |
| --- | --- |
| Source project / owner | `MCP-arch`; image build by its owner |
| Application / namespace | `mcp` |
| Image digest / architecture | `ghcr.io/charlene-hsu/mcp-home@sha256:69407992262cf922b3c93e2f9a94fc28f9eb56a4493f5cbad5746de1d96323de` (MCP-arch `19e4c85`, workflow run #1), `linux/amd64`; pull not yet proven on the node |
| Runtime / shutdown | Single uvicorn process; on SIGTERM it waits up to 10 s for in-flight requests; 20 s grace period |
| Ports / callers / dependencies | Container port `http` 8000; Service port 80. Callers: Discord bot. Outbound HTTPS to Google APIs, `api.github.com`, `api.hackmd.io` |
| Health checks | startup (every 2 s, up to 30), readiness (10 s) and liveness (30 s), all `GET /healthz`; process-level only, so an upstream outage does not restart the Pod |
| ConfigMap settings | `MCP_HOST=0.0.0.0`, `MCP_PORT=8000`, `MCP_TIMEZONE=Asia/Taipei`, `MCP_LOG_LEVEL=INFO`, `MCP_ALLOWED_HOSTS=mcp.mcp.svc.cluster.local` |
| Secret names and keys | Secret `mcp-credentials`: `MCP_AUTH_TOKEN` (required), `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REFRESH_TOKEN` (all three or none), `GITHUB_TOKEN`, `HACKMD_TOKEN`. Delivered as `sealedsecret-mcp-credentials.yaml` |
| Resource sizing | About 80 MiB RSS idle on the host. Requests 50m / 128Mi, memory limit 256Mi, no CPU limit. Confirm after real use |
| Ingress / TLS / access | None. Callers are in the cluster; the validator rejects any `mcp` route while LAN enforcement is undecided |
| Storage / backup / restore | Stateless. The Google refresh token and other credentials must be re-sealable from the owner's offline copy |
| Sync and namespace ownership | Application `mcp`, wave `1`, automated + `selfHeal`, no `prune`; sole owner of namespace `mcp` |
| Smoke test | `/healthz` returns 200; a request without the token returns 401; an authenticated client lists tools and calls one read-only tool |
| Rollback / migration constraints | `git revert` of the image digest change; no data migration |

## Caller URL

The Discord bot in K3s uses `http://mcp.mcp.svc.cluster.local/mcp` with the
bearer header. Use this exact name: `MCP_ALLOWED_HOSTS` rejects other Host
headers such as `mcp.mcp.svc`. Until the bot moves, it keeps using the interim
host deployment at `http://127.0.0.1:8000/mcp`.

## Before turning the drafts into active files

1. Install and verify the platform, including a real SealedSecret unseal.
2. If the `mcp-home` package is private, add the `ghcr.io` pull token to the
   host `registries.yaml`.
3. Confirm the digest in `deployment.yaml.example` is still the image to deploy.
4. Seal `mcp-credentials` against the cluster certificate into
   `sealedsecret-mcp-credentials.yaml` (strict scope: name `mcp-credentials`,
   namespace `mcp`). Never commit the plaintext.
5. Rename the `.yaml.example` files to `.yaml`, move `application.yaml.example`
   to `applications/app-mcp.yaml`, then run `python3 scripts/validate.py --render`.
6. Remove the draft notice at the top of this file.

## Verification

None yet. Link dated verification records here after an authorized sync.
