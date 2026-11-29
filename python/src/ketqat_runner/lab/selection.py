"""Choose a candidate from measured rows. Pure: no I/O, no clock, no NumPy.

The rule, in the order it is applied:

1. Only candidates that **completed** are considered. A candidate that was not
   run is not assumed to pass or to fail.
2. A candidate is **eligible** when ``infidelity <= max_error``, on the stored
   float, never on a rounded display value. The bound is inclusive.
3. Eligible candidates are ranked by total logical gates (fewest first), then by
   infidelity (smallest first), then by order and step count (smallest first),
   so the result does not depend on the order the rows arrive in.

What is claimed is limited to what was measured: "fewest gates among the
completed candidates". `scope` says how many that was, and whether any planned
candidate cheaper than the recommendation is missing from them.
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

RULE = {
    "eligibility": "infidelity <= max_error (inclusive), compared on the stored float, not a rounded value",
    "ranking": [
        "total logical gates, ascending",
        "infidelity, ascending",
        "order, ascending",
        "steps, ascending",
    ],
    "considered": "completed candidates only",
}


def ranking_key(candidate: Mapping[str, Any]) -> tuple[int, float, int, int]:
    return (
        candidate["gate_counts"]["total"],
        candidate["infidelity"],
        candidate["order"],
        candidate["steps"],
    )


def is_eligible(candidate: Mapping[str, Any], max_error: float) -> bool:
    return candidate["status"] == "completed" and candidate["infidelity"] <= max_error


def _brief(candidate: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "order": candidate["order"],
        "steps": candidate["steps"],
        "infidelity": candidate["infidelity"],
        "gate_counts": dict(candidate["gate_counts"]),
        "run_id": candidate.get("run_id"),
    }


def _percent(value: float) -> str:
    return f"{value * 100:.4g}%"


def _name(candidate: Mapping[str, Any]) -> str:
    ordinal = {1: "first", 2: "second"}.get(candidate["order"], str(candidate["order"]))
    steps = candidate["steps"]
    return f"{ordinal}-order, {steps} step{'s' if steps != 1 else ''}"


def select(candidates: Sequence[Mapping[str, Any]], max_error: float) -> dict[str, Any]:
    """The recommendation, its runner-up and the limits of the claim."""
    planned = len(candidates)
    completed = [candidate for candidate in candidates if candidate["status"] == "completed"]
    eligible = sorted((c for c in completed if c["infidelity"] <= max_error), key=ranking_key)

    orders = sorted({candidate["order"] for candidate in candidates})
    best_per_order: dict[str, Any] = {}
    for order in orders:
        of_order = [candidate for candidate in eligible if candidate["order"] == order]
        best_per_order[str(order)] = _brief(of_order[0]) if of_order else None

    selection: dict[str, Any] = {
        "max_error": max_error,
        "rule": RULE,
        "planned_count": planned,
        "completed_count": len(completed),
        "eligible_count": len(eligible),
        "best_per_order": best_per_order,
        "recommended": None,
        "runner_up": None,
        "closest_cheaper_rejected": None,
    }

    if not completed:
        selection["outcome"] = "not_evaluated"
        selection["scope"] = {
            "claim": "No candidate completed, so nothing is recommended and nothing is ruled out.",
            "cheaper_candidates_not_completed": [],
            "all_cheaper_candidates_completed": False,
        }
        selection["reason"] = "No candidate completed."
        return selection

    if not eligible:
        closest = min(completed, key=lambda c: (c["infidelity"], *ranking_key(c)))
        selection["outcome"] = "no_eligible_candidate"
        selection["closest_to_threshold"] = _brief(closest)
        selection["scope"] = {
            "claim": (
                f"None of the {len(completed)} completed candidates (of {planned} planned) has "
                f"infidelity <= {max_error!r}. This says nothing about candidates that were not run."
            ),
            "cheaper_candidates_not_completed": [],
            "all_cheaper_candidates_completed": len(completed) == planned,
        }
        selection["reason"] = (
            f"No completed candidate reaches {_percent(max_error)}. The closest is {_name(closest)} at "
            f"{_percent(closest['infidelity'])} with {closest['gate_counts']['total']} gates."
        )
        return selection

    recommended = eligible[0]
    recommended_total = recommended["gate_counts"]["total"]
    selection["outcome"] = "selected"
    selection["recommended"] = {**_brief(recommended), "margin": max_error - recommended["infidelity"]}

    if len(eligible) > 1:
        runner_up = eligible[1]
        gate_difference = runner_up["gate_counts"]["total"] - recommended_total
        selection["runner_up"] = {
            **_brief(runner_up),
            "difference_from_recommended": {
                "total_gates": gate_difference,
                "one_qubit_gates": runner_up["gate_counts"]["one_qubit"] - recommended["gate_counts"]["one_qubit"],
                "two_qubit_gates": runner_up["gate_counts"]["two_qubit"] - recommended["gate_counts"]["two_qubit"],
                "infidelity": runner_up["infidelity"] - recommended["infidelity"],
            },
            "ranked_lower_because": (
                f"it needs {gate_difference} more gates"
                if gate_difference > 0
                else "it has the same gate count and a larger infidelity"
                if runner_up["infidelity"] > recommended["infidelity"]
                else "it has the same gate count and infidelity; the lower order, then the lower step count, is preferred"
            ),
        }

    cheaper_completed = [c for c in completed if c["gate_counts"]["total"] < recommended_total]
    if cheaper_completed:
        closest = min(cheaper_completed, key=lambda c: (c["infidelity"], *ranking_key(c)))
        selection["closest_cheaper_rejected"] = {
            **_brief(closest),
            "exceeds_max_error_by": closest["infidelity"] - max_error,
        }

    cheaper_missing = sorted(
        (
            {"order": c["order"], "steps": c["steps"], "status": c["status"], "gate_counts": dict(c["gate_counts"])}
            for c in candidates
            if c["status"] != "completed" and c["gate_counts"]["total"] <= recommended_total
        ),
        key=lambda c: (c["gate_counts"]["total"], c["order"], c["steps"]),
    )
    selection["scope"] = {
        "claim": (
            f"Fewest total logical gates among the {len(completed)} completed candidates (of {planned} planned) "
            f"with infidelity <= {max_error!r}. Not a claim about step counts, orders or formulas outside that set."
        ),
        "cheaper_candidates_not_completed": cheaper_missing,
        "all_cheaper_candidates_completed": not cheaper_missing,
    }

    reason = [
        (f"{_name(recommended)} reaches {_percent(recommended['infidelity'])} (limit {_percent(max_error)}) with "
        f"{recommended_total} logical gates ({recommended['gate_counts']['one_qubit']} one-qubit, "
        f"{recommended['gate_counts']['two_qubit']} two-qubit), the fewest of the {len(eligible)} eligible candidates.")
    ]
    if selection["closest_cheaper_rejected"]:
        rejected = selection["closest_cheaper_rejected"]
        reason.append(
            f"Every completed candidate with fewer gates misses the limit; the nearest is {_name(rejected)} at "
            f"{_percent(rejected['infidelity'])} with {rejected['gate_counts']['total']} gates."
        )
    if selection["runner_up"]:
        runner = selection["runner_up"]
        reason.append(
            f"The runner-up is {_name(runner)} ({_percent(runner['infidelity'])}, "
            f"{runner['gate_counts']['total']} gates): {runner['ranked_lower_because']}."
        )
    for order, best in best_per_order.items():
        if best is None:
            reason.append(f"No completed order-{order} candidate reaches the limit.")
        elif int(order) != recommended["order"]:
            reason.append(
                f"The cheapest eligible order-{order} candidate is {_name(best)} with "
                f"{best['gate_counts']['total']} gates ({best['gate_counts']['total'] - recommended_total:+d})."
            )
    if cheaper_missing:
        reason.append(
            f"{len(cheaper_missing)} planned candidate(s) with no more gates than the recommendation did not "
            "complete, so a cheaper eligible setting among them is not ruled out."
        )
    text = " ".join(reason)
    selection["reason"] = text[0].upper() + text[1:]
    return selection
