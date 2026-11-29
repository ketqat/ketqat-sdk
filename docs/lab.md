# KetQat Lab

KetQat Lab runs several candidates under identical conditions on your machine,
chooses a setting from what was measured, and saves the experiment so the next
question can continue from it. It is free, local numerical simulation: no
account, no external LLM API, no QPU, no cloud.

There is one implementation, in the Python package (`ketqat_runner.lab`), with
two ways in:

- `ketqat lab ...` in a terminal;
- the Lab tools of `ketqat-mcp --lab`, for an AI agent such as Claude Code. Each
  tool runs `ketqat lab ... --json` and relays what it prints.

The agent's part is the language: turning "within 1%, in five minutes" into
`max_error: 0.01, time_budget_seconds: 300` and explaining the result. The SDK
receives structured parameters, checks them, and does the measuring.

The first kind of experiment, and the only one so far, is
`trotter-order-comparison`.

## Contents

- [Install](#install)
- [Use it from Claude Code](#use-it-from-claude-code)
- [Use it from a terminal](#use-it-from-a-terminal)
- [What is measured](#what-is-measured)
- [What the gate count means](#what-the-gate-count-means)
- [How a candidate is chosen](#how-a-candidate-is-chosen)
- [Status and outcome](#status-and-outcome)
- [Saved experiments and follow-ups](#saved-experiments-and-follow-ups)
- [Exports](#exports)
- [Running it again](#running-it-again)
- [MCP tools](#mcp-tools)
- [Python](#python)
- [The demo, measured](#the-demo-measured)
- [Limits](#limits)

## Install

The Python package is not on PyPI yet. Install it from a pinned commit into a
virtual environment; Lab needs the `algorithms` extra (NumPy):

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install "ketqat[algorithms] @ git+https://github.com/ketqat/ketqat-sdk@<commit>#subdirectory=python"
ketqat lab --help
```

Replace `<commit>` with a full commit SHA you have reviewed. Python 3.10 or newer.

## Use it from Claude Code

`ketqat-mcp` is the SDK's MCP server. By default it serves read-only circuit
tools. Started with `--lab` it also serves the Lab tools, which run the Python
package installed above. It needs Node.js 22 or newer. The npm package is not
published yet, so `npx` takes it from the same commit's source tarball:

```bash
claude mcp add ketqat-lab \
  -e KETQAT_PYTHON="$PWD/.venv/bin/python" \
  -- npx -y --package=https://github.com/ketqat/ketqat-sdk/archive/<commit>.tar.gz ketqat-mcp --lab

claude mcp list    # ketqat-lab: ... ✔ Connected
```

- `KETQAT_PYTHON` is the interpreter of the environment where you installed
  `ketqat[algorithms]`. Without it the server runs `ketqat` from `PATH`.
- Add `-e KETQAT_HOME=/some/dir` to keep experiments somewhere other than `~/.ketqat`.
- Write `--package=`, not `-p`: Claude Code 2.1.197 reads a `-p` anywhere on the
  line as its own print flag and rejects the command.
- `npx github:ketqat/ketqat-sdk` does not work with npm 10 (it tries to build the
  repository and stops with "GitFetcher requires an Arborist constructor"). The
  tarball URL installs the committed `dist/` as it is.
- From a clone, `node /path/to/ketqat-sdk/dist/mcp/bin.js --lab` is the same server.

Then ask in your own words. The user does not need to know a command name or
remember the earlier parameters:

> On a 4-qubit Ising model, compare first- and second-order Trotter. Among the
> settings whose error against the exact solution is within 1%, find the one with
> the fewest logical gates, within 5 minutes. Show why you chose it, a comparison
> figure, and how to run it again locally.

> Same model, but within 0.1%: what changes? Show it next to the previous one.

The first request becomes one `lab_create_experiment` call; the second becomes
`lab_branch_experiment` with `experiment_id: "latest"` and
`changes: {"max_error": 0.001}`. Each result leads with the recommended order,
step count, measured infidelity and gate count, then says how the runner-up
differs and which candidates were examined, and carries the paths of the figure
and table and a command to run it again.

What has been checked, and how, as of 2026-11-29: registering this server with
Claude Code 2.1.197 using the command above and seeing it connect
(`claude mcp list`); and both requests end to end through the official MCP
client over stdio, with the same candidates, recommendation and definitions as
the CLI. The conversation itself, a model in Claude Code choosing these tools
from those sentences, has not been verified yet.

## Use it from a terminal

```bash
ketqat lab compare trotter-orders --qubits 4 --coupling 1 --field 1 --time 1 \
  --orders 1,2 --steps 1:32 --max-error 0.01 --time-budget 300

ketqat lab branch latest --set max_error=0.001   # the follow-up; reuses the measurements
ketqat lab list
ketqat lab show latest                           # or an experiment ID
ketqat lab export latest --output ./lab-export   # record, candidates, table, figure, re-run scripts
ketqat lab reproduce latest                      # run again and compare with the saved measurements
```

Every command takes `--json` (the report an agent receives) and, where a record
is involved, `--full` (the stored record with every candidate).
`ketqat lab create --spec FILE` and `ketqat lab branch ID --changes FILE` take the
same parameters as JSON (`-` for standard input); that is the form the MCP tools use.

| Parameter | Flag | Default | Meaning |
|---|---|---|---|
| `qubits` | `--qubits` | 4 | Chain length, 1 to 10. |
| `coupling` | `--coupling` | 1 | `J` in `H = -J sum Z_i Z_{i+1} - h sum X_i`. |
| `field` | `--field` | 1 | `h`. |
| `time` | `--time` | 1 | Evolution time `t`. |
| `periodic` | `--periodic` | false | Close the chain into a ring. |
| `orders` | `--orders 1,2` | `[1, 2]` | Product-formula orders to compare. |
| `steps_min`, `steps_max` | `--steps 1:32` | 1, 32 | Step counts, inclusive. |
| `max_error` | `--max-error` | 0.01 | Largest acceptable infidelity, as a fraction: 1% is `0.01`. |
| `merge_adjacent_layers` | `--no-merge-adjacent-layers` | true | See [the gate count](#what-the-gate-count-means). |
| `time_budget_seconds` | `--time-budget` | 300 | Wall-clock budget for the whole experiment, up to 3600. |
| `goal` | `--goal` | none | The request in the user's words. Stored, not interpreted. |

The initial state is `|0...0>`. A parameter the SDK does not know, or a value
outside these ranges or the product's own, is refused with exit status 2 before
anything runs or is written.

Exit status: 0 when the command did what was asked, including an experiment that
found no eligible candidate or stopped at its budget with some candidates
measured; 1 when nothing could be measured or a reproduction did not match; 2
for a refusal.

## What is measured

For every order and step count in the range, one candidate. Each is measured in
two ways that must agree:

1. Its **gate sequence** is applied, gate by gate, to `|0...0>`, and the result is
   compared with the exact state `exp(-iHt)|0...0>` (dense eigendecomposition).
   The error is the infidelity

       1 - |<psi_exact|psi_trotter>|^2

   This value decides eligibility and the gate count of this sequence is the cost.
2. The catalog product [`trotter-ising-dynamics@1.0.0`](catalog.md) is run with
   the same parameters through `catalog.run`. That writes an ordinary
   [run record](catalog.md#run-records-ketqatrun-recordv1) (the candidate keeps
   its run ID), applies the product's parameter ranges and resource ceilings, and
   yields a second infidelity from the product's own evolution code, which
   applies whole layers to the amplitudes rather than gates. The two must agree
   within `1e-10`, or the candidate is recorded as failed.

All candidates of an experiment share the physics, the definitions, the software
versions and the precision (binary64). The exact state is computed once.

## What the gate count means

The cost is the **total number of logical gates** in the sequence that was
simulated, with its one- and two-qubit parts reported separately. The gate set is
the same for both orders:

- `rx(theta)` on one qubit, `RX(theta) = exp(-i theta X / 2)`: one 1-qubit gate;
- `rzz(theta)` on one bond, `RZZ(theta) = exp(-i theta Z Z / 2)`: one 2-qubit gate.

A field layer over an interval `tau` is `rx(-2 h tau)` on every qubit; a coupling
layer is `rzz(-2 J tau)` on every bond. First order applies a coupling layer then
a field layer per step; second order (Strang) applies half a field layer, a
coupling layer, and half a field layer.

Two rules decide what is counted. Both are stored with every experiment
(`definitions.cost`) and are the same for the recommendation, the table and the figure.

- **Zero angles are not gates.** A rotation whose angle is exactly `0.0` is not
  emitted (`J = 0`, `h = 0` or `t = 0`). Angles are not reduced modulo `2 pi`.
- **Adjacent layers of the same gate are merged** (the default). The gates commute,
  so `rx(a) rx(b) = rx(a + b)` exactly. In the second-order formula this fuses the
  trailing half field layer of one step with the leading half of the next, so `r`
  steps have `r + 1` field layers, not `2r`. With `merge_adjacent_layers: false`
  every layer of every step is counted as written.

For an open chain of `n` qubits that gives `r(2n - 1)` gates at first order and
`n(r + 1) + (n - 1)r` at second order merged (`2nr + (n - 1)r` unmerged).

The count is checked three ways in the tests: against these closed forms derived
by hand; by simulating the counted sequence and comparing the state with dense
Pauli matrices exponentiated independently of the SDK; and by exporting the
circuit as OpenQASM 3 and having the TypeScript engine parse, count and simulate it.

**This is not a hardware cost.** It contains no qubit connectivity or routing, no
decomposition into a device's native gates (a device without a native `RZZ` needs
more than one two-qubit gate for each), no noise and no error correction.

## How a candidate is chosen

1. Only candidates that **completed** are considered.
2. A candidate is **eligible** when `infidelity <= max_error`, compared on the
   stored float, never a rounded display value. The bound is inclusive.
3. Eligible candidates are ranked by total gates, then infidelity, then order,
   then steps, all ascending. The first is recommended and the second is the runner-up.

The report says, beside the recommendation: how the runner-up differs; the
cheapest eligible candidate of each order; the nearest cheaper candidate and by
how much it misses the limit; and `examined.claim`, which states the scope:
"fewest total logical gates among the N completed candidates (of M planned)". It
is not a claim about step counts, orders or formulas outside that set.

Candidates are measured cheapest first. If the budget runs out, what was measured
is every candidate up to some cost, so a recommendation found among them cannot be
undercut by one that was skipped; `examined.all_cheaper_candidates_completed`
says whether that holds, and `cheaper_candidates_not_completed` lists any exceptions.

## Status and outcome

| `status` | Meaning |
|---|---|
| `complete` | Every planned candidate was measured. |
| `partial` | Some were measured. `stopReason` is `time_budget_exhausted`, `interrupted` or `candidate_failures`. |
| `failed` | None was measured. |
| `interrupted` | Reported when reading a record whose process died before finalising it. The candidates marked `completed` were measured. |

| `outcome` | Meaning |
|---|---|
| `selected` | A candidate is recommended. |
| `no_eligible_candidate` | Candidates were measured and none is within the limit. `closest_to_threshold` names the nearest. |
| `not_evaluated` | Nothing was measured, so nothing is recommended and nothing is ruled out. |

`examined` always carries `planned`, `completed`, `failed`, `not_run`, `reused` and `executed`.

The time budget covers the whole experiment and is checked before each candidate
against the product's own time estimate for it. Each candidate is separately
subject to the product's ceilings (10 qubits, 30 s).

## Saved experiments and follow-ups

    $KETQAT_HOME/lab/experiments/<experiment-id>/experiment.json
    $KETQAT_HOME/lab/experiments/<experiment-id>/exports/
    $KETQAT_HOME/runs/<run-id>/record.json          one per measured candidate

`KETQAT_HOME` defaults to `~/.ketqat`. A record (`ketqat.lab.experiment/v1`) holds
the goal as stated, the physics, the error and cost definitions, the candidate
range, every candidate with its measurements and run ID, the product, SDK,
Python and NumPy versions, and the selection with its reason.

A record is rewritten after every candidate while it runs, and never again once
it is final. A follow-up (`ketqat lab branch`, `lab_branch_experiment`) is a new
record with a `parentId` and a `changes` list; the parent is not touched and
stays readable.

A follow-up **reuses** its parent's measurements when the physics, the error and
cost definitions, the Lab, product, SDK and NumPy versions and the precision are
all the same (`conditionFingerprint`). A new limit alone therefore measures
nothing again; a wider step range measures only the new candidates; a change to
`time`, `coupling`, `field`, `qubits`, `periodic` or `merge_adjacent_layers`
measures everything again. Reused candidates carry `measured_in`, the experiment
that ran them. `comparison_with_parent` puts the two limits and recommendations
side by side with their difference.

Continuing an interrupted experiment is the same operation with no changes:
`ketqat lab branch <id>` reuses what it finished and runs the rest.

## Exports

Written beside every experiment and again, anywhere, by `ketqat lab export`:

| File | Content |
|---|---|
| `experiment.json` | The record itself. |
| `candidates.json` | The candidate rows, the limit and the rule: enough to recompute the choice. |
| `comparison.md` | The answer, the definitions, the comparison with the parent and every candidate as a table. |
| `figure.svg` | Infidelity against total logical gates, both axes logarithmic. The two orders differ in colour and marker shape; the limit is a labelled line; the selection has a ring and a label; a follow-up also shows the previous limit and selection. |
| `rerun.sh`, `rerun.py` | Run it again (below). |
| `recommended-circuit.qasm` | The selected gate sequence as OpenQASM 3. `rzz` is declared with its standard definition, so a reader that inlines it sees three gates per `rzz`. |

Every value in every file comes from the one record.

![Infidelity against logical gate count for first- and second-order Trotter on a 4-qubit Ising chain, with the 1% and 0.1% limits and both selections marked](images/lab-trotter-orders.svg)

## Running it again

Each report carries the `ketqat lab compare ...` line that repeats it and a short
Python script. To also check the result:

```bash
KETQAT_HOME="$(mktemp -d)" sh exports/rerun.sh
# the same as: ketqat lab reproduce exports/experiment.json
```

This runs the saved specification as a new experiment and compares it with the
saved measurements candidate by candidate: gate counts must be equal, every
infidelity within `1e-9` (absolute; `--tolerance` changes it), and the
recommendation the same. It exits non-zero otherwise. Gate counts are integers
and reproduce exactly; infidelities come from a dense eigendecomposition and may
differ in their last digits between NumPy and BLAS builds. A candidate whose
infidelity sits within that distance of the limit could change sides on another machine.

## MCP tools

Served only by `ketqat-mcp --lab`. Without the flag the server lists and serves
exactly its ten read-only tools, and a Lab tool name is an unknown tool. An
argument other than `--lab` stops the server.

| Tool | Reads or writes | What it does |
|---|---|---|
| `lab_create_experiment` | writes | Run a new comparison from structured parameters. |
| `lab_branch_experiment` | writes | A follow-up from a saved experiment (`latest` by default) with `changes`. |
| `lab_get_experiment` | reads | The report of a saved experiment, or with `include_candidates` the record. |
| `lab_list_experiments` | reads | Saved experiments, newest first. |
| `lab_export_experiment` | writes | The exports, into `output_directory` or the experiment's own. |
| `lab_reproduce_experiment` | writes | Run a saved experiment again and compare. |

"Writes" means files under `KETQAT_HOME` (and `output_directory` for an export):
new experiment records, exports and run records. Nothing is overwritten or
deleted, and nothing leaves the machine. Each tool declares this in
`src/mcp/lab.ts`, and the MCP annotations are derived from the declaration:
`readOnlyHint` false for the four that write, `destructiveHint` and
`openWorldHint` false for all six.

Inputs are strict: an unknown parameter is refused, not ignored. The Python side
validates again and is the authority on limits; its refusals come back as tool
errors (`lab_refused`) with its message. If the Python package cannot be started
the error is `lab_runtime_missing` and says what to install.

## Python

```python
from ketqat_runner import lab

first = lab.create_experiment({"qubits": 4, "max_error": 0.01, "time_budget_seconds": 300})
first["selection"]["recommended"]       # order, steps, infidelity, gate_counts, run_id, margin
lab.build_report(first)["headline"]     # the report an agent receives

second = lab.branch_experiment(first["experimentId"], {"max_error": 0.001})
second["comparisonWithParent"]["difference"]
lab.list_experiments(); lab.load_experiment("latest")
```

## The demo, measured

Open chain, 4 qubits, `|0000>`, `J = h = t = 1`, orders 1 and 2, steps 1 to 32:
64 candidates, all measured. Run on 2026-11-29 from a clean virtual environment
installed from commit `a01b758`: Apple M2 Pro, macOS 27.0.1 arm64, Python
3.12.12, NumPy 2.5.5, ketqat 0.4.0.

| Limit | Selected | Infidelity | Total gates | 1-qubit | 2-qubit | Runner-up | Cheapest eligible first order | Elapsed |
|---|---|---:|---:|---:|---:|---|---|---:|
| 1% (`0.01`) | second order, 3 steps | 0.4793% | 25 | 16 | 9 | second order, 4 steps (0.1480%, 32 gates) | 8 steps (0.7752%, 56 gates) | 0.48 s; 64 run |
| 0.1% (`0.001`) | second order, 5 steps | 0.05993% | 39 | 24 | 15 | second order, 6 steps (0.02871%, 46 gates) | 23 steps (0.09181%, 161 gates) | 0.06 s; 64 reused |

Tightening the limit tenfold costs two more steps and 14 more gates (8 one-qubit,
6 two-qubit) at second order. The nearest cheaper candidates miss: second order,
2 steps (2.559%, 18 gates) for 1%, and second order, 4 steps (0.1480%, 32 gates)
for 0.1%. These are the fewest-gate settings among the 64 candidates measured,
under the counting rules above; they say nothing about other formulas, step
counts beyond 32 or any hardware.

With `merge_adjacent_layers: false` the same two settings are selected, at 33 and
55 gates.

## Limits

- One experiment kind: first- and second-order formulas for the transverse-field
  Ising chain, from `|0...0>`, up to 10 qubits and 512 candidates per experiment.
- Logical gate count only; see [what it means](#what-the-gate-count-means).
- The time budget is checked between candidates. One candidate cannot be
  interrupted part-way, but the product's ceiling bounds each at 30 s.
- A record left `running` by a process on another host is reported as interrupted.
- macOS and Linux are tested. Windows is not.

Candidates for the same experience after this one: surface-code memory at
distance 3 against distance 5, and Grover's search across iteration counts. Both
have catalog products with run records to build on. Neither is implemented here.
