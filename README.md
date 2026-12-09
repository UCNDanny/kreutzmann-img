# kreutzmann-img

Own-image builds of oauth2-proxy, Keycloak and OpenBao for `linux/amd64` and `linux/arm64`.
The GitHub Actions pipeline builds on native runners, tests and scans before
publication, and publishes signed multi-platform images to GHCR.

A release is blocked if any image has a vulnerability with an upstream fix, at any
severity, or any vulnerability that is known or likely to be exploited (CISA KEV, or
EPSS >= 0.1), fix or not. Other vulnerabilities without a fix (currently Debian base packages) do not block;
they are listed in [SECURITY-SCAN.md](SECURITY-SCAN.md) and
`compliance/vulnerability-findings.csv`.

**Status: hardened; not assessed or certified.** All images meet the CIS Docker
Benchmark image controls (section 4), checked by this repository but not independently
assessed; see `compliance/control-matrix.csv`. They use FIPS 140-3 validated cryptography
(Go Cryptographic Module, CMVP #5247, in oauth2-proxy and OpenBao; BouncyCastle FIPS in
strict mode in Keycloak). FIPS compliance of a deployment also depends on its host and
has not been assessed. What is covered and what is still open is listed in
[SECURITY-CONTROLS.md](SECURITY-CONTROLS.md). Do not describe these images, or services
built on them, as compliant or certified until an assessment has been done.

## Put this in your repository

Copy the **contents** of this directory to the root of your GitHub repository,
including `.github`, `.dockerignore`, and `.gitignore`. Use `main` as the default
branch, or update every `refs/heads/main`/branch condition in `release.yml`.
The workflows must be at the repository root to be discovered by GitHub.

In GitHub:

1. Protect `main`; require the six native `build` matrix checks. Enable secret scanning
   and push protection under Settings → Advanced Security.
2. Enable the monitor workflow (`monitor.yml`). It runs daily at 03:00 America/Nuuk
   and can also be run manually in Actions. Add the repository secret
   `UPDATE_PR_TOKEN`: a fine-grained personal access token for this repository only,
   with Contents and Pull requests read and write. The monitor opens its update PR with
   this token so the PR's checks start without approval. Enable "Allow auto-merge":
   the PR squash-merges itself once the required checks pass, and the monitor rescans
   after each release from `main`. Watch the repository's issues for its reports.
3. Ensure native `ubuntu-24.04-arm` runners are available for your repository/plan.
   Assign equivalent runners if necessary.
4. Signing and the Cosign SBOM attestation always run. GitHub-native artifact
   attestations (SLSA provenance, second SBOM) additionally run only on a public
   repo or an org/Enterprise plan; a user-owned private repo skips just those.

The monitor checks upstream releases and base-image digests and scans the published
`:latest` images on both architectures once a day. When there is something to act
on, it opens a single `monitor` issue, comments whenever the report changes, and closes
the issue once everything is addressed. It also opens or refreshes one
`automation/dependency-updates` PR with verified upstream inputs; the six
build/smoke/scan checks run on that PR, and it squash-merges itself once they all pass.
FIPS module changes remain manual. The update also locks the newest Debian
release of every package the Java base image ships outdated, resolved through apt's
signed indexes and fetched from snapshot.debian.org, and drops those entries once the
base catches up. It builds Keycloak from the updated lock, scans it, and pins the nearest
fixed Maven Central release of every flagged library in `lib/lib/main`; a Keycloak
upgrade clears those pins and the same scan re-adds any still needed.

For the first release, push these files to `main`,
then open **Actions → Build, validate, and release** and wait for all jobs to finish.
You can also select **Run workflow** on `main`. Each final `index` job prints the
exact image digest to use in your service. Set the service image source to that
reference, provide deployment variables through the hosting service, and deploy.
There is **no automatic production deployment**.

Images are published as:

- `ghcr.io/<lowercase-owner>/oauth2-proxy`
- `ghcr.io/<lowercase-owner>/keycloak`
- `ghcr.io/<lowercase-owner>/openbao`

Each `index` job prints a deployable `@sha256:...` digest to the workflow summary.
Every publish to `main` also refreshes two movable tags per image: `:latest` and
`:<upstream-version>` (for example `:7.15.6` for oauth2-proxy, `:26.8.2` for
Keycloak). Both move whenever the image is rebuilt — including base-image CVE
patches that do not change the upstream version — so pin the `@sha256:...` digest
for anything that must be reproducible. Immutable per-run tags encode source SHA,
run ID, and run attempt; architecture tags add `-amd64` or `-arm64`.

Only use one publishing repository per owner for these package names, or rename
the occurrences in the workflow before setting up another repository.

Set GHCR package visibility/access so Railway can pull the images. Public packages
avoid registry credentials; private packages require a suitably scoped pull credential.

## Build locally

Requires a running Docker engine with Buildx and Compose, Python 3.10+, and Make.
Run from this directory:

```sh
make setup
# Edit .env: database connection and upstream URLs.
make build
make identity
# Configure host HTTPS forwarding for your Keycloak hostname to localhost:8080.
# Once the apps realm issuer is reachable over HTTPS:
make gateway
```

`make setup` generates the client, cookie, and bootstrap administrator secrets in a
mode-0600 `.env`. It preserves an existing `.env` without rotating credentials.
Provide your existing external database credentials yourself. Local Compose needs
upstreams reachable from its containers; replace the example Railway private names.
Configure host HTTPS forwarding for your gateway hostname to localhost:4180 as well.

Use `make logs` to follow logs, `make down` to stop services, and `make up` for
subsequent starts after the realm and HTTPS routing have been configured.
Setup and build commands do not run tests. To run checks or build individual images:

```sh
python3 -m unittest discover -s tests -v
python3 scripts/dependencies.py --build oauth2-proxy
python3 scripts/dependencies.py --build keycloak
python3 scripts/dependencies.py --build openbao
python3 scripts/smoke.py oauth2-proxy
python3 scripts/smoke.py keycloak
python3 scripts/smoke.py openbao
```

The default platform matches the local machine. To build AMD64 explicitly:

```sh
python3 scripts/dependencies.py --build oauth2-proxy --platform linux/amd64 --tag kreutzmann-img/oauth2-proxy:amd64
python3 scripts/dependencies.py --build keycloak --platform linux/amd64 --tag kreutzmann-img/keycloak:amd64
python3 scripts/dependencies.py --build openbao --platform linux/amd64 --tag kreutzmann-img/openbao:amd64
```

Build through this script so all required build arguments come from the lock.
Base-image ARGs also have valid digest-pinned defaults, synchronized by the dependency
updater, so Docker's default-image checks do not emit warnings. Do not replace them
with `latest`.
Every remote input (source archives, BCFIPS and replacement JARs, Debian packages) is
fetched once from its locked URL into `.build/inputs/`, stored under its SHA-256, and
passed to the build as the `inputs` context; the Dockerfile checks the checksum again,
and the build itself downloads nothing but Go modules. Fetching waits out rate limits
(`Retry-After`, up to eight attempts), and CI caches the store per image and platform.
`python3 scripts/dependencies.py --fetch <image>` fills it ahead of a build. Keycloak also copies
its launcher, JVM options, security-update script, and lock from this repository.
Neither build needs deployment secrets.

### Before every commit or pull request

Run `make check` and open the pull request only when it ends with `Preflight passed.`
It runs what the release workflow runs, for every image on both platforms: unit tests,
build, smoke test, and the fixable-vulnerability gate with the same settings. It checks
all images, not only the one a change touches: a fix published upstream since the last
release can make an untouched image fail the gate. AMD64 runs under emulation on an
Apple Silicon Mac. Compiling OpenBao needs more than Docker Desktop's 4 GB default
(8 GB recommended); the check stops early with less. `--image` and `--platform` narrow a run while working, but the
full run comes before the pull request. The pull request template lists the remaining
manual checks.

## Updates and supply chain

`dependencies.lock.json` is the source of truth for release archives, checksums,
base-image index digests, source commit, compatible Go patch, BCFIPS artifacts and
Trivy version. CI, monitoring and local preflight use the same scanner version;
local preflight refuses a mismatched installation.

```sh
python3 scripts/dependencies.py --update
```

This refreshes stable upstream releases and base digests and derives BCFIPS versions
from Keycloak's release POM. The monitor uses this updater for its PRs; it can also be
run manually. All five pinned Go security modules, including `x/crypto`, are checked
against OSV, and the updater refuses to downgrade a module to avoid an advisory.
Review changes, especially major releases and crypto
provider changes. The Go FIPS module version stays explicitly pinned for manual review.
The initial archive hashes are obtained from trusted HTTPS upstreams and then locked;
this is not a substitute for upstream signature verification or a CMVP assessment.

All runtime images use digest-pinned distroless Debian 13 bases: static for the
gateway and OpenBao, Java 21 for Keycloak. UBI and its RPM tooling exist only in Keycloak's
build stage. No runtime contains a shell or package manager. Each image has a
`HEALTHCHECK` that runs `/usr/bin/healthcheck`, a small FIPS-mode Go program that calls the
URL in `HEALTHCHECK_URL` (oauth2-proxy `/ping`, Keycloak `/health/ready` on port 9000,
OpenBao `/v1/sys/health`); override that variable if the listener address or TLS
differs. A sealed OpenBao reports unhealthy. Keycloak starts
directly in Java; use `JAVA_TOOL_OPTIONS` for additional JVM options and keep
`start --optimized` for server startup.

OpenBao is built without its web UI and has no dev-mode default. It runs
`server -config=/openbao/config`, so mount the configuration there. Integrated
storage belongs on a volume at `/openbao/data`, which the image creates for UID 65532.
The CLI is the same binary: `docker exec <container> bao status`.
Base distro major/minor upgrades, action updates, and Go FIPS module upgrades require
review. Dependabot handles pinned GitHub Action updates.

Vulnerabilities with an available upstream fix, at every severity, block publication;
the gate sets `ignore-unfixed`. Findings with no fix — currently Debian base-OS packages
in the distroless images and `go-jose/v3` in OpenBao — are kept in each run's scan artifacts and in
`compliance/vulnerability-findings.csv`, and reviewed there instead of blocking, unless
they are known or likely to be exploited: any finding in the CISA KEV catalog or with an
EPSS score of 0.1 or more blocks publication, fixed or not (`scripts/exploits.py`).
Embedded secrets also block publication. The only exclusions any scan applies are
reviewed OpenVEX statements in `vex/<image>.openvex.json`; see
[SECURITY-CONTROLS.md](SECURITY-CONTROLS.md#vex-statements).
Every Go build and the smoke test still enforce that OpenPGP is absent from the gateway
and OpenBao dependency graphs; the evidence is retained in the image at
`/usr/share/ourimageshardened/packages.txt`.
The full JSON report, with any VEX-suppressed findings, remains available in each workflow run’s scan artifacts.
A clean scan does not establish compliance.
The gateway and OpenBao apply explicitly pinned `golang.org/x/crypto`, `golang.org/x/net` and gRPC security updates
from `go_security_updates` in the lock, verified through Go's checksum database. OpenBao also
takes the `go-jose/v4` pin, which its JWT sign-in uses, and the OpenTelemetry `otel` pin.
These pins require review when upstream dependencies change. Keycloak can also apply checksum-pinned library replacements before augmentation, recorded in
`keycloak_security_updates` in the lock. The nightly update maintains them; the build
fails if an expected upstream library has changed. Keycloak's distroless runtime leaves build tooling outside the final image. Upstream vulnerabilities with an available fix must be taken before a release can publish.
Native build jobs have read-only repository permissions. Publication jobs download
the tested artifacts and never execute application images or untrusted PR code.

Every published architecture image is signed and carries keyless Cosign SPDX SBOM,
CycloneDX SBOM and OpenVEX attestations, all bound to the workflow's GitHub OIDC identity. These need no
signing key or repository secret and work on a user-owned private repo. The
final multi-platform index is signed after assembly. Local builds are unsigned
until published by this workflow.

GitHub-native artifact attestations — SLSA build provenance and a second SBOM
attestation — additionally run per architecture, but GitHub only issues them for
a public repo or an org/Enterprise plan, so they self-skip on a user-owned
private repo. The Cosign SBOM attestation above does not depend on that.

Verify the GitHub workflow identity, issuer, and exact digest when consuming
signatures or attestations. They prove publisher identity, not compliance.

The release workflow's final `verify` job checks every published image, and the
daily monitor checks the published `:latest` images. Each check covers the index and
each platform's signature, both SBOMs, the VEX document and the SLSA provenance
against this repository's release workflow on `main`, plus the index's SLSA Build L3
provenance, signed by the official SLSA container builder (slsa-github-generator),
against this repository and branch. The release summary lists the result next to
each deployable digest; a failure in the monitor opens or updates its issue. Deploy
only digests the release summary shows as verified.
`slsa_verifier_version` in the lock pins the verifier, refreshed by the dependency update.

The same check can be run locally (needs `cosign`, `slsa-verifier`, `gh` and Docker
Buildx), but no local installation is required:

```sh
make verify IMAGE=ghcr.io/<owner>/<image>@sha256:...
```

Every pull request and push to `main` also runs CodeQL (`security-extended`, Go, Java,
Python and Actions); workflow changes run the zizmor audit, which fails on any finding.
OpenSSF Scorecard runs weekly and on pushes to `main`. Their results appear under the
repository's Security tab.

## Deployment

See [DEPLOY-RAILWAY.md](DEPLOY-RAILWAY.md) for the primary deployment.

`docker-compose.yml` is a host reference: external PostgreSQL and a trusted host TLS
reverse proxy are required. Ports bind only to loopback. It cannot resolve Railway
private names on an ordinary host. Use private connectivity appropriate for the host;
do not expose protected upstreams as a workaround.

Run `make setup` to generate `.env`, then supply connection settings and image digests.
Both images include public CA certificates from the digest-pinned CA base; no manual
certificate download or host mount is required. Keycloak uses the distroless Java trust store
and automatically prepares `/tmp/database-ca.pem` for the supplied JDBC configuration.
For an external service using a private CA, its trusted certificate must be provided
as `DATABASE_CA_PEM` by the deployment environment. The image cannot establish trust
in an unknown private CA automatically. Protect `.env` with mode 0600.
`docker compose config --quiet` checks configuration without printing
expanded secrets. Never share the output of a full expanded Compose configuration.

```sh
make setup
# Supply connection settings in .env before continuing.
docker compose config --quiet
docker compose up -d
```

Realm and client provisioning is managed separately through Keycloak's admin console
or your own provisioning process. This repository does not ship or import realm
configuration. Configure the matching issuer URL, client ID, client secret, callback
URL, scopes, groups, and upstreams through deployment variables. Existing realms
remain in the external database. Keycloak's local data is temporary. Remove bootstrap
administrator credentials after initial setup. Do not use `start-dev` in production.

## Verification limits

CI builds each image natively from locked inputs, runs the repository unit tests,
smoke-tests the built image under the production runtime restrictions, and blocks any
finding with an available fix before publishing signatures and a Cosign SBOM
attestation, plus GitHub-native SLSA provenance where GitHub supports it. The
smoke test checks the fixed non-root identity, the health check and its FIPS build,
that no file is setuid or setgid, that the image starts read-only with no
capabilities, the gateway's FIPS build flags and OpenPGP absence, and that Keycloak
reaches BCFIPS Approved Mode. It does not exercise OIDC login, database TLS, HTTP
routing, or the FIPS qualification of the host.

Before production, run the checklist in `DEPLOY-RAILWAY.md` against an isolated test
database and users. No database container or production credentials are used by CI.

## Attribution and disclaimer

These are unofficial rebuilds. Their only purpose is to rebuild the upstream
projects from locked, verified inputs so that vulnerabilities with an available
upstream fix are picked up promptly. No application code is forked or changed
beyond the checksum-pinned security updates recorded in `dependencies.lock.json`.

All rights, trademarks, and credit for the underlying software belong to their
respective projects and maintainers — oauth2-proxy (MIT), Keycloak (Apache-2.0), OpenBao (MPL-2.0),
the base images, the FIPS Go toolchain, BouncyCastle FIPS, and every bundled
library. Each stays under its own license inside the images. The full list is in
[THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md). This project is not affiliated
with, endorsed by, or supported by any of them, Red Hat, or the CNCF.

The original content of this repository — the Dockerfiles, scripts, workflows,
configuration, and documentation authored here — is **not open source and carries
no license**. It is published for transparency only; see [LICENSE](LICENSE). Do
not treat its availability as permission to reuse it, and do not treat anything in
it as production-ready. Ask first.

Nothing here has been formally assessed, audited, or certified by anyone. "Hardened"
describes the intent of the build choices — pinned inputs, distroless runtimes,
non-root read-only execution, prompt uptake of fixed CVEs — not a verified or
accredited state. There is no third-party review, no CMVP validation, and no
compliance claim. Treat every security property as unverified until you check it
yourself.

This repository and the images it produces are provided "as is", without warranty
of any kind. The maintainer accepts no responsibility or liability for any error,
vulnerability, misconfiguration, data loss, downtime, or damage arising from their
use. This is a personal project, built primarily for the maintainer's own
deployments and privacy needs. Anyone else using it is responsible for reviewing,
testing, and qualifying whatever they deploy.

This repository processes no personal data. Any privacy, data-protection, consent,
and terms-of-service obligations that arise from *running* Keycloak or oauth2-proxy
against real users belong entirely to whoever operates that deployment, not to
this repository or its maintainer.

Parts of this repository — code, configuration, and documentation — were produced
with the help of AI tools, including Claude and ChatGPT. It has not been
exhaustively reviewed line by line. The maintainer makes no guarantee of
correctness and is not responsible for any consequences of its use.
