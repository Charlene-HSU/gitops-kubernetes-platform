# CloudNativePG

Registered as `applications/platform-cloudnative-pg.yaml`, wave `0` (after
cert-manager). Decided 2026-12-05 as the platform's PostgreSQL: free, in-cluster,
with continuous off-host backups.

| Setting | Value |
| --- | --- |
| Operator chart | `cloudnative-pg` `0.29.2` (operator `1.30.2`, default PostgreSQL `18.7`), `values.yaml` |
| Backup plugin chart | `plugin-barman-cloud` `0.9.0` (plugin `v0.16.0`), `values-barman-cloud.yaml` |
| Namespace | `cnpg-system` (Pod Security restricted), created by `extra/namespace.yaml`; the plugin must share the operator's namespace, so both charts are sources of one Application |
| Sync | automated, `selfHeal`, no `prune`, `ServerSideApply=true` (large CRDs), `SkipDryRunOnMissingResource=true` (cert-manager CRDs) |

The native `barmanObjectStore` backup stanza is deprecated and removed in
CloudNativePG 1.32, so clusters use the plugin: an `ObjectStore`
(`barmancloud.cnpg.io/v1`) plus `plugins: [{name: barman-cloud.cloudnative-pg.io,
isWALArchiver: true}]` on the `Cluster`, and `ScheduledBackup` with
`method: plugin`.

Each service owns its `Cluster`, `ObjectStore`, `ScheduledBackup` and object-store
SealedSecret in its own namespace (see [apps/weekscope](../../apps/weekscope/README.md)).
Data lives on the node's `local-path` volume; only the object store survives the
loss of the node, so a backup must be restored once before relying on it.

Upgrades: read the operator release notes, bump the operator chart first, then
the plugin chart within its supported range. PostgreSQL major upgrades change
`imageName` on the Cluster and need their own rehearsal.

Sources: [operator values at 0.29.2](https://github.com/cloudnative-pg/charts/blob/cloudnative-pg-v0.29.2/charts/cloudnative-pg/values.yaml),
[plugin installation](https://cloudnative-pg.io/plugin-barman-cloud/docs/installation/),
[backup overview](https://cloudnative-pg.io/documentation/current/backup/).
