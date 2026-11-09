# Verification records

Use one Markdown record per component/change or maintenance window, named
`YYYY-MM-DD-<component>.md`. The current preparation result is recorded in
[2026-11-09-repository.md](2026-11-09-repository.md) (initial preparation) and
[2026-11-09-platform.md](2026-11-09-platform.md) (platform definitions).

Copy this structure for an actual deployment verification:

```text
# <Component> verification
Date/time and operator:
Environment and confirmed target identity:
Git revision and working-tree state:
Component, chart, image and client versions:
Scope and expected behavior:
Prerequisites and selected decisions:

Checks performed:
- Check / sanitized observation / pass or fail

Skipped or blocked checks:
- Check / reason / prerequisite or responsible follow-up

Rollback or restore evidence (if applicable):
Remaining risks/gaps:
Acceptance: pending / accepted / failed, with reason
```

Do not attach raw Secret manifests, kubeconfigs, private keys, tokens or
credential-bearing logs. Prefer concise sanitized observations over full dumps.
Git/Argo CD revisions and image digests are useful identifiers; secret values are
not evidence. A repository preparation record cannot accept cluster milestones.
