# Host and GitOps bootstrap

Status: bootstrap sources are complete; **nothing has been installed or applied by this
repository work**. Read [AGENTS.md](../AGENTS.md) first. Commands that change the
Arch host or cluster require approval before an agent executes them. Run this
procedure on the dedicated Arch host, not on the development Mac.

## Inputs needed before starting

Record these outside credential-bearing files:

- Host architecture, CPU/RAM/disk capacity, stable LAN address and maintenance window.
- Firewall implementation, allowed LAN ranges and ownership of ports 80/443.
- A read-only credential for `https://github.com/Charlene-HSU/gitops-kubernetes-platform.git`
  (deploy key or fine-grained token), managed outside Git.

Decided: app-of-apps entry point; automated sync with `selfHeal` and no `prune`
for root and children; explicit `Namespace` manifests; Sealed Secrets in
`kube-system`. Still open: Argo CD self-management (this procedure installs it
manually), plus the items in [AGENTS.md](../AGENTS.md#open-decisions).

## Version inventory

| Component/tool | Version | Status |
| --- | --- | --- |
| K3s | `v1.35.9+k3s1` | Pinned in `k3s/VERSION`; release confirmed on GitHub; not host-tested |
| Kubernetes schema target | `1.35.9` | Derived from the K3s version by the validation script |
| Argo CD | `v3.5.6` | Pinned in `argocd/kustomization.yaml`; not installed |
| Traefik chart | `41.4.0` (Traefik `v3.7.12`) | Pinned in `applications/platform-traefik.yaml`; values keys checked upstream; rendered and schema-validated locally 2026-11-28 |
| Sealed Secrets chart | `2.20.0` (controller `0.40.0`) | Pinned in `applications/platform-sealed-secrets.yaml`; values keys checked upstream; rendered and schema-validated locally 2026-11-28 |
| cert-manager chart | `v1.21.3` | Pinned in `applications/platform-cert-manager.yaml`; values keys checked upstream; rendered and schema-validated locally 2026-12-05 |
| CloudNativePG chart | `0.29.2` (operator `1.30.2`, PostgreSQL `18.7`) | Pinned in `applications/platform-cloudnative-pg.yaml`; values keys checked upstream; rendered and schema-validated locally 2026-12-05 |
| Barman Cloud Plugin chart | `0.9.0` (plugin `v0.16.0`) | Pinned in `applications/platform-cloudnative-pg.yaml` (second source); requires CloudNativePG 1.30+ in the same namespace and cert-manager; rendered and schema-validated locally 2026-12-05 |
| argocd CLI | `v3.5.6` | Match the server; not installed on the development machine |
| kubeseal | `v0.40.0` | Match the controller; not installed |
| kubectl | `v1.35.x` | Within one minor of the cluster. The development machine has Arch's `1.37.2`, used only for `kubectl kustomize`; use `sudo k3s kubectl` for cluster commands |
| Helm | `v4.3.0` | Only for local `helm template`; installed on the development machine (Arch package) |
| yamllint | `1.37.1` | Pinned in `requirements-dev.txt`; not installed |
| kubeconform | `v0.7.0` | Installed on the development machine (Arch package) |
| Python / PyYAML | 3.9+ / `6.0.3` | Available locally; pinned in `requirements-dev.txt` |

Re-check every pin against its upstream releases page for support and security
status before the first install. Changing the K3s version requires re-running the
render/schema checks against the new Kubernetes version. No tools are installed
automatically; installing packages requires approval.

## 1. Prepare the host

1. Confirm [K3s requirements](https://docs.k3s.io/installation/requirements),
   supported architecture, free space, time synchronization and stable LAN address.
2. Check that another ingress or host process is not occupying ports 80/443.
3. Plan firewall rules for approved clients. Do not expose the Kubernetes API,
   Argo CD, Grafana or other management interfaces to the internet by default.
4. Review `k3s/config.yaml.example`; it disables packaged Traefik while retaining
   the default SQLite, ServiceLB, containerd and networking components, and
   enables Secret encryption at rest. Both must be in place before the first
   start; `k3s/install-k3s.sh` refuses to install otherwise. After the first
   start, add `/var/lib/rancher/k3s/server/cred/encryption-config.json` to the
   protected off-host backup, separately from the datastore copy.

After approval, on the host:

```sh
sudo install -d -m 0700 /etc/rancher/k3s
sudo install -m 0600 bootstrap/k3s/config.yaml.example /etc/rancher/k3s/config.yaml
sudo install -m 0600 bootstrap/k3s/registries.yaml.example /etc/rancher/k3s/registries.yaml
```

The registry template is an empty mapping. Leave it empty for public pulls; for
private `ghcr.io` packages, enter a `read:packages` token **on the host only**.
Do not print that file or copy its filled contents back to this repository.

## 2. Install the pinned K3s release

Use the official installer through `k3s/install-k3s.sh`. Download the installer
to a private temporary location outside this checkout and review it before
execution. Host-side sequence, after approval:

```sh
set -eu
k3s_installer_dir="$(mktemp -d)"
curl -fsSL https://get.k3s.io -o "$k3s_installer_dir/install.sh"
# review "$k3s_installer_dir/install.sh" before continuing
sudo bootstrap/k3s/install-k3s.sh "$k3s_installer_dir/install.sh"
```

The wrapper aborts before the installer runs if `k3s/VERSION` is missing, empty
or not an exact `vX.Y.Z+k3sN` release (the upstream installer would otherwise
fall back to a floating channel), or if `/etc/rancher/k3s/config.yaml` does not
disable the packaged Traefik. It enables and starts the service only after the
installer succeeds. It finds `VERSION` next to itself, so the current directory
does not matter. `tests/test_install_k3s.py` covers these cases with stubs.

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


## 3. Install Argo CD (manual bootstrap)

`argocd/kustomization.yaml` pins the upstream `v3.5.6` install manifest, creates
the `argocd` namespace and patches `argocd-cm` with annotation tracking and the
child Application health check. Argo CD does not manage this installation; to
upgrade, change the tag there and re-apply in an approved window.

After approval, from a machine with the target kubeconfig:

```sh
kubectl config current-context
kubectl apply --server-side --force-conflicts -k bootstrap/argocd
kubectl -n argocd rollout status deploy/argocd-server
```

Server-side apply is required because the Argo CD CRDs exceed the client-side
annotation size limit.

Configure read-only access to the private repository through a private operator
procedure (`argocd repo add` with a deploy key, or a declarative repository
Secret created outside Git). Repository credentials and the initial admin
password never belong in Git or logs.

Until an ingress policy is approved, reach the API/UI through a localhost-bound
port-forward:

```sh
kubectl -n argocd port-forward --address 127.0.0.1 svc/argocd-server 8080:443
```

Open `https://localhost:8080` locally. Retrieving the initial password is a
human-only credential-handling step and is intentionally omitted.

## 4. Activate app-of-apps

1. Run `python3 scripts/validate.py --render` and review the diff. Push to `main`
   only after it passes.
2. After approval, apply the root once:

   ```sh
   kubectl apply -f bootstrap/root-app.yaml
   ```

3. The root (automated, `selfHeal`, no `prune`) creates the wave `-1` children
   `traefik` and `sealed-secrets`, and waits for them to be `Synced` and
   `Healthy` before any wave `1` service Application.
4. Verify with read-only checks:

   ```sh
   argocd app list
   kubectl -n traefik get svc traefik     # EXTERNAL-IP is the host address
   kubectl get ingressclass               # traefik is the default class
   kubectl -n kube-system get deploy sealed-secrets-controller
   kubectl -n kube-system get helmcharts  # no packaged traefik chart
   ```

5. Record evidence in a [verification record](../docs/verification/README.md).
   Prove rollback later with a small service change and `git revert`.

Removing a child file from `applications/` does not delete that Application,
because the root does not prune. Decommissioning is a separate approved step.

References: [K3s configuration](https://docs.k3s.io/installation/configuration),
[K3s installer options](https://docs.k3s.io/reference/env-variables),
[K3s v1.35 release notes](https://docs.k3s.io/release-notes/v1.35.X),
[Argo CD installation](https://argo-cd.readthedocs.io/en/stable/operator-manual/installation/),
[Argo CD health](https://argo-cd.readthedocs.io/en/stable/operator-manual/health/),
[Argo CD multiple sources](https://argo-cd.readthedocs.io/en/stable/user-guide/multiple_sources/).
