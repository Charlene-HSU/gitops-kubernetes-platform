# Traefik

Registered as `applications/platform-traefik.yaml`, wave `-1`.

| Setting | Value |
| --- | --- |
| Chart | `traefik` `41.4.0` (Traefik `v3.7.12`) from `https://traefik.github.io/charts` |
| Namespace | `traefik`, created by `extra/namespace.yaml` |
| Service | `LoadBalancer` via K3s ServiceLB, host ports 80 and 443 |
| IngressClass | `traefik`, cluster default |
| Dashboard | disabled until management-interface access is decided |
| Sync | automated, `selfHeal`, no `prune`, `ServerSideApply=true` for the CRDs |

The Application has three sources: the chart, this repository as `ref: values`
for `values.yaml`, and `extra/` (Kustomize) for resources the chart does not
provide. Keep Helm resource labels under chart control.

In chart v41 the Service type lives at `service.spec.type`; the older
`service.type` key is no longer read. Re-check value keys whenever the chart
version changes.

After deployment, verify the packaged K3s Traefik is absent, the Service has the
host address as its LoadBalancer IP, endpoints are ready, and an approved route
works from a LAN client. Listening on 443 alone does not establish trusted TLS.

Sources: [chart values at v41.4.0](https://github.com/traefik/traefik-helm-chart/blob/v41.4.0/traefik/values.yaml),
[K3s ServiceLB](https://docs.k3s.io/networking/networking-services).
