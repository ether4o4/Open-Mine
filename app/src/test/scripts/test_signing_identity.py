"""Exercise retained-key preparation with disposable keys and validate update identity."""
import base64
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
import unittest


REPO = Path(__file__).resolve().parents[4]
SCRIPT = REPO / 'scripts/create_signing_key.sh'
IDENTITY_MODULE = REPO / 'scripts/update_identity.py'
spec = importlib.util.spec_from_file_location('openmine_update_identity', IDENTITY_MODULE)
identity = importlib.util.module_from_spec(spec)
spec.loader.exec_module(identity)


class RetainedSigning(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        for executable in ('keytool', 'openssl'):
            if not shutil.which(executable):
                raise RuntimeError('Signing tests require ' + executable)
        cls.fixtures = tempfile.TemporaryDirectory(prefix='openmine-signing-fixtures-')
        cls.fixture_root = Path(cls.fixtures.name)
        cls.password = 'disposable-fixture-password'
        cls.process_env = {key: value for key, value in os.environ.items()
                           if not key.startswith('OPEN_MINE_')}
        cls.keys = []
        for name in ('retained', 'unrelated'):
            key = cls.fixture_root / (name + '.p12')
            env = dict(cls.process_env, FIXTURE_SIGNING_PASSWORD=cls.password)
            subprocess.run(['keytool', '-genkeypair', '-keystore', str(key),
                            '-storetype', 'PKCS12', '-storepass:env', 'FIXTURE_SIGNING_PASSWORD',
                            '-keypass:env', 'FIXTURE_SIGNING_PASSWORD', '-alias', 'open-mine',
                            '-keyalg', 'RSA', '-keysize', '2048', '-validity', '2',
                            '-dname', 'CN=Disposable Signing Test', '-noprompt'],
                           env=env, check=True, capture_output=True, timeout=30)
            certificate = key.with_suffix('.der')
            subprocess.run(['keytool', '-exportcert', '-keystore', str(key),
                            '-storetype', 'PKCS12', '-storepass:env', 'FIXTURE_SIGNING_PASSWORD',
                            '-alias', 'open-mine', '-file', str(certificate)],
                           env=env, check=True, capture_output=True, timeout=30)
            cls.keys.append((key, certificate))
        cls.expected_certificate = hashlib.sha256(cls.keys[0][1].read_bytes()).hexdigest()
        for name in ('backup', 'recovery'):
            subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes',
                            '-keyout', str(cls.fixture_root / (name + '-private.pem')),
                            '-out', str(cls.fixture_root / (name + '-public.pem')),
                            '-subj', '/CN=Disposable Backup Test', '-days', '2'],
                           env=cls.process_env, check=True, capture_output=True, timeout=30)

    @classmethod
    def tearDownClass(cls):
        cls.fixtures.cleanup()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='openmine-signing-test-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / 'scripts').mkdir()
        (self.root / '.github').mkdir()
        (self.root / 'runner').mkdir(mode=0o700)
        for script in (SCRIPT, IDENTITY_MODULE):
            shutil.copyfile(script, self.root / 'scripts' / script.name)
        contract = json.loads((REPO / '.github/update-identity.json').read_text())
        contract['signer_certificate_sha256'] = self.expected_certificate
        (self.root / '.github/update-identity.json').write_text(json.dumps(contract))
        for name in ('backup', 'recovery'):
            shutil.copyfile(self.fixture_root / (name + '-public.pem'),
                            self.root / '.github' / ('signing-' + name + '-public.pem'))
        self.env_file = self.root / 'build.env'
        self.env_file.touch(mode=0o600)
        self.env = dict(self.process_env, RUNNER_TEMP=str(self.root / 'runner'),
                        GITHUB_ENV=str(self.env_file))

    def secrets(self, key_number=0, password=None):
        return {
            'OPEN_MINE_SIGNING_P12_BASE64': base64.b64encode(self.keys[key_number][0].read_bytes()).decode(),
            'OPEN_MINE_RETAINED_SIGNING_PASSWORD': self.password if password is None else password,
        }

    def prepare(self, values):
        result = subprocess.run(['bash', str(self.root / 'scripts/create_signing_key.sh')],
                                cwd=self.root, env=dict(self.env, **values),
                                capture_output=True, text=True, timeout=30)
        self.assertNotIn(self.password, result.stdout + result.stderr, 'Password appeared in process output')
        for name, value in values.items():
            if name == 'OPEN_MINE_SIGNING_P12_BASE64':
                self.assertNotIn(value, result.stdout + result.stderr, 'Keystore appeared in process output')
        return result

    def assert_rejected(self, values, message):
        result = self.prepare(values)
        self.assertNotEqual(0, result.returncode)
        self.assertIn(message, result.stdout + result.stderr)
        self.assertEqual('', self.env_file.read_text())
        self.assertFalse((self.root / 'verification/signing-backup.cms').exists())
        self.assertEqual([], list((self.root / 'runner').iterdir()), 'Failed preparation left a private key behind')

    def exported_store(self):
        values = dict(line.split('=', 1) for line in self.env_file.read_text().splitlines())
        self.assertTrue(values['OPEN_MINE_SIGNING_PASSWORD'] == self.password)
        store = Path(values['OPEN_MINE_SIGNING_STORE'])
        self.assertEqual(0o600, store.stat().st_mode & 0o777)
        self.assertEqual(0o700, store.parent.stat().st_mode & 0o777)
        return store

    def test_missing_key_stops_instead_of_generating_an_identity(self):
        self.assert_rejected({}, 'retained signing identity is required')

    def test_partial_credentials_stop_before_key_import(self):
        self.assert_rejected({'OPEN_MINE_SIGNING_P12_BASE64': self.secrets()['OPEN_MINE_SIGNING_P12_BASE64']},
                             'Both retained signing secrets are required')

    def test_wrong_password_does_not_export_or_replace_key(self):
        self.assert_rejected(self.secrets(password='wrong-disposable-password'), 'Cannot open the retained signing key')

    def test_unrelated_key_and_environment_pin_override_are_rejected(self):
        values = self.secrets(1)
        values['OPEN_MINE_EXPECTED_SIGNER_SHA256'] = hashlib.sha256(self.keys[1][1].read_bytes()).hexdigest()
        self.assert_rejected(values, 'does not match the delivered APK')

    def test_multiline_password_is_rejected_before_environment_export(self):
        self.assert_rejected(self.secrets(password='not-a-key-password\nEXTRA=value'), 'one environment-file line')

    def test_mixed_local_and_ci_credentials_are_rejected(self):
        values = dict(self.secrets(), OPEN_MINE_SIGNING_STORE=str(self.keys[0][0]),
                      OPEN_MINE_SIGNING_PASSWORD=self.password)
        self.assert_rejected(values, 'not both')

    def test_same_retained_key_is_reused_and_encrypted_backup_is_recoverable(self):
        stores = []
        for unused in range(2):
            self.env_file.write_text('')
            result = self.prepare(self.secrets())
            self.assertEqual(0, result.returncode, result.stderr)
            self.assertIn(self.expected_certificate, result.stdout)
            store = self.exported_store()
            stores.append(store)
            self.assertTrue(store.read_bytes() == self.keys[0][0].read_bytes(), 'Imported key bytes changed')
        self.assertNotEqual(stores[0], stores[1], 'Each preparation needs a private working directory')
        self.assertEqual('retained\n', (self.root / 'verification/signing-source.txt').read_text())
        backup = self.root / 'verification/signing-backup.cms'
        decrypted = subprocess.run(['openssl', 'cms', '-decrypt', '-binary', '-inform', 'DER',
                                    '-in', str(backup), '-recip', str(self.fixture_root / 'recovery-public.pem'),
                                    '-inkey', str(self.fixture_root / 'recovery-private.pem')],
                                   env=self.process_env, check=True, capture_output=True, timeout=30)
        with tarfile.open(fileobj=io.BytesIO(decrypted.stdout), mode='r:gz') as archive:
            self.assertEqual(['open-mine.p12', 'password.txt'], archive.getnames())
            self.assertTrue(archive.extractfile('open-mine.p12').read() == self.keys[0][0].read_bytes(),
                            'Backup did not retain the imported key')
            self.assertTrue(archive.extractfile('password.txt').read().decode() == self.password,
                            'Backup did not retain its password')

    def test_local_retained_store_has_the_same_pin_gate(self):
        result = self.prepare({'OPEN_MINE_SIGNING_STORE': str(self.keys[0][0]),
                               'OPEN_MINE_SIGNING_PASSWORD': self.password})
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertTrue(self.exported_store().read_bytes() == self.keys[0][0].read_bytes())


class UpdateEvidence(unittest.TestCase):
    def setUp(self):
        self.contract = identity.load_identity()
        self.evidence = {
            'package': self.contract['package'],
            'version_code': self.contract['baseline_version_code'] + 1,
            'version_name': '0.4.3-dev',
            'signer_certificate_sha256': self.contract['signer_certificate_sha256'],
            'update_identity': dict(self.contract),
            'update_signer_matches': True,
        }

    def test_higher_version_and_pinned_signer_are_update_compatible(self):
        self.assertEqual(self.contract, identity.validate_evidence(self.evidence, self.evidence['version_code']))

    def test_wrong_signer_or_package_cannot_be_reported_as_an_update(self):
        for field, value in (('signer_certificate_sha256', '0' * 64), ('package', 'com.example.other')):
            with self.subTest(field=field), self.assertRaises(ValueError):
                identity.validate_evidence(dict(self.evidence, **{field: value}))

    def test_baseline_or_lower_version_is_rejected(self):
        for version in (self.contract['baseline_version_code'], 1):
            with self.subTest(version=version), self.assertRaises(ValueError):
                identity.validate_evidence(dict(self.evidence, version_code=version))

    def test_version_must_match_ci_request(self):
        with self.assertRaisesRegex(ValueError, 'requested build version'):
            identity.validate_evidence(self.evidence, self.evidence['version_code'] + 1)

    def test_android_version_bounds_and_non_integer_inputs(self):
        self.assertEqual(2_100_000_000, identity.version_code('2100000000'))
        for value in (0, -1, 2_100_000_001, '', '1.0', '2e9', ' 13', '013', True, 13.5, None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                identity.version_code(value)

    def test_modified_baseline_or_unverified_evidence_is_rejected(self):
        changed = dict(self.contract, signer_certificate_sha256='0' * 64)
        for patch_values in ({'update_identity': changed}, {'update_signer_matches': False}):
            with self.subTest(fields=tuple(patch_values)), self.assertRaises(ValueError):
                identity.validate_evidence(dict(self.evidence, **patch_values))

    def test_release_names_cannot_contain_paths(self):
        with self.assertRaises(ValueError):
            identity.validate_evidence(dict(self.evidence, version_name='../wrong'))


if __name__ == '__main__':
    unittest.main(verbosity=2)
