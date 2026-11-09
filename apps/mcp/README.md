# mcp — MCP server (placeholder)

Status: **slot reserved only.** The server is still being built; how it runs in
the cluster will be decided once it exists.

Already fixed:

- Name `mcp` for namespace, workload, Service and Ingress.
- LAN-only access. The hostname comes from `hostnames.yaml` key `mcp`.

To decide when the server is ready: transport (HTTP/SSE or streamable HTTP),
port and health check, authentication even on the LAN, required Secrets, state,
and how LAN-only access is enforced at Traefik (see `docs/decisions.md`).
