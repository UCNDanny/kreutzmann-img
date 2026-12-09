#!/usr/bin/env python3
"""Verify a published image before deploying it: signatures, SBOMs, VEX and SLSA provenance.

Usage: verify.py ghcr.io/OWNER/IMAGE@sha256:... [--repo OWNER/REPO]
Needs cosign, slsa-verifier, gh and docker buildx. Checks the index and every platform image.
"""
import argparse
import json
import re
import subprocess
import sys

ISSUER = 'https://token.actions.githubusercontent.com'
ATTESTATIONS = ('spdxjson', 'cyclonedx', 'openvex')


def check(label, command):
    result = subprocess.run(command, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    print(('ok    ' if result.returncode == 0 else 'FAIL  ') + label, flush=True)
    if result.returncode:
        print(result.stderr.strip(), file=sys.stderr)
    return result.returncode == 0


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('image')
    parser.add_argument('--repo')
    args = parser.parse_args()
    if not re.fullmatch(r'[^@\s]+@sha256:[0-9a-f]{64}', args.image):
        sys.exit('Give the image by digest: NAME@sha256:...')
    repo = args.repo or subprocess.check_output(
        ['gh', 'repo', 'view', '--json', 'nameWithOwner', '--jq', '.nameWithOwner'], text=True).strip()
    # Read from GitHub, never a flag, so a public release is always held to every check.
    private = subprocess.check_output(['gh', 'api', f'repos/{repo}', '--jq', '.private'], text=True).strip() == 'true'
    identity = ['--certificate-identity',
                f'https://github.com/{repo}/.github/workflows/release.yml@refs/heads/main',
                '--certificate-oidc-issuer', ISSUER]
    name = args.image.split('@')[0]
    index = json.loads(subprocess.check_output(
        ['docker', 'buildx', 'imagetools', 'inspect', '--raw', args.image], text=True))
    platforms = [(f'{m["platform"]["os"]}/{m["platform"]["architecture"]}', f'{name}@{m["digest"]}')
                 for m in index.get('manifests', []) if m.get('platform', {}).get('os') != 'unknown']
    if not platforms:
        sys.exit(f'{args.image} is not a multi-platform index.')
    ok = check('index signature', ['cosign', 'verify', *identity, args.image])
    ok &= check('index SLSA Build L3 provenance',
                ['slsa-verifier', 'verify-image', args.image,
                 '--source-uri', f'github.com/{repo}', '--source-branch', 'main'])
    for platform, ref in platforms:
        ok &= check(f'{platform} signature', ['cosign', 'verify', *identity, ref])
        for kind in ATTESTATIONS:
            ok &= check(f'{platform} {kind} attestation',
                        ['cosign', 'verify-attestation', '--type', kind, *identity, ref])
        if private:
            print(f'skip  {platform} GitHub SLSA provenance (GitHub issues none for a private user repo)')
            continue
        ok &= check(f'{platform} SLSA provenance',
                    ['gh', 'attestation', 'verify', f'oci://{ref}', '--repo', repo,
                     '--signer-workflow', f'{repo}/.github/workflows/release.yml',
                     '--predicate-type', 'https://slsa.dev/provenance/v1'])
    print('\nVerified.' if ok else '\nVerification failed: do not deploy this digest.')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
