#!/usr/bin/env python3
"""Seal the stocks Secrets (operator-run; see README.md).

Reads values from prompts, never from arguments, files or the environment, and passes
them to kubeseal on stdin. Only SealedSecret ciphertext is written, next to this script.
Secrets are read without echo. The allowlist is shown while typing, because a typo there
locks you out, and so is the Discord channel ID; neither is printed again.

    python3 apps/stocks/seal-secrets.py oauth access r2 discord

Each argument seals one Secret; omit the ones you do not want to replace. For discord,
press Enter at both prompts to turn sell alerts off.
"""

import getpass
import json
import re
import subprocess
import sys
from pathlib import Path

NAMESPACE = 'stocks'
HERE = Path(__file__).resolve().parent
SECRETS = {
    'oauth': ('stocks-oauth', ['google-client-id', 'google-client-secret', 'github-client-id', 'github-client-secret']),
    'access': ('stocks-access', ['allowed-google-emails', 'allowed-github-users']),
    'r2': ('stocks-r2', ['access-key-id', 'secret-access-key']),
    'discord': ('stocks-discord', ['bot-token', 'channel-id']),
}
OPTIONAL = {'discord'}  # all values blank turns the feature off
# What each value looks like, so a paste mistake is caught before it reaches the cluster.
FORMATS = {
    'google-client-id': (r'[\w-]+\.apps\.googleusercontent\.com', 'ends with .apps.googleusercontent.com'),
    'allowed-google-emails': (r'[^@\s,]+@[^@\s,]+(,[^@\s,]+@[^@\s,]+)*', 'full addresses separated by commas'),
    'allowed-github-users': (r'[A-Za-z0-9-]{1,39}(,[A-Za-z0-9-]{1,39})*', 'user names or numeric IDs separated by commas'),
    'access-key-id': (r'\S{32}', '32 characters; copy it again from the R2 token page'),
    'secret-access-key': (r'\S{64}', '64 characters; copy it again from the R2 token page'),
    'bot-token': (r'[\w-]+\.[\w-]+\.[\w-]+', 'three parts joined by dots, from the Bot page; not the client secret or public key'),
    'channel-id': (r'[0-9]{15,20}', 'digits only; right-click the channel and choose Copy Channel ID'),
}


def ask(key: str, optional: bool = False) -> str:
    if key == 'allowed-github-users':
        print('  Use numeric IDs (field "id" of https://api.github.com/users/<name>): after a rename anyone can take the old name.')
    if key.startswith('allowed-') or key == 'channel-id':
        value = re.sub(r'\s*,\s*', ',', input(f'{key}: ').strip())
    else:
        value = getpass.getpass(f'{key} (hidden): ').strip()
    if not value:
        if optional:
            return value
        sys.exit(f'{key} must not be empty (nothing is echoed while pasting; paste once, then press Enter)')
    pattern, hint = FORMATS.get(key, (r'\S+', 'no spaces'))
    if not re.fullmatch(pattern, value):
        sys.exit(f'{key} has an unexpected format: {hint}')
    print(f'  received {len(value)} characters')
    return value


def seal(purpose: str) -> None:
    name, keys = SECRETS[purpose]
    print(f'{name}:')
    values = {key: ask(key, purpose in OPTIONAL) for key in keys}
    if any(values.values()) and not all(values.values()):
        sys.exit(f'{" and ".join(keys)} go together: fill in both, or leave both blank to turn {purpose} off')
    if not any(values.values()):
        print(f'  left blank: {purpose} is off')
    secret = {
        'apiVersion': 'v1',
        'kind': 'Secret',
        'metadata': {'name': name, 'namespace': NAMESPACE},
        'type': 'Opaque',
        'stringData': values,
    }
    result = subprocess.run(['kubeseal', '--scope', 'strict', '--format', 'yaml'],
                            input=json.dumps(secret).encode(), capture_output=True, check=False)
    del secret, values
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
