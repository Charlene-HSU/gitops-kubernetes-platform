# Decisions required before activation

The authoritative open list is [AGENTS.md](../AGENTS.md#open-decisions).
This document explains choices without selecting them. Record each actual
choice in AGENTS.md and the affected runbook/manifest in the same change.

| Area | Options and trade-offs | Blocks |
| --- | --- | --- |
| Argo CD self-management | Manual versioned bootstrap keeps controller recovery independent of itself; a child Application provides Git reconciliation but requires careful controller upgrade/rollback ownership | Final installation source and upgrade runbook |
| Sync policy | Manual sync offers an operator checkpoint; automated sync deploys Git changes without it. `selfHeal` corrects live drift. `prune` removes resources absent from Git and makes deletion review essential | Root and all child Applications; decide each independently |
| Namespace creation | Explicit Namespace manifest makes ownership and ordering visible; `CreateNamespace=true` avoids a separate manifest and uses `managedNamespaceMetadata` for labels. Do not let both approaches compete | Active service/platform registration |
| Sealed Secrets namespace | `kube-system` aligns with kubeseal namespace defaults; a dedicated namespace separates the controller but requires `--controller-namespace` consistently. Controller service name must also match kubeseal configuration | Controller Application and sealing commands |
| External access | LAN-only routes limit intended reach; internet access needs DNS, TLS, authentication and firewall review. Management interfaces need their own policy | Ingress hostnames, certificates and remote access |
| Registry | Hosted registry reduces local operations; a self-hosted registry adds storage, backup and availability responsibilities. Host-level pull credentials are already decided | Actual service image references and host credentials |
| CI | Hosted CI reduces host maintenance; self-hosted CI needs runner security/availability. Start from the local validation command, then decide triggers and required checks | Pipeline file and enforcement |
| Trivy | Build-time, scheduled and release-time scans cover different exposure windows; gating needs severity thresholds and expiring exceptions. Scan/deploy the same digest | Scan automation and release gates |
| Monitoring | Upstream stack chart integrates components but may cost more memory; separately managed components offer narrower scope with more integration work. Choose retention/storage and alert delivery | Monitoring Applications and values |
| Network isolation | Retain current connectivity until traffic is mapped, or adopt explicit policies after testing enforcement. Default-deny requires DNS, dependency, metrics and ingress allowances | Policy manifests and acceptance tests |

## Inputs still needed

Actual host identity/address and capacity; Git URL; approved access hosts; service
source/image digests, runtime ports and health contracts; Bot/MCP configuration
and Secret key names; persistent data and recovery objectives; backup location
and retention; exact component/client versions still marked pending.

Do not place credentials in answers recorded in Git. Record names, ownership and
verification results, not sensitive values. A pending decision means that related
resources remain unregistered; it does not mean a temporary default was adopted.
