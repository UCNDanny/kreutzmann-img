# Security scope and evidence

Status: **hardened; not assessed or certified**. The CIS Docker Benchmark image
controls (section 4) are met and self-checked. `compliance/control-matrix.csv` also maps
NIST SP 800-190, NIST SP 800-218 (SSDF), SLSA, SBOM, VEX, KEV/EPSS, SCAP/OVAL and CNSA,
marking each row self-checked, partial, not met or not applicable.

CIS/STIG compliance is not a property inferred from a small image or a vulnerability
scan. FIPS validation concerns exact modules and their Security Policies, including
operating environments and approved use. No badges or compliance labels are emitted.

## Implemented image/runtime controls

| Control | Implementation | Boundary |
| --- | --- | --- |
| Fixed non-root identity | UID/GID 65532 gateway and OpenBao; 1000 Keycloak | Images and Compose |
| No web console | OpenBao built without the `ui` tag; smoke test fails on any build tag | Image |
| No build toolchain in final image | Multi-stage source builds | Images |
| Health check | `HEALTHCHECK` runs `/usr/bin/healthcheck` (FIPS build) against `HEALTHCHECK_URL` | Image; Railway uses its own health checks |
| No setuid/setgid files | Smoke test fails on any such file | Images |
| Immutable application files | Smoke test fails on any world-writable path or any file owned by the runtime user; it may own only its data directories | Images |
| SLSA Build L3 provenance | The official SLSA container builder signs each index's provenance in its own isolated workflow; CI verification checks it with `slsa-verifier` | Release from `main` |
| `COPY` only | Remote inputs fetched with `curl` and verified with `sha256sum` | Build stages |
| Read-only root filesystem | Compose and smoke test | Railway enforcement unverified |
| Dropped capabilities / no privilege escalation | Compose and smoke test | Railway enforcement unverified |
| Restricted temporary storage | Owned bounded tmpfs with noexec/nosuid/nodev | Compose and smoke test |
| Verified build inputs | Digest-pinned bases and checksum-pinned archives/JARs | Distroless runtime digests in dependencies.lock.json |
| Authenticated database TLS | Explicit JDBC verify-full + CA path | Requires live certificate/hostname test |
| Supply-chain evidence | Native builds, fix-available CVE gate at all severities, Cosign signing plus SPDX, CycloneDX and OpenVEX attestations on every image; GitHub-native SLSA provenance only on a public/Enterprise repo | GitHub Actions must run in user's repo |
| Exploit-aware gate | Any finding in CISA KEV or with EPSS >= 0.1 blocks a release, fixed or not, until fixed or covered by a reviewed `not_affected` statement in `vex/` | Daily feeds; monitor reports them |
| No embedded secrets | Trivy secret scanner in the release gate | Images |
| Deployment verification | The release's `verify` job and the daily monitor check signatures, SBOMs, VEX and provenance against this repository's release workflow (`scripts/verify.py`, also `make verify` locally) | Railway cannot enforce it; deploy only digests the release summary shows as verified |
| Code and workflow analysis | CodeQL `security-extended` (Go, Java, Python, Actions), zizmor workflow audit, OpenSSF Scorecard | Repository |
| Source protection | Ruleset on `main`; secret scanning with push protection | Repository settings |
| Public access boundary | Private upstreams, only gateway app domain | Operator must verify Railway exposure |

`compliance/control-matrix.csv` maps these controls to the CIS Docker Benchmark section 4
identifiers with their evidence. Before an assessment, confirm the benchmark revision and
have the rows checked independently; host, daemon and runtime sections are out of image scope.
Host requirements do not become image requirements simply because an OS is in the image.
Do not add host daemons or kernel settings to a distroless image to appease a scanner.

## Cryptography

- oauth2-proxy, OpenBao and the health check build with `GOFIPS140=v1.0.0` and
  `CGO_ENABLED=0`, which turns FIPS mode on by default. Go Cryptographic Module v1.0.0 is
  FIPS 140-3 validated under CMVP certificate 5247 (active as of November 2026). Check its
  Security Policy against the actual operating environment before use in an assessed system.
- Go's module mode does not prove every oauth2-proxy or OpenBao dependency or operation is inside
  that module's boundary. A complete cryptographic call-path audit is outstanding.
  Do not use `GODEBUG=fips140=only` as a production substitute for that assessment.
- Keycloak uses the BCFIPS versions declared by the pinned release POM and strict
  mode. The smoke test confirms `Approved Mode` initialization before an intentional
  unreachable-database exit; it does not claim a working database-backed login or an
  assessed host.
- BCFIPS uses its Java implementation on both architectures so AMD64 does not
  extract executable JNI libraries into the non-executable `/tmp` mount.
- Keycloak's supported FIPS setup has JVM and host requirements. `FIPS-JVM: unknown`
  on a non-qualified host is **not a passing compliance result**, even if the BCFIPS
  provider reports Approved Mode.
- BCFIPS certificate applicability, Java build, other crypto providers, JDBC TLS,
  AMD64/ARM64 environments, and Railway's host/edge/database remain unassessed.
- A Let's Encrypt server certificate does not establish FIPS qualification of the TLS
  implementation serving it. Define whether the external edge/database are in scope.

Do not auto-upgrade cryptographic module identities under an existing validation claim.
A dependency PR may update BCFIPS versions to match Keycloak, but requires human review
of the corresponding certificates and operating conditions. If the combination cannot
be qualified on Railway, the deployment cannot be called compliant there.

## VEX statements

`vex/<image>.openvex.json` holds the only exclusions any scan applies. Add a
`not_affected` statement only after reviewing the code path, with a justification
and the evidence; never generate one automatically to make a gate pass. Unfixed
findings without a statement stay visible in the scan artifacts and
`compliance/vulnerability-findings.csv`.

## Not met, and why

- CNSA 2.0: algorithms are FIPS-approved, but the CNSA suite is not enforced, and public
  TLS terminates at the hosting edge.
- NIST SP 800-190 4.1.3: inputs are pinned and verified, but image contents are not
  malware-scanned.
- SSDF PW.7: code is analysed automatically; no second person reviews changes.

## Required assessment records

Record benchmark/STIG version, control ID, scope, implementation, evidence, status,
owner, and exception expiry. `not assessed` is not `pass`; `not applicable` needs a
rationale. Scan results alone do not complete manual/operational controls. Qualify each
architecture independently on a permitted operating environment; QEMU is only a build
and functional test aid.

Sources:

- https://www.cisecurity.org/benchmark/docker
- https://csrc.nist.gov/pubs/sp/800/190/final
- https://csrc.nist.gov/pubs/sp/800/218/final
- https://slsa.dev/spec/v1.0/levels
- https://openvex.dev
- https://www.cisa.gov/known-exploited-vulnerabilities-catalog
- https://www.first.org/epss
- https://www.cyber.mil/stigs/downloads/
- https://dl.dod.cyber.mil/wp-content/uploads/devsecops/pdf/Final_DevSecOps_Enterprise_Container_Hardening_Guide_1.2.pdf
- https://go.dev/doc/security/fips140
- https://www.keycloak.org/server/fips
- https://csrc.nist.gov/projects/cryptographic-module-validation-program/validated-modules/search
- https://jdbc.postgresql.org/documentation/ssl/
- https://docs.railway.com/networking/private-networking
