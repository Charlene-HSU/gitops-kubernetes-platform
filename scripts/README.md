# Repository validation

From the repository root:

```sh
python3 scripts/validate.py
python3 -m unittest discover -s tests -v
python3 scripts/validate.py --render
```

The first command checks local inline Markdown links, YAML syntax (including
`.example` files), duplicate keys, unresolved active placeholders, some image
pinning rules, Application placement, child finalizers/waves and chart source
conventions. It requires Python 3.9+ and PyYAML. It reads Git-tracked and
non-ignored untracked files, including staged/unstaged working-tree contents.
It never reads kubeconfig or invokes cluster operations.

`--render` additionally requires yamllint and, as needed, kubectl, Helm and
kubeconform. A missing tool or failed renderer returns nonzero. Templates are
not deployed or rendered. Active Applications and every Kustomize path under
apps/, platform/ and bootstrap/ are rendered and schema-validated. Chart-only
preparation values without an Application are not rendered automatically.

Helm rendering uses the Application's chart repository, exact version, release
name, namespace and `$values/` files, includes CRDs and sets the K3s Kubernetes
version. Only `releaseName` and `valueFiles` Helm options are implemented;
additional options fail explicitly rather than producing a misleading render.
Git sources must point to this checkout of the repository; external Git
manifest/value sources are not supported by this workflow. Run from the desired
Git revision; this validates working-tree content, not remote `main`.

kubeconform uses the default Kubernetes schemas and the CRDs catalog. Add missing
CRD schemas under `schemas/<group>/<kind>_<apiVersion>.json`. Missing schemas
are errors; they are never silently ignored. Chart fetches and uncached schemas
need internet access even though no cluster is contacted.

Tool failure output is suppressed because renderers may include Secret bodies.
Reproduce the named command locally when investigating, keep output in private
storage and sanitize any report. This checker rejects project Secret data; it
is not a comprehensive secret scanner. Rendered Secret payloads are rejected as
well; if an upstream component requires chart-generated Secret data, review that
requirement and extend the validation workflow explicitly before adoption.

An explicit tag can be syntactically pinned while still being mutable in the
registry; only a digest binds content. Cluster behavior, service contracts,
chart compatibility, resource sizing and registry tag immutability need separate
review. A passing structural check is not deployment acceptance.

## Offline sandbox tests

`tests/test_repository.py` runs against the real repository files with only
Python and PyYAML. It simulates what Argo CD would do and guards against drift:

- Root directory source (non-recursive `*.yaml`) yields only child Applications.
- Every Application uses the decided sync policy and this repository's URL.
- Sync waves: platform before services; CRD consumers (SealedSecret,
  IngressRoute) come after their provider and set `SkipDryRunOnMissingResource`.
- Each namespace has exactly one owning Namespace manifest; `kube-system` has none.
- The Application health Lua in `argocd-cm` is executed through a small
  translator for its restricted Lua subset (unknown constructs fail the test).
- Pinned versions in files match `AGENTS.md` and `bootstrap/README.md`;
  K3s stays on a supported minor line.
- Templates still pass the policy once placeholders are filled.
- No plain Secret data; credential files are ignored by Git.

These tests do not render Helm charts or the remote Argo CD manifest, and do not
check API schemas. That still requires `--render` and testing on the Arch host.

## Render pipeline and install script sandboxes

`tests/test_repository.py` (`RenderPipelineSandbox`) runs `validate.render()`
on the real repository, and on scratch copies with injected mistakes, with
kubectl, Helm, kubeconform and yamllint replaced by an in-process Kustomize
emulator (resources, components, replacements, namespace). Chart output is not
available offline, so Helm sources render as empty.

`tests/test_install_k3s.py` runs `bootstrap/k3s/install-k3s.sh` in a temporary
directory with a stub installer and a stub `systemctl`.
