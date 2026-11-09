# Sealed Secrets

Pending: controller namespace, exact upstream chart version and sync policy.
No chart values or Application are activated here until those choices are made.

Deploy this prerequisite at wave `-1`. Keep kubeseal compatible with the chosen
controller and record its version in bootstrap/README.md. Never commit dummy
ciphertext or plaintext Secret manifests as a working deployment.

See the [secrets runbook](../../docs/secrets.md) for certificate handling,
strict-scope naming, status verification and backup requirements.
