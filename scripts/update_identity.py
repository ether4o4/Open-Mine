"""Validate the public signing identity and version of updates to the delivered APK."""
import argparse
import hashlib
import json
from pathlib import Path
import re


IDENTITY_FILE = Path(__file__).resolve().parents[1] / '.github/update-identity.json'
MAX_VERSION_CODE = 2_100_000_000


def require(condition, message):
    if not condition:
        raise ValueError(message)


def load_identity():
    identity = json.loads(IDENTITY_FILE.read_text())
    require(identity.get('schema') == 1, 'Unsupported update identity schema')
    require(identity.get('package') == 'com.openmine', 'Unexpected update package')
    for field in ('signer_certificate_sha256', 'baseline_apk_sha256'):
        require(re.fullmatch(r'[0-9a-f]{64}', identity.get(field, '')) is not None,
                'Invalid public update identity: ' + field)
    require(re.fullmatch(r'[0-9a-f]{40}', identity.get('baseline_source_commit', '')) is not None,
            'Invalid baseline source commit')
    version = identity.get('baseline_version_code')
    require(type(version) is int and 0 < version < MAX_VERSION_CODE,
            'Invalid baseline version code')
    require(isinstance(identity.get('baseline_version_name'), str)
            and bool(identity['baseline_version_name']), 'Missing baseline version name')
    return identity


def version_code(value):
    if type(value) is int:
        result = value
    else:
        require(isinstance(value, str) and re.fullmatch(r'[1-9][0-9]*', value) is not None,
                'Version code must be a positive decimal integer')
        result = int(value)
    require(0 < result <= MAX_VERSION_CODE, 'Version code exceeds Android update bounds')
    return result


def validate_upgrade(package, version, signer, expected_version_code=None):
    identity = load_identity()
    require(package == identity['package'], 'APK package differs from the delivered app')
    require(signer == identity['signer_certificate_sha256'],
            'Signing certificate does not match the delivered APK; refusing an incompatible update')
    code = version_code(version)
    require(code > identity['baseline_version_code'],
            'Update version code must exceed the delivered baseline')
    if expected_version_code is not None:
        require(code == version_code(expected_version_code),
                'APK version code differs from the requested build version')
    return identity


def validate_evidence(evidence, expected_version_code=None):
    identity = validate_upgrade(evidence.get('package'), evidence.get('version_code'),
                                evidence.get('signer_certificate_sha256'), expected_version_code)
    require(evidence.get('update_identity') == identity, 'Artifact update identity evidence differs from the pinned baseline')
    require(evidence.get('update_signer_matches') is True, 'Artifact has no verified update signing identity')
    require(re.fullmatch(r'[0-9][A-Za-z0-9.+_-]{0,79}', evidence.get('version_name', '')) is not None,
            'Invalid APK version name')
    return identity


def verify_certificate(path):
    digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    require(digest == load_identity()['signer_certificate_sha256'],
            'Signing certificate does not match the delivered APK; recover its retained key instead of creating a new key')
    return digest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--certificate', required=True, type=Path, help='DER certificate exported by keytool')
    args = parser.parse_args()
    try:
        print('Pinned update signing identity verified:', verify_certificate(args.certificate))
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        parser.exit(1, str(exc) + '\n')


if __name__ == '__main__':
    main()
