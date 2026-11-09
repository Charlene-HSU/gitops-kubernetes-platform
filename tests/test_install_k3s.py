"""Sandbox tests for bootstrap/k3s/install-k3s.sh.

The script runs against a copy of itself in a temporary directory, with a stub
installer and a stub `systemctl` on PATH. Nothing touches the real host.
"""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'bootstrap/k3s/install-k3s.sh'
CONFIG = 'disable:\n  - traefik\nwrite-kubeconfig-mode: "0600"\nsecrets-encryption: true\n'


class InstallK3sScript(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.k3s_dir = self.tmp / 'bootstrap/k3s'
        self.k3s_dir.mkdir(parents=True)
        shutil.copy(SCRIPT, self.k3s_dir / 'install-k3s.sh')
        self.log = self.tmp / 'calls.log'
        self.config = self.tmp / 'config.yaml'
        self.config.write_text(CONFIG)
        bin_dir = self.tmp / 'bin'
        bin_dir.mkdir()
        systemctl = bin_dir / 'systemctl'
        systemctl.write_text(f'#!/bin/sh\necho "systemctl $*" >> "{self.log}"\n')
        systemctl.chmod(0o755)
        self.path = f'{bin_dir}{os.pathsep}{os.environ["PATH"]}'
        self.installer = self.write_installer(0)

    def write_installer(self, exit_code):
        installer = self.tmp / f'installer-{exit_code}.sh'
        installer.write_text(
            f'echo "installer version=$INSTALL_K3S_VERSION skip_start=$INSTALL_K3S_SKIP_START '
            f'skip_enable=$INSTALL_K3S_SKIP_ENABLE exec=$INSTALL_K3S_EXEC" >> "{self.log}"\n'
            f'exit {exit_code}\n')
        return installer

    def run_script(self, *args, version='v1.35.9+k3s1\n', cwd=None):
        if version is not None:
            (self.k3s_dir / 'VERSION').write_text(version)
        env = {**os.environ, 'PATH': self.path, 'K3S_CONFIG_FILE': str(self.config)}
        return subprocess.run(['sh', str(self.k3s_dir / 'install-k3s.sh'), *args],
                              cwd=cwd or self.tmp, env=env, capture_output=True, text=True)

    def calls(self):
        return self.log.read_text().splitlines() if self.log.exists() else []

    def test_installs_exact_version_then_starts_service(self):
        result = self.run_script(str(self.installer), cwd='/')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.calls(), [
            'installer version=v1.35.9+k3s1 skip_start=true skip_enable=true exec=server',
            'systemctl enable --now k3s'])

    def test_bad_versions_never_reach_the_installer(self):
        for version in (None, '', '\n', 'latest', 'v1.35', 'v1.35.9', 'stable', '$(id)', 'v1.35.9+k3s1 extra'):
            with self.subTest(version=version):
                version_file = self.k3s_dir / 'VERSION'
                if version_file.exists():
                    version_file.unlink()
                if self.log.exists():
                    self.log.unlink()
                result = self.run_script(str(self.installer), version=version)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(self.calls(), [], 'installer or systemctl ran with a bad version')

    def test_failed_install_does_not_start_service(self):
        result = self.run_script(str(self.write_installer(3)))
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(len(self.calls()), 1)
        self.assertTrue(self.calls()[0].startswith('installer '))

    def test_config_must_disable_packaged_traefik(self):
        for config in ('write-kubeconfig-mode: "0600"\nsecrets-encryption: true\n',
                       'disable:\n  - servicelb\nsecrets-encryption: true\n', None):
            with self.subTest(config=config):
                if config is None:
                    self.config.unlink()
                else:
                    self.config.write_text(config)
                result = self.run_script(str(self.installer))
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(self.calls(), [])

    def test_config_must_enable_secrets_encryption(self):
        for config in ('disable:\n  - traefik\n', 'disable:\n  - traefik\nsecrets-encryption: false\n',
                       'disable:\n  - traefik\n# secrets-encryption: true\n'):
            with self.subTest(config=config):
                self.config.write_text(config)
                result = self.run_script(str(self.installer))
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('secrets-encryption', result.stderr)
                self.assertEqual(self.calls(), [])

    def test_requires_existing_installer_argument(self):
        for args in ((), (str(self.tmp / 'missing.sh'),), (str(self.installer), 'extra')):
            with self.subTest(args=args):
                self.assertNotEqual(self.run_script(*args).returncode, 0)
                self.assertEqual(self.calls(), [])

    def test_repository_config_template_satisfies_the_script(self):
        self.config.write_text((ROOT / 'bootstrap/k3s/config.yaml.example').read_text())
        self.assertEqual(self.run_script(str(self.installer)).returncode, 0)


if __name__ == '__main__':
    unittest.main()
