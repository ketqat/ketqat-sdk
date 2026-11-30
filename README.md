# KetQat SDK

[![License](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](LICENSE)
[![CI](https://github.com/ketqat/ketqat-sdk/actions/workflows/ci.yml/badge.svg)](https://github.com/ketqat/ketqat-sdk/actions)

**Official KetQat quantum software, run on your own machine.** KetQat curates a
catalog of quantum software in three areas: quantum algorithms, quantum error
correction and quantum information. Find a product on [ketqat.com](https://ketqat.com),
then install and run it locally with this SDK.

**All KetQat SDK algorithms and software products are free and open source.**
Every catalog product is Apache-2.0 code in this repository: no payment, login,
entitlement or telemetry. No account, QPU or upload is required: your
parameters, inputs and results stay on your machine. Nothing in KetQat is sold:
[KetQat Commons](https://ketqat.com/commons), the knowledge base and learning
paths that use this SDK, is free as well.

"Officially provided by KetQat" means KetQat selected, implemented or integrated,
validated and maintains the product. It never means KetQat invented the method.
Every product states its origin, the open-source projects it builds on, its
references, its license and its contributors.

## The catalog

| Product | What it does |
|---|---|
| `grover-search` | Simulate Grover's search on up to 20 qubits and get the exact success probability plus seeded measurement counts. |
| `quantum-phase-estimation` | Simulate textbook quantum phase estimation for a given eigenphase and read off the estimate, its probability and seeded counts. |
| `qaoa-maxcut` | Run QAOA on a small graph with an exhaustive angle grid and compare the expected cut with the exact MaxCut optimum. |
| `vqe-ground-state` | Minimise the energy of a Pauli Hamiltonian with a hardware-efficient ansatz and compare with the exact ground energy. |
| `quantum-fourier-transform` | Apply the QFT gate sequence to a basis, uniform or random state on up to 16 qubits and compare it with the DFT definition. |
| `trotter-ising-dynamics` | Evolve a transverse-field Ising chain with a first- or second-order product formula and measure the error against exact dynamics. |
| `quantum-teleportation` | Teleport a chosen or random qubit state through a Bell pair and verify unit fidelity on every measurement outcome. |
| `surface-code-memory` | Estimate the logical error rate of a rotated surface-code memory with Stim sampling, PyMatching decoding and a Wilson interval. |
| `steane-code` | Enumerate every single-qubit Pauli error on the Steane code, verify its syndrome and correction, and show where distance 3 stops. |
| `repetition-code` | Monte Carlo logical error rate of the n-qubit bit-flip repetition code under i.i.d. bit flips, beside the exact binomial value. |
| `surface-code-threshold-study` | Distance x error-rate sweep with Stim + PyMatching: Wilson points, suppression factors, bootstrapped threshold crossing, report. |
| `quantum-state-measures` | Entropies, purity, fidelity, trace distance, mutual information, concurrence and negativity for a preset or your own state. |
| `quantum-state-tomography` | Reconstruct a known pure state of up to 4 qubits from sampled Pauli measurements by linear inversion, with physicality and fidelity. |
| `quantum-channel-analysis` | From Kraus operators: Choi matrix, CPTP check, Pauli transfer matrix, gate fidelities, unitarity and diamond distance in one report. |
| `randomized-benchmarking-suite` | Standard, interleaved and simultaneous Clifford RB in one run: error per Clifford, gate error with Magesan bounds, bootstrap CIs, report. |
| `quantum-volume-certification` | Quantum volume per Cross et al. 2019: finite-shot heavy outputs, the 2-sigma pass rule, per-width intervals, achieved QV and a report. |

Definitions live in [`catalog/`](catalog/): one JSON file per product, validated
against [`catalog/schema/product.schema.json`](catalog/schema/product.schema.json),
indexed with a sha256 per file in `catalog/catalog.json`. The same files ship
inside the Python package, so the CLI works offline, and in the npm package as
`ketqat-sdk/catalog/catalog.json`. Full reference: [`docs/catalog.md`](docs/catalog.md).

### Install and run

The Python package is **not on PyPI yet**. Install it from a pinned commit of
this repository, with the extras the product needs (`catalog show` prints them):

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install "ketqat[algorithms,qec,qinfo] @ git+https://github.com/ketqat/ketqat-sdk@<commit>#subdirectory=python"

ketqat catalog search
ketqat catalog show surface-code-memory
ketqat catalog run surface-code-memory@1.0.0 --param distance=5 --param physical_error_rate=0.003 --seed 7
ketqat runs list
```

Replace `<commit>` with a full commit SHA you have reviewed. Or from Python:

```python
from ketqat_runner import catalog

record = catalog.run("grover-search@1.0.0", seed=7, n_qubits=5, marked=[3, 17], shots=1000)
print(record.result["success_probability"], record.result_sha256)
```

Every run writes a record to `$KETQAT_HOME/runs/<run-id>/record.json` (default
`~/.ketqat`): product, version, parameters, seed, environment, result and the
sha256 of the result. The same version, parameters and seed reproduce the same
`resultSha256` on the same software stack. Unknown parameters or versions are
refused with a non-zero exit; nothing falls back to demo data.

### Free and open source

- **Every product is free and open source** (Apache-2.0) in this repository. A
  run never contacts a server and never loads account, entitlement or network
  code.
- **KetQat Pro for software is retired.** Until SDK 0.4.0 (2026-11-23) four
  products (`quantum-channel-analysis`, `surface-code-threshold-study`,
  `randomized-benchmarking-suite`, `quantum-volume-certification`) were
  distributed as signed KetQat Pro bundles. Their code is now here under
  Apache-2.0 as version 1.1.0, identical to 1.0.0: the same parameters and seed
  reproduce a 1.0.0 run's `resultSha256`. `ketqat pro login|status|install`
  remain only as deprecated commands that say so and exit 0.
- **Usage reports are opt-in.** `ketqat report RUN_ID` prints the exact JSON it
  would send (product, version, status, time, SDK version and a report ID) and
  sends it only after you confirm. Parameters, inputs, results, file paths and
  environment are never sent.

## KetQat Lab: ask your AI agent for an experiment

KetQat Lab runs several candidates under identical conditions on your machine,
chooses a setting from what was measured, and saves the experiment so the next
question can continue from it. Free, local numerical simulation: no account, no
external LLM API, no QPU, no cloud. Full reference: [`docs/lab.md`](docs/lab.md).

**1. Install** the Python package into a clean virtual environment (Python 3.10+):

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install "ketqat[algorithms] @ git+https://github.com/ketqat/ketqat-sdk@<commit>#subdirectory=python"
```

**2. Register the Lab tools with Claude Code** (Node.js 22+). `ketqat-mcp` serves
read-only tools by default; `--lab` adds the Lab tools, which save experiments
under `KETQAT_HOME` (default `~/.ketqat`) and nothing else:

```bash
claude mcp add ketqat-lab \
  -e KETQAT_PYTHON="$PWD/.venv/bin/python" \
  -- npx -y --package=https://github.com/ketqat/ketqat-sdk/archive/<commit>.tar.gz ketqat-mcp --lab

claude mcp list    # ketqat-lab: ... ✔ Connected
```

Use the same full commit SHA in both places. Write `--package=`, not `-p`: Claude
Code reads `-p` as its own flag. Registration and connection were checked with
Claude Code 2.1.197; the two requests below were checked end to end through the
official MCP client, not yet as a conversation in Claude Code
([details](docs/lab.md#use-it-from-claude-code)).

**3. Ask**, in your own words:

> On a 4-qubit Ising model, compare first- and second-order Trotter. Among the
> settings whose error against the exact solution is within 1%, find the one with
> the fewest logical gates, within 5 minutes. Show why you chose it, a comparison
> figure, and how to run it again locally.

> Same model, but within 0.1%: what changes? Show it next to the previous one.

The answer leads with the recommended order, step count, measured error and gate
count; then how the runner-up differs and which candidates were examined. The
second request continues from the saved experiment, so nobody has to remember a
command or the earlier parameters. Measured on the 64 candidates of that demo:

| Limit | Selected | Infidelity | Logical gates (1-qubit + 2-qubit) |
|---|---|---:|---:|
| 1% | second order, 3 steps | 0.4793% | 25 (16 + 9) |
| 0.1% | second order, 5 steps | 0.05993% | 39 (24 + 15) |

"Fewest" means among the candidates that were measured. The gate count is a
logical one, RX and RZZ counted once each with adjacent layers merged; it has no
hardware routing, native-gate decomposition or noise in it
([definition](docs/lab.md#what-the-gate-count-means)).

**4. Open saved results**, with or without an agent:

```bash
ketqat lab list                                   # every experiment, newest first
ketqat lab show latest                            # recommendation, reason, definitions, file paths
ketqat lab export latest --output ./lab-export    # experiment.json, candidates.json, comparison.md, figure.svg, rerun.sh
ketqat lab reproduce latest                       # run it again and compare with the saved measurements
```

The same experiment from a terminal:

```bash
ketqat lab compare trotter-orders --qubits 4 --orders 1,2 --steps 1:32 --max-error 0.01 --time-budget 300
ketqat lab branch latest --set max_error=0.001
```

## Also in this SDK

**Qiskit regression checks** remain a supported feature: compare circuit changes
and SDK upgrades against an explicit baseline and policy, locally or in GitHub
Actions, with a portable report of what changed and which limits were exceeded.
See the [Qiskit regression quickstart](docs/regression-quickstart.md).

Existing Quantum Decision Intelligence resource estimates and research records
remain available. They make no calendar forecasts or vendor recommendations.

Underneath that sits an open, vendor-neutral registry for reproducible quantum
error-correction and quantum-algorithm research: run a real benchmark locally, publish the
result with a server-verified reproducibility hash, and see it compared apples-to-apples on
the [decoder leaderboard](https://ketqat.com/leaderboard). That is still here and still
works -- it is the evidence layer the estimates rest on rather than the headline.

This repository contains everything you need to participate:

- **`ketqat` (Python)** -- the catalog CLI and local runner: runs catalog products and benchmark manifests against real dependencies (Stim + PyMatching for QEC) and produces results with canonical reproducibility hashes. Not on PyPI yet; install from a pinned commit as above.
- **`ketqat-sdk` (TypeScript)** -- the contract layer: typed schemas, validators, hashing, scientific-compatibility helpers, the catalog definitions, and a REST client for [ketqat.com](https://ketqat.com). Not on npm yet.

**You can check a published result yourself**, with no account and no checkout:
[verify a published result](docs/verify-a-published-result.md). If your hash does not
match ours, [tell us](docs/independent-reproduction.md) -- that is a finding, not a failed
attempt.

**Before you rely on any number from this project**, read
[what it covers and what it does not](docs/scope-and-limits.md). The short
version: two decoders, no hardware, circuit-level noise only, and a leaderboard
that is currently a record rather than a comparison.

## Run your first benchmark in 3 minutes

Measured from a clean virtual environment with a cold package cache: 21 seconds
for the QEC path, 4 seconds for the algorithm-only path. Three minutes is the
budget, not the target.

After the first public release, the clone-free path is:

```bash
# 1. Install the runner with real QEC dependencies (Python 3.10+)
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install "ketqat[qec]"

# 2. Run a real surface-code memory experiment (Stim sampling + MWPM decoding)
ketqat examples list
ketqat run surface-code-memory --output run.json

# The run prints what it found. If it reports "logical error rate < 3.7e-02
# (upper bound)", that is not a rate of zero -- it means no logical failure was
# observed and the shot count could not resolve the rate any tighter. Raise
# `shots` in the manifest to tighten the bound.

# 3. Publish it later, if you choose (create a token after signing in)
# Both CLIs read KETQAT_API_TOKEN; KETQAT_TOKEN is also accepted. Setting both to
# different tokens is refused rather than resolved, since the wrong one would file
# your run under someone else's identity.
export KETQAT_API_TOKEN="kq_..."
ketqat publish run.json --dry-run   # shows exactly what would be sent
ketqat publish run.json
```

The server independently recalculates the reproducibility hash and rejects the import if it doesn't match -- a published run can't silently drift from what you actually ran. Your run appears on your [dashboard](https://ketqat.com/dashboard), gets its own page with a downloadable reproducibility bundle, and -- if it targets a standard QEC suite -- lands on the [leaderboard](https://ketqat.com/leaderboard) next to every other run on the exact same suite and version.

The public packages are not published yet. Until the human first-release checklist is complete, use the source-install path in the canonical quickstart: [`docs/quickstart.md`](docs/quickstart.md). The same page should be mirrored for web users at [ketqat.com/docs/quickstart](https://ketqat.com/docs/quickstart).

## Reproducing someone else's result

Every run page on ketqat.com has a downloadable bundle with the exact manifest, environment, and hash used. Reproducing is the same one-line `ketqat run` command -- no special tooling.

## What this SDK owns


- QEC and quantum-algorithm artifact contracts
- Experiment manifests and benchmark-result contracts
- Zod runtime validators and generated JSON Schemas
- Deterministic reproducibility hashing
- Scientific compatibility helpers
- A framework-independent REST client
- Demo fixtures that are visibly marked with `is_demo: true`
- A local Python runner package under `python/`

The web app owns persistence, UI, APIs, authorization, charts, and deployment.

## Install

Public npm release is pending. For existing TypeScript consumers, use the
reviewed exact-commit [source installation](docs/quickstart.md).

The npm tarball contains only the TypeScript SDK runtime, declarations, schemas, and examples. The Python runner is a separate PyPI distribution named `ketqat`; Python source and test caches are not part of `ketqat-sdk`.

Node.js 22 or newer is required. CI clean-installs and type-checks the packed tarball on every currently supported Node.js LTS line (22 and 24); EOL Node.js releases are not supported.

During coordinated development, the web app should consume a released package, exact Git commit dependency, or generated package tarball. Do not use the old vendored `lib/ketqat-sdk` copy.

## Public Exports

```ts
import {
  ArtifactSchema,
  BenchmarkResultSchema,
  BenchmarkSuiteSchema,
  ExperimentManifestSchema,
  ReproducibilityBundleSchema,
  VerificationEvidenceSchema,
  calculateReproducibilityHash,
  compareRunCompatibility,
} from "ketqat-sdk"

import { KetQatClient } from "ketqat-sdk/client"
import { demoArtifacts, demoBenchmarkSuites, demoRuns } from "ketqat-sdk/demo"
```

Subpath exports are available for:

- `ketqat-sdk/contracts`
- `ketqat-sdk/schemas`
- `ketqat-sdk/reproducibility`
- `ketqat-sdk/compatibility`
- `ketqat-sdk/client`
- `ketqat-sdk/demo`

## Resource Intelligence

`ketqat-sdk/intelligence` costs a workload under explicitly stated assumptions and reports
what hardware would have to achieve for the result to be worth having. It answers three
questions and refuses a fourth:

1. How much logical and physical resource would this computation require?
2. Which algorithm, QEC, hardware, layout, factory and error-model assumptions does that
   answer depend on?
3. What would hardware performance, runtime, factory throughput and cost have to satisfy
   to beat a stated classical baseline?

It does not answer "when will quantum win". A crossing date requires a hardware forecast,
and a forecast presented as a calculation is the most quotable and least defensible number
this package could emit.

```bash
ketqat-engine intelligence validate examples/intelligence/demo-assessment.yaml
ketqat-engine intelligence report   examples/intelligence/demo-assessment.yaml --output report.json
ketqat-engine intelligence verify   report.json
```

`verify` recomputes the estimates, thresholds and decision assessments from the bundle's
own inputs and compares them, not just the hash. A hash check proves the file was not
edited; it does not prove the conclusions follow from the inputs, and a bundle whose
decision section was written by hand and then re-hashed would pass one and fail the other.

Three things are enforced by the types rather than by convention:

- **A bare number is not representable.** Every decision-bearing quantity carries its unit,
  evidence class (`MEASURED`, `USER_PROVIDED`, `DERIVED`, `MODELLED`, `UNKNOWN`), bound
  kind, source, model and version, assumptions, sensitivity and limitations. A quantity
  with no value must declare `UNKNOWN`; one declaring `UNKNOWN` cannot carry a number.
- **No economic conclusion without both halves.** Absent a classical baseline or a quantum
  cost model, every economic threshold is `UNKNOWN` and names the missing input. No price
  for fault-tolerant quantum machine time is invented, because none exists to look up.
- **No averaging across assumptions.** There is deliberately no function that combines two
  estimates. A mean of a conservative and an optimistic footprint is a number no model
  predicts, carrying the apparent authority of both.

Above the code threshold the estimator reports infeasible with the reason, never a very
large number -- a large number reads as "expensive but possible", which is the opposite of
true.

## Schema Versioning

The npm package version and research schema version are separate. `SDK_VERSION` is currently `0.2.0`; `SCHEMA_VERSION` is currently `0.1`.

Generated JSON Schemas are committed in `schemas/` for:

- artifacts
- benchmark suites
- QEC experiment manifests
- algorithm experiment manifests
- QEC benchmark results
- algorithm benchmark results
- verification evidence
- reproducibility bundles

Regenerate them with:

```bash
npm run build
```

## Runner

The local runner lives in `python/` and exposes:

```bash
ketqat examples list
ketqat examples copy surface-code-memory --output surface-code-memory.yaml
ketqat run grover-search --output output/algorithm-run.json
ketqat run surface-code-memory --output output/qec-run.json
ketqat run surface-code-memory.yaml --output output/customized-qec-run.json
```

The distribution is named `ketqat` and is importable as `ketqat_runner`. It is
not on PyPI yet; install from a pinned commit:

```bash
pip install "ketqat[qec] @ git+https://github.com/ketqat/ketqat-sdk@<commit>#subdirectory=python"
pip install "ketqat[algorithms] @ git+https://github.com/ketqat/ketqat-sdk@<commit>#subdirectory=python"
```

Normal QEC execution requires NumPy, Stim, and PyMatching. If those packages are missing, the runner exits non-zero and does not write a successful result file. There is no automatic synthetic fallback.

The MVP runner supports small local experiments only:

- QEC: rotated surface-code memory experiments using real Stim detector sampling and PyMatching decoding
- Algorithms: Grover search on small marked-state problems using local deterministic shot simulation. This manifest path samples from the analytic success probability and does not simulate a circuit; the catalog product `grover-search` is the statevector simulation.

QEC coordinate seeds are derived deterministically from the global seed, benchmark-suite version, code distance, and physical error rate. Decoder latency is reported as total batch decode latency in milliseconds, with per-shot latency and component timings in metric metadata.

It does not execute arbitrary user source code and does not submit jobs to QPUs.

## Reproducibility Hashing

`calculateReproducibilityHash(input)` uses deterministic SHA-256 hashing over canonical JSON. It includes schema version, domain, benchmark identity, configuration, source reference, software versions, and environment information. It excludes run IDs, timestamps, database IDs, submission timestamps, UI metadata, and the stored hash itself.

Cross-language parity fixtures live in `fixtures/reproducibility/` and are tested from both TypeScript and Python.

Canonical JSON includes explicit `null` values and excludes only documented volatile/access-control fields. Python runner hashes before the null-parity fix omitted `null` object fields, so results containing explicit null metadata must be rehashed with the current SDK/runner before import; inputs without explicit nulls keep their existing hashes.

Verification evidence is modeled as a separate contract. It records schema validation, hash verification, review notes, and reproduction evidence without becoming part of existing benchmark-result hash inputs. Hash verification alone is not accepted as `REPRODUCED`; independent reproduction evidence must include a durable evidence URL, the verified reproducibility hash, and a command or immutable source commit.

Registry records may include `owner_username` and `visibility` when returned by the multi-user Web platform. These fields are access-control and attribution metadata. They are intentionally accepted by artifact, benchmark-suite, and benchmark-result contracts, but they are excluded from reproducibility hash inputs.

`ReproducibilityBundleSchema` validates the JSON returned by the Web run bundle endpoint. A bundle carries the stored benchmark result, benchmark-suite definition, environment, benchmark-run verification evidence, citation, and reproduction instructions. The bundle `experiment_manifest` field is the stored run configuration exactly as submitted; it is intentionally an open record and is not required to satisfy `ExperimentManifestSchema`, because imported runs persist arbitrary configuration snapshots. The bundle-level `reproducibility_hash` must match the enclosed benchmark result hash, but bundle verification evidence remains outside benchmark-result hash inputs.

Typed clients can parse bundles directly:

```ts
const client = new KetQatClient({ baseUrl: "https://ketqat.com" })
const bundle = await client.runs.getBundle("surface-code-mwpm-baseline-4aefa985")
```

Use `client.runs.downloadBundle(slug)` when raw download behavior is required.

Authenticated clients can import benchmark results into the Web registry. Pass a KetQat API token from Web settings as `token`; by default the raw benchmark result is submitted, and private imports can be requested with the optional `visibility` field:

```ts
const client = new KetQatClient({
  baseUrl: "https://ketqat.com",
  token: process.env.KETQAT_API_TOKEN,
})

const imported = await client.runs.import(result, { visibility: "PRIVATE" })
```

## Compatibility

Use:

- `compareRunCompatibility(left, right, suites)`
- `findComparableMetricCoordinates(left, right)`
- `compareExactReproductionConfiguration(left, right)`

Cross-domain comparison is rejected. Runs are comparable only when benchmark suite, benchmark version, schema version, and required metric coordinates align. Runs with disjoint coordinate sets, such as different QEC `(metric, code_distance, physical_error_rate)` points or different algorithm qubit counts, are incompatible.

## Contributing & project structure

- SDK bugs and feature requests: open an [Issue](https://github.com/ketqat/ketqat-sdk/issues) in this repository. See [CONTRIBUTING.md](CONTRIBUTING.md) and our [Code of Conduct](CODE_OF_CONDUCT.md).
- OSS maturity work is tracked against the dated [Claude for OSS readiness audit](docs/oss-readiness/claude-for-oss-readiness-audit.md). The audit reports unknown metrics as unknown and does not claim current program eligibility.
- Cross-repository proposals, RFCs, and roadmap live in [`ketqat/ketqat-planning`](https://github.com/ketqat/ketqat-planning).
- The web application (persistence, UI, APIs, authorization, deployment) is a separate repository; this SDK stays framework-independent.
- Substantial pull requests should link an Issue and describe schema, reproducibility, scientific-validity, and security impact.

## Development

```bash
npm install
npm run build
npm test
npm run verify:clean-install
npm run verify:quickstart
python3.11 -m pip install -e "python[qec,qinfo,algorithms]" pytest
python3.11 -m pytest python/tests
python -m ketqat_runner.catalog.build --check     # catalog.json and the packaged copy are current
KETQAT_RUN_SLOW_TESTS=1 python -m pytest -m slow python/tests/test_catalog_examples.py
```

Before creating a release tag, run the same credential-free guard used by the publishing workflow:

```bash
scripts/release-preflight.sh v0.2.0
```

It performs read-only duplicate-version checks against npm and PyPI and then validates both release artifacts from clean installs. It never publishes and does not read registry credentials.

Public registry readback, artifact attestation, GitHub Release creation, and partial-release recovery are documented in [`docs/release-recovery.md`](docs/release-recovery.md).

The first public release remains blocked on the human ownership, Trusted Publisher, protected Environment, and approval steps in [`docs/first-release-checklist.md`](docs/first-release-checklist.md). Do not create a release tag until every hard-stop item is signed off.

## Citing

Cite the **version** you ran, not just the project: a result is reproducible only against the
schema and hashing behaviour of that version.

`CITATION.cff` is the machine-readable form, and it now ships inside the npm tarball, the
wheel and the sdist, so an installed copy is citable without the repository. A published run
has its own BibTeX, generated from the record, carrying the benchmark suite and version it
was measured under — that is what makes it comparable to anything else, and it is what a
paper comparing decoders should cite.

There is no DOI: nothing has been deposited with an archive yet, and publishing an
identifier that does not resolve is worse than having none. See
[`docs/citation.md`](docs/citation.md), including the human steps for minting one.

## Scientific Limitations

Demo data is synthetic and marked with `is_demo: true`. It must not be read as performance evidence, popularity ranking, or scientific verification. Real local QEC runs are still small software simulations, not QPU evidence. Threshold claims require real benchmark methodology and review outside this MVP.

## Security Limitations

The SDK validates research contracts and computes hashes. It does not authenticate users, execute uploaded code, or manage provider credentials. The API token is read from the environment and never written to disk, and the SDK writes no credential-like file. (SDK versions before 0.4.0 cached a short-lived KetQat Pro entitlement token at `$KETQAT_HOME/pro/entitlement.token` after `ketqat pro login`; 0.4.0 neither reads nor writes it, and leaves any existing file alone.) Every catalog product is code in this package; nothing is downloaded and executed at run time.

## License

Apache License 2.0, see [LICENSE](LICENSE).

## Hosted worker transport

AWS migration tracking: [#272](https://github.com/ketqat/ketqat-sdk/issues/272).

The [native Lambda worker target](worker/lambda/README.md) supports bounded jobs
with process-enforced deadlines and request-bound callbacks. The production paired
images were built from source `198ab4e`, published through actual main-only OIDC and promoted by
Web to production Lambda live 2 / Batch definition 2. Production scientific outputs
match full local SDK replay; a 20-qubit result also completed through the S3
transport. GCP services/jobs/storage were removed on October 3 JST. The production
large authenticated browser download remains a human handoff after Brave blocked
it; job success does not establish download acceptance. Jobs above 780 seconds
still require Batch, and the public 900-second scientific contract is unchanged.
See the [current hosting record](https://github.com/ketqat/ketqat-web/blob/main/docs/aws-cutover-2026-10-03.md) (private Web repository; maintainer access required).
`KETQAT_WORKER_AUTH_MODE=signed-request` uses a runtime-injected
`KETQAT_WORKER_CALLBACK_SECRET` (at least 32 bytes) to sign 60-second callbacks
bound to origin, method, path, attempt and body hash. The key is infrastructure
identity, not a quantum-provider credential. Missing keys, insecure origins and
unknown modes fail closed. `google-oidc` remains a library compatibility default for historical callers;
deployed AWS runtimes explicitly require `signed-request`, with no GCP runtime
dependency. Local callers can inject an
`IdentityTokenSource`. Provider adapters and scientific result contracts are unchanged.
The main-only OIDC workflow publishes scanned native ARM64 Lambda/Batch images
and copies the identical staging pair into production ECR. Web owns runtime
promotion of those digests and coordinated dispatch. OIDC publication and native
large-result delivery passed; long-work evidence and the production authenticated
large-download handoff retain their separately documented acceptance boundaries. See the
[worker preparation guide](worker/lambda/README.md#immutable-image-publication).
