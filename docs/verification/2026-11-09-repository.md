# Repository preparation verification

Date: 2026-11-09 (Asia/Taipei).
Environment: development Mac checkout; no Arch host or cluster accessed.
Git state: work on `main`; files are currently uncommitted. No commit or push
performed. This record describes source preparation, not deployed state.

## Scope

K3s host examples and release baseline, Argo CD configuration/Application
examples, service templates, Traefik values, validation utility/tests and
operational documentation. No deployable Application has been registered.

## Checks

- Structural checker: YAML syntax and duplicate keys, active placeholders,
  local inline Markdown links, basic resource/Application conventions.
- Regression suite: invalid/duplicate YAML, credential-safe errors, image tag
  parsing with registry ports, path traversal rejection, exact Helm arguments,
  unsupported Helm options and failure propagation/missing tools.
- File formatting and ignored-path behavior checked separately.
- K3s release baseline confirmed in official release notes.
- Traefik preparation keys checked against pinned upstream chart values.
- Backup/token pairing and Application health requirements reviewed against
  official documentation; source references live in the relevant runbooks.

Final results:

| Check | Result |
| --- | --- |
| `python3 scripts/validate.py` | PASS; 0 active Applications; schema target `1.34.12` |
| `python3 -m unittest discover -s tests -v` | PASS; 12 tests |
| File formatting | PASS; 39 non-ignored repository files checked for final LF and trailing whitespace |
| Ignore behavior | PASS; registry template and SealedSecret path remain trackable; local credentials and Python cache excluded |
| `python3 scripts/validate.py --render` | BLOCKED as expected; exit 1 because yamllint is missing |

No workload or milestone acceptance is implied by these checks.

## Not executed

- yamllint: tool absent; full-validation command must fail until available.
- kubectl kustomize / Helm / kubeconform: tools absent; no active Application or
  Kustomize source registered. Traefik values have not been locally rendered.
- Argo CD installation/health Lua runtime, API admission, sync ordering and
  workload startup: need chosen versions/policies and target cluster.
- LAN HTTP/TLS, private image pulls, actual SealedSecret decrypt/consumer use,
  reboot recovery and off-host data restore: need host, credentials and selected
  deployment contracts.
- CI, Trivy, monitoring and NetworkPolicy: deferred pending policy decisions.

## Acceptance

Repository preparation only. All operational milestones remain pending.
See [decisions](../decisions.md) for blockers and required inputs.
