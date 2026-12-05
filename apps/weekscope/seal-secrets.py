#!/usr/bin/env python3
"""Seal Weekscope's production Secrets (operator-run; see README.md).

Reads values from hidden prompts, never from arguments, files or the environment,
and passes them to kubeseal on stdin. Only SealedSecret ciphertext is written,
next to this script. Nothing secret is printed.

    python3 apps/weekscope/seal-secrets.py r2 oauth token-keys

Each argument seals one Secret; omit the ones you do not want to replace.
For token-keys, leave the prompt empty to generate a new Fernet key. A generated
key is written once to a 0600 file outside the repository so you can store it
in your password manager; delete that file afterwards.
"""

import base64
import getpass
import json
import os
import subprocess
import sys
from pathlib import Path

NAMESPACE = 'weekscope'
HERE = Path(__file__).resolve().parent
SECRETS = {
    'r2': ('weekscope-r2', ['access-key-id', 'secret-access-key']),
    'oauth': ('weekscope-oauth', [
        'google-client-id', 'google-client-secret',
        'github-client-id', 'github-client-secret',
        'google-data-client-id', 'google-data-client-secret',
    ]),
    'token-keys': ('weekscope-token-keys', ['token-encryption-keys']),
}
KEY_FILE = Path.home() / 'weekscope-token-encryption-key.txt'


def ask(key: str) -> str:
    value = getpass.getpass(f'{key}: ').strip()
    if key == 'token-encryption-keys' and not value:
        value = base64.urlsafe_b64encode(os.urandom(32)).decode()
        fd = os.open(KEY_FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, 'w') as handle:
            handle.write(value + '\n')
        print(f'  generated; saved once to {KEY_FILE} (mode 0600). Back it up, then delete it.')
    if not value:
        sys.exit(f'{key} must not be empty (nothing is echoed while pasting; paste once, then press Enter)')
    # R2 S3 credentials: 32-character access key ID, 64-character secret.
    expected = {'access-key-id': 32, 'secret-access-key': 64}.get(key)
    if expected and len(value) != expected:
        sys.exit(f'{key} should be {expected} characters, got {len(value)}; copy it again from the R2 token page')
    print(f'  received {len(value)} characters')
    return value


def seal(purpose: str) -> None:
    name, keys = SECRETS[purpose]
    print(f'{name}:')
    secret = {
        'apiVersion': 'v1',
        'kind': 'Secret',
        'metadata': {'name': name, 'namespace': NAMESPACE},
        'type': 'Opaque',
        'stringData': {key: ask(key) for key in keys},
    }
    result = subprocess.run(
        ['kubeseal', '--scope', 'strict', '--format', 'yaml'],
        input=json.dumps(secret).encode(),
        capture_output=True,
        check=False,
    )
    del secret
    if result.returncode != 0:
        sys.exit(f'kubeseal failed for {name} (exit {result.returncode}); check the controller and context')
    target = HERE / f'sealedsecret-{name}.yaml'
    target.write_bytes(result.stdout)
    print(f'  wrote {target.relative_to(HERE.parent.parent)}')


def main() -> None:
    purposes = sys.argv[1:]
    if not purposes or any(p not in SECRETS for p in purposes):
        sys.exit(f'usage: {sys.argv[0]} {{{",".join(SECRETS)}}}...')
    context = subprocess.run(['kubectl', 'config', 'current-context'],
                             capture_output=True, text=True, check=True).stdout.strip()
    print(f'Sealing for kubectl context {context!r}, namespace {NAMESPACE!r} (strict scope).')
    for purpose in purposes:
        seal(purpose)


if __name__ == '__main__':
    main()
