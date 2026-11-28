# Service onboarding

Follow [AGENTS.md](../AGENTS.md#onboarding-a-service). This runbook prepares Git
changes; it does not authorize a commit, push or cluster mutation.

## Collect the deployment contract

Record these non-sensitive facts in `apps/<name>/README.md`:

| Field | Required information |
| --- | --- |
| Identity | DNS-compatible name reused for directory, namespace, Deployment, Service and Application |
| Source | Source project and image build owner; this repository owns deployment only |
| Image | Reachable registry and digest, supported node architecture; prove a pull through workload startup |
| Process | HTTP server, outbound worker, job or stateful workload; command, ports and shutdown behavior |
| Health | Actual readiness/startup/liveness mechanisms; a dependency outage should not cause needless liveness restarts |
| Configuration | Non-secret settings and defaults; required Secret names/keys without values |
| Resources | Requests/limits justified by expected and observed use |
| Access | Internal callers, approved ingress hostname/TLS/scope, external dependencies and DNS |
| Data | PVCs/storage, backup owner and restore evidence before persistent onboarding |
| Operations | Expected smoke test, log location, rollback trigger and data compatibility constraints |

Do not create a Deployment for a guessed image or a dummy Secret to make the
folder appear complete. The personal website contract is drafted in
[apps/web/README.md](../apps/web/README.md); the MCP server has a reserved slot
in [apps/mcp/README.md](../apps/mcp/README.md); the Discord Bot will run in K3s
(its contract is still unknown). None is deployable yet.

## Prepare and review

1. Start from [templates](templates/README.md); retain only applicable resources.
   Keep `namespace.yaml` (wave `-1`); this Application is its only owner.
2. Use digest-pinned images where possible. New private registries need a
   separately approved host `registries.yaml` update and K3s restart.
3. Put normal settings in a ConfigMap generator. Put real sealed output in
   `sealedsecret-<name>-<purpose>.yaml`; reference expected Secret keys explicitly.
4. For an HTTP route, confirm the service's access scope is decided, then follow
   [components/hostnames](../components/hostnames/README.md): one Ingress named
   after the service, one rule with the placeholder host, a hostnames key and its
   replacement, and `components: [../../components/hostnames]`.
5. Match Service selectors to Pod labels and targetPort to the named container
   port. Avoid creating public routes for an outbound-only worker.
6. Render and schema-validate the service before adding its Application. Review
   generated names, namespace, ports, security context, probes and resource size.
7. Register `applications/app-<name>.yaml`, wave `1`, with the finalizer and the
   standard sync policy (automated, `selfHeal`, no `prune`). Run rendering/schema
   validation again.

## Verify after an authorized sync

First confirm context and intended node. Read workload status, Events, rollout
status and logs without printing secret data. Confirm correct image digest,
readiness, ConfigMap/Secret availability and expected behavior.

For HTTP, test in order: workload readiness, Service endpoints, approved Traefik
route, then full route from a LAN client. For a bot, invoke a harmless known
command. For MCP, connect with the intended authenticated client and invoke a
non-destructive tool; protocol transport/auth details come from the service
contract, not from guessed ingress settings.

Record revision, observed results and remaining gaps in a verification record.
Repeat the relevant smoke test after rollback. A Git revert does not roll back a
database migration or restore deleted persistent data.
