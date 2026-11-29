"""`ketqat lab` subcommands.

    ketqat lab compare trotter-orders --qubits 4 --max-error 0.01
    ketqat lab branch latest --set max_error=0.001
    ketqat lab show latest
    ketqat lab list
    ketqat lab export latest --output ./lab-export
    ketqat lab reproduce latest

`ketqat lab create --spec -` and `ketqat lab branch ID --changes -` take the same
parameters as JSON on standard input; that is the form the MCP Lab tools use, so
a request from an agent and a command typed here run the same code.

With `--json` the output is the report (`lab.build_report`): the recommendation
first, then why, what was examined, definitions and how to run it again. With
`--full` it is the stored record, candidates included.

Exit status: 0 when the command did what was asked, including an experiment that
finished without an eligible candidate or stopped at its time budget with some
candidates measured (the status says which); 1 when nothing could be measured or
a reproduction did not match; 2 for a request that was refused before anything ran.
"""

from __future__ import annotations

import argparse
import json
import signal
import sys
from pathlib import Path
from typing import Any

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_USAGE = 2


def add_parser(subcommands: Any) -> None:
    lab = subcommands.add_parser(
        "lab",
        help="Compare candidates locally, choose from the measurements, continue from a saved experiment.",
        description=(
            "KetQat Lab runs on this machine and never contacts a server. Experiments are saved under "
            "$KETQAT_HOME/lab/experiments (KETQAT_HOME defaults to ~/.ketqat)."
        ),
    )
    lab_sub = lab.add_subparsers(dest="lab_command", required=True)

    def output_flags(parser: Any) -> None:
        parser.add_argument("--json", action="store_true", help="Print the structured report as JSON.")
        parser.add_argument("--full", action="store_true", help="Print the stored record, candidates included.")

    compare = lab_sub.add_parser("compare", help="Run a new comparison.")
    compare_sub = compare.add_subparsers(dest="lab_kind", required=True)
    trotter = compare_sub.add_parser(
        "trotter-orders",
        help="First- against second-order Trotter for the transverse-field Ising chain.",
        description=(
            "Measures every order and step count in the range against the exact state, then selects the "
            "candidate with the fewest logical gates among those with infidelity <= --max-error."
        ),
    )
    trotter.add_argument("--qubits", type=int, help="Chain length (default 4).")
    trotter.add_argument("--coupling", type=float, help="J (default 1).")
    trotter.add_argument("--field", type=float, help="h (default 1).")
    trotter.add_argument("--time", type=float, help="Evolution time t (default 1).")
    trotter.add_argument("--periodic", action="store_true", default=None, help="Close the chain into a ring.")
    trotter.add_argument("--orders", help="Comma-separated orders to compare (default 1,2).")
    trotter.add_argument("--steps", help="Step range MIN:MAX, inclusive (default 1:32).")
    trotter.add_argument("--max-error", type=float, help="Largest acceptable infidelity (default 0.01, i.e. 1%%).")
    trotter.add_argument(
        "--no-merge-adjacent-layers",
        dest="merge_adjacent_layers",
        action="store_false",
        default=None,
        help="Count every layer of every step as written instead of merging adjacent layers of the same gate.",
    )
    trotter.add_argument("--time-budget", type=float, help="Seconds for the whole experiment (default 300).")
    trotter.add_argument("--goal", help="The request in the user's words, stored with the experiment.")
    output_flags(trotter)

    create = lab_sub.add_parser("create", help="Run a new comparison from a JSON specification.")
    create.add_argument("--spec", required=True, help="Path to a JSON object of parameters, or - for standard input.")
    output_flags(create)

    branch = lab_sub.add_parser(
        "branch",
        help="Continue from a saved experiment with some parameters changed.",
        description=(
            "Creates a new experiment that names its parent and what changed. The parent is not modified. "
            "Saved measurements are reused when the conditions and implementation versions are the same."
        ),
    )
    branch.add_argument("experiment", help="Parent experiment ID, or `latest`.")
    branch.add_argument(
        "--set",
        action="append",
        default=[],
        metavar="FIELD=VALUE",
        help="A parameter to change, e.g. max_error=0.001. Repeat for several. Values are read as JSON when they parse.",
    )
    branch.add_argument("--changes", help="Path to a JSON object of changes, or - for standard input.")
    output_flags(branch)

    show = lab_sub.add_parser("show", help="Show a saved experiment.")
    show.add_argument("experiment", nargs="?", default="latest", help="Experiment ID, or `latest` (default).")
    output_flags(show)

    listing = lab_sub.add_parser("list", help="List saved experiments, newest first.")
    listing.add_argument("--json", action="store_true")

    export = lab_sub.add_parser(
        "export",
        help="Write the record, candidate JSON, table, figure and re-run scripts for an experiment.",
    )
    export.add_argument("experiment", nargs="?", default="latest", help="Experiment ID, or `latest` (default).")
    export.add_argument("--output", type=Path, help="Directory to write into. Defaults to the experiment's exports/.")
    export.add_argument("--json", action="store_true")

    reproduce = lab_sub.add_parser(
        "reproduce",
        help="Run a saved experiment again and compare with its measurements.",
        description=(
            "Runs the same specification as a new experiment and compares candidate by candidate: gate "
            "counts must be equal, infidelities within --tolerance, and the recommendation the same."
        ),
    )
    reproduce.add_argument("experiment", help="Experiment ID, `latest`, or the path of an exported experiment.json.")
    reproduce.add_argument("--tolerance", type=float, help="Absolute infidelity tolerance (default 1e-9).")
    output_flags(reproduce)


def run(args: argparse.Namespace) -> int:
    from ..catalog.loader import CatalogError
    from ..catalog.params import ParameterError
    from . import LabSpecError, LabStoreError

    # A polite stop (the MCP bridge sends SIGTERM at its deadline) finalises the record as
    # partial instead of leaving it marked as running.
    def _interrupt(signum: int, frame: Any) -> None:  # noqa: ARG001
        raise KeyboardInterrupt

    try:
        signal.signal(signal.SIGTERM, _interrupt)
    except (ValueError, OSError):
        pass  # not the main thread, or no SIGTERM on this platform

    try:
        return _dispatch(args)
    except (LabSpecError, LabStoreError, ParameterError, CatalogError) as exc:
        print(str(exc), file=sys.stderr)
        return EXIT_USAGE


def _read_json(source: str, what: str) -> Any:
    from . import LabSpecError

    try:
        text = sys.stdin.read() if source == "-" else Path(source).expanduser().read_text(encoding="utf-8")
    except OSError as exc:
        raise LabSpecError(f"Could not read {what} from {source}: {exc}") from exc
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise LabSpecError(f"{what} is not valid JSON: {exc}") from exc


def _parse_assignments(assignments: list[str]) -> dict[str, Any]:
    from . import LabSpecError

    changes: dict[str, Any] = {}
    for assignment in assignments:
        name, separator, text = assignment.partition("=")
        if not separator or not name:
            raise LabSpecError(f"--set takes FIELD=VALUE; got {assignment!r}.")
        try:
            changes[name] = json.loads(text)
        except json.JSONDecodeError:
            changes[name] = text
    return changes


def _trotter_spec(args: argparse.Namespace) -> dict[str, Any]:
    from . import KIND, LabSpecError

    spec: dict[str, Any] = {"kind": KIND}
    for name in ("qubits", "coupling", "field", "time", "periodic", "max_error", "merge_adjacent_layers", "goal"):
        value = getattr(args, name)
        if value is not None:
            spec[name] = value
    if args.time_budget is not None:
        spec["time_budget_seconds"] = args.time_budget
    if args.orders is not None:
        try:
            spec["orders"] = [int(part) for part in args.orders.split(",")]
        except ValueError as exc:
            raise LabSpecError(f"--orders takes comma-separated integers, e.g. 1,2; got {args.orders!r}.") from exc
    if args.steps is not None:
        low, separator, high = args.steps.partition(":")
        try:
            spec["steps_min"], spec["steps_max"] = int(low), int(high if separator else low)
        except ValueError as exc:
            raise LabSpecError(f"--steps takes MIN:MAX, e.g. 1:32; got {args.steps!r}.") from exc
    return spec


def _dispatch(args: argparse.Namespace) -> int:
    from . import (
        branch_experiment,
        create_experiment,
        export_experiment,
        list_experiments,
        load_experiment,
        read_experiment_file,
        reproduce_experiment,
    )
    from .experiment import REPRODUCTION_TOLERANCE

    command = args.lab_command
    if command == "compare":
        return _finish(args, create_experiment(_trotter_spec(args)))
    if command == "create":
        return _finish(args, create_experiment(_read_json(args.spec, "The specification")))
    if command == "branch":
        changes = dict(_read_json(args.changes, "The changes")) if args.changes else {}
        changes.update(_parse_assignments(args.set))
        return _finish(args, branch_experiment(args.experiment, changes))
    if command == "show":
        return _finish(args, load_experiment(args.experiment), ran=False)
    if command == "list":
        summaries = list_experiments()
        if args.json:
            print(json.dumps({"experiments": summaries}, indent=2, ensure_ascii=False))
            return EXIT_OK
        if not summaries:
            print("No Lab experiments yet. Start one with: ketqat lab compare trotter-orders")
            return EXIT_OK
        for summary in summaries:
            chosen = summary["recommended"]
            choice = (
                f"order {chosen['order']}, {chosen['steps']} steps, {chosen['total_gates']} gates"
                if chosen
                else summary["outcome"] or "-"
            )
            parent = f"\tparent {summary['parentId']}" if summary["parentId"] else ""
            print(
                f"{summary['experimentId']}\t{summary['status']}\tlimit {summary['max_error']:g}\t{choice}{parent}"
            )
        return EXIT_OK
    if command == "export":
        record = load_experiment(args.experiment)
        paths = export_experiment(record, args.output)
        if args.json:
            print(json.dumps({"experimentId": record["experimentId"], "artifacts": paths}, indent=2))
            return EXIT_OK
        print(f"Exported {record['experimentId']}:")
        for path in paths.values():
            print(f"  {path}")
        return EXIT_OK
    if command == "reproduce":
        candidate_path = Path(args.experiment).expanduser()
        reference = (
            read_experiment_file(candidate_path) if candidate_path.is_file() else load_experiment(args.experiment)
        )
        tolerance = REPRODUCTION_TOLERANCE if args.tolerance is None else args.tolerance
        record = reproduce_experiment(reference, tolerance=tolerance)
        status = _finish(args, record)
        return status if record["reproduction"]["reproduced"] else EXIT_FAILED
    return EXIT_USAGE


def _finish(args: argparse.Namespace, record: dict[str, Any], *, ran: bool = True) -> int:
    from . import build_report

    if getattr(args, "full", False):
        print(json.dumps(record, indent=2, sort_keys=True, ensure_ascii=False))
    elif getattr(args, "json", False):
        print(json.dumps(build_report(record), indent=2, ensure_ascii=False))
    else:
        print(_describe(build_report(record)))
    return EXIT_FAILED if ran and record["status"] == "failed" else EXIT_OK


def _describe(report: dict[str, Any]) -> str:
    examined = report["examined"]
    lines = [f"Experiment {report['experimentId']}  ({report['kind']})"]
    status = report["status"] + (f" ({report['stopReason']})" if report.get("stopReason") else "")
    lines.append(
        f"Status:      {status}; {examined['completed']} of {examined['planned']} candidates measured "
        f"({examined['executed']} run, {examined['reused']} reused, {examined['failed']} failed, "
        f"{examined['not_run']} not run)"
    )
    headline = report["headline"]
    if headline:
        lines += [
            f"Recommended: order {headline['order']}, {headline['steps']} steps",
            f"Infidelity:  {headline['infidelity_percent']:.4g}%  (limit {headline['max_error'] * 100:.6g}%)",
            (f"Gates:       {headline['total_gates']} logical "
            f"({headline['one_qubit_gates']} one-qubit + {headline['two_qubit_gates']} two-qubit)"),
        ]
    else:
        lines.append(f"Recommended: none ({report['outcome'] or 'not selected yet'})")
    if report.get("reason"):
        lines += ["", report["reason"]]
    if examined.get("claim"):
        lines += ["", f"Scope: {examined['claim']}"]
    if report.get("comparison_with_parent_markdown"):
        lines += ["", f"Compared with {report['parentId']}:", report["comparison_with_parent_markdown"]]
    if report.get("decision_table_markdown"):
        lines += ["", report["decision_table_markdown"]]
    reproduction = report.get("reproduction")
    if reproduction:
        lines += [
            "",
            f"Reproduction of {reproduction['reference_id']}: "
            + ("REPRODUCED" if reproduction["reproduced"] else "NOT REPRODUCED")
            + f"; {reproduction['candidates_compared']} candidates compared, largest infidelity difference "
            f"{reproduction['max_abs_infidelity_difference']:.3g} (tolerance "
            f"{reproduction['infidelity_abs_tolerance']:g}), {len(reproduction['gate_count_mismatches'])} gate-count "
            f"mismatches, recommendation {'matches' if reproduction['recommendation_matches'] else 'differs'}.",
        ]
    cost = report["definitions"]["cost"]
    lines += [
        "",
        f"Error:  {report['definitions']['error']['formula']}",
        f"Cost:   {cost['counting']}; {cost['merging']}.",
        "        Not included: " + ", ".join(cost["excludes"]) + ".",
        "",
        f"Run again:   {report['rerun']['command']}",
        f"Check saved: {report['rerun']['verify_against_saved']}",
        f"Record:      {report['open']['record']}",
    ]
    for path in report["artifacts"].values():
        lines.append(f"             {path}")
    return "\n".join(lines)
