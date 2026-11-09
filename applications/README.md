# Child Applications

The root Application (`bootstrap/root-app.yaml`) reads only `*.yaml` in this
directory, without recursion. This README is not a Kubernetes resource.

| File | Application | Wave | Source |
| --- | --- | --- | --- |
| `platform-traefik.yaml` | `traefik` | `-1` | Chart `traefik` 41.4.0 + `platform/traefik/` |
| `platform-sealed-secrets.yaml` | `sealed-secrets` | `-1` | Chart `sealed-secrets` 2.20.0 + `platform/sealed-secrets/` |

Every child uses `automated` sync with `selfHeal: true` and `prune: false`,
carries the resources finalizer, and has an explicit Namespace manifest (except
components in K3s-owned `kube-system`). `scripts/validate.py` enforces these.

To add a service, start from the
[Application templates](../docs/templates/README.md) and follow the
[onboarding runbook](../docs/service-onboarding.md).

Deleting a file here does not delete the Application, because the root does not
prune. Decommissioning is a separate approved step that cascades to all of the
Application's resources.
