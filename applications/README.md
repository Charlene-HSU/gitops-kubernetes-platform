# Child Applications

This directory is intentionally not deployable yet. No child Application has
been registered. The future root Application reads only `*.yaml` here, without
recursion; this README is not a Kubernetes resource.

Before adding an Application, resolve its source, exact chart version if any,
namespace ownership and sync policy. Use the templates in
[docs/templates](../docs/templates/README.md). Each child owns exactly one
component and carries the resources finalizer and the appropriate sync wave.

Deleting an Application file can cascade to all its resources when pruning is
enabled. Treat removal as decommissioning and obtain confirmation first.
