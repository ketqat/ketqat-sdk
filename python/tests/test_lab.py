"""KetQat Lab (ketqat-sdk#309): gate counts, selection, history and the two surfaces.

Three kinds of check, kept apart on purpose:

- **Independent references.** Gate counts against closed forms derived by hand
  from the product formulas; states against dense Pauli matrices exponentiated
  by eigendecomposition, which share no code with `lab.gates` or
  `ketqat_runner.trotter`; and the exported circuit against the TypeScript
  engine's own parser and simulator.
- **The rule.** Selection on constructed rows: the inclusive limit on the stored
  float, ties, nothing eligible, nothing measured.
- **The record.** The demo end to end, recomputing the recommendation from the
  exported candidates without `lab.selection`; a follow-up that reuses
  measurements and leaves its parent untouched; a spent time budget; an
  interrupted run; and the CLI and a real MCP client agreeing.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import random
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ElementTree
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")

from ketqat_runner import lab  # noqa: E402
from ketqat_runner.lab import experiment as lab_experiment  # noqa: E402
from ketqat_runner.lab import store as lab_store  # noqa: E402
from ketqat_runner.lab.gates import (  # noqa: E402
    count_gates,
    planned_gate_counts,
    simulate_gate_sequence,
    to_openqasm3,
    trotter_gate_sequence,
)
from ketqat_runner.lab.selection import select  # noqa: E402
from ketqat_runner.trotter import trotter_evolution  # noqa: E402

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
DEMO = {"qubits": 4, "coupling": 1.0, "field": 1.0, "time": 1.0, "orders": [1, 2], "steps_min": 1, "steps_max": 32}


@pytest.fixture(autouse=True)
def _isolated_home(tmp_path, monkeypatch):
    monkeypatch.setenv("KETQAT_HOME", str(tmp_path / "home"))


def _cli(*args: str, home: Path, stdin: str | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "ketqat_runner.cli", "lab", *args],
        input=stdin,
        capture_output=True,
        text=True,
        env={**os.environ, "KETQAT_HOME": str(home)},
        timeout=300,
    )


def _node_helper(name: str) -> list[str]:
    """The command for a helper under tests/lab-helpers, or skip when it cannot run here."""
    node = shutil.which("node")
    built = (REPOSITORY_ROOT / "dist/mcp/bin.js").is_file()
    installed = (REPOSITORY_ROOT / "node_modules/@modelcontextprotocol/sdk").is_dir()
    if not (node and built and installed):
        pytest.skip("needs node, `npm ci` and `npm run build` (the CI Python job has all three)")
    return [node, str(REPOSITORY_ROOT / "tests/lab-helpers" / name)]


# ----------------------------------------------------------------- gate counts


@pytest.mark.parametrize(
    ("qubits", "periodic", "order", "steps", "merge", "expected"),
    [
        # First order: each step is one ZZ layer (one RZZ per bond) and one X layer (one RX per qubit).
        (4, False, 1, 1, True, (7, 4, 3)),
        (4, False, 1, 10, True, (70, 40, 30)),
        (4, False, 1, 10, False, (70, 40, 30)),
        # Second order, as written: X/2, ZZ, X/2 per step, so 2 X layers per step.
        (4, False, 2, 1, False, (11, 8, 3)),
        (4, False, 2, 3, False, (33, 24, 9)),
        # Second order, merged: neighbouring half steps fuse, leaving steps + 1 X layers.
        (4, False, 2, 1, True, (11, 8, 3)),
        (4, False, 2, 3, True, (25, 16, 9)),
        (4, False, 2, 5, True, (39, 24, 15)),
        # A ring of four has four bonds; a ring of two is left open (one bond).
        (4, True, 1, 2, True, (16, 8, 8)),
        (3, True, 2, 2, True, (15, 9, 6)),
        (3, False, 2, 2, False, (16, 12, 4)),
        (2, True, 1, 3, True, (9, 6, 3)),
        # One qubit has no bonds: every X layer merges into a single RX.
        (1, False, 1, 5, True, (1, 1, 0)),
        (1, False, 2, 5, False, (10, 10, 0)),
    ],
)
def test_gate_counts_match_hand_derived_values(qubits, periodic, order, steps, merge, expected) -> None:
    arguments = dict(coupling=0.7, field=1.3, time=0.9, steps=steps, order=order, periodic=periodic, merge_adjacent_layers=merge)
    total, one_qubit, two_qubit = expected
    counted = count_gates(trotter_gate_sequence(qubits, **arguments))
    assert counted == {"total": total, "one_qubit": one_qubit, "two_qubit": two_qubit}
    assert planned_gate_counts(qubits, **arguments) == counted


def test_demo_gate_counts_follow_the_closed_forms() -> None:
    """Open chain of n: first order r(2n - 1); second order merged n(r + 1) + (n - 1)r."""
    n = 4
    for steps in range(1, 33):
        first = planned_gate_counts(n, coupling=1.0, field=1.0, time=1.0, steps=steps, order=1)
        second = planned_gate_counts(n, coupling=1.0, field=1.0, time=1.0, steps=steps, order=2)
        assert first == {"total": steps * (2 * n - 1), "one_qubit": n * steps, "two_qubit": (n - 1) * steps}
        assert second == {
            "total": n * (steps + 1) + (n - 1) * steps,
            "one_qubit": n * (steps + 1),
            "two_qubit": (n - 1) * steps,
        }


def test_zero_angle_gates_are_not_counted() -> None:
    common = dict(time=1.0, steps=6, order=1)
    # No field: only ZZ layers remain, and with merging they are one layer.
    assert planned_gate_counts(4, coupling=1.0, field=0.0, **common) == {"total": 3, "one_qubit": 0, "two_qubit": 3}
    assert planned_gate_counts(4, coupling=1.0, field=0.0, merge_adjacent_layers=False, **common) == {
        "total": 18,
        "one_qubit": 0,
        "two_qubit": 18,
    }
    # No coupling: only X layers remain.
    assert planned_gate_counts(4, coupling=0.0, field=1.0, **common) == {"total": 4, "one_qubit": 4, "two_qubit": 0}
    # No time: nothing happens, so there is no circuit.
    assert planned_gate_counts(4, coupling=1.0, field=1.0, time=0.0, steps=6, order=2) == {
        "total": 0,
        "one_qubit": 0,
        "two_qubit": 0,
    }
    # A multiple of 2 pi is still a gate: angles are not reduced modulo the period.
    assert planned_gate_counts(2, coupling=0.0, field=math.pi, time=1.0, steps=1, order=1)["total"] == 2


# ---------------------------------------------------------------------- states


def _pauli_sum(n: int, terms: list[tuple[str, tuple[int, ...]]]) -> np.ndarray:
    """A sum of Pauli strings as a dense matrix; qubit q is bit q of the basis index."""
    paulis = {
        "I": np.eye(2, dtype=complex),
        "X": np.array([[0, 1], [1, 0]], dtype=complex),
        "Z": np.array([[1, 0], [0, -1]], dtype=complex),
    }
    total = np.zeros((1 << n, 1 << n), dtype=complex)
    for label, qubits in terms:
        factor = np.eye(1, dtype=complex)
        for qubit in reversed(range(n)):  # the most significant qubit is the leftmost Kronecker factor
            factor = np.kron(factor, paulis[label if qubit in qubits else "I"])
        total += factor
    return total


def _exponential(hermitian: np.ndarray, coefficient: complex) -> np.ndarray:
    values, vectors = np.linalg.eigh(hermitian)
    return vectors @ np.diag(np.exp(coefficient * values)) @ vectors.conj().T


def _reference_trotter_state(n: int, bonds, *, coupling, field, time, steps, order) -> np.ndarray:
    """exp(-iHt) split by the textbook formulas, as dense matrices. Shares nothing with the SDK."""
    dt = time / steps
    x_sum = _pauli_sum(n, [("X", (q,)) for q in range(n)])
    zz_sum = _pauli_sum(n, [("Z", bond) for bond in bonds]) if bonds else np.zeros((1 << n, 1 << n), dtype=complex)
    evolve_zz = _exponential(zz_sum, 1j * coupling * dt)  # exp(-i (-J ZZ) dt)
    if order == 1:
        step = _exponential(x_sum, 1j * field * dt) @ evolve_zz
    else:
        half = _exponential(x_sum, 1j * field * dt / 2)
        step = half @ evolve_zz @ half
    state = np.zeros(1 << n, dtype=complex)
    state[0] = 1.0
    for _ in range(steps):
        state = step @ state
    return state


@pytest.mark.parametrize(
    ("qubits", "bonds", "periodic"),
    [(1, [], False), (2, [(0, 1)], False), (3, [(0, 1), (1, 2)], False), (3, [(0, 1), (1, 2), (2, 0)], True)],
)
@pytest.mark.parametrize("order", [1, 2])
@pytest.mark.parametrize("merge", [True, False])
def test_gate_sequence_state_matches_dense_matrices_and_the_product(qubits, bonds, periodic, order, merge) -> None:
    physics = dict(coupling=0.8, field=1.1, time=0.7)
    for steps in (1, 2, 5):
        gates = trotter_gate_sequence(
            qubits, steps=steps, order=order, periodic=periodic, merge_adjacent_layers=merge, **physics
        )
        simulated = simulate_gate_sequence(gates, qubits)
        reference = _reference_trotter_state(qubits, bonds, steps=steps, order=order, **physics)
        product = trotter_evolution(qubits, steps=steps, order=order, periodic=periodic, **physics)
        # Amplitude by amplitude, including the global phase: RX and RZZ add none.
        assert np.allclose(simulated, reference, atol=1e-12, rtol=0)
        assert np.allclose(simulated, product, atol=1e-12, rtol=0)


def test_merging_changes_the_count_and_not_the_state() -> None:
    arguments = dict(coupling=1.0, field=1.0, time=1.0, steps=7, order=2)
    merged = trotter_gate_sequence(4, merge_adjacent_layers=True, **arguments)
    written = trotter_gate_sequence(4, merge_adjacent_layers=False, **arguments)
    assert len(written) - len(merged) == 4 * 6  # six interior boundaries, one RX per qubit saved at each
    assert np.allclose(simulate_gate_sequence(merged, 4), simulate_gate_sequence(written, 4), atol=1e-12, rtol=0)


def test_exported_circuit_agrees_with_the_typescript_engine() -> None:
    """Count and state, checked by code written in another language against the exported QASM."""
    command = _node_helper("engine-check.mjs")
    for order, steps, periodic in ((1, 3, False), (2, 3, False), (2, 2, True)):
        gates = trotter_gate_sequence(3, coupling=0.9, field=1.2, time=0.8, steps=steps, order=order, periodic=periodic)
        counts = count_gates(gates)
        completed = subprocess.run(
            command, input=to_openqasm3(gates, 3), capture_output=True, text=True, timeout=120, cwd=REPOSITORY_ROOT
        )
        assert completed.returncode == 0, completed.stderr
        engine = json.loads(completed.stdout)
        assert engine["qubits"] == 3
        # The engine inlines the declared rzz as cx, rz, cx: three gates, two of them two-qubit.
        assert engine["two_qubit_gate_count"] == 2 * counts["two_qubit"]
        assert engine["gate_count"] == counts["one_qubit"] + 3 * counts["two_qubit"]
        theirs = np.array(engine["statevector"]["real"]) + 1j * np.array(engine["statevector"]["imaginary"])
        ours = simulate_gate_sequence(gates, 3)
        assert abs(abs(np.vdot(ours, theirs)) ** 2 - 1.0) < 1e-12


# ------------------------------------------------------------------- selection


def _row(order: int, steps: int, total: int, infidelity: float, status: str = "completed") -> dict:
    return {
        "order": order,
        "steps": steps,
        "status": status,
        "infidelity": infidelity,
        "gate_counts": {"total": total, "one_qubit": total, "two_qubit": 0},
        "run_id": f"run-{order}-{steps}",
    }


def test_the_limit_is_inclusive_and_compared_before_rounding() -> None:
    exactly = _row(2, 3, 25, 0.01)
    just_over = _row(2, 2, 18, math.nextafter(0.01, 1.0))
    assert f"{just_over['infidelity']:.12f}" == f"{exactly['infidelity']:.12f}"  # indistinguishable once rounded
    chosen = select([just_over, exactly], 0.01)
    assert chosen["outcome"] == "selected"
    assert (chosen["recommended"]["order"], chosen["recommended"]["steps"]) == (2, 3)
    assert chosen["recommended"]["margin"] == 0.0
    assert chosen["eligible_count"] == 1
    assert chosen["closest_cheaper_rejected"]["steps"] == 2
    assert chosen["closest_cheaper_rejected"]["exceeds_max_error_by"] > 0


def test_ties_are_broken_by_infidelity_then_order_then_steps() -> None:
    rows = [
        _row(2, 4, 30, 0.004),
        _row(1, 6, 30, 0.002),  # same gates, smaller infidelity: wins
        _row(1, 9, 30, 0.002),  # same gates and infidelity, more steps
        _row(2, 5, 30, 0.002),  # same gates and infidelity, higher order
        _row(2, 9, 44, 0.0001),
    ]
    for seed in range(20):
        shuffled = rows[:]
        random.Random(seed).shuffle(shuffled)
        chosen = select(shuffled, 0.01)
        assert (chosen["recommended"]["order"], chosen["recommended"]["steps"]) == (1, 6)
        assert (chosen["runner_up"]["order"], chosen["runner_up"]["steps"]) == (1, 9)
        assert chosen["runner_up"]["difference_from_recommended"]["total_gates"] == 0


def test_no_eligible_candidate_is_not_a_failure_and_not_a_recommendation() -> None:
    chosen = select([_row(1, 1, 7, 0.75), _row(2, 1, 11, 0.53)], 0.01)
    assert chosen["outcome"] == "no_eligible_candidate"
    assert chosen["recommended"] is None
    assert chosen["closest_to_threshold"]["order"] == 2
    assert chosen["completed_count"] == 2 and chosen["eligible_count"] == 0


def test_candidates_that_did_not_run_are_neither_chosen_nor_ruled_out() -> None:
    rows = [
        _row(2, 2, 18, 0.0, status="not_run"),  # would win if it had been measured
        _row(2, 3, 25, 0.004),
        _row(1, 8, 56, 0.007, status="failed"),
    ]
    chosen = select(rows, 0.01)
    assert (chosen["recommended"]["order"], chosen["recommended"]["steps"]) == (2, 3)
    assert chosen["scope"]["all_cheaper_candidates_completed"] is False
    assert [c["steps"] for c in chosen["scope"]["cheaper_candidates_not_completed"]] == [2]
    assert "1 completed candidates (of 3 planned)" in chosen["scope"]["claim"]

    nothing = select([_row(1, 1, 7, 0.0, status="not_run")], 0.01)
    assert nothing["outcome"] == "not_evaluated" and nothing["recommended"] is None


# ------------------------------------------------------------------ experiments


def _recompute(candidates: list[dict], max_error: float) -> tuple[int, int] | None:
    """The stated rule, written out again without `lab.selection`."""
    eligible = [c for c in candidates if c["status"] == "completed" and c["infidelity"] <= max_error]
    if not eligible:
        return None
    best = min(eligible, key=lambda c: (c["gate_counts"]["total"], c["infidelity"], c["order"], c["steps"]))
    return best["order"], best["steps"]


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_demo_one_percent_then_a_tenth_of_a_percent(tmp_path) -> None:
    first = lab.create_experiment({**DEMO, "max_error": 0.01, "time_budget_seconds": 300, "goal": "1% in 5 minutes"})
    assert first["status"] == "complete"
    assert first["progress"] == {"planned": 64, "completed": 64, "failed": 0, "not_run": 0, "reused": 0, "executed": 64}
    assert first["elapsedSeconds"] < 300
    chosen = first["selection"]["recommended"]
    assert (chosen["order"], chosen["steps"]) == (2, 3)
    assert chosen["gate_counts"] == {"total": 25, "one_qubit": 16, "two_qubit": 9}
    assert chosen["infidelity"] == pytest.approx(0.004792577922, abs=1e-10)
    assert first["selection"]["runner_up"]["steps"] == 4
    assert first["selection"]["best_per_order"]["1"]["steps"] == 8
    assert first["selection"]["scope"]["all_cheaper_candidates_completed"] is True

    # Every candidate went through the catalog product and kept its run record.
    from ketqat_runner.catalog import load_record

    for candidate in first["candidates"]:
        record = load_record(candidate["run_id"])
        assert record.product_id == "kq.algorithms.trotter-ising-dynamics"
        assert (record.parameters["order"], record.parameters["steps"]) == (candidate["order"], candidate["steps"])
        assert record.result_sha256 == candidate["result_sha256"] and record.verify_result_hash()
        assert abs(record.result["infidelity"] - candidate["infidelity"]) <= lab_experiment.CONSISTENCY_TOLERANCE

    # The exports are the record, and the recommendation follows from the exported rows alone.
    exports = lab_store.experiment_directory(first["experimentId"]) / "exports"
    exported = json.loads((exports / "candidates.json").read_text())
    assert exported["candidates"] == first["candidates"]
    assert _recompute(exported["candidates"], exported["max_error"]) == (2, 3)
    assert json.loads((exports / "experiment.json").read_text()) == first
    table = (exports / "comparison.md").read_text()
    assert "| 2 | 3 | 25 | 16 | 9 | 0.4793% | **selected** |" in table
    assert first["candidates"][0]["run_id"] in table

    parent_path = lab_store.experiment_path(first["experimentId"])
    parent_bytes = _sha256(parent_path)
    runs_before = len(list((tmp_path / "home" / "runs").iterdir()))

    second = lab.branch_experiment("latest", {"max_error": 0.001})
    assert second["parentId"] == first["experimentId"]
    assert second["changes"] == [{"field": "max_error", "from": 0.01, "to": 0.001}]
    assert second["progress"]["reused"] == 64 and second["progress"]["executed"] == 0
    assert second["reuse"]["from_parent"] is True
    assert len(list((tmp_path / "home" / "runs").iterdir())) == runs_before  # nothing was measured again
    chosen = second["selection"]["recommended"]
    assert (chosen["order"], chosen["steps"]) == (2, 5)
    assert chosen["gate_counts"] == {"total": 39, "one_qubit": 24, "two_qubit": 15}
    assert _recompute(second["candidates"], 0.001) == (2, 5)
    assert all(c["measured_in"] == first["experimentId"] for c in second["candidates"])

    comparison = second["comparisonWithParent"]
    assert comparison["parent"]["max_error"] == 0.01 and comparison["this"]["max_error"] == 0.001
    assert comparison["parent"]["recommended"]["steps"] == 3 and comparison["this"]["recommended"]["steps"] == 5
    assert comparison["difference"] == {
        "order_changed": False,
        "steps": 2,
        "total_gates": 14,
        "one_qubit_gates": 8,
        "two_qubit_gates": 6,
        "infidelity": chosen["infidelity"] - first["selection"]["recommended"]["infidelity"],
        "total_gates_ratio": 39 / 25,
    }

    # The parent is byte for byte what it was, still opens, and cannot be written over.
    assert _sha256(parent_path) == parent_bytes
    assert lab.load_experiment(first["experimentId"]) == first
    with pytest.raises(lab.LabStoreError, match="final"):
        lab_store.write_experiment({**first, "status": "running"})
    assert [summary["experimentId"] for summary in lab.list_experiments()] == [
        second["experimentId"],
        first["experimentId"],
    ]

    report = lab.build_report(second)
    assert report["headline"]["steps"] == 5 and report["headline"]["total_gates"] == 39
    assert "| change | | same | +2 | +14 | +8 | +6 |" in report["comparison_with_parent_markdown"]
    assert report["rerun"]["command"].startswith("ketqat lab compare trotter-orders --qubits 4 ")
    assert Path(report["artifacts"]["figure_svg"]).is_file()


def test_figure_marks_both_orders_the_limits_and_the_choice() -> None:
    first = lab.create_experiment({**DEMO, "steps_max": 12})
    second = lab.branch_experiment(first["experimentId"], {"max_error": 0.001})
    exports = lab_store.experiment_directory(second["experimentId"]) / "exports"
    svg = (exports / "figure.svg").read_text()
    root = ElementTree.fromstring(svg)  # well-formed XML
    namespace = "{http://www.w3.org/2000/svg}"
    text = " ".join(element.text or "" for element in root.iter(f"{namespace}text"))
    for expected in (
        "First order (Lie-Trotter)",
        "Second order (Strang)",
        "limit 0.1%",
        "previous limit 1%",
        "selected: 5 steps, 39 gates",
        "previous: 3 steps, 25 gates",
        "Total logical gates",
    ):
        assert expected in text
    assert len(root.findall(f".//{namespace}path[@class='line series-1']")) == 1
    assert len(root.findall(f".//{namespace}path[@class='line series-2']")) == 1
    # One marker with a tooltip per measured candidate, and different shapes per order.
    assert len(root.findall(f".//{namespace}g/{namespace}title")) == 24
    assert len(root.findall(f".//{namespace}g/{namespace}circle")) == 12
    assert len(root.findall(f".//{namespace}g/{namespace}rect")) == 12
    qasm = (exports / "recommended-circuit.qasm").read_text()
    assert qasm.count("\nrx(") == 24 and qasm.count("\nrzz(") == 15


def test_a_spent_time_budget_leaves_a_partial_experiment_limited_to_what_ran() -> None:
    ticks = iter(range(10_000))
    record = lab.create_experiment(
        {**DEMO, "max_error": 0.01, "time_budget_seconds": 40.0}, clock=lambda: float(next(ticks))
    )
    progress = record["progress"]
    assert record["status"] == "partial" and record["stopReason"] == "time_budget_exhausted"
    assert 0 < progress["completed"] < progress["planned"] == 64
    assert progress["not_run"] == 64 - progress["completed"] and progress["failed"] == 0
    # Cheapest first: what ran is a prefix of the plan, so nothing cheaper than the choice was skipped.
    statuses = [candidate["status"] for candidate in record["candidates"]]
    assert statuses == ["completed"] * progress["completed"] + ["not_run"] * progress["not_run"]
    assert all(c["not_run_reason"] == "time_budget_exhausted" for c in record["candidates"] if c["status"] == "not_run")
    totals = [candidate["gate_counts"]["total"] for candidate in record["candidates"]]
    assert totals == sorted(totals)
    selection = record["selection"]
    assert selection["outcome"] == "selected"
    assert (selection["recommended"]["order"], selection["recommended"]["steps"]) == (2, 3)
    assert selection["scope"]["all_cheaper_candidates_completed"] is True
    assert f"{progress['completed']} completed candidates (of 64 planned)" in selection["scope"]["claim"]
    assert _recompute(record["candidates"], 0.01) == (2, 3)

    # A stricter limit than anything measured in the time available: partial, and nothing eligible.
    ticks = iter(range(10_000))
    strict = lab.create_experiment(
        {**DEMO, "max_error": 1e-6, "time_budget_seconds": 40.0}, clock=lambda: float(next(ticks))
    )
    assert strict["status"] == "partial" and strict["selection"]["outcome"] == "no_eligible_candidate"
    assert strict["selection"]["recommended"] is None

    # No time at all: nothing measured, which is a failed experiment and not "no eligible candidate".
    ticks = iter(range(10_000))
    empty = lab.create_experiment({**DEMO, "time_budget_seconds": 0.5}, clock=lambda: float(next(ticks)))
    assert empty["status"] == "failed" and empty["stopReason"] == "time_budget_exhausted"
    assert empty["progress"]["completed"] == 0 and empty["selection"]["outcome"] == "not_evaluated"


def test_a_failed_candidate_is_recorded_and_the_rest_still_run(monkeypatch) -> None:
    real = lab_experiment.measure_candidate

    def flaky(spec, order, steps, exact):
        if (order, steps) == (1, 2):
            raise lab.LabMeasurementError("simulated disagreement")
        return real(spec, order, steps, exact)

    monkeypatch.setattr(lab_experiment, "measure_candidate", flaky)
    record = lab.create_experiment({**DEMO, "steps_max": 4})
    assert record["status"] == "partial" and record["stopReason"] == "candidate_failures"
    assert record["progress"] == {"planned": 8, "completed": 7, "failed": 1, "not_run": 0, "reused": 0, "executed": 7}
    failed = [c for c in record["candidates"] if c["status"] == "failed"]
    assert [(c["order"], c["steps"]) for c in failed] == [(1, 2)]
    assert "simulated disagreement" in failed[0]["error"]
    assert record["selection"]["scope"]["cheaper_candidates_not_completed"][0]["status"] == "failed"


def test_an_interruption_keeps_what_was_measured(monkeypatch) -> None:
    real = lab_experiment.measure_candidate
    calls = {"count": 0}

    def interrupted(spec, order, steps, exact):
        calls["count"] += 1
        if calls["count"] == 4:
            raise KeyboardInterrupt
        return real(spec, order, steps, exact)

    monkeypatch.setattr(lab_experiment, "measure_candidate", interrupted)
    record = lab.create_experiment({**DEMO, "steps_max": 4})
    assert record["status"] == "partial" and record["stopReason"] == "interrupted"
    assert record["progress"]["completed"] == 3 and record["progress"]["not_run"] == 5
    assert lab.load_experiment(record["experimentId"]) == record


def test_a_killed_run_is_reported_as_interrupted_and_can_be_continued() -> None:
    finished = lab.create_experiment({**DEMO, "steps_max": 4})
    # What a process killed after three candidates leaves behind: status running, a dead owner.
    dead = subprocess.Popen([sys.executable, "-c", "pass"])
    dead.wait()
    abandoned = json.loads(json.dumps(finished))
    abandoned["experimentId"] = "lab-20200101T000000Z-0badc0de"
    abandoned["status"], abandoned["finishedAt"], abandoned["selection"] = "running", None, None
    abandoned["runner"] = {"pid": dead.pid, "host": lab_store.runner_identity()["host"]}
    for candidate in abandoned["candidates"][3:]:
        for name in ("infidelity", "fidelity", "run_id", "result_sha256", "product_infidelity", "eligible"):
            candidate.pop(name, None)
        candidate["status"] = "pending"
    path = lab_store.experiment_path(abandoned["experimentId"])
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(abandoned))

    seen = lab.load_experiment(abandoned["experimentId"])
    assert seen["status"] == "interrupted" and "never finalised" in seen["statusReason"]
    assert [c["status"] for c in seen["candidates"]] == ["completed"] * 3 + ["pending"] * 5
    assert json.loads(path.read_text())["status"] == "running"  # reading does not rewrite the file
    listed = {summary["experimentId"]: summary["status"] for summary in lab.list_experiments()}
    assert listed[abandoned["experimentId"]] == "interrupted"

    # Continuing it is a new experiment that reuses the three measurements and runs the other five.
    resumed = lab.branch_experiment(abandoned["experimentId"], {})
    assert resumed["status"] == "complete" and resumed["parentId"] == abandoned["experimentId"]
    assert resumed["progress"]["reused"] == 3 and resumed["progress"]["executed"] == 5
    for name in ("order", "steps", "infidelity", "gate_counts"):
        assert resumed["selection"]["recommended"][name] == finished["selection"]["recommended"][name]


def test_measurements_are_reused_only_when_the_conditions_match() -> None:
    first = lab.create_experiment({**DEMO, "steps_max": 6})

    wider = lab.branch_experiment(first["experimentId"], {"steps_max": 8})
    assert wider["progress"]["reused"] == 12 and wider["progress"]["executed"] == 4

    longer = lab.branch_experiment(first["experimentId"], {"time": 2.0})
    assert longer["progress"]["reused"] == 0 and longer["progress"]["executed"] == 12
    assert longer["reuse"]["from_parent"] is False and "differ" in longer["reuse"]["reason"]
    assert longer["conditionFingerprint"] != first["conditionFingerprint"]

    unmerged = lab.branch_experiment(first["experimentId"], {"merge_adjacent_layers": False})
    assert unmerged["progress"]["reused"] == 0
    assert unmerged["definitions"]["cost"]["merge_adjacent_layers"] is False
    by_key = {(c["order"], c["steps"]): c for c in unmerged["candidates"]}
    assert by_key[(2, 3)]["gate_counts"]["total"] == 33 and by_key[(1, 3)]["gate_counts"]["total"] == 21

    # A different implementation version is a different condition, whatever the physics.
    assert lab_experiment.condition_fingerprint(
        lab.normalize_spec(first["spec"]), {**first["implementation"], "lab_version": "next"}
    ) != first["conditionFingerprint"]

    with pytest.raises(lab.LabSpecError, match="Nothing differs"):
        lab.branch_experiment(first["experimentId"], {})
    with pytest.raises(lab.LabSpecError, match="cannot be changed"):
        lab.branch_experiment(first["experimentId"], {"kind": "something-else"})


def test_requests_that_cannot_run_are_refused_before_anything_is_written(tmp_path) -> None:
    for spec, message in (
        ({"qubits": 11}, "limit 10 qubits"),  # the product's own ceiling, with its message
        ({"coupling": 1e9}, "above the maximum"),
        ({"max_error": 0}, "max_error"),
        ({"max_error": 1.5}, "max_error"),
        ({"orders": [3]}, "orders"),
        ({"steps_min": 5, "steps_max": 2}, "above steps_max"),
        ({"steps_max": 600}, "above the limit of 512"),
        ({"time_budget_seconds": 1e6}, "time_budget_seconds"),
        ({"shots": 100}, "Unknown field"),
        ({"kind": "grover"}, "Unknown experiment kind"),
    ):
        with pytest.raises(lab.LabSpecError, match=message):
            lab.create_experiment(spec)
    assert not (tmp_path / "home").exists()


def test_reproduction_in_a_new_store_matches_and_a_tampered_reference_does_not(tmp_path, monkeypatch) -> None:
    original = lab.create_experiment({**DEMO, "steps_max": 10})
    exports = lab_store.experiment_directory(original["experimentId"]) / "exports"
    carried = tmp_path / "carried"
    shutil.copytree(exports, carried)

    monkeypatch.setenv("KETQAT_HOME", str(tmp_path / "elsewhere"))
    reference = lab.read_experiment_file(carried / "experiment.json")
    again = lab.reproduce_experiment(reference)
    report = again["reproduction"]
    assert again["reproduces"] == original["experimentId"] and again["experimentId"] != original["experimentId"]
    assert report["reproduced"] is True and report["candidates_compared"] == 20
    assert report["max_abs_infidelity_difference"] <= report["infidelity_abs_tolerance"] == 1e-9
    assert report["gate_count_mismatches"] == [] and report["recommendation_matches"] is True

    # The generated shell script is the same check, runnable from the exported directory alone.
    script = subprocess.run(
        ["sh", str(carried / "rerun.sh"), "--json"],
        capture_output=True,
        text=True,
        timeout=300,
        env={
            **os.environ,
            "KETQAT_HOME": str(tmp_path / "third"),
            "PATH": f"{Path(sys.executable).parent}{os.pathsep}{os.environ['PATH']}",
        },
    )
    assert script.returncode == 0, script.stderr
    assert json.loads(script.stdout)["reproduction"]["reproduced"] is True

    tampered = json.loads(json.dumps(reference))
    tampered["candidates"][5]["infidelity"] += 1e-6
    tampered["candidates"][6]["gate_counts"]["total"] += 1
    mismatch = lab.reproduce_experiment(tampered)["reproduction"]
    assert mismatch["reproduced"] is False
    assert len(mismatch["infidelity_mismatches"]) == 1 and len(mismatch["gate_count_mismatches"]) == 1


# -------------------------------------------------------------------- surfaces


def _comparable(record_or_report: dict) -> dict:
    """What must be identical however an experiment was requested."""
    return {
        "definitions": record_or_report["definitions"],
        "physics": record_or_report["physics"],
        "objective": {k: v for k, v in record_or_report["objective"].items() if k != "goal"},
    }


def _rows(record: dict) -> list[tuple]:
    return [
        (c["order"], c["steps"], c["status"], c["gate_counts"]["total"], c["gate_counts"]["one_qubit"],
         c["gate_counts"]["two_qubit"], c["infidelity"])
        for c in record["candidates"]
    ]  # fmt: skip


def test_cli_flags_and_cli_json_specification_are_the_same_experiment(tmp_path) -> None:
    flags = _cli(
        "compare", "trotter-orders", "--qubits", "4", "--coupling", "1", "--field", "1", "--time", "1",
        "--orders", "1,2", "--steps", "1:32", "--max-error", "0.01", "--time-budget", "300", "--full",
        home=tmp_path / "flags",
    )  # fmt: skip
    assert flags.returncode == 0, flags.stderr
    spec = _cli(
        "create", "--spec", "-", "--full",
        home=tmp_path / "spec",
        stdin=json.dumps({**DEMO, "max_error": 0.01, "time_budget_seconds": 300}),
    )  # fmt: skip
    assert spec.returncode == 0, spec.stderr
    by_flags, by_spec = json.loads(flags.stdout), json.loads(spec.stdout)
    assert _rows(by_flags) == _rows(by_spec) and len(_rows(by_flags)) == 64
    assert by_flags["selection"]["recommended"].keys() == by_spec["selection"]["recommended"].keys()
    for name in ("order", "steps", "infidelity", "gate_counts"):
        assert by_flags["selection"]["recommended"][name] == by_spec["selection"]["recommended"][name]
    assert _comparable(by_flags) == _comparable(by_spec)
    assert by_flags["conditionFingerprint"] == by_spec["conditionFingerprint"]

    # The follow-up needs neither the earlier parameters nor the experiment ID.
    follow_up = _cli("branch", "latest", "--set", "max_error=0.001", "--json", home=tmp_path / "flags")
    assert follow_up.returncode == 0, follow_up.stderr
    report = json.loads(follow_up.stdout)
    assert (report["headline"]["order"], report["headline"]["steps"], report["headline"]["total_gates"]) == (2, 5, 39)
    assert report["comparison_with_parent"]["difference"]["total_gates"] == 14
    assert report["examined"]["reused"] == 64

    human = _cli("show", home=tmp_path / "flags")
    assert "Recommended: order 2, 5 steps" in human.stdout and "39 logical" in human.stdout
    listing = _cli("list", "--json", home=tmp_path / "flags")
    assert [e["max_error"] for e in json.loads(listing.stdout)["experiments"]] == [0.001, 0.01]

    exported = _cli("export", "latest", "--output", str(tmp_path / "out"), "--json", home=tmp_path / "flags")
    assert exported.returncode == 0, exported.stderr
    assert sorted(path.name for path in (tmp_path / "out").iterdir()) == [
        "candidates.json", "comparison.md", "experiment.json", "figure.svg",
        "recommended-circuit.qasm", "rerun.py", "rerun.sh",
    ]  # fmt: skip


def test_cli_exit_status_separates_refused_empty_and_ineligible(tmp_path) -> None:
    refused = _cli("compare", "trotter-orders", "--qubits", "11", home=tmp_path / "home")
    assert refused.returncode == 2 and "limit 10 qubits" in refused.stderr and refused.stdout == ""
    assert not (tmp_path / "home").exists()

    missing = _cli("show", "lab-20200101T000000Z-00000000", home=tmp_path / "home")
    assert missing.returncode == 2 and "No Lab experiment" in missing.stderr
    assert _cli("show", "../../etc/passwd", home=tmp_path / "home").returncode == 2

    # Nothing fits a budget this small: nothing measured, exit 1, and the record says why.
    empty = _cli("compare", "trotter-orders", "--steps", "1:4", "--time-budget", "1e-9", "--json", home=tmp_path / "home")
    report = json.loads(empty.stdout)
    assert empty.returncode == 1
    assert (report["status"], report["stopReason"], report["outcome"]) == ("failed", "time_budget_exhausted", "not_evaluated")
    assert report["examined"]["completed"] == 0 and report["examined"]["planned"] == 8 and report["headline"] is None

    # Everything measured and nothing within the limit: the command succeeded; the outcome says so.
    strict = _cli("compare", "trotter-orders", "--steps", "1:4", "--max-error", "1e-9", "--json", home=tmp_path / "home")
    report = json.loads(strict.stdout)
    assert strict.returncode == 0
    assert (report["status"], report["outcome"]) == ("complete", "no_eligible_candidate")
    assert report["examined"]["completed"] == 8 and report["closest_to_threshold"]["steps"] == 4


def test_a_real_mcp_client_gets_the_same_experiment_as_the_cli(tmp_path) -> None:
    """The official MCP client, a real stdio pipe, `ketqat-mcp --lab`, and this interpreter behind it."""
    command = _node_helper("mcp-session.mjs")
    parameters = {**DEMO, "max_error": 0.01, "time_budget_seconds": 300}

    cli_run = _cli("create", "--spec", "-", "--full", home=tmp_path / "cli", stdin=json.dumps(parameters))
    assert cli_run.returncode == 0, cli_run.stderr
    by_cli = json.loads(cli_run.stdout)

    session = subprocess.run(
        command,
        input=json.dumps(
            {
                "lab": True,
                "calls": [
                    {"name": "lab_create_experiment", "arguments": {**parameters, "goal": "1% within 5 minutes"}},
                    {"name": "lab_get_experiment", "arguments": {"include_candidates": True}},
                    {"name": "lab_branch_experiment", "arguments": {"changes": {"max_error": 0.001}}},
                    {"name": "lab_list_experiments", "arguments": {}},
                    {"name": "lab_create_experiment", "arguments": {"qubits": 4, "steps_min": 9, "steps_max": 3}},
                    {"name": "lab_get_experiment", "arguments": {"experiment_id": "../../secret"}},
                ],
            }
        ),
        capture_output=True,
        text=True,
        timeout=600,
        cwd=REPOSITORY_ROOT,
        env={**os.environ, "KETQAT_HOME": str(tmp_path / "mcp"), "KETQAT_PYTHON": sys.executable},
    )
    assert session.returncode == 0, session.stderr
    outcome = json.loads(session.stdout)
    created, stored, follow_up, listing, refused, traversal = outcome["results"]

    # Side effects are declared: only the two tools that read are marked read-only.
    hints = {tool["name"]: tool["annotations"] for tool in outcome["tools"] if tool["name"].startswith("lab_")}
    assert {name for name, hint in hints.items() if hint["readOnlyHint"]} == {"lab_get_experiment", "lab_list_experiments"}
    assert all(hint["destructiveHint"] is False and hint["openWorldHint"] is False for hint in hints.values())
    assert all(tool["annotations"]["readOnlyHint"] for tool in outcome["tools"] if not tool["name"].startswith("lab_"))

    assert created["isError"] is False
    report = created["structuredContent"]
    assert (report["status"], report["outcome"]) == ("complete", "selected")
    assert report["examined"]["completed"] == report["examined"]["planned"] == 64
    assert report["objective"]["goal"] == "1% within 5 minutes"

    # Candidates, recommendation and definitions: the same through MCP as from the terminal.
    by_mcp = stored["structuredContent"]
    assert by_mcp["experimentId"] == report["experimentId"]
    assert _rows(by_mcp) == _rows(by_cli)
    for name in ("order", "steps", "infidelity", "gate_counts"):
        assert by_mcp["selection"]["recommended"][name] == by_cli["selection"]["recommended"][name]
    assert _comparable(by_mcp) == _comparable(by_cli)
    assert by_mcp["conditionFingerprint"] == by_cli["conditionFingerprint"]

    assert follow_up["isError"] is False
    second = follow_up["structuredContent"]
    assert second["parentId"] == report["experimentId"]
    assert (second["headline"]["order"], second["headline"]["steps"], second["headline"]["total_gates"]) == (2, 5, 39)
    assert second["comparison_with_parent"]["parent"]["recommended"]["steps"] == 3
    assert second["examined"]["reused"] == 64 and second["examined"]["executed"] == 0
    assert [e["experimentId"] for e in listing["structuredContent"]["experiments"]] == [
        second["experimentId"],
        report["experimentId"],
    ]

    # Refusals come back as tool errors with the SDK's own message, not as broken plumbing.
    assert refused["isError"] is True and "above steps_max" in json.loads(refused["text"])["message"]
    assert traversal["isError"] is True and json.loads(traversal["text"])["error"] == "invalid_input"


def test_a_lab_run_imports_no_network_code(tmp_path) -> None:
    forbidden = ["ketqat_runner.catalog.net", "ketqat_runner.catalog.report", "ketqat_runner.publish",
                 "ketqat_runner.jobs", "urllib.request", "http.client", "socketserver"]  # fmt: skip
    script = (
        "import json, sys\n"
        "from ketqat_runner import lab\n"
        "first = lab.create_experiment({'steps_max': 3})\n"
        "lab.branch_experiment('latest', {'max_error': 0.5})\n"
        f"print(json.dumps([name for name in {forbidden!r} if name in sys.modules]))\n"
    )
    completed = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        env={**os.environ, "KETQAT_HOME": str(tmp_path / "home")},
        timeout=300,
    )
    assert completed.returncode == 0, completed.stderr
    assert json.loads(completed.stdout) == []
