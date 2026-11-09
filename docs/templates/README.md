# Deployment templates

These `.yaml.example` files are valid YAML skeletons, not active resources. They
contain `REPLACE_...` markers and must remain outside registered source paths.
The checker validates their YAML syntax but does not schema-validate or deploy
them. No template implies a choice for an open decision.

## Service manifests

Copy the needed files from `service/` into `apps/<name>/` and remove `.example`
from each filename. Replace the service name consistently and supply a verified
image digest. Then adapt the contract:

- The HTTP skeleton uses port 8080, `/healthz` and `/readyz`. These are examples;
  confirm actual endpoints and change all ports/probes together.
- Resource requests/limits are initial example values; size them against observed
  workload use and the single node's capacity before onboarding.
- The image must support running as non-root without privilege escalation. If
  not, fix the image or document/review the necessary runtime permissions.
- ConfigMap changes use Kustomize hash suffixes to trigger a rollout. Keep
  references by generator name, not a manually copied generated hash.
- Selectors are explicit and contain only `app.kubernetes.io/name`. Common labels
  do not modify selectors. Pod templates receive the common labels.
- Always include `namespace.yaml` (wave `-1`). Namespaces are created by explicit
  manifests, never `CreateNamespace=true`. Never give two Applications ownership
  of the same namespace.
- Ingress is optional. Its host is always the placeholder
  `hostname.set-by-components-hostnames.invalid`; the real value comes from
  [components/hostnames](../../components/hostnames/README.md). Bots and
  outbound workers may need neither Service nor Ingress nor HTTP probes.
- Add only real kubeseal output when a Secret contract exists; no fake encrypted
  data or plaintext Secret file is included.

## Applications

Choose `applications/kustomize.yaml.example` for owned manifests or
`applications/helm.yaml.example` for an upstream chart. For the latter, the
`ref: values` source supplies files from the repository root; do not add a path
to that source unless you intentionally want it to generate resources too.
The third source, `extra/`, is a Kustomization that holds at least the
component's `namespace.yaml` (omit it only for K3s-owned `kube-system`).

Set the namespace and exact chart version. The Git URL and the standard sync
policy (automated, `selfHeal`, no `prune`) are already filled in. For SealedSecret/IngressRoute dependents, add
`SkipDryRunOnMissingResource=true` and a reviewed retry policy to handle initial
CRD creation. This does not replace verification that prerequisites are healthy.
Use wave `-1` for Traefik/Sealed Secrets, `0` for other platform components and
`1` for services.

Before registration, run structural, rendering and schema checks and verify
namespace ownership, image compatibility and deletion impact. A placeholder-free
file alone is not sufficient evidence of deployment readiness.
