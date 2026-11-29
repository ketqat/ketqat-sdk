"""Run a Lab comparison: measure every candidate under one set of conditions, then choose.

The first (and so far only) kind is ``trotter-order-comparison``: first- and
second-order product formulas for the transverse-field Ising chain, over a
range of step counts, ranked by logical gate count among the candidates whose
infidelity against the exact state is within a limit.

Each candidate is measured in two ways that must agree:

1. Its gate sequence (`gates.trotter_gate_sequence`) is applied gate by gate to
   ``|0...0>`` and compared with the exact state. The infidelity used for the
   choice and the gate count used as the cost both come from this sequence.
2. The catalog product ``trotter-ising-dynamics`` is run with the same
   parameters through `ketqat_runner.catalog.run`. That writes an ordinary run
   record (the candidate keeps its run ID), applies the product's resource
   ceilings, and gives a second infidelity, from the product's own evolution
   code, that must match the first.

Everything is local: no account, no network, no hardware.
"""

from __future__ import annotations

import hashlib
import math
import time as _time
from typing import Any, Callable, Mapping

from ..hashing import canonical_json
from ..runner_version import SDK_VERSION
from . import selection as _selection
from .gates import (
    cost_definition,
    count_gates,
    planned_gate_counts,
    simulate_gate_sequence,
    trotter_gate_sequence,
)
from .store import (
    FINAL_STATUSES,
    LabStoreError,
    EXPERIMENT_SCHEMA,
    load_experiment,
    new_experiment_id,
    runner_identity,
    write_experiment,
)

KIND = "trotter-order-comparison"
PRODUCT_SLUG = "trotter-ising-dynamics"
PRODUCT_VERSION = "1.0.0"

#: Bump when the measurement, the gate sequence or the counting rules change.
#: Saved measurements are reused only by an experiment with the same value.
LAB_IMPLEMENTATION_VERSION = "1"

MAX_CANDIDATES = 512
MAX_TIME_BUDGET_SECONDS = 3600.0
#: The Lab's infidelity and the product's (rounded to 12 places) must agree this closely.
CONSISTENCY_TOLERANCE = 1e-10
#: A re-run on another machine is expected to reproduce every infidelity this closely.
REPRODUCTION_TOLERANCE = 1e-9

DEFAULT_SPEC: dict[str, Any] = {
    "kind": KIND,
    "goal": None,
    "qubits": 4,
    "coupling": 1.0,
    "field": 1.0,
    "time": 1.0,
    "periodic": False,
    "orders": [1, 2],
    "steps_min": 1,
    "steps_max": 32,
    "max_error": 0.01,
    "merge_adjacent_layers": True,
    "time_budget_seconds": 300.0,
}

#: Fields a follow-up experiment may change. `kind` is not one of them.
CHANGEABLE_FIELDS = tuple(key for key in DEFAULT_SPEC if key != "kind")

#: Fields that define what is measured. A change to any other field (the limit,
#: the budget, the stated goal) leaves saved measurements valid.
_PHYSICS_FIELDS = ("qubits", "coupling", "field", "time", "periodic")


class LabSpecError(ValueError):
    """Structured parameters that do not describe a runnable experiment. Nothing was run."""


class LabMeasurementError(RuntimeError):
    """A candidate whose two measurements disagree, or whose state is not normalised."""


# ----------------------------------------------------------------------- spec


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _is_integer(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def normalize_spec(raw: Mapping[str, Any]) -> dict[str, Any]:
    """Check structured parameters and fill in defaults. Nothing is coerced silently."""
    if not isinstance(raw, Mapping):
        raise LabSpecError("An experiment specification is a JSON object.")
    unknown = sorted(set(raw) - set(DEFAULT_SPEC))
    if unknown:
        raise LabSpecError(
            f"Unknown field(s) {', '.join(unknown)}. Known fields: {', '.join(DEFAULT_SPEC)}."
        )
    spec = {**DEFAULT_SPEC, **{key: value for key, value in raw.items() if value is not None or key == "goal"}}

    if spec["kind"] != KIND:
        raise LabSpecError(f"Unknown experiment kind {spec['kind']!r}. This SDK implements {KIND!r}.")
    if spec["goal"] is not None and (not isinstance(spec["goal"], str) or len(spec["goal"]) > 2000):
        raise LabSpecError("goal is a string of at most 2000 characters, or null.")
    if not _is_integer(spec["qubits"]) or spec["qubits"] < 1:
        raise LabSpecError(f"qubits must be a positive integer; got {spec['qubits']!r}.")
    for name in ("coupling", "field", "time"):
        if not _is_number(spec[name]):
            raise LabSpecError(f"{name} must be a finite number; got {spec[name]!r}.")
        spec[name] = float(spec[name])
    if not isinstance(spec["periodic"], bool):
        raise LabSpecError(f"periodic must be true or false; got {spec['periodic']!r}.")
    if not isinstance(spec["merge_adjacent_layers"], bool):
        raise LabSpecError(f"merge_adjacent_layers must be true or false; got {spec['merge_adjacent_layers']!r}.")

    orders = spec["orders"]
    if (
        not isinstance(orders, (list, tuple))
        or not orders
        or any(not _is_integer(order) or order not in (1, 2) for order in orders)
        or len(set(orders)) != len(orders)
    ):
        raise LabSpecError(f"orders must be a non-empty list of distinct values from [1, 2]; got {orders!r}.")
    spec["orders"] = sorted(orders)

    for name in ("steps_min", "steps_max"):
        if not _is_integer(spec[name]) or spec[name] < 1:
            raise LabSpecError(f"{name} must be a positive integer; got {spec[name]!r}.")
    if spec["steps_min"] > spec["steps_max"]:
        raise LabSpecError(f"steps_min ({spec['steps_min']}) is above steps_max ({spec['steps_max']}).")
    planned = len(spec["orders"]) * (spec["steps_max"] - spec["steps_min"] + 1)
    if planned > MAX_CANDIDATES:
        raise LabSpecError(
            f"{planned} candidates is above the limit of {MAX_CANDIDATES} per experiment. "
            "Narrow the step range or compare one order."
        )

    if not _is_number(spec["max_error"]) or not 0 < spec["max_error"] <= 1:
        raise LabSpecError(
            f"max_error is an infidelity in (0, 1], for example 0.01 for 1%; got {spec['max_error']!r}."
        )
    spec["max_error"] = float(spec["max_error"])
    budget = spec["time_budget_seconds"]
    if not _is_number(budget) or not 0 < budget <= MAX_TIME_BUDGET_SECONDS:
        raise LabSpecError(
            f"time_budget_seconds must be in (0, {MAX_TIME_BUDGET_SECONDS:.0f}]; got {budget!r}."
        )
    spec["time_budget_seconds"] = float(budget)
    return {key: spec[key] for key in DEFAULT_SPEC}


def _product_parameters(spec: Mapping[str, Any], order: int, steps: int) -> dict[str, Any]:
    return {
        "qubits": spec["qubits"],
        "coupling": spec["coupling"],
        "field": spec["field"],
        "time": spec["time"],
        "steps": steps,
        "order": order,
        "periodic": spec["periodic"],
        "fit_scaling": False,
    }


def _plan(spec: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Every candidate with its gate count, cheapest first.

    Cheapest first is also the evaluation order. If the time budget runs out,
    what was measured is then every candidate up to some cost, so a
    recommendation found among them cannot be undercut by one that was skipped.
    """
    from ..catalog.loader import load_catalog
    from ..catalog.params import ParameterError, resolve_parameters
    from ..catalog.products import load_implementation

    product, _ = load_catalog().resolve(PRODUCT_SLUG)
    implementation = load_implementation(product.id)
    label = f"{PRODUCT_SLUG}@{PRODUCT_VERSION}"

    candidates = []
    for order in spec["orders"]:
        for steps in range(spec["steps_min"], spec["steps_max"] + 1):
            parameters = _product_parameters(spec, order, steps)
            try:
                # The product's own declared ranges and resource ceilings apply to every candidate.
                resolved = resolve_parameters(product.inputs, parameters, product_label=label)
                implementation.validate(resolved)
            except ParameterError as exc:
                raise LabSpecError(f"Candidate order={order}, steps={steps} is refused by {label}: {exc}") from exc
            candidates.append(
                {
                    "order": order,
                    "steps": steps,
                    "status": "pending",
                    "gate_counts": planned_gate_counts(
                        spec["qubits"],
                        coupling=spec["coupling"],
                        field=spec["field"],
                        time=spec["time"],
                        steps=steps,
                        order=order,
                        periodic=spec["periodic"],
                        merge_adjacent_layers=spec["merge_adjacent_layers"],
                    ),
                    "estimated_seconds": float(implementation.estimate_seconds(resolved)),
                }
            )
    candidates.sort(key=lambda c: (c["gate_counts"]["total"], c["order"], c["steps"]))
    return candidates


# ----------------------------------------------------------------- definitions


def _error_definition() -> dict[str, Any]:
    return {
        "metric": "infidelity",
        "formula": "1 - |<psi_exact|psi_trotter>|^2",
        "psi_trotter": "the state after applying the counted gate sequence to |0...0>",
        "psi_exact": "exp(-iHt)|0...0> by eigendecomposition of the dense Hamiltonian",
        "threshold": "eligible when infidelity <= max_error, compared on the stored float (inclusive)",
        "cross_check": (
            f"each value is compared with the infidelity reported by {PRODUCT_SLUG}@{PRODUCT_VERSION} "
            f"for the same parameters and must agree within {CONSISTENCY_TOLERANCE:g}"
        ),
        "resolution": "IEEE 754 binary64; differences near 1e-16 are rounding, not Trotter error",
    }


def _physics(spec: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "model": "H = -J sum_<i,j> Z_i Z_j - h sum_i X_i",
        "qubits": spec["qubits"],
        "coupling": spec["coupling"],
        "field": spec["field"],
        "time": spec["time"],
        "boundary": "periodic" if spec["periodic"] and spec["qubits"] > 2 else "open",
        "initial_state": "|" + "0" * spec["qubits"] + ">",
    }


def _implementation() -> dict[str, Any]:
    from ..catalog.execute import capture_run_environment

    environment = capture_run_environment(["algorithms"])
    return {
        "lab_version": LAB_IMPLEMENTATION_VERSION,
        "sdk_version": SDK_VERSION,
        "product": {"slug": PRODUCT_SLUG, "version": PRODUCT_VERSION},
        "precision": "binary64 (numpy complex128 amplitudes)",
        "python": environment["python"],
        "platform": environment["platform"],
        "packages": environment["packages"],
    }


def condition_fingerprint(spec: Mapping[str, Any], implementation: Mapping[str, Any]) -> str:
    """What must be equal for a saved measurement to stand in for a new one.

    The physics, the error and cost definitions, the product and Lab versions,
    the SDK and NumPy versions and the precision. Not the limit, the candidate
    range, the budget or the goal: those change which measurements are needed
    and how they are judged, not what any one of them is.
    """
    conditions = {
        "kind": KIND,
        "physics": {name: spec[name] for name in _PHYSICS_FIELDS},
        "error": _error_definition(),
        "cost": cost_definition(merge_adjacent_layers=spec["merge_adjacent_layers"]),
        "lab_version": implementation["lab_version"],
        "sdk_version": implementation["sdk_version"],
        "product": implementation["product"],
        "precision": implementation["precision"],
        "packages": implementation["packages"],
    }
    return hashlib.sha256(canonical_json(conditions).encode("utf-8")).hexdigest()


# ---------------------------------------------------------------- measurement


def _exact_state(spec: Mapping[str, Any]) -> Any:
    import numpy as np

    from ..trotter import exact_evolution, ising_hamiltonian

    hamiltonian = ising_hamiltonian(
        spec["qubits"], coupling=spec["coupling"], field=spec["field"], periodic=spec["periodic"]
    )
    initial = np.zeros(1 << spec["qubits"], dtype=np.complex128)
    initial[0] = 1.0
    return exact_evolution(hamiltonian, spec["time"], initial)


def measure_candidate(spec: Mapping[str, Any], order: int, steps: int, exact: Any) -> dict[str, Any]:
    """Count and simulate one candidate's gate sequence, run the product, and require agreement."""
    import numpy as np

    from ..catalog.execute import run as run_product

    gates = trotter_gate_sequence(
        spec["qubits"],
        coupling=spec["coupling"],
        field=spec["field"],
        time=spec["time"],
        steps=steps,
        order=order,
        periodic=spec["periodic"],
        merge_adjacent_layers=spec["merge_adjacent_layers"],
    )
    gate_counts = count_gates(gates)
    state = simulate_gate_sequence(gates, spec["qubits"])
    norm = float(np.vdot(state, state).real)
    if abs(norm - 1.0) > 1e-9:
        raise LabMeasurementError(f"The simulated state has norm^2 {norm!r}, not 1.")
    fidelity = float(abs(np.vdot(exact, state)) ** 2)
    infidelity = 1.0 - fidelity

    # seed=0: the product is deterministic, and a fixed seed keeps the run record repeatable.
    record = run_product(f"{PRODUCT_SLUG}@{PRODUCT_VERSION}", seed=0, **_product_parameters(spec, order, steps))
    product_infidelity = float(record.result["infidelity"])
    if abs(infidelity - product_infidelity) > CONSISTENCY_TOLERANCE:
        raise LabMeasurementError(
            f"The gate sequence gives infidelity {infidelity!r} but {PRODUCT_SLUG} run {record.run_id} reports "
            f"{product_infidelity!r}; they must agree within {CONSISTENCY_TOLERANCE:g}."
        )
    return {
        "infidelity": infidelity,
        "fidelity": fidelity,
        "gate_counts": gate_counts,
        "run_id": record.run_id,
        "result_sha256": record.result_sha256,
        "product_infidelity": product_infidelity,
    }


# ------------------------------------------------------------------ comparing


def _recommendation_brief(record: Mapping[str, Any]) -> dict[str, Any] | None:
    recommended = (record.get("selection") or {}).get("recommended")
    if not recommended:
        return None
    return {
        "order": recommended["order"],
        "steps": recommended["steps"],
        "infidelity": recommended["infidelity"],
        "gate_counts": dict(recommended["gate_counts"]),
    }


def _comparison_with_parent(parent: Mapping[str, Any], record: Mapping[str, Any]) -> dict[str, Any]:
    before = _recommendation_brief(parent)
    after = _recommendation_brief(record)
    comparison: dict[str, Any] = {
        "parent_id": parent["experimentId"],
        "changes": record["changes"],
        "parent": {
            "max_error": parent["objective"]["max_error"],
            "status": parent["status"],
            "outcome": (parent.get("selection") or {}).get("outcome"),
            "recommended": before,
        },
        "this": {
            "max_error": record["objective"]["max_error"],
            "status": record["status"],
            "outcome": record["selection"]["outcome"],
            "recommended": after,
        },
        "difference": None,
    }
    if before and after:
        comparison["difference"] = {
            "order_changed": before["order"] != after["order"],
            "steps": after["steps"] - before["steps"],
            "total_gates": after["gate_counts"]["total"] - before["gate_counts"]["total"],
            "one_qubit_gates": after["gate_counts"]["one_qubit"] - before["gate_counts"]["one_qubit"],
            "two_qubit_gates": after["gate_counts"]["two_qubit"] - before["gate_counts"]["two_qubit"],
            "infidelity": after["infidelity"] - before["infidelity"],
            "total_gates_ratio": (
                after["gate_counts"]["total"] / before["gate_counts"]["total"]
                if before["gate_counts"]["total"]
                else None
            ),
        }
    return comparison


def _reproduction_report(reference: Mapping[str, Any], record: Mapping[str, Any], tolerance: float) -> dict[str, Any]:
    """Compare a fresh run with a saved one, candidate by candidate."""
    fresh = {(c["order"], c["steps"]): c for c in record["candidates"]}
    compared = 0
    largest = 0.0
    gate_mismatches = []
    infidelity_mismatches = []
    missing = []
    for saved in reference["candidates"]:
        if saved["status"] != "completed":
            continue
        key = (saved["order"], saved["steps"])
        again = fresh.get(key)
        if again is None or again["status"] != "completed":
            missing.append({"order": key[0], "steps": key[1]})
            continue
        compared += 1
        if again["gate_counts"] != saved["gate_counts"]:
            gate_mismatches.append(
                {"order": key[0], "steps": key[1], "saved": saved["gate_counts"], "rerun": again["gate_counts"]}
            )
        difference = abs(again["infidelity"] - saved["infidelity"])
        largest = max(largest, difference)
        if difference > tolerance:
            infidelity_mismatches.append(
                {"order": key[0], "steps": key[1], "saved": saved["infidelity"], "rerun": again["infidelity"]}
            )
    saved_choice = _recommendation_brief(reference)
    rerun_choice = _recommendation_brief(record)
    same_choice = (saved_choice is None) == (rerun_choice is None) and (
        saved_choice is None
        or (saved_choice["order"], saved_choice["steps"]) == (rerun_choice["order"], rerun_choice["steps"])
    )
    return {
        "reference_id": reference["experimentId"],
        "infidelity_abs_tolerance": tolerance,
        "gate_counts": "must be equal",
        "candidates_compared": compared,
        "candidates_missing": missing,
        "max_abs_infidelity_difference": largest,
        "infidelity_mismatches": infidelity_mismatches,
        "gate_count_mismatches": gate_mismatches,
        "recommendation_matches": same_choice,
        "reproduced": compared > 0
        and not missing
        and not gate_mismatches
        and not infidelity_mismatches
        and same_choice,
    }


def _progress(candidates: list[dict[str, Any]]) -> dict[str, int]:
    def count(status: str) -> int:
        return sum(1 for candidate in candidates if candidate["status"] == status)

    reused = sum(1 for c in candidates if c["status"] == "completed" and c.get("measured_in"))
    return {
        "planned": len(candidates),
        "completed": count("completed"),
        "failed": count("failed"),
        "not_run": count("not_run"),
        "reused": reused,
        "executed": count("completed") - reused,
    }


def _finalize(
    record: dict[str, Any],
    *,
    stop_reason: str | None,
    parent: Mapping[str, Any] | None,
    reproduces: Mapping[str, Any] | None,
    tolerance: float,
    elapsed: float,
) -> None:
    from ..catalog.records import isoformat, utc_now

    candidates = record["candidates"]
    for candidate in candidates:
        if candidate["status"] == "pending":
            candidate["status"] = "not_run"
            candidate["not_run_reason"] = stop_reason or "stopped"
    record["progress"] = _progress(candidates)
    planned, completed, failed = (record["progress"][name] for name in ("planned", "completed", "failed"))
    if completed == planned:
        record["status"], record["stopReason"] = "complete", None
    else:
        record["status"] = "partial" if completed else "failed"
        record["stopReason"] = stop_reason or ("candidate_failures" if failed else "stopped")

    selection = _selection.select(candidates, record["objective"]["max_error"])
    for candidate in candidates:
        if candidate["status"] == "completed":
            candidate["eligible"] = _selection.is_eligible(candidate, record["objective"]["max_error"])
    record["selection"] = selection
    if parent is not None:
        record["comparisonWithParent"] = _comparison_with_parent(parent, record)
    if reproduces is not None:
        record["reproduction"] = _reproduction_report(reproduces, record, tolerance)
    record["finishedAt"] = isoformat(utc_now())
    record["elapsedSeconds"] = round(elapsed, 3)
    record.pop("runner", None)


def _run(
    spec: dict[str, Any],
    *,
    parent: Mapping[str, Any] | None = None,
    changes: list[dict[str, Any]] | None = None,
    reproduces: Mapping[str, Any] | None = None,
    tolerance: float = REPRODUCTION_TOLERANCE,
    clock: Callable[[], float] = _time.monotonic,
    export: bool = True,
) -> dict[str, Any]:
    from ..catalog.records import isoformat, utc_now

    try:
        import numpy  # noqa: F401
    except ImportError as exc:
        raise LabSpecError(
            'KetQat Lab needs NumPy. Install it with: pip install "ketqat[algorithms]". Nothing was run.'
        ) from exc

    started = clock()
    created = utc_now()
    candidates = _plan(spec)
    implementation = _implementation()
    fingerprint = condition_fingerprint(spec, implementation)

    record: dict[str, Any] = {
        "schema": EXPERIMENT_SCHEMA,
        "experimentId": new_experiment_id(created),
        "kind": KIND,
        "createdAt": isoformat(created),
        "finishedAt": None,
        "status": "running",
        "stopReason": None,
        "runner": runner_identity(),
        "parentId": parent["experimentId"] if parent is not None else None,
        "changes": changes or [],
        "spec": dict(spec),
        "objective": {
            "goal": spec["goal"],
            "max_error": spec["max_error"],
            "minimize": "total_logical_gates",
            "time_budget_seconds": spec["time_budget_seconds"],
        },
        "physics": _physics(spec),
        "definitions": {
            "error": _error_definition(),
            "cost": cost_definition(merge_adjacent_layers=spec["merge_adjacent_layers"]),
        },
        "candidateRange": {
            "orders": spec["orders"],
            "steps_min": spec["steps_min"],
            "steps_max": spec["steps_max"],
            "planned": len(candidates),
            "evaluation_order": "ascending total logical gates, then order, then steps",
        },
        "limits": {
            "time_budget_seconds": spec["time_budget_seconds"],
            "per_candidate": f"the parameter ranges and resource ceilings of {PRODUCT_SLUG}@{PRODUCT_VERSION}",
            "max_candidates": MAX_CANDIDATES,
        },
        "implementation": implementation,
        "conditionFingerprint": fingerprint,
        "reproducibility": {
            "infidelity_abs_tolerance": REPRODUCTION_TOLERANCE,
            "gate_counts": "exact",
            "note": (
                "Gate counts are integers and reproduce exactly. Infidelities come from a dense "
                "eigendecomposition and may differ in the last digits between NumPy/BLAS builds."
            ),
        },
        "candidates": candidates,
        "progress": _progress(candidates),
        "selection": None,
        "elapsedSeconds": None,
    }
    if reproduces is not None:
        record["reproduces"] = reproduces["experimentId"]

    reusable: dict[tuple[int, int], Mapping[str, Any]] = {}
    if parent is not None and parent.get("conditionFingerprint") == fingerprint:
        reusable = {
            (c["order"], c["steps"]): c for c in parent["candidates"] if c["status"] == "completed"
        }
    record["reuse"] = {
        "from_parent": bool(reusable),
        "reason": (
            None
            if parent is None
            else "conditions, implementation versions and precision match the parent"
            if reusable
            else "the parent has no completed candidates to reuse"
            if parent.get("conditionFingerprint") == fingerprint
            else "conditions or implementation versions differ from the parent, so every candidate is measured again"
        ),
    }

    write_experiment(record)

    stop_reason: str | None = None
    budget = spec["time_budget_seconds"]
    exact: Any = None
    try:
        for candidate in candidates:
            key = (candidate["order"], candidate["steps"])
            saved = reusable.get(key)
            if saved is not None and saved["gate_counts"] == candidate["gate_counts"]:
                for name in ("infidelity", "fidelity", "run_id", "result_sha256", "product_infidelity"):
                    candidate[name] = saved[name]
                candidate["status"] = "completed"
                candidate["measured_in"] = saved.get("measured_in") or parent["experimentId"]
                candidate["elapsed_seconds"] = 0.0
                continue

            elapsed = clock() - started
            if elapsed >= budget or elapsed + candidate["estimated_seconds"] > budget:
                stop_reason = "time_budget_exhausted"
                break

            candidate_started = clock()
            try:
                if exact is None:
                    exact = _exact_state(spec)
                measured = measure_candidate(spec, candidate["order"], candidate["steps"], exact)
                if measured["gate_counts"] != candidate["gate_counts"]:
                    raise LabMeasurementError(
                        f"Planned {candidate['gate_counts']} gates but the simulated sequence has "
                        f"{measured['gate_counts']}."
                    )
                candidate.update(measured)
                candidate["status"] = "completed"
            except Exception as exc:  # noqa: BLE001 - recorded on the candidate; the others still run
                candidate["status"] = "failed"
                candidate["error"] = f"{type(exc).__name__}: {exc}"
            candidate["elapsed_seconds"] = round(clock() - candidate_started, 6)
            # Rewritten after every candidate, so an interrupted run leaves what it finished.
            record["progress"] = _progress(candidates)
            write_experiment(record)
    except KeyboardInterrupt:
        stop_reason = "interrupted"

    _finalize(
        record,
        stop_reason=stop_reason,
        parent=parent,
        reproduces=reproduces,
        tolerance=tolerance,
        elapsed=clock() - started,
    )
    write_experiment(record)
    if export:
        from .export import export_experiment

        export_experiment(record)
    return record


# ------------------------------------------------------------------ public API


def create_experiment(spec: Mapping[str, Any], *, clock: Callable[[], float] = _time.monotonic, export: bool = True) -> dict[str, Any]:
    """Run a new comparison from structured parameters and return its saved record."""
    return _run(normalize_spec(spec), clock=clock, export=export)


def branch_experiment(
    parent_id: str,
    changes: Mapping[str, Any],
    *,
    clock: Callable[[], float] = _time.monotonic,
    export: bool = True,
) -> dict[str, Any]:
    """Continue from a saved experiment with some fields changed.

    The parent is read, never written. Candidates it completed are reused when
    the conditions, implementation versions and precision are the same, so a
    change to the limit alone measures nothing again.
    """
    if not isinstance(changes, Mapping):
        raise LabSpecError("changes is a JSON object of field: new value.")
    unknown = sorted(set(changes) - set(CHANGEABLE_FIELDS))
    if unknown:
        raise LabSpecError(
            f"Field(s) {', '.join(unknown)} cannot be changed. Changeable: {', '.join(CHANGEABLE_FIELDS)}."
        )
    parent = load_experiment(parent_id)
    if parent.get("kind") != KIND:
        raise LabSpecError(f"Experiment {parent['experimentId']} is a {parent.get('kind')!r}, not a {KIND!r}.")
    parent_spec = normalize_spec(parent["spec"])
    # The goal is what was asked this time, so it is not inherited and is not a "change".
    spec = normalize_spec({**parent_spec, "goal": None, **changes})
    differences = [
        {"field": name, "from": parent_spec[name], "to": spec[name]}
        for name in CHANGEABLE_FIELDS
        if name != "goal" and spec[name] != parent_spec[name]
    ]
    if not differences and parent["status"] == "complete":
        raise LabSpecError(
            f"Nothing differs from {parent['experimentId']}, which is complete. Change at least one of: "
            f"{', '.join(CHANGEABLE_FIELDS)}. Nothing was run."
        )
    return _run(spec, parent=parent, changes=differences, clock=clock, export=export)


def reproduce_experiment(
    reference: Mapping[str, Any],
    *,
    tolerance: float = REPRODUCTION_TOLERANCE,
    clock: Callable[[], float] = _time.monotonic,
    export: bool = True,
) -> dict[str, Any]:
    """Run a saved experiment's specification again and compare candidate by candidate.

    `reference` is a record, from this store or read from an exported file. The
    new experiment is saved like any other and carries a `reproduction` report.
    """
    if reference.get("schema") != EXPERIMENT_SCHEMA or reference.get("kind") != KIND:
        raise LabSpecError(f"Not a {EXPERIMENT_SCHEMA} record of kind {KIND!r}.")
    if reference.get("status") not in FINAL_STATUSES:
        raise LabSpecError(
            f"Experiment {reference.get('experimentId')} is {reference.get('status')!r}; only a finished "
            "experiment can be reproduced."
        )
    if not _is_number(tolerance) or tolerance < 0:
        raise LabSpecError(f"tolerance must be a non-negative number; got {tolerance!r}.")
    return _run(
        normalize_spec(reference["spec"]),
        reproduces=reference,
        tolerance=float(tolerance),
        clock=clock,
        export=export,
    )


__all__ = [
    "CHANGEABLE_FIELDS",
    "CONSISTENCY_TOLERANCE",
    "DEFAULT_SPEC",
    "KIND",
    "LAB_IMPLEMENTATION_VERSION",
    "LabMeasurementError",
    "LabSpecError",
    "LabStoreError",
    "MAX_CANDIDATES",
    "REPRODUCTION_TOLERANCE",
    "branch_experiment",
    "condition_fingerprint",
    "create_experiment",
    "measure_candidate",
    "normalize_spec",
    "reproduce_experiment",
]
