# Host and GitOps bootstrap

Status: preparation files exist; **nothing has been installed or applied by this
repository work**. Read [AGENTS.md](../AGENTS.md) first. Commands that change the
Arch host or cluster require approval before an agent executes them. Run this
procedure on the dedicated Arch host, not on the development Mac.

## Inputs and blockers

Record these outside credential-bearing files before starting:

- Host architecture, CPU/RAM/disk capacity, stable LAN address and maintenance window.
- Firewall implementation, allowed LAN ranges and ownership of ports 80/443.
- Git repository URL and a read-only Git credential managed outside Git.
- Exact Argo CD release and installation method; whether it self-manages later.
- Root and child sync policies, including deletion/prune behavior.
- Namespace creation approach and Sealed Secrets controller namespace.
- For each component: exact chart version and compatible client versions.

See [decision options](../docs/decisions.md). Do not activate `.example` files or
invent choices to get past these blockers.

## Version inventory

| Component/tool | Version | Verification/status |
| --- | --- | --- |
| K3s | `v1.34.12+k3s1` | Pinned in `k3s/VERSION`; confirmed in official release notes; host compatibility and startup not tested |
| Kubernetes schema target | `1.34.12` | Derived from K3s version by validation script |
| Traefik chart | `41.4.0` preparation baseline | Values keys checked upstream; no Application pin or local render yet |
| Argo CD server and CLI | Pending | Select an exact release before installation; record server/CLI versions together |
| kubectl | Not installed in this development environment | Select an exact compatible client version before deployment checks |
| Helm | Not installed | Record exact version before chart rendering |
| Sealed Secrets chart/controller and kubeseal | Pending / not installed | Choose namespace and pin compatible releases together |
| yamllint | Not installed | Full validation is blocked until an exact version is recorded |
| kubeconform | Not installed | Full validation is blocked until an exact version is recorded |
| Python | Existing Python 3; script requires 3.9+ | Development validation only |
| PyYAML | `6.0.3` | Available locally; pinned in `requirements-dev.txt` |

The K3s pin is a confirmed baseline, not a claim to be the latest release. Review
support status, security advisories and release notes before the first install.
Changing it requires rerendering/schema checks against the new Kubernetes version.
No tools are installed automatically. Installing packages requires approval.

## 1. Prepare the host

1. Confirm [K3s requirements](https://docs.k3s.io/installation/requirements),
   supported architecture, free space, time synchronization and stable LAN address.
2. Check that another ingress or host process is not occupying ports 80/443.
3. Plan firewall rules for approved clients. Do not expose the Kubernetes API,
   Argo CD, Grafana or other management interfaces to the internet by default.
4. Review `k3s/config.yaml.example`; it disables packaged Traefik while retaining
   the default SQLite, ServiceLB, containerd and networking components.

After approval, on the host:

```sh
sudo install -d -m 0700 /etc/rancher/k3s
sudo install -m 0600 bootstrap/k3s/config.yaml.example /etc/rancher/k3s/config.yaml
sudo install -m 0600 bootstrap/k3s/registries.yaml.example /etc/rancher/k3s/registries.yaml
```

The registry template is an empty mapping. Leave it empty for public pulls; once
a private registry is chosen, enter a scoped read-only token **on the host only**.
Do not print that file or copy its filled contents back to this repository.

## 2. Install the pinned K3s release

Use the official installer. Download it to a private temporary location outside
this checkout and review it before execution. Do not run the installer until the
config file disables Traefik. Example host-side sequence, after approval:

```sh
k3s_installer_dir="$(mktemp -d)"
curl -fsSL https://get.k3s.io -o "$k3s_installer_dir/install.sh"
sudo env INSTALL_K3S_VERSION="$(cat bootstrap/k3s/VERSION)" \
  INSTALL_K3S_SKIP_START=true INSTALL_K3S_SKIP_ENABLE=true \
  INSTALL_K3S_EXEC=server sh "$k3s_installer_dir/install.sh"
sudo systemctl enable --now k3s
```

This explicitly separates installation from first service startup. Do not use
`--cluster-init` or an external datastore for this SQLite single-node design.
Do not install K3s through pacman/AUR. Do not output the generated kubeconfig,
server token or registry credentials.

Read-only verification on the host:

```sh
sudo k3s kubectl config current-context
systemctl status k3s --no-pager
sudo k3s kubectl get nodes -o wide
sudo k3s kubectl get pods -A
sudo k3s kubectl -n kube-system get helmcharts
```

Check the node is `Ready`, packaged components recover and the packaged Traefik
chart/workload is absent. A matching context name alone does not prove the right
host: compare node identity with the intended machine. Schedule an approved
reboot, then repeat the checks to confirm startup at boot. Record evidence in
[verification records](../docs/verification/README.md).

## 3. Prepare Argo CD (blocked on release/method and policy decisions)

1. Select and record an exact release and the bootstrap installation method.
   Fetch the release-specific upstream manifest/chart; never install a floating
   `stable`, `latest` or `main` URL as the version source.
2. Decide namespace creation, then install manually after approval. Initial
   bootstrap is the documented exception to Git reconciliation; do not take over
   resources later owned by Argo CD through direct edits.
3. Merge the data fragment in `argocd/argocd-cm.yaml.example` into the chosen
   installation source. Preserve other ConfigMap entries. It sets annotation
   tracking and child Application health assessment, keeping an unsynced child
   from being counted as healthy. Review it against the selected Argo CD release.
4. Configure read-only Git access through a private operator procedure. No
   repository credentials or initial admin password belong in Git or logs.
5. Until an ingress policy is approved, access the API/UI with a localhost-bound
   port-forward after confirming context:

```sh
kubectl config current-context
kubectl -n argocd port-forward --address 127.0.0.1 svc/argocd-server 8080:443
```

Open `https://localhost:8080` locally. Any initial password retrieval remains a
human-only credential-handling step and is intentionally omitted.

## 4. Activate app-of-apps (blocked on sync policies)

1. Copy `root-app.yaml.example` to `root-app.yaml`, set the actual Git URL and the
   chosen sync policy. Root is the manually created entry point. Review whether
   it should carry a cascading finalizer; none is assumed by the template.
2. Create child Applications using the reviewed templates. Set exact chart
   versions, destination namespaces and policies. Confirm a single owner for
   every namespace and shared resource.
3. The root directory source includes only `*.yaml`, non-recursively. Keep child
   Applications directly under `applications/`; never put templates there.
4. Run the validation workflow and review the diff before an authorized commit
   or push. Have the operator apply the completed root once, after approval.
5. Sync prerequisites (wave `-1`) before services (wave `1`). A root sync does not
   itself cause a manually synced child to deploy. If child automated sync is
   not chosen, manually sync the prerequisite children first, verify them, then
   proceed to dependents. Do not expect waves to resolve missing sync policy.
6. Verify child revision, sync/health and actual behavior; prove rollback with a
   small service change and `git revert` after commits/pushes are authorized.

No mutation commands for incomplete Applications are supplied here. First
installation must be reviewed with the chosen policies and exact versions.

References: [K3s configuration](https://docs.k3s.io/installation/configuration),
[K3s installer options](https://docs.k3s.io/reference/env-variables),
[K3s release baseline](https://docs.k3s.io/release-notes/v1.34.X),
[Argo CD health](https://argo-cd.readthedocs.io/en/stable/operator-manual/health/),
[Argo CD multiple sources](https://argo-cd.readthedocs.io/en/stable/user-guide/multiple_sources/).
