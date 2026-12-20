import hashlib
import importlib.util
import json
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('dependencies', ROOT / 'scripts/dependencies.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

class RepositoryTests(unittest.TestCase):
    def test_go_security_updates_never_downgrade_to_avoid_an_advisory(self):
        with patch.object(module, 'fetch', return_value=b'v1.1.0\nv1.2.0\nv1.3.0'), \
             patch.object(module, 'osv_affected', side_effect=lambda name, version: version != 'v1.1.0'):
            with self.assertRaisesRegex(ValueError, 'at or above v1.2.0'):
                module.latest_go_module('example.org/module', 'v1.2.0')

    def test_go_security_updates_choose_the_newest_unaffected_stable_version(self):
        with patch.object(module, 'fetch', return_value=b'v1.1.0\nv1.2.0\nv1.3.0\nv2.0.0-rc.1'), \
             patch.object(module, 'osv_affected', side_effect=lambda name, version: version == 'v1.3.0'):
            self.assertEqual(module.latest_go_module('example.org/module', 'v1.1.0'), 'v1.2.0')

    def test_base_defaults_match_the_lock(self):
        lock = json.loads((ROOT / 'dependencies.lock.json').read_text())
        for image in module.IMAGES:
            source = (ROOT / ('Dockerfile.' + image)).read_text()
            for name, ref in lock['bases'].items():
                match = re.search(r'^ARG ' + name.upper() + r'_IMAGE=(.+)$', source, re.M)
                if match:
                    self.assertEqual(match.group(1), ref)

    def test_build_inputs_are_pinned(self):
        lock = json.loads((ROOT / 'dependencies.lock.json').read_text())
        for image in lock['bases'].values():
            self.assertRegex(image, r'@sha256:[a-f0-9]{64}$')
        self.assertRegex(lock['go_fips_module'], r'^v\d+\.\d+\.\d+$')
        for name in module.IMAGES:
            args = module.build_args(name)
            dockerfile = (ROOT / ('Dockerfile.' + name)).read_text()
            declared = set(re.findall(r'^ARG (\w+)', dockerfile, re.M))
            self.assertFalse(set(args) - declared)
            self.assertFalse(declared - set(args) - {'TARGETOS', 'TARGETARCH'})
            for key, value in args.items():
                if key.endswith('SHA256'):
                    self.assertRegex(value, r'^[a-f0-9]{64}$')
    def test_actions_are_commit_pinned(self):
        for path in (ROOT / '.github/workflows').glob('*.yml'):
            for ref in re.findall(r'uses:\s*(\S+)', path.read_text()):
                # The SLSA builder refuses commit refs; it verifies its own release tag.
                if ref.startswith('slsa-framework/slsa-github-generator/'):
                    self.assertRegex(ref, r'@v\d+\.\d+\.\d+$')
                    continue
                self.assertRegex(ref, r'^[\w-]+/[\w-]+(/[\w-]+)*@[a-f0-9]{40}$')
    def test_keycloak_security_update_replacements_are_jars(self):
        lock = json.loads((ROOT / 'dependencies.lock.json').read_text())
        for update in lock['keycloak_security_updates']:
            self.assertTrue(update['file'].endswith('.jar'))
            if replacement := update.get('replacement_file'):
                self.assertTrue(replacement.endswith('.jar'))
                self.assertNotEqual(replacement, update['file'])
    def test_keycloak_pins_take_the_nearest_fix_and_keep_the_upstream_file(self):
        self.assertEqual(module.nearest_fix('33.6.0-jre', '32.0.0-jre, 33.7.2-jre, 34.0.0-jre'), '33.7.2-jre')
        self.assertIsNone(module.nearest_fix('2.0.0', '1.9.9'))
        lock = {'keycloak_security_updates': [{'file': 'g.a-1.0.0.jar', 'replacement_file': 'g.a-1.1.0.jar',
                                               'url': 'old', 'sha256': 'old'}]}
        vulns = [{'PkgPath': module.KEYCLOAK_LIBRARIES + 'g.a-1.1.0.jar', 'PkgName': 'g:a',
                  'InstalledVersion': '1.1.0', 'FixedVersion': '1.1.5, 1.2.0'},
                 {'PkgPath': module.KEYCLOAK_LIBRARIES + 'g.a-1.1.0.jar', 'PkgName': 'g:a',
                  'InstalledVersion': '1.1.0', 'FixedVersion': '1.1.3'},
                 {'PkgPath': 'opt/keycloak/providers/bc-fips.jar', 'PkgName': 'b:fips',
                  'InstalledVersion': '1.0', 'FixedVersion': '2.0'}]
        with tempfile.NamedTemporaryFile('w', suffix='.json') as report, \
             patch.object(module, 'fetch', return_value=b'jar') as fetch:
            json.dump({'Results': [{'Vulnerabilities': vulns}]}, report)
            report.flush()
            module.pin_keycloak(lock, report.name)
        fetch.assert_called_once_with('https://maven-central.storage-download.googleapis.com/maven2/g/a/1.1.5/a-1.1.5.jar')
        self.assertEqual(lock['keycloak_security_updates'], [
            {'file': 'g.a-1.0.0.jar', 'replacement_file': 'g.a-1.1.5.jar',
             'url': 'https://maven-central.storage-download.googleapis.com/maven2/g/a/1.1.5/a-1.1.5.jar',
             'sha256': hashlib.sha256(b'jar').hexdigest()}])
    def test_every_image_has_a_reviewed_openvex_document(self):
        for image in module.IMAGES:
            vex = json.loads((ROOT / f'vex/{image}.openvex.json').read_text())
            self.assertEqual(vex['@context'], 'https://openvex.dev/ns/v0.2.0')
            for statement in vex['statements']:
                self.assertIn(statement['status'], ('not_affected', 'affected', 'fixed', 'under_investigation'))
                self.assertTrue(statement['products'])
                if statement['status'] == 'not_affected':
                    self.assertTrue(statement.get('justification') or statement.get('impact_statement'))
    def test_exploit_gate_blocks_kev_and_high_epss_only(self):
        spec = importlib.util.spec_from_file_location('exploits', ROOT / 'scripts/exploits.py')
        exploits = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(exploits)
        vulns = [{'VulnerabilityID': cve, 'PkgName': 'p'} for cve in ('CVE-1-1', 'CVE-1-2', 'CVE-1-3')]
        def fetch(url):
            if url == exploits.KEV:
                return {'vulnerabilities': [{'cveID': 'CVE-1-1'}]}
            return {'data': [{'cve': 'CVE-1-2', 'epss': '0.5'}, {'cve': 'CVE-1-3', 'epss': '0.01'}]}
        with tempfile.NamedTemporaryFile('w', suffix='.json') as report, patch.object(exploits, 'fetch', fetch):
            json.dump({'Results': [{'Vulnerabilities': vulns}]}, report)
            report.flush()
            rows = exploits.exploitable([f'img={report.name}'])
        self.assertEqual([row[1] for row in rows], ['CVE-1-1', 'CVE-1-2'])
    def test_keycloak_inputs_cover_every_locked_download_for_the_platform(self):
        lock = json.loads((ROOT / 'dependencies.lock.json').read_text())
        found = dict(module.inputs('keycloak', 'linux/arm64'))
        self.assertIn(lock['keycloak']['url'], found)
        for provider in lock['bcfips'].values():
            self.assertEqual(found[provider['url']], provider['sha256'])
        for update in lock['debian_security_updates']:
            self.assertIn(update['debs']['arm64']['url'], found)
            self.assertNotIn(update['debs']['amd64']['url'], found)
    def test_fetch_waits_out_rate_limits_and_honours_retry_after(self):
        import email.message
        import urllib.error
        headers = email.message.Message()
        headers['Retry-After'] = '7'
        limited = urllib.error.HTTPError('u', 429, 'Too Many Requests', headers, None)
        response = unittest.mock.MagicMock()
        response.__enter__.return_value.read.return_value = b'ok'
        with patch.object(module.urllib.request, 'urlopen', side_effect=[limited, response]), \
             patch.object(module.time, 'sleep') as sleep:
            self.assertEqual(module.fetch('https://example.org/a'), b'ok')
        sleep.assert_called_once_with(7)
        missing = urllib.error.HTTPError('u', 404, 'Not Found', email.message.Message(), None)
        with patch.object(module.urllib.request, 'urlopen', side_effect=missing), \
             patch.object(module.time, 'sleep') as sleep, self.assertRaises(urllib.error.HTTPError):
            module.fetch('https://example.org/a')
        sleep.assert_not_called()
    def test_no_broad_health_bypass(self):
        compose = (ROOT / 'docker-compose.yml').read_text()
        self.assertNotIn('SKIP_AUTH_ROUTES', compose)
        self.assertNotIn('sslmode=require', compose)
        self.assertNotIn('9000:9000', compose)

if __name__ == '__main__':
    unittest.main()
