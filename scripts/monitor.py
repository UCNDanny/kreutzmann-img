#!/usr/bin/env python3
"""Print a Markdown report of available updates, fixable and exploited vulnerabilities.

Usage: monitor.py IMAGE=TRIVY_JSON [...]
Prints nothing when there is nothing to act on.
"""
import json
from pathlib import Path
import sys

import dependencies
import exploits

# Derived from a version change; listing them separately only adds noise.
DERIVED = ('url', 'sha256', 'commit')

def leaves(value, prefix=''):
    if isinstance(value, dict):
        for key, child in value.items():
            yield from leaves(child, f'{prefix}.{key}' if prefix else key)
    elif isinstance(value, list) and all(isinstance(child, dict) and 'package' in child for child in value):
        for child in value:
            yield from leaves({k: v for k, v in child.items() if k != 'package'}, f'{prefix}.{child["package"]}')
    else:
        yield prefix, value

def updates():
    current = dict(leaves(json.loads(dependencies.LOCK.read_text())))
    available = dict(leaves(dependencies.resolve()))
    return [(key, current.get(key), value) for key, value in available.items()
            if current.get(key) != value and key.rsplit('.', 1)[-1] not in DERIVED]

def findings(image, report):
    for result in json.loads(Path(report).read_text()).get('Results', []):
        for vuln in result.get('Vulnerabilities') or []:
            if vuln.get('FixedVersion'):
                yield (image, vuln['VulnerabilityID'], vuln['Severity'], vuln['PkgName'],
                       vuln['InstalledVersion'], vuln['FixedVersion'])

def table(header, rows):
    lines = ['| ' + ' | '.join(header) + ' |', '|' + ' --- |' * len(header)]
    lines += ['| ' + ' | '.join(f'`{cell}`' for cell in row) + ' |' for row in rows]
    return '\n'.join(lines)

def main(scans):
    sections = []
    if rows := updates():
        sections.append('## Upstream updates\n\n' + table(('Input', 'Locked', 'Available'), rows)
                        + '\n\nThe dependency update PR applies these and merges itself once its checks pass.')
    rows = sorted({row for scan in scans for row in findings(*scan.split('=', 1))})
    if rows:
        sections.append('## Fixable vulnerabilities in published `:latest` images\n\n'
                        + table(('Image', 'Vulnerability', 'Severity', 'Package', 'Installed', 'Fixed'), rows)
                        + '\n\nDebian fixes, Keycloak library fixes and base refreshes arrive in the dependency '
                        'update PR, which merges itself once its checks pass.')
    if rows := exploits.exploitable(scans):
        sections.append('## Exploited or likely exploited findings in published `:latest` images\n\n'
                        + table(('Image', 'Vulnerability', 'CISA KEV', 'EPSS', 'Package'), rows)
                        + f'\n\nThese block the next release (KEV, or EPSS >= {exploits.EPSS_THRESHOLD}) '
                        'until fixed or covered by a reviewed not_affected statement in `vex/`.')
    if sections:
        print('\n\n'.join(sections))

if __name__ == '__main__':
    main(sys.argv[1:])
