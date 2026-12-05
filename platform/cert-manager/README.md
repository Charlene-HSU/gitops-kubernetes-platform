# cert-manager

Registered as `applications/platform-cert-manager.yaml`, wave `-1`.

| Setting | Value |
| --- | --- |
| Chart | `cert-manager` `v1.21.3` from `https://charts.jetstack.io` |
| Namespace | `cert-manager` (Pod Security restricted), created by `extra/namespace.yaml` |
| CRDs | installed by the chart (`crds.enabled`), kept on uninstall (`crds.keep`) |
| startupapicheck | disabled; Argo CD health gates the next wave instead of a Helm hook |
| Sync | automated, `selfHeal`, no `prune`, `ServerSideApply=true` |

Current consumer: the Barman Cloud Plugin in `cnpg-system`, which creates its own
self-signed `Issuer` and client/server `Certificate`s for mTLS with the
CloudNativePG operator. No public ACME issuer is configured; TLS for public
hostnames still ends at Cloudflare.

After sync, check the three Deployments are ready and the plugin's Certificates in
`cnpg-system` report `Ready=True`.

Sources: [chart values at v1.21.3](https://github.com/cert-manager/cert-manager/blob/v1.21.3/deploy/charts/cert-manager/values.yaml).
