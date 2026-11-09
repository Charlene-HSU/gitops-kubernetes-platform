# Host maintenance and recovery

Runbook for the Arch host and single-node SQLite K3s cluster. Read-only checks
are permitted after confirming the target. Host/cluster mutations, including
restarts, upgrades and restores, require approval before an agent executes them.
Read [AGENTS.md](../AGENTS.md#agent-rules) and [bootstrap](../bootstrap/README.md).
This is a procedure framework; the backup destination and recovery objectives
are still missing, and no restore has been performed.

## Maintenance preparation

1. Confirm intended host, current K3s release, node identity, free disk space and
   current Application revisions/status. Do not inspect credential files.
2. Review pending changes, upstream release notes and Arch news. Ensure access
   to the host remains possible while the Kubernetes API is unavailable.
3. Confirm a recent usable off-host backup and a recovery path compatible with
   the current versions. Record a maintenance window and expected interruption.
4. Obtain approval for the specific host/cluster mutations. Keep Arch system
   updates and K3s upgrades in separate windows so failures can be isolated.

## Updates

### Arch Linux

Use full system upgrades (`pacman -Syu`), not partial upgrades. Review Arch news
and any manual intervention requirements before executing. Check package
configuration changes and reboot requirements. K3s is installed by the official
script, so pacman does not control its version. Kernel/network/storage changes
can still affect the cluster; verify them after the update.

### K3s

Change `bootstrap/k3s/VERSION` in Git first, review supported upgrade sequencing
and packaged component changes, then run the official installer with
`INSTALL_K3S_VERSION` from that file during an approved window. Preserve the
intended configuration and service options. Render/schema-validate deployment
paths against the new Kubernetes version before pushing.

Do not assume a binary downgrade safely reverses a datastore migration. Prefer
a version-compatible restore if upstream does not support the required rollback.
A K3s restart or host reboot interrupts this single-node platform.

### Post-maintenance checks

On the host, confirm context before Kubernetes checks:

```sh
sudo k3s kubectl config current-context
systemctl status k3s --no-pager
sudo k3s kubectl get nodes -o wide
sudo k3s kubectl get pods -A
```

Then verify Applications at intended revisions are `Synced`/`Healthy`, platform
controllers are ready, approved ingress works from a LAN client, and critical
service smoke tests pass. Record actual versions, interruptions and failures.

## Backup inventory

Before persistent onboarding, choose protected off-host storage, encryption and
access controls, backup frequency, retention, RPO (acceptable data loss) and RTO
(acceptable recovery time). These operational inputs are not selected here.

| Item | Location / requirement |
| --- | --- |
| SQLite datastore | `/var/lib/rancher/k3s/server/db/`; back up consistently while K3s is stopped in the procedure below |
| Matching server token | `/var/lib/rancher/k3s/server/token`; protect with the datastore, never print it |
| Secrets encryption key | `/var/lib/rancher/k3s/server/cred/encryption-config.json`; required to read any Secret after a restore. Store it separately from the datastore copy (a stolen datastore backup alone then exposes no Secret), protect it like the Sealed Secrets keys, never print it |
| Host configuration | `/etc/rancher/k3s/config.yaml` and `registries.yaml`; the latter contains credentials |
| Release and host inventory | K3s version, architecture, storage layout and required host setup facts |
| Local persistent volumes | `/var/lib/rancher/k3s/storage/` plus any custom host paths; identify actual PVC/PV mappings and ownership |
| Application data | Native database backups or filesystem copies with documented consistency guarantees |
| Sealed Secrets keys | Controller Secrets labeled `sealedsecrets.bitnami.com/sealed-secrets-key`; human-only export to protected storage |
| Git source | An accessible copy of the intended revisions; Git is not a backup of workload data |

## Consistent backup procedure

1. Inventory workloads, PVCs and application writers. Arrange application-native
   consistent backups or an approved quiesce/stop process. Stopping the K3s
   server service alone does not guarantee workload containers have stopped;
   explicitly verify application write activity is quiesced before copying data.
2. **While the Kubernetes API is still running**, export the Sealed Secrets
   controller keys through the human-only private workflow (it reads them
   through the API). Confirm the export succeeded and that the key count matches
   the controller's active and historical keys before continuing. Record the
   export time. Refresh key backups after renewal; retain keys needed for older
   ciphertext. Do not stop K3s if this step failed.
3. In an approved maintenance window, stop K3s and verify the API/service has
   stopped. Take a complete consistent copy of the SQLite `server/db/` directory
   and the matching server token. Keep any existing WAL/SHM files with that
   stopped directory snapshot; do not copy a live database and separately copy
   moving WAL files as if that were an atomic backup. Record the snapshot time.
4. Back up host configuration and application data using each service's agreed
   consistency procedure. Preserve permissions, ownership and filesystem metadata.
5. Transfer the protected backup off-host, verify integrity and access, and
   record the backup ID, versions, the key export and datastore snapshot times,
   and the data consistency method, without secrets. A key export taken after
   the snapshot is fine; one older than the last key renewal is not.
6. Restart K3s and resume application writers through the approved maintenance
   process. Run the post-maintenance checks. Do not treat a failed backup as
   successful merely because services were restarted.

An online SQLite backup API workflow is possible but is not implemented here;
use a tested procedure rather than a live filesystem copy. The commands for
secret export and destructive restore are intentionally left to the private
operator workflow.

## Restore and recovery drill

Prefer a separate isolated host/test environment so the drill cannot overwrite
production data or send duplicate bot messages, jobs or webhooks. Before restore,
identify version compatibility, intended node identity, application side effects
and how Git/Argo CD will be kept from reconciling prematurely.

1. Obtain approval for the restore target and mutations. Verify backup integrity
   and availability of the matching token, required keys and application data.
2. Prepare a compatible Arch/K3s host with the documented configuration. Stop
   K3s before replacing datastore files. Preserve the failed state privately if
   needed for investigation; never restore over live database files.
3. Restore the SQLite directory, matching server token, the secrets encryption
   key (`server/cred/encryption-config.json`), host configuration
   and necessary storage metadata with correct ownership/permissions. Do not
   substitute a newly generated token for the one paired with the datastore.
4. Restore service data with its own tested procedure. If rebuilding from Git
   instead of restoring the datastore, restore Sealed Secrets controller keys
   before reconciling dependent SealedSecrets. Do not print key contents.
5. Start K3s and verify the node and storage. Confirm expected Secret recreation
   through SealedSecret status and workload behavior.
6. Reconcile at the intended Git revision using the chosen policies, then verify
   controllers, PVC attachment, readable/writable data and application smoke tests.
7. Record elapsed recovery time, recovered data point, mismatches, failed steps
   and follow-up actions. Compare measured results with the selected RPO/RTO.

Do not mark recovery accepted until an actual off-host restore succeeds.
Deleting an Application/PVC or reverting Git does not restore persistent data.

References: [Arch maintenance](https://wiki.archlinux.org/title/System_maintenance),
[K3s backup/restore](https://docs.k3s.io/datastore/backup-restore),
[K3s killall behavior](https://docs.k3s.io/upgrades/killall).
