# Troubleshooting

Use read-only inspection first. Before cluster commands, run
`kubectl config current-context`, then compare node identity with the intended
host. Do not print Secret values, credentials or complete configuration files
that may contain them. Sanitize application logs before sharing them.

## Start with the failing layer

| Symptom | Read-only checks | What the result tells you |
| --- | --- | --- |
| API unreachable | On host: `systemctl status k3s --no-pager`; network path and intended context | Host/service/API issue before GitOps troubleshooting |
| Application not syncing | Application conditions, source/revision, repository connectivity, retry status | Distinguishes render/auth failures from CRD ordering or retry exhaustion |
| Application `OutOfSync` after a removal | Resources marked as requiring pruning | Expected: prune is disabled; delete through an approved step. The child health check still reports it Healthy, so later waves are not blocked |
| Old `<name>-config-<hash>` ConfigMaps accumulate | `kubectl -n <namespace> get configmaps` | Expected after config changes: generated ConfigMaps carry `IgnoreExtraneous`, so they do not affect sync. Remove them with the cleanup below |
| Root stuck on a wave | Child sync/health, Application health configuration in `argocd-cm` and prerequisite Events | A degraded or unsynced wave `-1` child blocks later waves |
| ImagePullBackOff | Pod Events, image spelling/digest/architecture, registry reachability and host credential update status | Pull/auth/network errors; cached images can hide bad credentials |
| CrashLoopBackOff | Previous/current container logs, termination reason, probes, resource use and configuration references | Startup/configuration, OOM or incorrect liveness contract |
| Service has no endpoints | Pod readiness and `app.kubernetes.io/name` selector equality | Selector mismatch or unready workload |
| Ingress 404 | Host header, IngressClass, route conflicts, Traefik logs and backend name/port | Route not selected or incorrect ingress configuration |
| Ingress 502/503 | EndpointSlices, target port, readiness and backend protocol | Route exists but backend is unavailable or mismatched |
| SealedSecret not synced | SealedSecret conditions/Events, controller readiness, name/namespace and target certificate | Scope mismatch, wrong cluster key or missing controller |
| PVC pending | PVC/Pod Events, storage class, local provisioner and node free space | Provisioning/capacity/scheduling problem; never delete PVC as a first fix |

Useful read-only commands after confirming the target:

```sh
kubectl get nodes -o wide
kubectl get applications -n argocd
kubectl get pods -A
kubectl get events -A --sort-by=.metadata.creationTimestamp
kubectl get ingressclasses
kubectl -n kube-system get helmcharts
```

For a known failing namespace, use `kubectl -n <namespace> describe pod <pod>`,
`logs <pod> -c <container> --tail=100`, `get services`, `get endpointslices` and
`get sealedsecrets`. Treat log output as potentially sensitive. Inspect specific
Application status instead of dumping all manifests.

## Cleaning up leftovers kept by disabled prune

Prune is disabled, so resources removed from Git and earlier generated
ConfigMaps stay in the cluster. Cleanup is an approved, manual step:

1. Confirm the context and the Application. List what Argo CD would prune:
   `argocd app diff <app>` and the Application's resources marked
   "requires pruning". For generated ConfigMaps, list
   `kubectl -n <namespace> get configmaps` and identify hashes that no current
   Pod template references (`kubectl -n <namespace> get deploy -o yaml` shows the
   referenced name; do not print ConfigMap contents if they could be sensitive).
2. Review each object and its owner. Never remove a PVC, Namespace or Secret
   this way without a separate data review.
3. After approval, prune that Application once with
   `argocd app sync <app> --prune`, or delete the listed old ConfigMaps by name.
4. Verify the Application is `Synced`/`Healthy` and the workload still behaves.

## Fix and verify

For Argo-owned resources, fix the repository source and use the selected sync
workflow. Do not patch live resources, restart a rollout or install a second
controller to bypass the failure. Host restarts, firewall changes, manual syncs
and decommissioning require approval.

Record the failing revision, sanitized symptom, root cause, Git change and
behavior after recovery. Rollback through `git revert` after commit/push is
authorized. Persistent state and migrations require their own recovery plan.
