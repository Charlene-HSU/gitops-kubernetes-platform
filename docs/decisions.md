# Decisions required before activation

The authoritative open list is [AGENTS.md](../AGENTS.md#open-decisions).
This document explains the remaining choices without selecting them. Record each actual
choice in AGENTS.md and the affected runbook/manifest in the same change.

| Area | Options and trade-offs | Blocks |
| --- | --- | --- |
| Argo CD self-management | Manual versioned bootstrap keeps controller recovery independent of itself; a child Application provides Git reconciliation but requires careful controller upgrade/rollback ownership | Final installation source and upgrade runbook |
| External access | LAN-only routes limit intended reach; internet access needs DNS, TLS, authentication and firewall review. Management interfaces need their own policy | Ingress hostnames, certificates and remote access |
| Registry | Hosted registry reduces local operations; a self-hosted registry adds storage, backup and availability responsibilities. Host-level pull credentials are already decided | Actual service image references and host credentials |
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
| K3s release line | 1.35 (`v1.35.9+k3s1`), replacing EOL 1.34 | `bootstrap/k3s/VERSION` |

## Inputs still needed

Actual host identity/address and capacity; read-only Git credential; approved access hosts; service
source/image digests, runtime ports and health contracts; Bot/MCP configuration
and Secret key names; persistent data and recovery objectives; backup location
and retention; exact component/client versions still marked pending.

Do not place credentials in answers recorded in Git. Record names, ownership and
verification results, not sensitive values. A pending decision means that related
resources remain unregistered; it does not mean a temporary default was adopted.
