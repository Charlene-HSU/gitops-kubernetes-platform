# Service deployments

Registered: `web`, `status` and `cloudflared`. Source code and image builds belong to each
service's own repository. This directory holds deployment contracts only.

Use the [service onboarding runbook](../docs/service-onboarding.md) and
[reviewable templates](../docs/templates/README.md). Do not copy placeholders
into an active service directory. A bot or other outbound worker may need no
Service or Ingress; adapt resources to its actual runtime contract.
