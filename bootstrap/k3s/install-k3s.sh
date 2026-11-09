#!/bin/sh
# Install the pinned K3s release on the Arch host. Host mutation: run only after approval.
#
#   sudo bootstrap/k3s/install-k3s.sh /path/to/reviewed/install.sh
#
# Guarantees:
# - The version comes from bootstrap/k3s/VERSION next to this script, regardless of the
#   current directory, and must be an exact vX.Y.Z+k3sN release. A missing, empty or
#   malformed file aborts before the installer runs, so the installer can never fall
#   back to a channel (floating) version.
# - The K3s config must already disable the packaged Traefik and enable Secret
#   encryption at rest; both are hard to change after the first start.
# - The service is enabled and started only if the installer succeeded.
#
# Test hooks (used by tests/test_install_k3s.py): K3S_CONFIG_FILE overrides the config
# path; systemctl is resolved from PATH.
set -eu

fail() {
  echo "install-k3s: $*" >&2
  exit 1
}

[ "$#" -eq 1 ] || fail "usage: install-k3s.sh <reviewed installer script>"
installer=$1
[ -f "$installer" ] || fail "installer not found: $installer"

script_dir=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd) || fail "cannot locate script directory"
version_file="$script_dir/VERSION"
[ -r "$version_file" ] || fail "missing $version_file"
version=$(tr -d '[:space:]' < "$version_file") || fail "cannot read $version_file"
printf '%s\n' "$version" | grep -Eq '^v[0-9]+\.[0-9]+\.[0-9]+\+k3s[0-9]+$' \
  || fail "VERSION must be an exact release such as v1.35.9+k3s1"

config=${K3S_CONFIG_FILE:-/etc/rancher/k3s/config.yaml}
[ -r "$config" ] || fail "missing $config; copy bootstrap/k3s/config.yaml.example first"
grep -Eq '^disable:' "$config" && grep -Eq '^[[:space:]]*-[[:space:]]*traefik[[:space:]]*$' "$config" \
  || fail "$config must disable the packaged traefik before the first start"
grep -Eq '^secrets-encryption:[[:space:]]*true[[:space:]]*$' "$config" \
  || fail "$config must set secrets-encryption: true before the first start"

echo "install-k3s: installing K3s $version"
env INSTALL_K3S_VERSION="$version" \
  INSTALL_K3S_SKIP_START=true INSTALL_K3S_SKIP_ENABLE=true \
  INSTALL_K3S_EXEC=server sh "$installer" || fail "installer failed; service not started"

systemctl enable --now k3s || fail "systemctl could not enable and start k3s"
echo "install-k3s: k3s $version enabled and started"
