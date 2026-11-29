"""What can be taken away from an experiment: a report, a table, a figure, a way to run it again.

Every value in every file comes from one experiment record. Nothing is measured
or recomputed here apart from the choice of rows to show.

    exports/experiment.json            the record itself
    exports/candidates.json            the candidate rows, for recomputing the choice independently
    exports/comparison.md              the answer, the definitions and every candidate as a table
    exports/figure.svg                 infidelity against logical gates
    exports/rerun.sh, rerun.py         run it again and compare with the saved measurements
    exports/recommended-circuit.qasm   the selected gate sequence as OpenQASM 3
"""

from __future__ import annotations

import json
import shlex
from pathlib import Path
from typing import Any, Mapping

from ..catalog.records import _write_atomically
from .figure import ORDER_SHORT, format_percent, render_figure
from .gates import to_openqasm3, trotter_gate_sequence
from .store import LabStoreError, experiment_directory, experiment_path, load_experiment

CANDIDATES_SCHEMA = "ketqat.lab.candidates/v1"

ARTIFACT_FILES = {
    "experiment_json": "experiment.json",
    "candidates_json": "candidates.json",
    "comparison_markdown": "comparison.md",
    "figure_svg": "figure.svg",
    "rerun_shell": "rerun.sh",
    "rerun_python": "rerun.py",
    "recommended_circuit_qasm": "recommended-circuit.qasm",
}


def _steps(count: int) -> str:
    return f"{count} step{'s' if count != 1 else ''}"


def _setting(candidate: Mapping[str, Any]) -> str:
    return f"{ORDER_SHORT[candidate['order']]}, {_steps(candidate['steps'])}"


# ------------------------------------------------------------------- re-running


def rerun_command(spec: Mapping[str, Any]) -> str:
    """The `ketqat lab compare` line that runs this specification again."""
    arguments = [
        "ketqat", "lab", "compare", "trotter-orders",
        "--qubits", str(spec["qubits"]),
        "--coupling", repr(spec["coupling"]),
        "--field", repr(spec["field"]),
        "--time", repr(spec["time"]),
        "--orders", ",".join(str(order) for order in spec["orders"]),
        "--steps", f"{spec['steps_min']}:{spec['steps_max']}",
        "--max-error", repr(spec["max_error"]),
        "--time-budget", repr(spec["time_budget_seconds"]),
    ]  # fmt: skip
    if spec["periodic"]:
        arguments.append("--periodic")
    if not spec["merge_adjacent_layers"]:
        arguments.append("--no-merge-adjacent-layers")
    return " ".join(shlex.quote(argument) for argument in arguments)


def rerun_python(spec: Mapping[str, Any]) -> str:
    """A short script that runs this specification again through the Python API."""
    parameters = {key: value for key, value in spec.items() if key not in ("kind", "goal")}
    lines = ["from ketqat_runner import lab", "", "record = lab.create_experiment({"]
    lines += [f"    {key!r}: {value!r}," for key, value in parameters.items()]
    lines += [
        "})",
        'print(record["experimentId"], record["status"], record["progress"])',
        'print(record["selection"]["recommended"])',
        "",
    ]
    return "\n".join(lines)


def _rerun_shell(record: Mapping[str, Any]) -> str:
    tolerance = record["reproducibility"]["infidelity_abs_tolerance"]
    return "\n".join(
        [
            "#!/bin/sh",
            f"# Re-run KetQat Lab experiment {record['experimentId']} on this machine and compare the fresh",
            "# measurements with the saved ones: gate counts must be equal, every infidelity within",
            f"# {tolerance:g} (absolute), and the recommendation the same. Exits non-zero otherwise.",
            "#",
            "# Use a separate store so the original is left alone:",
            '#   KETQAT_HOME="$(mktemp -d)" sh rerun.sh',
            "#",
            "# The same comparison without the check against the saved record:",
            f"#   {rerun_command(record['spec'])}",
            "set -eu",
            'here="$(cd "$(dirname "$0")" && pwd)"',
            'exec ketqat lab reproduce "$here/experiment.json" "$@"',
            "",
        ]
    )


# ----------------------------------------------------------------------- tables


def _row(candidate: Mapping[str, Any], role: str) -> str:
    counts = candidate["gate_counts"]
    return (
        f"| {role} | {candidate['order']} | {candidate['steps']} | {counts['total']} | {counts['one_qubit']} | "
        f"{counts['two_qubit']} | {format_percent(candidate['infidelity'])} |"
    )


def decision_table(record: Mapping[str, Any]) -> str:
    """The few rows the choice turns on: the selection, what it beat and what it could not undercut."""
    selection = record.get("selection") or {}
    rows: list[tuple[str, Mapping[str, Any]]] = []
    seen: set[tuple[int, int]] = set()

    def add(role: str, candidate: Mapping[str, Any] | None) -> None:
        if candidate and (candidate["order"], candidate["steps"]) not in seen:
            seen.add((candidate["order"], candidate["steps"]))
            rows.append((role, candidate))

    add("selected", selection.get("recommended"))
    add("runner-up", selection.get("runner_up"))
    for order, best in (selection.get("best_per_order") or {}).items():
        add(f"cheapest eligible, order {order}", best)
    add("nearest cheaper, over the limit", selection.get("closest_cheaper_rejected"))
    add("closest to the limit", selection.get("closest_to_threshold"))
    if not rows:
        return ""
    lines = [
        "| Role | Order | Steps | Total gates | 1-qubit | 2-qubit | Infidelity |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    lines += [_row(candidate, role) for role, candidate in rows]
    return "\n".join(lines)


def parent_table(record: Mapping[str, Any]) -> str:
    """This experiment beside the one it continues from."""
    comparison = record.get("comparisonWithParent")
    if not comparison:
        return ""

    def cells(side: Mapping[str, Any]) -> str:
        chosen = side["recommended"]
        if not chosen:
            return f"| {side['max_error'] * 100:.6g}% | - | - | - | - | - | {side['outcome']} |"
        counts = chosen["gate_counts"]
        return (
            f"| {side['max_error'] * 100:.6g}% | {chosen['order']} | {chosen['steps']} | {counts['total']} | "
            f"{counts['one_qubit']} | {counts['two_qubit']} | {format_percent(chosen['infidelity'])} |"
        )

    lines = [
        "| Experiment | Limit | Order | Steps | Total gates | 1-qubit | 2-qubit | Infidelity |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
        f"| previous `{comparison['parent_id']}` {cells(comparison['parent'])}",
        f"| this `{record['experimentId']}` {cells(comparison['this'])}",
    ]
    difference = comparison.get("difference")
    if difference:
        lines.append(
            f"| change | | {'changed' if difference['order_changed'] else 'same'} | {difference['steps']:+d} | "
            f"{difference['total_gates']:+d} | {difference['one_qubit_gates']:+d} | "
            f"{difference['two_qubit_gates']:+d} | {difference['infidelity'] * 100:+.4g} pt |"
        )
    return "\n".join(lines)


def comparison_markdown(record: Mapping[str, Any]) -> str:
    """The whole experiment as a readable document."""
    selection = record.get("selection") or {}
    recommended = selection.get("recommended")
    physics = record["physics"]
    progress = record["progress"]
    cost = record["definitions"]["cost"]
    error = record["definitions"]["error"]
    limit = record["objective"]["max_error"]

    lines = [f"# KetQat Lab experiment `{record['experimentId']}`", ""]
    if record["objective"].get("goal"):
        lines += [f"Goal as stated: {record['objective']['goal']}", ""]
    if recommended:
        counts = recommended["gate_counts"]
        lines += [
            (f"**Selected: {_setting(recommended)}.** Infidelity {format_percent(recommended['infidelity'])} "
            f"(limit {limit * 100:.6g}%), {counts['total']} logical gates "
            f"({counts['one_qubit']} one-qubit + {counts['two_qubit']} two-qubit)."),
            "",
        ]
    else:
        lines += [f"**No setting selected** ({selection.get('outcome')}).", ""]
    lines += [selection.get("reason") or "", ""]
    lines += [
        f"- Status: `{record['status']}`"
        + (f" (stopped: {record['stopReason']})" if record.get("stopReason") else "")
        + f"; {progress['completed']} of {progress['planned']} planned candidates measured"
        + f" ({progress['executed']} run now, {progress['reused']} reused, {progress['failed']} failed, "
        f"{progress['not_run']} not run).",
        f"- Scope of the claim: {(selection.get('scope') or {}).get('claim', '')}",
        (f"- Model: `{physics['model']}`, {physics['qubits']} qubits, J = {physics['coupling']:g}, "
        f"h = {physics['field']:g}, t = {physics['time']:g}, {physics['boundary']} boundary, "
        f"initial state `{physics['initial_state']}`."),
        (f"- Candidates: orders {record['candidateRange']['orders']}, steps "
        f"{record['candidateRange']['steps_min']} to {record['candidateRange']['steps_max']}."),
        f"- Error: `{error['formula']}`; {error['threshold']}.",
        f"- Cost: {cost['counting']}. Zero angles: {cost['zero_angle_gates']}. Merging: {cost['merging']}.",
        f"- Not in the cost: {', '.join(cost['excludes'])}.",
        f"- Elapsed {record['elapsedSeconds']} s of a {record['objective']['time_budget_seconds']:g} s budget; "
        f"ketqat {record['implementation']['sdk_version']}, "
        f"{record['implementation']['product']['slug']}@{record['implementation']['product']['version']}, "
        f"Python {record['implementation']['python']}, "
        + ", ".join(f"{name} {version}" for name, version in record["implementation"]["packages"].items() if name != "ketqat")
        + ".",
        "",
    ]

    table = parent_table(record)
    if table:
        changes = ", ".join(f"`{c['field']}` {c['from']!r} -> {c['to']!r}" for c in record["changes"]) or "none"
        lines += ["## Compared with the previous experiment", "", f"Changed: {changes}.", "", table, ""]

    table = decision_table(record)
    if table:
        lines += ["## Rows the choice turns on", "", table, ""]

    table_note = (
        "Sorted by total logical gates. Infidelities are shown to four significant digits; the choice uses the "
        "stored values in `experiment.json`."
    )
    lines += [
        "## Every candidate",
        "",
        table_note,
        "",
        "| Order | Steps | Total gates | 1-qubit | 2-qubit | Infidelity | Within limit | Status | Run ID |",
        "|---:|---:|---:|---:|---:|---:|---|---|---|",
    ]
    chosen_key = (recommended["order"], recommended["steps"]) if recommended else None
    for candidate in sorted(
        record["candidates"], key=lambda c: (c["gate_counts"]["total"], c["order"], c["steps"])
    ):
        counts = candidate["gate_counts"]
        done = candidate["status"] == "completed"
        status = candidate["status"] + (" (reused)" if candidate.get("measured_in") else "")
        within = ("yes" if candidate.get("eligible") else "no") if done else "-"
        if (candidate["order"], candidate["steps"]) == chosen_key:
            within = "**selected**"
        lines.append(
            f"| {candidate['order']} | {candidate['steps']} | {counts['total']} | {counts['one_qubit']} | "
            f"{counts['two_qubit']} | {format_percent(candidate['infidelity']) if done else '-'} | {within} | "
            f"{status} | {candidate.get('run_id') or '-'} |"
        )
    rerun_note = (
        "`sh rerun.sh` (beside this file) runs the same specification and checks the fresh measurements against "
        f"the saved ones: gate counts equal, infidelities within {record['reproducibility']['infidelity_abs_tolerance']:g}."
    )
    lines += [
        "",
        "## Run it again",
        "",
        "```bash",
        rerun_command(record["spec"]),
        "```",
        "",
        rerun_note,
        "",
    ]
    return "\n".join(lines)


# ---------------------------------------------------------------------- exports


def _parent_of(record: Mapping[str, Any]) -> Mapping[str, Any] | None:
    if not record.get("parentId"):
        return None
    try:
        return load_experiment(record["parentId"])
    except LabStoreError:
        return None


def export_experiment(record: Mapping[str, Any], directory: Path | str | None = None) -> dict[str, str]:
    """Write every export for a record and return their paths, keyed as in `ARTIFACT_FILES`."""
    target = Path(directory).expanduser() if directory else experiment_directory(record["experimentId"]) / "exports"
    files: dict[str, str] = {
        "experiment_json": json.dumps(record, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        "candidates_json": json.dumps(
            {
                "schema": CANDIDATES_SCHEMA,
                "experimentId": record["experimentId"],
                "max_error": record["objective"]["max_error"],
                "rule": (record.get("selection") or {}).get("rule"),
                "candidates": record["candidates"],
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        "comparison_markdown": comparison_markdown(record),
        "figure_svg": render_figure(record, _parent_of(record)),
        "rerun_shell": _rerun_shell(record),
        "rerun_python": rerun_python(record["spec"]),
    }
    recommended = (record.get("selection") or {}).get("recommended")
    if recommended:
        spec = record["spec"]
        files["recommended_circuit_qasm"] = to_openqasm3(
            trotter_gate_sequence(
                spec["qubits"],
                coupling=spec["coupling"],
                field=spec["field"],
                time=spec["time"],
                steps=recommended["steps"],
                order=recommended["order"],
                periodic=spec["periodic"],
                merge_adjacent_layers=spec["merge_adjacent_layers"],
            ),
            spec["qubits"],
        )
    paths = {}
    for key, text in files.items():
        path = target / ARTIFACT_FILES[key]
        _write_atomically(path, text)
        paths[key] = str(path)
    return paths


def existing_artifacts(experiment_id: str) -> dict[str, str]:
    """Paths of the default exports that are on disk."""
    directory = experiment_directory(experiment_id) / "exports"
    return {
        key: str(directory / name) for key, name in ARTIFACT_FILES.items() if (directory / name).is_file()
    }


# ----------------------------------------------------------------------- report


def build_report(record: Mapping[str, Any], artifacts: Mapping[str, str] | None = None) -> dict[str, Any]:
    """The structured answer an agent or a person reads first.

    Ordered the way it should be told: the recommendation, why it and not the
    runner-up, what was and was not examined, then definitions and how to run it
    again. `candidates` are not included; they are in the record and the exports.
    """
    selection = record.get("selection") or {}
    recommended = selection.get("recommended")
    headline = None
    if recommended:
        headline = {
            "order": recommended["order"],
            "steps": recommended["steps"],
            "infidelity": recommended["infidelity"],
            "infidelity_percent": recommended["infidelity"] * 100,
            "total_gates": recommended["gate_counts"]["total"],
            "one_qubit_gates": recommended["gate_counts"]["one_qubit"],
            "two_qubit_gates": recommended["gate_counts"]["two_qubit"],
            "max_error": selection["max_error"],
            "summary": (
                f"{_setting(recommended)}: infidelity {format_percent(recommended['infidelity'])}, "
                f"{recommended['gate_counts']['total']} logical gates"
            ),
        }
    scope = selection.get("scope") or {}
    experiment_id = record["experimentId"]
    return {
        "experimentId": experiment_id,
        "kind": record["kind"],
        "status": record["status"],
        "stopReason": record.get("stopReason") or record.get("statusReason"),
        "outcome": selection.get("outcome"),
        "headline": headline,
        "reason": selection.get("reason"),
        "runner_up": selection.get("runner_up"),
        "closest_cheaper_rejected": selection.get("closest_cheaper_rejected"),
        "closest_to_threshold": selection.get("closest_to_threshold"),
        "best_per_order": selection.get("best_per_order"),
        "examined": {
            **record["progress"],
            "orders": record["candidateRange"]["orders"],
            "steps_min": record["candidateRange"]["steps_min"],
            "steps_max": record["candidateRange"]["steps_max"],
            "evaluation_order": record["candidateRange"]["evaluation_order"],
            "claim": scope.get("claim"),
            "all_cheaper_candidates_completed": scope.get("all_cheaper_candidates_completed"),
            "cheaper_candidates_not_completed": scope.get("cheaper_candidates_not_completed"),
        },
        "parentId": record.get("parentId"),
        "changes": record.get("changes"),
        "comparison_with_parent": record.get("comparisonWithParent"),
        "comparison_with_parent_markdown": parent_table(record) or None,
        "reuse": record.get("reuse"),
        "reproduction": record.get("reproduction"),
        "objective": record["objective"],
        "physics": record["physics"],
        "definitions": record["definitions"],
        "decision_table_markdown": decision_table(record) or None,
        "elapsed_seconds": record.get("elapsedSeconds"),
        "rerun": {
            "command": rerun_command(record["spec"]),
            "python": rerun_python(record["spec"]),
            "verify_against_saved": f"ketqat lab reproduce {experiment_id}",
            "infidelity_abs_tolerance": record["reproducibility"]["infidelity_abs_tolerance"],
            "gate_counts": record["reproducibility"]["gate_counts"],
        },
        "open": {
            "show": f"ketqat lab show {experiment_id}",
            "record": str(experiment_path(experiment_id)),
        },
        "artifacts": dict(artifacts if artifacts is not None else existing_artifacts(experiment_id)),
        "implementation": record["implementation"],
        "createdAt": record.get("createdAt"),
    }
