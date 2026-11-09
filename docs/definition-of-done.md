# Definition of done

All milestones below are **pending**. Source preparation is not evidence of
cluster acceptance. Record results using the [verification record](verification/README.md),
including date, environment, Git revision, exact versions, checks performed,
observed behavior and skipped checks. Never include secret values.

| Milestone | Required acceptance evidence |
| --- | --- |
| Bootstrap | Documented setup brings up pinned K3s on Arch; packaged Traefik absent; after an approved reboot systemd starts K3s, node returns to `Ready` and test workload recovers |
| GitOps | Root discovers intended children; child health assessment and annotation tracking configured; selected sync policies work; test change reaches intended revision and behavior; Git revert restores prior deployment |
| Ordering | Prerequisite CRDs/controllers ready before dependents; verify actual child sync behavior, especially with manual child policies |
| Ingress | Argo-installed Traefik has default IngressClass and ServiceLB exposure; approved HTTP route works from LAN; if TLS is selected, verify hostname, trust chain and renewal separately |
| Secrets | Real target-bound SealedSecret reports `Synced=True`; consumer works; required Secret names/keys documented without values; key backup/recovery procedure available |
| Onboarding | Each service has an explicit runtime/image/configuration contract and independent Application; probes/resources/selectors/ports verified; service-specific smoke test passes |
| Recovery | Protected off-host backup restores required cluster state and service data in a real drill before persistent onboarding; result compared with selected RPO/RTO |
| Validation/CI | Changed paths lint/render/schema-validate against pinned versions; once provider selected, CI runs the same checks with recorded tool versions and visible failures |
| Monitoring | Prometheus scrapes intended targets; Grafana displays CPU, memory and Pod restarts; retention, storage and chosen alerts verified |
| Image scanning | Scan timing, severity policy and expiring exceptions recorded; if gating releases, deployed digest equals scanned digest |
| Network isolation | Only if adopted: actual enforcement proves both allowed and denied traffic, including DNS, ingress, dependencies and monitoring |

## Evidence quality

- Record command outcome and meaningful observed behavior; `Healthy` alone does
  not prove client reachability, protocol correctness or a usable backup.
- Distinguish unavailable prerequisites from failed checks and intentionally
  skipped optional checks. Do not mark a milestone accepted with mandatory gaps.
- LAN ingress acceptance uses an approved route. Port 443 being open is not
  proof of valid TLS; do not require a TLS policy that has not yet been selected.
- For rollback, include both revisions and the smoke test before/after. For
  persistent services, record data compatibility separately from manifest rollback.
