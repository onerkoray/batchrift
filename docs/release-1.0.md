# Release operations for BatchRift 1.0.0

The original local archive and GitHub-built distributions have separate provenance.
The public packages use the 1.0.0 runtime and a registry-specific description.
The GitHub workflow checks the installed code, source archive and recovery inputs
before requesting an OpenID Connect identity for PyPI. After publication, a job
without a repository checkout downloads the public wheel, compares it byte for
byte with the approved artifact and tests a clean installation.

## Verify the full-day run in this repository

The [reviewed 24-hour run](../evidence/v10/day/BatchRift-1.0.0-24h-Verification.md) passed on 31 December 2026. Use `python evidence/v10/day/audit.py` to replay it with the standard library. The source checkout omits distribution binaries. Install from the repository with `python -m pip install -r requirements.txt .`.

## Verify the original local distribution archive

Use Python 3.12 in an isolated environment. Check the ZIP digest against a trusted copy before executing the included code. OpenSSL 3 is required for signature verification.

```sh
python validation/verify_release.py
python validation/sign10.py dist --trust-sha256 "$TRUSTED_PEM_SHA256"
python -m pip install -r requirements-postgres.txt dist/batchrift-1.0.0-py3-none-any.whl
python -m pip check
python validation/check_release10.py
```

TRUSTED_PEM_SHA256 is the SHA-256 digest of the exact public PEM bytes obtained independently. Omitting the option verifies consistency against the included key alone. The local distribution uses a one-time Ed25519 key. It establishes no enduring publisher identity. Its private half is excluded. The detached signature covers dist/SHA256SUMS, which covers the wheel, source distribution and CycloneDX document. The top-level manifest checks all listed files. A supplied checksum list alone cannot authenticate an entire archive.

Use requirements.txt in place of requirements-postgres.txt for DuckDB-only projects. The wheel contains the CLI. The source archive contains the validation harness and documentation. Use the ZIP for the prebuilt distributions and their signature.

## Rehearse the full-day gate

Run the following commands from a trusted checkout or extracted archive. Use a continuously available, unprivileged Linux host with PostgreSQL server tools on PATH. The harness starts private databases and immediately stops only its own PostgreSQL test server at injection points. Reserve storage for temporary files. Keep the host awake. The default pair runs concurrently for at least 86,400 seconds.

```sh
python validation/long_run9.py day-run
batchrift qualify day-run/evidence.zip --out day-qualification.json
```

The default verifier reads seven members in memory or as bounded streams without extracting paths. It checks filenames, duplicate entries, engine identities, cycle order, observation gaps, interruption cadence, restart observations, logical digests and both independently produced summaries. A valid but short run exits 1. A malformed archive exits 2. Only a completed qualifying pair exits 0. Smoke runs cannot qualify, even if the threshold is lowered. The check cannot certify the physical host or prevent deliberate fabrication of all records. Preserve the original logs and reviewer provenance.

For a ten-minute rehearsal run the following two commands. The lowered limit is only for testing.

```sh
python validation/long_run9.py rehearsal --seconds 600
batchrift qualify rehearsal/evidence.zip --min-seconds 600
```

Keep evidence from separate runs distinct. A stopped or partially recorded job needs a new full run. The [operator guide](operations-0.9.md) describes the workload and recovery boundaries.

## Run the project suite

The verification report lists upstream repository IDs and exact revisions. Use local trusted trees, unchanged SQL and original line endings. No validation job downloads or executes a third-party checkout automatically.

```sh
python validation/external10.py requests "$CHECKOUT" late.json
python validation/external10.py requests "$CHECKOUT" ordered.json --ordered
```

The six cases under validation/projects use three typed steps. The ordered control swaps the first two steps. The harness compares target SQL and staged project hashes, including the inputs used by local models. The root argument points to the repository, including any subproject directory. Use the key from index.json. For payments, industrial, territories and energy, use the mixed-file harness and a matching PostgreSQL server installation.

```sh
python validation/external_v8.py payments "$CHECKOUT" 18 subscriptions.json
```

The portable adapter preserves signed and unsigned DuckDB 128-bit output values as distinct integer families. It uses the exact portable row encoding. It does not silently coerce them into BIGINT or map them to PostgreSQL numeric. See [the matrix guide](matrix.md) for comparison scope.

## GitHub checks and distribution

1. Inspect the reviewed commit, dependencies, workflows and event fixtures. Bootstrap the revision workflow on a trusted branch containing the checker. The pull request and merge group check uses the baseline case and read-only checkouts. Require **Compare base and candidate** on the protected branch and enable merge groups after a successful live rehearsal. Check the retained revision JSON and Markdown in the workflow artifacts. See [GitHub checks](github.md).
2. Dispatch the release workflow with publishing disabled. Inspect the wheel, source distribution, SBOM and test logs. The inventory uses the installed runtime plus the PostgreSQL extra and both lock files. It excludes the operating system, external PostgreSQL binary, optional browser and build tooling.
3. Protect the endurance environment with required reviewers and restrict deployments to the v1.0.0 tag. Review the original full-day ZIP in the repository. The recovery run predates the packaging commit. Its scope is the frozen runtime and supervisor, not a new run of the CI-built wheel. The distribution check compares all 38 runtime files against a digest from the original wheel and checks the supervisor and original evidence hashes. A runtime change requires new evidence and review. Set ENDURANCE_SHA256 to the reviewed ZIP digest and ENDURANCE_COMMIT to the tag commit approved for packaging. The workflow fetches the ZIP from this exact commit and replays both journals at the 86,400-second threshold.
4. Set up PyPI Trusted Publishing for the intended repository, release.yml and the protected pypi environment. Allow the release tag only and require approval. The publisher uses OIDC. No long-lived upload token is stored. Confirm project ownership or name availability before publishing. The workflow does not overwrite a published version.
5. Dispatch **Verify Python release** on the reviewed tag with publish enabled after the preceding checks. The protected jobs validate endurance, request provenance for both distributions and inventory, then upload the two Python formats. Inspect the actual registry and attestations before announcing availability. GitHub-built bytes may differ from local packages. The local one-time signature does not apply to a separate CI build.

## Stage the product site

Open site/index.html for offline use. Build a host-specific deployment outside the tracked tree. Provide a bare DNS host and the verified repository identifier at build time.

```sh
python validation/site10.py --host "$SITE_HOST" --repository "$GITHUB_REPOSITORY" --out public
python validation/check_site10.py public/index.html
```

The output contains index.html, favicon.svg, CNAME, robots.txt, sitemap.xml and .nojekyll. The adjacent public-directory.html contains a directory entry for a portfolio page. It is kept out of the public site bundle. Browser tests use Playwright and optionally BATCHRIFT_CHROMIUM. To regenerate only the generic offline page, run validation/site10.py without arguments.

For Pages deployment use the SITE_HOST repository variable, a protected github-pages environment and a reviewed v1.0.0 tag. Configure the custom domain and verify domain ownership before DNS changes. Dispatch **Deploy reviewed documentation** only after approval. Check HTTPS, canonical links, sitemap and the demo on the deployed origin before integrating the portfolio entry. The Vercel site uses the public project URL and the shared directory design. Deploy only the public directory. The generic offline page and the optional Pages workflow are separate from this deployment.
