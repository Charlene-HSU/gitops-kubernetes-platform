# Secrets and registry operations

No secret values may appear in Git, logs, verification records or chat output.
Do not use `kubectl get secret -o yaml/json`, decode values or inspect kubeconfig
credentials. The agent verifies status and workload behavior only.

## Prepare the controller

Choose controller namespace, exact chart/controller version, matching kubeseal
version and the actual controller service name first. kubeseal defaults may not
match Helm naming; set the chart name or use explicit CLI flags consistently.
Deploy at wave `-1`, then verify controller readiness before sealing.

## Sealing procedure (operator credential handling)

1. Obtain the target controller's **public** sealing certificate through the
   approved operator workflow. Record the target cluster identity and fetch date;
   never confuse this certificate with controller private keys.
2. Confirm the final Secret name, namespace and key contract. Strict scope binds
   ciphertext to name and namespace; a rename requires resealing.
3. In a private workspace outside this checkout, prepare input without shell
   history/argument exposure or terminal output. Seal it with kubeseal using the
   target public certificate, strict scope and YAML output. Never create a
   plaintext Secret file inside this repository, even if ignored.
4. Copy only the resulting SealedSecret into `apps/<name>/`, with the final
   metadata and expected Secret template. Review that encryptedData contains
   ciphertext and no plaintext Secret document accompanies it.
5. Include it in Kustomize resources. Set a lower resource sync wave than the
   consuming workload if needed. If its CRD comes from another Application, use
   `SkipDryRunOnMissingResource=true` and the selected retry policy.
6. After authorized sync, check `SealedSecret` condition `Synced=True`, Events and
   consumer readiness/behavior. Do not retrieve the created Secret payload.

No credential-producing shell pipeline is provided because actual controller
identity, input source and key names are not yet known. This avoids encouraging
plaintext values in shell arguments or printed intermediates.

## Rotation and recovery

- Rotate the upstream credential, seal the new value for the same name/namespace,
  review and deploy through Git, then verify consumers and revoke the old value
  according to the provider's overlap rules.
- Updating a Secret does not automatically refresh environment variables in
  running containers. Plan an explicit Git change to the Pod template for such
  consumers, or use the workload's documented reload mechanism.
- Controller key renewal does not automatically re-encrypt every Git ciphertext.
  Retain needed historical private keys, and refresh protected off-host backups
  after renewal. Key compromise requires rotating affected upstream credentials.
- Key export/restore is a human-run secret-handling procedure. Verify recovered
  SealedSecrets through status and behavior; never output private key material.

## Registry credential changes

The host's `registries.yaml` is node-wide. Use a read-only pull token with the
smallest repository scope, edit the host file privately, then schedule an
approved K3s restart. Test a workload pull of the intended digest and check
Events for authentication, CA trust or architecture failures. Reusing an
already-cached image is not evidence that new credentials work.

Sources: [Sealed Secrets](https://github.com/bitnami-labs/sealed-secrets),
[K3s private registry configuration](https://docs.k3s.io/installation/private-registry).
