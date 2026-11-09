# Traefik

`values.yaml` implements the already-decided entry point: one replica,
LoadBalancer Service for K3s ServiceLB, default IngressClass `traefik`, and
published Service status for Kubernetes Ingress. The dashboard IngressRoute is
disabled pending management-interface access decisions.

The values keys were checked against upstream chart **41.4.0**. This is a
preparation baseline, not a claim that the chart has rendered or been installed.
The actual Application must pin its chart version and re-render these values.
No child Application is registered because sync policy and namespace creation
are still open.

Use the multi-source template with chart repository
`https://traefik.github.io/charts`, chart `traefik`, wave `-1`, release name
`traefik`, and `$values/platform/traefik/values.yaml`. Keep Helm resource labels
under chart control. Confirm no other workload owns host ports 80 or 443.

After deployment, verify the packaged K3s Traefik is absent, the Service has a
LoadBalancer address, endpoints are ready and an approved route works from a
LAN client. Listening on 443 alone does not establish trusted TLS.

Sources: [pinned chart values](https://github.com/traefik/traefik-helm-chart/blob/v41.4.0/traefik/values.yaml),
[K3s ServiceLB](https://docs.k3s.io/networking/networking-services).
