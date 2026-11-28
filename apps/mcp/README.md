# mcp — MCP server deployment contract

Status: **draft, not deployable.** The `*.yaml.example` files here are reviewed
drafts, not active resources: no Application is registered, the image digest is
not yet published, and no SealedSecret exists. The platform itself (K3s, Argo CD,
Sealed Secrets) is not installed yet.

The name `mcp` is reused for namespace, Deployment, Service and Application.
Access is LAN-only; how that is enforced at Traefik is still an open decision
(see [AGENTS.md](../../AGENTS.md#open-decisions)), so this draft has **no
Ingress**. In-cluster callers use the Service directly.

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
| Image digest / architecture | **Pending**: registry undecided; record `<registry>/mcp-home@sha256:…` and node architecture (amd64) once pushed |
| Runtime / shutdown | Single uvicorn process; SIGTERM handled by uvicorn; 30 s grace period |
| Ports / callers / dependencies | Container port `http` 8000; Service port 80. Callers: Discord bot. Outbound HTTPS to Google APIs, `api.github.com`, `api.hackmd.io` |
| Health checks | startup, readiness and liveness all `GET /healthz` (process-level only, so an upstream outage does not restart the Pod) |
| ConfigMap settings | `MCP_HOST=0.0.0.0`, `MCP_PORT=8000`, `MCP_TIMEZONE=Asia/Taipei`, `MCP_LOG_LEVEL=INFO`; `MCP_ALLOWED_HOSTS` unset until the caller's Host header is known |
| Secret names and keys | Secret `mcp-credentials`: `MCP_AUTH_TOKEN` (required), `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REFRESH_TOKEN` (all three or none), `GITHUB_TOKEN`, `HACKMD_TOKEN`. Delivered as `sealedsecret-mcp-credentials.yaml` |
| Resource sizing | Initial guess: requests 50m / 128Mi, limits 500m / 256Mi. Measure after first run |
| Ingress / TLS / access | None yet. LAN enforcement is undecided, and the validator rejects any `mcp` route until it is decided |
| Storage / backup / restore | Stateless. The Google refresh token and other credentials must be re-sealable from the owner's offline copy |
| Sync and namespace ownership | Application `mcp`, wave `1`, automated + `selfHeal`, no `prune`; sole owner of namespace `mcp` |
| Smoke test | `/healthz` returns 200; a request without the token returns 401; an authenticated client lists tools and calls one read-only tool |
| Rollback / migration constraints | `git revert` of the image digest change; no data migration |

## Caller URL

If the Discord bot runs in the cluster: `http://mcp.mcp.svc.cluster.local/mcp`
with the bearer header. If it stays on the host, it cannot reach a ClusterIP
Service; that case needs the LAN-only route decision first.

## Before turning the drafts into active files

1. Install and verify the platform, including a real SealedSecret unseal.
2. Choose the image registry; build, push and record the digest.
3. Replace `REPLACE_IMAGE_WITH_DIGEST` in `deployment.yaml.example`.
4. Seal `mcp-credentials` against the cluster certificate into
   `sealedsecret-mcp-credentials.yaml` (strict scope: name `mcp-credentials`,
   namespace `mcp`). Never commit the plaintext.
5. Rename the `.yaml.example` files to `.yaml`, move `application.yaml.example`
   to `applications/app-mcp.yaml`, then run `python3 scripts/validate.py --render`.
6. Remove the draft notice at the top of this file.

## Verification

None yet. Link dated verification records here after an authorized sync.
