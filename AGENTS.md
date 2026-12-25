# AGENTS.md

Guidance for developers and AI coding agents working in this repository. This project runs a Kubernetes service platform on a dedicated, always-on Arch Linux host. Git records the desired state of service deployments and platform configuration. Argo CD reconciles that state with the cluster. README.md provides the project overview and milestones. This guide defines implementation, operations, and verification practices.

> Status: the project is in its initial phase. The layout and procedures below describe the target architecture. Add files and operational steps as each milestone lands.

The platform layer is defined in Git: the Argo CD bootstrap source (`bootstrap/argocd/`), the root Application (`bootstrap/root-app.yaml`), and child Applications for Traefik and Sealed Secrets (`applications/`). Services registered under `apps/`: `web` (the personal website), `status` (the cluster status page and internal dashboard), `weekscope` (the weekly planner, prepared and awaiting secrets and image digest), `stocks` (the personal stock dashboard) and `cloudflared` (the Cloudflare Tunnel connector that publishes them). Files ending in `.example` are non-deployable templates and must never be included in an Application source. See [bootstrap/README.md](bootstrap/README.md) for the version inventory and [docs/README.md](docs/README.md) for runbooks.

## Agent rules

These rules apply to every task. When a rule conflicts with a task request, stop and ask.

- **Change state through Git only.** Do not run `kubectl apply`, `create`, `edit`, `patch`, `delete`, `scale`, `rollout restart`, or `helm install/upgrade` against resources that Argo CD manages. Direct changes either get reverted by `selfHeal` or leave the cluster drifted from Git. Make the change in this repository instead.
- **Read-only cluster access is fine.** Commands such as `kubectl get`, `describe`, `logs`, `events`, `kubectl kustomize`, `helm template`, `kubectl apply --dry-run=server`, and `argocd app get/diff` may run without asking, after confirming the context with `kubectl config current-context`.
- **Ask before anything that mutates the cluster or host.** This includes `argocd app sync`, manual Argo CD bootstrap steps, `systemctl start/stop/restart`, editing files under `/etc/rancher/k3s/` or `/var/lib/rancher/`, `pacman -Syu`, package installs, reboots, firewall changes, and deleting PVCs, namespaces, or Applications.
- **Never expose secret values.** Do not run `kubectl get secret -o yaml/json`, decode Secret data, print tokens, or read kubeconfig credentials. Verify secrets through resource status and workload behavior. Never write plaintext or base64-encoded Secret data, private keys, tokens, or kubeconfigs into the repository, commit messages, or logs.
- **Do not settle open decisions.** If a task depends on an item in [Open decisions](#open-decisions), present the options and trade-offs and wait for a choice. Record the decision in this guide once it is made.
- **Report verification honestly.** State which checks ran, which were skipped, and which need a cluster, credentials, or components that are not yet installed.

## Git workflow

- This is a private, single-maintainer repository. Work happens directly on `main`, with no topic branches or pull requests.
- Argo CD tracks `main`. A push to `main` can be deployed automatically, so treat every push as a deployment.
- Do not commit or push unless asked. Before pushing, run the rendering checks for every changed path and report the results.
- Keep each commit scoped to one service or platform component so that a single `git revert` rolls back one change cleanly.
- Use [Conventional Commits](https://www.conventionalcommits.org/) with the component as the scope: `<type>(<scope>): <summary>`. Common types are `feat`, `fix`, `chore`, `docs`, and `refactor`. Examples: `feat(whoami): add ingress route`, `chore(sealed-secrets): bump chart to 2.16.1`, `docs(agents): record ingress decision`.
- `stocks` deploys itself: after its tests pass on `main`, the stocks repository's GitHub Actions runs `deploy/apply_to_gitops.py`, requires `scripts/validate.py` to pass and `tests/` to show no new failures, then pushes one `chore(stocks): deploy <sha>` commit as `github-actions[bot]` with a fine-grained token limited to this repository (decided 2026-12-25). Pull before committing here. Change `apps/stocks/` in the stocks repository's `deploy/gitops/`, or the next deploy overwrites it; only its SealedSecrets are edited here.
- Never rewrite published history on `main` (no force push). Roll back with `git revert`.

## Stack

| Layer | Technology | Responsibility and status |
| --- | --- | --- |
| Host and cluster | Arch Linux, systemd, single-node K3s | Run K3s directly on the host as a systemd service. Use the embedded containerd runtime and the default SQLite datastore. |
| GitOps | Git, Argo CD | Manage service deployments and platform settings through declarative Applications that track a designated Git source. |
| Configuration | Kubernetes YAML, Kustomize, Helm | Use Kustomize for project-owned manifests. For third-party components, use upstream Helm charts through Argo CD multi-source Applications, with chart versions and values tracked in Git (see [Conventions](#conventions)). |
| Secrets | Sealed Secrets, kubeseal | Store encrypted SealedSecret resources in Git. The controller creates the corresponding Kubernetes Secrets in the cluster. |
| Service entry points | Kubernetes Service, Ingress, Traefik | One shared HTTP entry point. The K3s-packaged Traefik is disabled. Argo CD installs Traefik from the upstream Helm chart under `platform/traefik/`. Hostnames are centralized (see [Hostnames](#hostnames)); exposure scope is in [Network exposure](#network-exposure). Public traffic arrives through a Cloudflare Tunnel (`apps/cloudflared/`); TLS ends at Cloudflare. |
| Databases | CloudNativePG, Barman Cloud Plugin, cert-manager | PostgreSQL clusters run in their service's namespace (`apps/<name>/cluster.yaml`). Every cluster archives WAL and daily base backups to off-host object storage (Cloudflare R2) through the plugin; cert-manager issues the plugin's mTLS certificates (decided 2026-12-05). |
| Monitoring | Prometheus, Grafana | Planned. Installation method, retention, and alert coverage remain open. |
| Image scanning | Trivy | Planned. Scan timing, severity thresholds, and exception handling remain open. |
| Network isolation | Kubernetes NetworkPolicy | Candidate. Review expected traffic and verify policy enforcement before deciding on isolation rules and additional controls. |

Build images on a development machine or in CI and publish them to a registry the host can reach. K3s pulls and runs those images through its embedded containerd, authenticating with the host-level `registries.yaml` (see [Image registry access](#image-registry-access)). [K3s quick start](https://docs.k3s.io/quick-start) · [K3s datastore](https://docs.k3s.io/datastore)

## Component ownership

Every component has exactly one owner. Do not let Argo CD manage anything owned by K3s or the host, and do not hand-edit anything owned by Argo CD.

| Owner | Components | How to change |
| --- | --- | --- |
| Host (manual, documented in `bootstrap/`) | K3s binary and systemd unit, `/etc/rancher/k3s/config.yaml`, `/etc/rancher/k3s/registries.yaml`, host firewall, Arch packages | Update the tracked template in `bootstrap/k3s/`, then apply on the host during maintenance (requires asking first). |
| K3s packaged components | CoreDNS, ServiceLB (klipper-lb), local-path-provisioner, metrics-server, flannel, the embedded network policy controller | Change only through K3s configuration flags. Their versions follow the K3s version. |
| Argo CD | Traefik, Sealed Secrets, monitoring, and every service under `apps/` | Change in Git. |

Traefik's `LoadBalancer` Service is exposed on the host's ports 80 and 443 through ServiceLB. Mark Traefik's IngressClass as the cluster default in its Helm values so Ingresses without `ingressClassName` still route.

## Versions

Pin every version explicitly. Do not use version ranges, `latest`, or floating tags.

- **K3s**: `bootstrap/k3s/VERSION` holds the exact release, such as `v1.xx.y+k3s1`. Install and upgrade with the official install script and `INSTALL_K3S_VERSION` set from that file. Do not install K3s from pacman or the AUR, so that `pacman -Syu` never upgrades K3s as a side effect. Upgrading K3s also upgrades its packaged components; check the release notes for them.
- **Helm charts**: set an exact chart version in each Application's `targetRevision`.
- **Images**: use a digest or an immutable tag.
- **Client tools**: record the versions of `kubectl`, `helm`, `kubeseal`, and `argocd` in `bootstrap/README.md`. Keep `kubeseal` compatible with the deployed Sealed Secrets controller.

Current pins (not yet installed or host-tested; the full inventory is in [bootstrap/README.md](bootstrap/README.md)):

| Component | Version | Where pinned |
| --- | --- | --- |
| K3s | `v1.35.9+k3s1` (Kubernetes `1.35.9`) | `bootstrap/k3s/VERSION` |
| Argo CD | `v3.5.6` | `bootstrap/argocd/kustomization.yaml` |
| Traefik chart | `41.4.0` | `applications/platform-traefik.yaml` |
| Sealed Secrets chart | `2.20.0` (controller `0.40.0`) | `applications/platform-sealed-secrets.yaml` |
| cert-manager chart | `v1.21.3` | `applications/platform-cert-manager.yaml` |
| CloudNativePG chart | `0.29.2` (operator `1.30.2`) | `applications/platform-cloudnative-pg.yaml` |
| Barman Cloud Plugin chart | `0.9.0` (plugin `v0.16.0`) | `applications/platform-cloudnative-pg.yaml` (second source) |

Before the first install, re-check each pin against its upstream releases page for support and security status.

## Open decisions

Agents must not choose among these on their own (see [Agent rules](#agent-rules)). Move an item out of this list and into the relevant section once it is decided.

| Area | Undecided |
| --- | --- |
| Argo CD self-management | Whether Argo CD manages its own installation through a child Application after bootstrap. The entry point itself is decided: app-of-apps. |
| External access | How MCP's LAN-only access would be enforced if MCP ever needs a route (not needed while its callers run in the cluster). The website's domain and exposure are decided (see [Network exposure](#network-exposure)). |
| Image registry | Whether to add a pull-through cache on the host to survive registry outages at deploy time. Location (`ghcr.io`) and authentication (host-level `registries.yaml`) are decided. |
| CI | CI provider and which rendering checks run there. |
| Image scanning | When Trivy runs, severity thresholds, exception handling, and whether scans gate releases. |
| Monitoring | Prometheus and Grafana installation method, retention, and alert coverage. |
| Network isolation | Whether to adopt NetworkPolicy, and which rules. |

## Development and verification

- Before running cluster commands, use `kubectl config current-context` to confirm the intended target. On the Arch host, use `systemctl status k3s` to check the service and `sudo k3s kubectl get nodes` to verify that the node is `Ready`.
- Render changes with `kubectl kustomize <path>` or `helm template`, depending on the source. Use the chart version and values intended for deployment. Check namespaces, image references, labels, Service selectors, and ports.
- When the target cluster and its required CRDs are available, use `kubectl apply --dry-run=server` on the rendered manifests to check API compatibility and admission. Verify workload startup, connectivity, and configuration after sync.
- Check that Argo CD reports `Synced` and `Healthy` at the intended Git revision. For failures, review Application messages and Kubernetes Events. If Pods fail to start, check image pulls, probes, and required configuration.
- Match verification to the change. Record which checks ran and which require a cluster, credentials, or components that are still pending.

### Offline checks

These run on a development machine without cluster access. Run them on every changed path before pushing to `main`.

```sh
# YAML syntax and style
yamllint .

# Schema validation of rendered manifests, against the Kubernetes version in bootstrap/k3s/VERSION
kubectl kustomize <path> | kubeconform -strict -summary \
  -kubernetes-version <k8s-version> \
  -schema-location default \
  -schema-location 'https://raw.githubusercontent.com/datreeio/CRDs-catalog/main/{{.Group}}/{{.ResourceKind}}_{{.ResourceAPIVersion}}.json'

# Helm-based components: render with the pinned chart version and committed values, then validate the same way
helm template <release> <chart> --version <chart-version> -f <values.yaml> | kubeconform ...
```

- `<k8s-version>` is the K3s version without the `+k3s` suffix, for example `1.xx.y`.
- The CRDs catalog covers Argo CD `Application`, `SealedSecret`, and Traefik resources. If a CRD is missing there, add its schema under a local directory and pass it as another `-schema-location`. Do not use `-ignore-missing-schemas` to silence the gap.
- Commit a `.yamllint` config at the repository root. Record `yamllint` and `kubeconform` versions with the other client tools.

The local entry point is `python3 scripts/validate.py` for structural checks and `python3 scripts/validate.py --render` for required lint/render/schema checks. See [scripts/README.md](scripts/README.md) for dependencies, supported sources and limits. Structural success is not deployment acceptance. The full command fails when a required tool is unavailable; it never silently treats a skipped render as a pass. Templates are syntax-checked but not rendered or deployed.

## Project map

| Path | Purpose |
| --- | --- |
| `bootstrap/` | Host setup instructions and client tool versions (`README.md`), initial Argo CD installation, and `root-app.yaml`, the root Application applied once by hand. |
| `bootstrap/argocd/` | Manual Argo CD install source: pinned upstream manifest, `argocd` namespace, `argocd-cm` patch (annotation tracking, Application health). |
| `bootstrap/k3s/` | `VERSION`, and credential-free templates `config.yaml.example` and `registries.yaml.example` for the files under `/etc/rancher/k3s/`. |
| `applications/` | Child Application manifests, one file per component or service (`platform-<name>.yaml`, `app-<name>.yaml`). The root Application tracks this directory. |
| `components/hostnames/` | Kustomize Component holding every Ingress hostname in one file. |
| `apps/<service>/` | Manifests or Helm values for one service. Rendered by that service's child Application. |
| `platform/<component>/` | Manifests or Helm values for one shared component, such as `sealed-secrets`, `traefik`, or `monitoring`. |
| `docs/` | Runbooks, acceptance criteria, and verification records. |
| `docs/templates/` | Inactive `.yaml.example` service and Application skeletons; never registered directly. |
| `scripts/` | Read-only local structural and rendering/schema validation tools. |
| `tests/` | Offline sandbox tests: validator rules (`test_validate.py`), repository content and Argo CD behavior (`test_repository.py`), the K3s install wrapper (`test_install_k3s.py`). Run `python3 -m unittest discover -s tests`. |
| `requirements-dev.txt` | Exact Python dependency for local validation; no automatic package installation. |

### App-of-apps layout

```text
bootstrap/root-app.yaml        (applied once by hand; then automated, selfHeal, no prune)
  └─ tracks applications/
       ├─ platform-sealed-secrets.yaml  → platform/sealed-secrets/   wave -1
       ├─ platform-traefik.yaml         → platform/traefik/          wave -1
       └─ app-<service>.yaml            → apps/<service>/            wave 1
```

- Registering a component or service means adding one file under `applications/`. Do not put Application manifests inside `apps/` or `platform/`, so that the root Application and the child Applications never render the same object.
- The sync wave annotation goes on the child Application manifest in `applications/`.
- Child Applications carry the `resources-finalizer.argocd.argoproj.io` finalizer. Because the root does not prune, deleting a file in `applications/` only leaves that Application orphaned in the cluster. Decommissioning is a separate, approved step: delete the Application in Argo CD, which then cascades to all its resources. Confirm before either step.
- Assign shared resources a single owner so that two Applications do not reconcile the same object.
- The prepared root template uses a non-recursive directory source including only `*.yaml` in `applications/`. Keep child Application files directly in that directory; README files and `.example` templates are not resources.

## Conventions

### Naming

Use one DNS-1123 name (lowercase letters, digits, `-`) per service and reuse it everywhere:

| Location | Name |
| --- | --- |
| Directory | `apps/<name>/` |
| Application file | `applications/app-<name>.yaml` |
| Application `metadata.name` | `<name>` |
| Namespace | `<name>` |
| Main Deployment and Service | `<name>` |
| SealedSecret | `<name>-<purpose>`, such as `<name>-db` |

Platform components follow the same pattern: `platform/<component>/`, `applications/platform-<component>.yaml`, Application name `<component>`. Choose SealedSecret names carefully: under strict scope the ciphertext is bound to the name and namespace, so renaming requires resealing.

### Labels

- Project-owned resources carry `app.kubernetes.io/name`, `app.kubernetes.io/part-of`, and `app.kubernetes.io/managed-by: argocd`.
- Selectors use only `app.kubernetes.io/name`. Selectors are immutable, so never put changing values such as a version into them.
- Add common labels with Kustomize `labels:` and `includeSelectors: false`. Write selectors explicitly in each resource.
- Leave labels of Helm-rendered resources to the chart.
- `application.resourceTrackingMethod: annotation` is set in `argocd-cm` (by `bootstrap/argocd/argocd-cm-patch.yaml`), so Argo CD tracking never conflicts with the `app.kubernetes.io/instance` label that Helm charts set.

### Sync policy

Decided for the root and every child Application, and enforced by `scripts/validate.py`:

```yaml
syncPolicy:
  automated:
    selfHeal: true
    prune: false
```

- A push to `main` deploys automatically, and live drift is reverted.
- Resources removed from Git are **not** deleted from the cluster. Argo CD reports them as `OutOfSync` and requiring pruning. Deleting them is an approved manual step (`argocd app sync <app> --prune`, or deleting the object), never a side effect of an agent's commit.
- Add `retry` to Applications whose resources depend on CRDs from another Application.
- `automated.enabled: false` is rejected; it silently turns automated sync off.
- Every project Git source (path and `ref: values`) must use `REPOSITORY_URL` from `scripts/validate.py`, which must match `git remote get-url origin`. Only source fields the local renderer reproduces are allowed (`chart`/`helm.releaseName`/`helm.valueFiles`, `path`, `ref`; `directory` only on the root). `kustomize`, `plugin` and other Helm options are rejected until the renderer supports them, so local checks never pass on content Argo CD would render differently.
- The Application health check in `argocd-cm` reports a child Healthy only when no operation is running or failed, its last comparison matches the current spec (sources and destination), and it is Synced or OutOfSync only by resources awaiting prune. A status left from the previous version cannot release the next wave.

### Namespaces

- Every namespace is created by an explicit `Namespace` manifest with sync wave `-1`, owned by exactly one Application. `CreateNamespace=true` is not used; the validator rejects it.
- Kustomize services: `apps/<name>/namespace.yaml`.
- Helm components: `platform/<component>/extra/namespace.yaml`, delivered through the `extra/` source.
- `kube-system` belongs to K3s. Components installed there (Sealed Secrets) do not ship a Namespace manifest.
- `argocd` is created by the manual bootstrap source `bootstrap/argocd/namespace.yaml`.

### Hostnames

All Ingress hostnames live in `components/hostnames/hostnames.yaml`, one key per host. A service owns the key equal to its name and any `<name>-<suffix>` keys (for a second host, such as `status-ops`). A service Ingress uses the placeholder host `hostname.set-by-components-hostnames.invalid` and includes `../../components/hostnames` under `components:`; a Kustomize replacement fills in the real value. Never write a real hostname in any manifest, Helm values file or template outside that component (Markdown may mention current URLs). Each Ingress has exactly one rule and is named after its hostnames key.

`scripts/validate.py` enforces this:

- Only `Ingress` may route traffic. `IngressRoute`, `IngressRouteTCP/UDP` and Gateway API routes (`HTTPRoute`, `GRPCRoute`, `TLSRoute`, `TCPRoute`, `UDPRoute`) are rejected in sources and in rendered output, because their hosts cannot come from the component.
- Before rendering, an Ingress has exactly one rule with the placeholder host and no `defaultBackend`.
- After rendering (`--render`), every route is checked against the Application (or `apps/<name>`/`platform/<name>` path) that produced it: its hosts must be among that owner's own `hostnames.yaml` entries, catch-all rules are rejected, a LAN-only owner without enforcement may not render any route, and a registered Application must not use an undecided `.invalid` name.
- `hostnames.yaml` keys must each have exactly one replacement targeting the Ingress of the same name.
- Helm charts keep their bundled Ingress/IngressRoute disabled. A chart-based component that needs a route adds an Ingress under `platform/<component>/extra/` with the same placeholder mechanism.

Changing the domain in Git is a one-file change, but the website also bakes its canonical origin into the build (`site.yaml` in the site repository), so it must be rebuilt for the same domain; see [apps/web/README.md](apps/web/README.md). See [components/hostnames/README.md](components/hostnames/README.md).

### Directory layout

There is one environment, so do not use base/overlays. Introduce them only when a second environment exists.

Project-owned service:

```text
apps/<name>/
  kustomization.yaml
  namespace.yaml
  deployment.yaml
  service.yaml
  ingress.yaml
  sealedsecret-<name>-<purpose>.yaml
```

- One resource per file, named after its kind in lowercase.
- Generate ordinary settings with `configMapGenerator`, so content changes roll the Deployment. Because prune is disabled, earlier hashed ConfigMaps stay behind; set `generatorOptions.annotations` `argocd.argoproj.io/compare-options: IgnoreExtraneous` so they do not keep the Application OutOfSync, and remove them with the cleanup procedure in [docs/troubleshooting.md](docs/troubleshooting.md). The validator enforces the annotation.
- `secretGenerator` is rejected: it would put Secret data in Git. Use SealedSecrets.

Upstream Helm chart (platform components, or services packaged as charts):

```text
platform/<component>/
  values.yaml
  extra/            (Kustomize source for what the chart does not provide, such as namespace.yaml)
```

- The child Application uses multi-source: one source is the chart repository with an exact chart version, and a second source is this repository with `ref: values`, referenced from the first as `$values/platform/<component>/values.yaml`. If `extra/` exists, add it as a third source.
- Do not use Kustomize `helmCharts`. It requires `--enable-helm` in Argo CD and renders differently from `helm template`.
- Validate with `helm template` using the same chart version and `values.yaml` (see [Offline checks](#offline-checks)).

References: [multiple sources](https://argo-cd.readthedocs.io/en/stable/user-guide/multiple_sources/) and [resource tracking](https://argo-cd.readthedocs.io/en/stable/user-guide/resource_tracking/).

## Host bootstrap and GitOps deployment

1. Give the Arch host a stable LAN address, such as a DHCP reservation. Check the K3s host requirements. Copy `bootstrap/k3s/config.yaml.example` to `/etc/rancher/k3s/config.yaml`. It must include `disable: [traefik]` before the first K3s start, so the packaged Traefik is never installed. Copy `registries.yaml.example` to `/etc/rancher/k3s/registries.yaml` and fill in credentials on the host only.
2. Install K3s with `bootstrap/k3s/install-k3s.sh <reviewed installer>`, which passes `INSTALL_K3S_VERSION` from `bootstrap/k3s/VERSION` and refuses to run on a missing or malformed version. Enable the systemd service at boot. Verify the node is ready, then reboot during setup and confirm that the service starts automatically and the node returns to `Ready`. Allow ports 80 and 443 from the LAN in the host firewall.
3. Install Argo CD with `kubectl apply --server-side --force-conflicts -k bootstrap/argocd`. This pins the release and patches `argocd-cm` with annotation tracking and the `argoproj.io/Application` health check (required for cross-Application sync waves). Configure read-only Git access, then apply `bootstrap/root-app.yaml` once. From then on, the root Application reconciles child Application definitions from `applications/` according to its selected policy; each child reconciles workloads according to its own policy. Until Traefik is synced there is no ingress, so reach the Argo CD UI or API with `kubectl port-forward`. Host configuration, systemd, and the host firewall belong to the host setup and maintenance process. Argo CD manages resources inside the cluster.
4. Sync platform prerequisites before their dependents, using the mechanism in [Sync ordering](#sync-ordering). When Argo CD uses a Helm chart, Helm renders the manifests and Argo CD reconciles the resulting resources.
5. Change manifests, Kustomize settings, or Helm values in Git. Once the change reaches `main`, Argo CD applies it automatically (see [Sync policy](#sync-policy)). Removed resources must be pruned in a separate approved step.
6. To roll back a deployment, revert the relevant Git change and verify the resulting sync and service behavior. Recover persistent data through the applicable backup procedure.

References: [K3s requirements](https://docs.k3s.io/installation/requirements), [K3s configuration](https://docs.k3s.io/installation/configuration), [Argo CD declarative setup](https://argo-cd.readthedocs.io/en/stable/operator-manual/declarative-setup/), [cluster bootstrapping](https://argo-cd.readthedocs.io/en/stable/operator-manual/cluster-bootstrapping/), [automated sync](https://argo-cd.readthedocs.io/en/stable/user-guide/auto_sync/), and [Helm integration](https://argo-cd.readthedocs.io/en/stable/user-guide/helm/).

### Sync ordering

Use the `argocd.argoproj.io/sync-wave` annotation. Lower waves sync first, and Argo CD waits for each wave to become healthy before starting the next.

| Wave | Contents |
| --- | --- |
| `-1` | Platform prerequisites that provide CRDs or admission others depend on: Sealed Secrets, Traefik, cert-manager. |
| `0` | Other platform components: CloudNativePG with the Barman Cloud Plugin (needs cert-manager), later monitoring. |
| `1` | Services under `apps/`. |

- Inside one Application, waves order its resources. For example, a Namespace and its SealedSecrets can go in a lower wave than the Deployment that reads them.
- Across Applications, the root Application orders child Applications by the wave on each manifest in `applications/`. Argo CD does not assess Application health by default, so without the `argoproj.io/Application` health check in `argocd-cm` the root would not wait for a wave to become healthy.
- Every child syncs automatically, so the root waits for wave `-1` children to report `Synced` and `Healthy` before creating wave `1` children. The health check in `bootstrap/argocd/argocd-cm-patch.yaml` treats an unsynced child as `Progressing`. Verify the actual first-bootstrap ordering on the installed Argo CD release.
- Resources whose CRD comes from another Application, such as SealedSecrets or Traefik `IngressRoute`s, should set the sync option `SkipDryRunOnMissingResource=true` and rely on sync retry for the first bootstrap.

References: [sync waves](https://argo-cd.readthedocs.io/en/stable/user-guide/sync-waves/) and [Application health](https://argo-cd.readthedocs.io/en/stable/operator-manual/health/#argocd-app).

## Onboarding a service

Keep each service independently deployable and reversible. Each service project owns its source code, language, and build process. This repository owns its deployment contract.

| Item | Information to provide |
| --- | --- |
| Deployment identity | Service name, target namespace, Argo CD Application, and the Git path or chart source it tracks. |
| Image | Registry location and an explicit version, preferably a digest or immutable tag. Private registries authenticate through the host's `registries.yaml`; do not add `imagePullSecrets`. A new private registry requires a host change (see [Image registry access](#image-registry-access)). |
| Runtime | Workload type, required settings, dependencies, and container ports when relevant. Add resource requests, limits, and health probes as appropriate for long-running workloads. |
| Internal access | Use a `ClusterIP` Service when other workloads need to connect. Verify that its selector matches the intended Pods and that its target port is correct. |
| HTTP access | Add an Ingress when clients outside the cluster need HTTP access. Specify the hostname or path and backend Service. Check for route conflicts and verify the intended access scope from a client. |
| Configuration and secrets | Use ConfigMaps or deployment parameters for ordinary settings. Use SealedSecrets for sensitive values and document the expected Secret names and keys. |
| Persistent data | Document PVCs, storage needs, and the backup and restore procedure where persistence is required. |

Confirm that the cluster can pull the image, then add the manifests under `apps/<service>/` and register the service with `applications/app-<service>.yaml` (sync wave `1`). After sync, verify the workload's expected behavior. For a LAN HTTP endpoint, test the full route from a LAN client through Traefik and the Service to the workload. [K3s networking services](https://docs.k3s.io/networking/networking-services)

## Secrets and network security

- The controller runs in `kube-system` as `sealed-secrets-controller`, matching `kubeseal` defaults, so no `--controller-namespace` or `--controller-name` flags are needed.
- Seal values using the target cluster's public certificate. Under the default strict scope, the ciphertext is bound to the Secret name and namespace. Reseal before changing either.
- K3s encrypts Secrets at rest (`secrets-encryption: true` in `bootstrap/k3s/config.yaml.example`, enforced by `install-k3s.sh`). Datastore backups are copied off-host; the encryption key is backed up separately, so a datastore copy alone exposes no Secret. Root on the host can still read both.
- Commit SealedSecret ciphertext and references. Keep plaintext and base64-encoded Secret data, sealing private keys, credential-bearing kubeconfigs, server tokens, and registry tokens outside Git.
- Keep sealing key backups in access-controlled storage and refresh them after key renewal. When recovering existing SealedSecrets in a rebuilt cluster, restore the corresponding keys and verify that the controller can recreate the Secrets. Verify through resource status and workload behavior without printing secret values.

### Image registry access

- Service images are published to GitHub Container Registry, `ghcr.io/charlene-hsu/<image>`, by each service repository's own build. Private packages need a classic personal access token with only `read:packages`, entered on the host.
- Registry credentials and mirrors live in `/etc/rancher/k3s/registries.yaml` on the host and apply to every pull on the node. Workloads do not use `imagePullSecrets`.
- Git tracks only `bootstrap/k3s/registries.yaml.example`, with placeholders instead of credentials. Use a read-only pull token scoped to the needed repositories.
- K3s reads the file at startup. Changing it requires `systemctl restart k3s`, which briefly interrupts the API server; ask first. Verify with a test pull or a Pod that uses a private image.
- Because the credentials are node-wide, any workload on the node can pull from that registry. Revisit this if the cluster becomes multi-tenant.

### Network exposure

Decided exposure scope:

| Service | Scope | Current state |
| --- | --- | --- |
| Personal website (`web`) | Public | `wowkfccc.link` through a Cloudflare Tunnel (decided 2026-12-01). `cloudflared` runs in K3s with a remotely managed tunnel; its token is the SealedSecret `cloudflared-tunnel`. The tunnel's public hostnames are set in the Cloudflare dashboard and point at `http://traefik.traefik.svc.cluster.local:80`; TLS ends at Cloudflare. No router port is opened |
| Status page (`status`) | Public, plus an operators-only host | `status.wowkfccc.link` (public) and `ops.wowkfccc.link` (internal dashboard) through the same Cloudflare Tunnel (decided 2026-12-03). The ops hostname sits behind a Cloudflare Access application and is never cached; `internal-api` also verifies the Access JWT on every request. See [apps/status/README.md](apps/status/README.md) |
| Weekscope (`weekscope`) | Public | `scope.wowkfccc.link` through the same Cloudflare Tunnel (decided 2026-12-05). Sign-in and data are per-account inside the app; PostgreSQL runs in the cluster under CloudNativePG with backups in Cloudflare R2. See [apps/weekscope/README.md](apps/weekscope/README.md) |
| Stocks (`stocks`) | Public, allowlisted sign-in | `stock.wowkfccc.link` through the same Cloudflare Tunnel. The app only admits Google and GitHub accounts on its allowlist. Market data and holdings are SQLite files on local volumes; holdings are backed up daily to Cloudflare R2; sell alerts with stock names go to the owner's Discord channel. See [apps/stocks/README.md](apps/stocks/README.md) |
| MCP server (`mcp`) | Cluster-internal | No route. Its caller, the Discord bot, runs in K3s and uses the `mcp` Service. `scripts/validate.py` still rejects any route under `apps/mcp/`, because LAN-only enforcement is not chosen |
| Argo CD UI, Grafana, Traefik dashboard | Operators only | No Ingress; use `kubectl port-forward` bound to localhost |

Traefik serves every route on the same host ports 80/443 and selects by Host header. If those ports are ever reachable from the internet, a LAN-only route is reachable too unless something enforces the scope (a tunnel that forwards only public hostnames, an `IPAllowList` middleware with `externalTrafficPolicy: Local`, or a LAN-only entrypoint). Opening the host firewall or router to the internet is a host change that requires approval and its own review.

- Keep initial ingress testing on the LAN. NetworkPolicy remains pending. Before choosing rules, map required ingress, egress, DNS, monitoring, and dependency traffic. If policies are adopted, test both allowed and denied connections against the actual cluster implementation.

References: [Sealed Secrets](https://github.com/bitnami/sealed-secrets) and [Kubernetes NetworkPolicy](https://kubernetes.io/docs/concepts/services-networking/network-policies/).

## Operations and milestones

Detailed procedures live in `docs/`. Read the relevant file before working on these areas.

| Topic | Document |
| --- | --- |
| Arch and K3s updates, backup locations, recovery | [docs/host-maintenance.md](docs/host-maintenance.md) |
| Milestone acceptance criteria | [docs/definition-of-done.md](docs/definition-of-done.md) |
| Host and GitOps bootstrap, tool inventory | [bootstrap/README.md](bootstrap/README.md) |
| Decision options and missing deployment inputs | [docs/decisions.md](docs/decisions.md) |
| Service onboarding and template use | [docs/service-onboarding.md](docs/service-onboarding.md), [docs/templates/README.md](docs/templates/README.md) |
| Sealing, rotation and registry handling | [docs/secrets.md](docs/secrets.md) |
| Read-only troubleshooting | [docs/troubleshooting.md](docs/troubleshooting.md) |
| Verification record format and results | [docs/verification/README.md](docs/verification/README.md) |

- After the basic GitOps flow works, add the offline checks from [Development and verification](#development-and-verification) to CI, then Trivy image scanning.
- Before onboarding any workload with long-lived data, an off-host backup must exist and have been test-restored.

## Keeping this guide current

Update this guide in the same commit when the repository layout, sync policy, component ownership, pinned-version locations, or an open decision changes. Keep step-by-step runbooks in `docs/` and link them from here.
