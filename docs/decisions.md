# Decisions required before activation

The authoritative open list is [AGENTS.md](../AGENTS.md#open-decisions).
This document explains the remaining choices without selecting them. Record each actual
choice in AGENTS.md and the affected runbook/manifest in the same change.

| Area | Options and trade-offs | Blocks |
| --- | --- | --- |
| Argo CD self-management | Manual versioned bootstrap keeps controller recovery independent of itself; a child Application provides Git reconciliation but requires careful controller upgrade/rollback ownership | Final installation source and upgrade runbook |
| Website exposure and TLS | Every option needs DNS, TLS and an approved host firewall/router review before anything is reachable from the internet. Router port forward + cert-manager (HTTP-01 or DNS-01) exposes the home IP and makes every Traefik route reachable unless scoped; Cloudflare Tunnel needs no open port and keeps everything else unreachable from outside; Tailscale Funnel limits the domain to `*.ts.net` | Public `web` route, certificates |
| MCP LAN-only enforcement | Only needed if a client outside the cluster must reach MCP. Cloudflare Tunnel that routes only the website makes it implicit; otherwise a Traefik `IPAllowList` middleware (requires `externalTrafficPolicy: Local` to see client IPs) or a LAN-only entrypoint | A future MCP Ingress |
| Registry pull-through cache | Running pods and restarts use the node's image cache, so a registry outage mainly blocks new pulls. The kubelet garbage-collects unused images under disk pressure, so a rollback to a previous digest can also need a pull; keep disk headroom, and a host-level pull-through cache can cover outages at the cost of running it | Outage resilience only |
| CI | Hosted CI reduces host maintenance; self-hosted CI needs runner security/availability. Start from the local validation command, then decide triggers and required checks | Pipeline file and enforcement |
| Trivy | Build-time, scheduled and release-time scans cover different exposure windows; gating needs severity thresholds and expiring exceptions. Scan/deploy the same digest | Scan automation and release gates |
| Monitoring | Upstream stack chart integrates components but may cost more memory; separately managed components offer narrower scope with more integration work. Choose retention/storage and alert delivery | Monitoring Applications and values |
| Network isolation | Retain current connectivity until traffic is mapped, or adopt explicit policies after testing enforcement. Default-deny requires DNS, dependency, metrics and ingress allowances | Policy manifests and acceptance tests |

## Decided

| Area | Decision | Recorded in |
| --- | --- | --- |
| GitOps entry point | App-of-apps; root applied once by hand | AGENTS.md, `bootstrap/root-app.yaml` |
| Ingress ownership | Packaged Traefik disabled; Argo CD installs the upstream chart | AGENTS.md, `applications/platform-traefik.yaml` |
| Registry authentication | Host-level `registries.yaml`; no `imagePullSecrets` | AGENTS.md, `docs/secrets.md` |
| Helm with Git values | Argo CD multi-source with `ref: values` | AGENTS.md Conventions |
| Sync policy | Root and children: automated, `selfHeal: true`, `prune: false` | AGENTS.md Sync policy, validator |
| Namespace creation | Explicit `Namespace` manifests, wave `-1`; no `CreateNamespace=true` | AGENTS.md Namespaces, validator |
| Sealed Secrets namespace | `kube-system`, service `sealed-secrets-controller` | `applications/platform-sealed-secrets.yaml` |
| Hostnames | Centralized in `components/hostnames/hostnames.yaml`, filled by Kustomize replacements | AGENTS.md Hostnames |
| Exposure scope | Website public; MCP LAN-only (no route until enforced); management interfaces via `kubectl port-forward` only | AGENTS.md Network exposure, validator |
| Registry | GitHub Container Registry, `ghcr.io/charlene-hsu/<image>`; private packages pulled with a host-only `read:packages` token (2026-11-28) | AGENTS.md Image registry access, `bootstrap/k3s/registries.yaml.example` |
| MCP callers | The Discord bot moves into K3s and calls MCP through its ClusterIP Service; MCP has no route (2026-11-28) | AGENTS.md Network exposure, `apps/mcp/README.md` |
| K3s release line | 1.35 (`v1.35.9+k3s1`), replacing EOL 1.34 | `bootstrap/k3s/VERSION` |

## Inputs still needed

Actual host identity/address and capacity; read-only Git credential; approved access hosts; service
source/image digests, runtime ports and health contracts; Bot/MCP configuration
and Secret key names; persistent data and recovery objectives; backup location
and retention; exact component/client versions still marked pending.

Do not place credentials in answers recorded in Git. Record names, ownership and
verification results, not sensitive values. A pending decision means that related
resources remain unregistered; it does not mean a temporary default was adopted.
