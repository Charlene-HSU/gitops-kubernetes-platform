# Sealed Secrets

Registered as `applications/platform-sealed-secrets.yaml`, wave `-1`.

| Setting | Value |
| --- | --- |
| Chart | `sealed-secrets` `2.20.0` from `https://bitnami-labs.github.io/sealed-secrets` |
| Controller | `0.40.0` |
| Namespace | `kube-system` (owned by K3s; no Namespace manifest here) |
| Service name | `sealed-secrets-controller` (`fullnameOverride`), matching kubeseal defaults |
| Sync | automated, `selfHeal`, no `prune` |

Use `kubeseal` `v0.40.0` and record it in `bootstrap/README.md` when installed.
Never commit dummy ciphertext or plaintext Secret manifests.

After the first sync, the controller generates its sealing key as a Secret in
`kube-system`. Argo CD does not track that Secret. Back it up off-host through
the human-only procedure in [host-maintenance.md](../../docs/host-maintenance.md)
before sealing anything that matters.

See the [secrets runbook](../../docs/secrets.md) for certificate handling,
strict-scope naming, status verification and backup requirements.

Sources: [chart values at helm-v2.20.0](https://github.com/bitnami-labs/sealed-secrets/blob/helm-v2.20.0/helm/sealed-secrets/values.yaml).
