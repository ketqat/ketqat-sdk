# Changelog

Notable changes to `ketqat-sdk` (npm) and `ketqat` (PyPI), which are versioned together.

The two packages share a version because they share a contract: the reproducibility hash,
the canonical serialization and the schemas must agree byte for byte across the two
languages. A release where they disagreed would be a release where the same run produced
two different hashes, so there is no version in which one is ahead of the other.

Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow
[Semantic Versioning](https://semver.org/spec/v2.0.0.html), with one addition specific to
this project: **any change to hashed payloads, the exclusion set, the canonical form or
number formatting is breaking**, whatever it looks like in the diff. It changes every
future hash and silently breaks comparison with every stored run.

## Unreleased — will be 0.4.0

Nothing has been published. `ketqat-sdk` on npm and `ketqat` on PyPI both return 404, and
first publication is gated by [`docs/first-release-checklist.md`](docs/first-release-checklist.md),
which is a human decision.

The version files say 0.4.0 because that is the version this release *will* carry; the heading
still says Unreleased because it has not been released. Both statements are true at once, and
collapsing them into a dated heading would be the untrue one. 0.3.0 was never published either;
its entries below are part of this release.

**Why 0.4.0, and why not 1.0.0**, is recorded in [`docs/release/versioning.md`](docs/release/versioning.md).
Briefly: 0.3.0 was overtaken, before publication, by a removed module and new catalog versions
that need this package (a minor bump under 0.x), and 1.0.0 promises API stability that a contract
with one internal consumer and no external feedback has no evidence it can keep.

### Added — KetQat Lab

- **KetQat Lab** ([#309](https://github.com/ketqat/ketqat-sdk/issues/309)): run several candidates
  under identical conditions on this machine, choose from what was measured, and continue from
  the saved experiment. The first kind, `trotter-order-comparison`, measures first- and
  second-order product formulas for the transverse-field Ising chain over a step range and
  recommends the candidate with the fewest logical gates among those with infidelity
  `1 - |<psi_exact|psi_trotter>|^2 <= max_error`, compared on the unrounded value. Reference:
  [`docs/lab.md`](docs/lab.md).
- `ketqat lab compare | create | branch | show | list | export | reproduce`, and
  `ketqat_runner.lab` in Python. Experiments are saved under `$KETQAT_HOME/lab/experiments`
  (`ketqat.lab.experiment/v1`); a final record is never rewritten, a follow-up names its parent
  and its changes, and measurements are reused only when the physics, definitions, versions and
  precision match. `complete`, `partial` and `failed` are distinct statuses, as are the outcomes
  `selected`, `no_eligible_candidate` and `not_evaluated`; completed and planned counts are
  always reported, and a recommendation claims only "among the completed candidates".
- **A logical gate count for the Trotter circuits**, which the catalog product does not report:
  one `RX` per qubit and one `RZZ` per bond per layer, zero-angle gates omitted, adjacent layers
  of the same gate merged by default (`merge_adjacent_layers`), total and one-/two-qubit
  breakdown. Counted from the gate sequence that is simulated, which must agree with the
  product's own evolution for every candidate, and tested against hand-derived closed forms,
  dense Pauli matrices and the TypeScript engine reading the exported OpenQASM 3. It is not a
  hardware cost: no routing, native-gate decomposition or noise. The
  `trotter-ising-dynamics` product, its results and its hashes are unchanged.
- **`ketqat-mcp --lab`**: six Lab tools (`lab_create_experiment`, `lab_branch_experiment`,
  `lab_get_experiment`, `lab_list_experiments`, `lab_export_experiment`,
  `lab_reproduce_experiment`) in `src/mcp/lab.ts`. They run `ketqat lab ... --json` from the
  Python package, so the CLI and MCP are one implementation. Without `--lab` the server lists
  and serves exactly its ten read-only tools; Lab tools declare what they write and advertise
  `readOnlyHint: false` unless they only read. No hashed payload, schema or existing tool changed.

### Changed — every catalog product is free and open source (0.4.0)

- **All KetQat SDK algorithms and software products are free and open source**
  ([#306](https://github.com/ketqat/ketqat-sdk/issues/306), strategy
  [ketqat-planning#158](https://github.com/ketqat/ketqat-planning/issues/158)). The four
  products offered as KetQat Pro now ship in this package under Apache-2.0:
  `quantum-channel-analysis`, `surface-code-threshold-study`, `randomized-benchmarking-suite`
  and `quantum-volume-certification` (code in
  `python/src/ketqat_runner/catalog/products/{channel_analysis,threshold_study,rb_suite,qv_certification}/`).
  Each definition is now tier `free`, license `Apache-2.0`, with a new current version
  **1.1.0** (2026-11-23, `sdkMinVersion` 0.4.0, extras without `pro`) and its 1.0.0 entry kept
  with status `supported` and otherwise unchanged. Both versions run the same code, so the same
  parameters and seed reproduce the 1.0.0 `resultSha256`; `python/tests/test_catalog_version_compat.py`
  checks twelve hashes recorded once from the 1.0.0 code as distributed
  (`fixtures/catalog/relicensed-products-1.0.0.json`: parameters, seeds, digests, no code).
  Results keep their `ketqat.pro.*/v1` schema identifiers for that reason. The analytic tests
  were ported into `python/tests/test_catalog_{channel_analysis,threshold_study,rb_suite,qv_certification}.py`
  and are named in each definition's `validation`; each definition has a real `sampleResult`
  generated by running 1.1.0, and its example was executed verbatim in a clean virtualenv on
  the maintainer's machine (not yet by CI, so `implementationStatus` is `implemented`).
- **The software Pro gate is retired.** `catalog.run` has no Pro branch: every product runs
  from this package with no account, entitlement, network access or telemetry, and the
  import-graph test now covers runs of the four former Pro products (1.0.0 and 1.1.0).
  `ketqat pro login|status|install` are deprecated no-ops: they print that every product is
  free and open source, that nothing needs to be installed or unlocked, and that KetQat Academy
  Pro is a separate educational subscription not required for any SDK functionality, then exit
  0 without contacting a server or touching a file. `ketqat_runner.catalog.pro` (entitlement
  tokens, Ed25519 signing keys, bundle download and verification) is removed, as is its test
  file; nothing needed it to read historical data. Files an earlier SDK cached under
  `$KETQAT_HOME/pro/` are left untouched and unused. Run records and their hashes are
  unchanged and stay readable. The `pro` extra is kept as an empty alias so older install lines
  still resolve; `cryptography` left `pro` and `all`. `catalog.build` now refuses a current
  definition with tier `pro`; the product schema is unchanged, so historical definitions still
  validate.
- Version 0.3.0 -> 0.4.0 in `package.json`, `package-lock.json`, `python/pyproject.toml`,
  `ketqat_runner.__version__`, `SDK_VERSION` and both `CITATION.cff` copies.

#### License-transition record

| | |
|---|---|
| Products | `kq.qinfo.channel-analysis`, `kq.qec.surface-code-threshold-study`, `kq.qinfo.randomized-benchmarking-suite`, `kq.qinfo.quantum-volume-certification` (version 1.0.0 code, published here as 1.1.0) |
| Prior license | `LicenseRef-KetQat-Pro` (proprietary; distributed only as signed bundles from the private `ketqat-web` repository) |
| New license | `Apache-2.0` |
| Date | 2026-11-23 |
| Authorization | Owner directive, [ketqat-planning#158](https://github.com/ketqat/ketqat-planning/issues/158); implemented in [ketqat-sdk#306](https://github.com/ketqat/ketqat-sdk/issues/306) |
| Audit | The 3,142 lines of Python were authored solely by the KetQat owner account (commits of 2026-10-29 and 2026-11-01, ketqat-web#414 and #439). They import only NumPy, Stim, the standard library and `ketqat_runner` internals (`randomized_benchmarking`, `quantum_volume`, `qec_statistics`, `runner`, `catalog.params`); no third-party code was copied, and they contain no secrets or URLs. The only non-code artefacts, leak-test sentinel strings and proprietary license headers, were removed in the port; the algorithms are unchanged (only docstrings and import paths differ). |

### Added

- **The official KetQat catalog, run locally**
  ([#284](https://github.com/ketqat/ketqat-sdk/issues/284)). `catalog/` holds the product
  schema (`ketqat.catalog.product/v1`), one definition per product and a generated index
  with a sha256 per file; the npm package exports them (`ketqat-sdk/catalog/catalog.json`,
  `ketqat-sdk/catalog/products/*`) and the Python package ships a byte-identical copy.
  New commands `ketqat catalog search|show|install|run`, `ketqat runs list|show`,
  `ketqat report` (opt-in, shows the exact six-field payload first) and
  `ketqat pro login|status|install`; Python API `ketqat_runner.catalog.run(...)`. Runs
  write `ketqat.run-record/v1` records under `$KETQAT_HOME/runs/`.
  Launch products, all 1.0.0: `grover-search` (new NumPy statevector simulation; the old
  manifest family still samples the analytic probability), `quantum-phase-estimation`
  (wraps the existing statevector simulation), `surface-code-memory` (wraps the existing
  Stim + PyMatching experiment), `quantum-state-measures` (new) and the Pro
  `quantum-channel-analysis` (definition only; its implementation is delivered as a signed
  bundle). New extras `qinfo` and `pro` (`cryptography`, for Ed25519 verification).
  (Pro parts superseded before publication by the 0.4.0 entry above: every product is now
  free and open source, and `ketqat pro` is a deprecated no-op.)
  No existing schema, hash or contract semantic changes; `hashing.canonical_json` is a new
  function and leaves every existing hash unchanged.

- **Quantum Resource Intelligence: contracts, threshold engine, decision assessment and
  reproducible bundles** ([#236](https://github.com/ketqat/ketqat-sdk/issues/236)).
  A new `ketqat-sdk/intelligence` export, additive throughout: no existing schema, hash,
  or contract semantic changes.

  The engine already computed code distances, footprints and distillation costs. What was
  missing was everything that turns those into something a decision can rest on. This adds
  it: `QuantumWorkload`, `ClassicalBaseline`, `ResourceScenario`, `HardwareModelSnapshot`,
  `QecModelSnapshot`, `EconomicModel`, `ResourceEstimateSnapshot`, `AdvantageThreshold`,
  `DecisionAssessment` and `ResourceIntelligenceBundle`, with ten generated JSON Schemas.

  Four properties are structural rather than documented:

  - **Every decision-bearing number wears an envelope.** A bare `number` is not
    representable. Each carries its unit, evidence class, bound kind, source, model and
    version, assumptions, sensitivity and limitations. A quantity with no value is forced
    to declare `UNKNOWN`; a quantity declaring `UNKNOWN` cannot carry a number.
  - **Economic conclusions are gated on evidence.** `POTENTIALLY_ECONOMIC` and
    `ECONOMICALLY_COMPETITIVE_UNDER_ASSUMPTIONS` are unreachable unless a classical
    baseline *and* a quantum cost model are both present. With neither, the assessment
    says `Insufficient evidence for economic comparison` and names the missing input. No
    price for quantum machine time is invented anywhere in the module.
  - **Three footprints stay apart.** The algorithm's own patches, the routing space a
    lattice-surgery layout needs, and the magic-state factory are computed and reported
    separately. If distillation cannot reach its target error the factory is not sized, so
    the *total* is `UNKNOWN` rather than the algorithm figure under a label implying the
    whole.
  - **Thresholds are conditions, not dates.** "A surface-code cycle below 250 ns would be
    required to beat the supplied classical runtime" is checkable and stays true whatever
    any vendor ships. No calendar-year projection is produced.

  Runtime is costed twice -- once limited by logical cycles, once by magic-state
  throughput -- because which one binds is the actionable output, and reporting only the
  first attributes a factory bottleneck to the wrong subsystem.

- **`ketqat-engine intelligence` commands**: `validate`, `estimate`, `compare`, `report`
  and `verify`. `verify` recomputes the estimates, thresholds *and* decision assessments
  from the bundle's own inputs, not merely its hash: a bundle whose conclusions were edited
  by hand and then re-hashed passes a hash check and fails this one, with a non-zero exit.

  Assessment documents are read as JSON or as a **declared subset of YAML**, parsed in
  repository so the runtime dependency set stays `zod` alone. Anchors, aliases, tags, flow
  collections and multi-document files are refused by name rather than mis-parsed.

- **Three read-only MCP tools**: `estimate_resource_intelligence`,
  `compare_resource_scenarios`, `verify_resource_intelligence_bundle`. They are in
  `src/mcp/index.ts` because they genuinely change nothing -- no remote write, no queued
  job, no purchased device time.

- **Cross-language hash parity for bundles.** `fixtures/reproducibility/resource-intelligence-bundle.json`
  is hashed by both implementations in CI. The bundle reuses the existing version 2
  exclusion set rather than extending it, which is why every timestamp in the module is
  called `created_at` -- a key the canonicalizer has dropped at every level since version 1.
  Extending the exclusion set would have been a new hash version, and a new hash version
  invalidates comparison with every record already stored.

### Changed

- The npm package size policy moved from 2 MB to 2.5 MB, with the reason recorded in
  `scripts/verify-package-contents.mjs`. The measured cost of #236 was ~510 KB against a
  1.68 MB baseline, after two reductions made while adding it: naming the `Quantity` type
  so declarations reference it instead of expanding it structurally (413 KB of
  `bundle.d.ts` became 6 KB), and emitting the new schemas with in-document `$ref`s
  instead of full inlining (216 KB became 61 KB). The same treatment applied to
  `dist/contracts` and `dist/engine`, plus the ~490 KB of source maps that point at files
  the package does not ship, is [#237](https://github.com/ketqat/ketqat-sdk/issues/237).


- **Release artifacts are built and checked without being published.**
  `npm run build:release` produces the npm tarball, the Python wheel and sdist, CycloneDX
  SBOMs for both, `SHA256SUMS`, provenance and reproducibility evidence in `dist-release/`.
  Every artifact is built **twice** into separate directories and the digests compared, so
  reproducibility is measured rather than asserted. `npm run verify:release` gates on the
  contents of those files rather than on a manifest describing them.
- **`CITATION.cff` now ships inside every artifact.** It was in the repository and in none
  of the three artifacts, so an installed copy could not be cited — and `pip install` never
  sees the repository. `python/CITATION.cff` is a byte-identical copy of the canonical file,
  and `npm run verify:citation` fails when the two differ. A symlink was tried first and
  does not work: sdists and wheels store a symlink as a symlink, and the packaged file
  resolved to nothing.
- **A clean-room workflow** installs only the built artifacts into fresh environments and
  runs an algorithm and a three-decoder QEC comparison there, with the checkout nowhere on
  the path.

### Fixed

- **The TypeScript CLI accepts `KETQAT_API_TOKEN`** ([#218](https://github.com/ketqat/ketqat-sdk/issues/218)).
  It read `KETQAT_TOKEN` while the Settings page that mints the token, this README, the
  quickstart and the Python CLI all said `KETQAT_API_TOKEN`, so following the documentation
  produced "No API token" with the token already exported. Both names now resolve in both
  languages; two different values are refused rather than resolved, because a job and its
  results are owned and choosing one files an immutable record under an identity the user
  did not pick.

### Security

- **Branch protection on `main`** now requires a pull request, requires all 14 CI contexts,
  enforces linear history, applies to administrators, and forbids force pushes and
  deletions. Required signed commits were enabled, measured to block every merge this
  project can make, and switched off again — the record of that is in
  [ketqat-planning#47](https://github.com/ketqat/ketqat-planning/issues/47).
- CodeQL, Scorecard and dependency review actions pinned to the CodeQL v4 line
  ([#116](https://github.com/ketqat/ketqat-sdk/pull/116)).

## 0.2.0 — unreleased

The version both packages currently declare. It has never been published, so there is no
release entry for it; the work it contains is recorded in the issues and pull requests of
this repository and in `ketqat-planning`.
