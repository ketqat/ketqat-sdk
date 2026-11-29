"""The comparison figure: infidelity against logical gate count, as a standalone SVG.

Written by hand so the Lab needs no plotting library. Both axes are
logarithmic, where a product formula's error is close to a straight line.

The two orders are told apart by colour *and* marker shape (circle, square) and
are named in the legend and at the end of each line. The limit is a labelled
horizontal line, the selected candidate has a ring and a label, and every
marker carries a tooltip with its exact values. The file follows the viewer's
light or dark setting.
"""

from __future__ import annotations

import math
from typing import Any, Mapping

WIDTH, HEIGHT = 860, 500
LEFT, RIGHT, TOP, BOTTOM = 76, 176, 104, 58
#: Infidelities at or below this are rounding, not Trotter error, and are drawn on the floor.
FLOOR = 1e-16

ORDER_NAMES = {1: "First order (Lie-Trotter)", 2: "Second order (Strang)"}
ORDER_SHORT = {1: "first order", 2: "second order"}

STYLE = """
  .surface { fill: #fcfcfb; }
  .ink { fill: #0b0b0b; }
  .ink2 { fill: #52514e; }
  .muted { fill: #898781; }
  .grid { stroke: #e1e0d9; stroke-width: 1; }
  .axis { stroke: #c3c2b7; stroke-width: 1; }
  .limit { stroke: #52514e; stroke-width: 1.5; }
  .limit-previous { stroke: #898781; stroke-width: 1; }
  .series-1 { stroke: #2a78d6; }
  .series-2 { stroke: #eb6834; }
  .mark-1 { fill: #2a78d6; }
  .mark-2 { fill: #eb6834; }
  .line { fill: none; stroke-width: 2; stroke-linejoin: round; stroke-linecap: round; }
  .mark { stroke: #fcfcfb; stroke-width: 2; }
  .ring { fill: none; stroke: #0b0b0b; stroke-width: 2; }
  .ring-previous { fill: none; stroke: #898781; stroke-width: 1.5; }
  text { font-family: system-ui, -apple-system, "Segoe UI", sans-serif; font-size: 12px; }
  .title { font-size: 15px; font-weight: 600; }
  .tick { font-size: 11px; }
  @media (prefers-color-scheme: dark) {
    .surface { fill: #1a1a19; }
    .ink { fill: #f0efec; }
    .ink2 { fill: #c3c2b7; }
    .grid { stroke: #2c2c2a; }
    .axis { stroke: #383835; }
    .limit { stroke: #c3c2b7; }
    .series-1 { stroke: #3987e5; }
    .series-2 { stroke: #d95926; }
    .mark-1 { fill: #3987e5; }
    .mark-2 { fill: #d95926; }
    .mark { stroke: #1a1a19; }
    .ring { stroke: #f0efec; }
  }
"""


def escape(text: str) -> str:
    """XML text escaping. Not `xml.sax.saxutils.escape`: that module imports `urllib.request`,
    and a Lab run imports no network code."""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def format_percent(value: float) -> str:
    """An infidelity as a percentage with four significant digits."""
    if abs(value) < 1e-15:
        return "<1e-13%"
    return f"{value * 100:.4g}%"


def _threshold_label(value: float) -> str:
    return f"{value * 100:.6g}%"


def _number(value: float) -> str:
    return f"{value:.6g}"


def _decade_label(exponent: int) -> str:
    percent_exponent = exponent + 2
    if percent_exponent >= 0:
        return f"{10 ** percent_exponent}%"
    if percent_exponent >= -4:
        return f"{10.0 ** percent_exponent:.{-percent_exponent}f}%"
    return f"1e{percent_exponent}%"


def _gate_ticks(low: float, high: float) -> list[int]:
    ticks = []
    exponent = math.floor(math.log10(low))
    while 10**exponent <= high:
        for mantissa in (1, 2, 5):
            value = mantissa * 10**exponent
            if low <= value <= high:
                ticks.append(int(value))
        exponent += 1
    return ticks


def render_figure(record: Mapping[str, Any], parent: Mapping[str, Any] | None = None) -> str:
    """The figure for one experiment; `parent` adds the previous limit and choice."""
    physics = record["physics"]
    limit = record["objective"]["max_error"]
    measured = [c for c in record["candidates"] if c["status"] == "completed"]
    selection = record.get("selection") or {}
    recommended = selection.get("recommended")
    previous_limit = parent["objective"]["max_error"] if parent else None
    previous = ((parent or {}).get("selection") or {}).get("recommended")

    plot_left, plot_right = LEFT, WIDTH - RIGHT
    plot_top, plot_bottom = TOP, HEIGHT - BOTTOM

    parts: list[str] = [
        (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}" width="{WIDTH}" height="{HEIGHT}" '
        f'role="img" aria-labelledby="lab-title lab-desc">'),
        f"<style>{STYLE}</style>",
        f'<rect class="surface" width="{WIDTH}" height="{HEIGHT}"/>',
    ]

    title = (
        f"Trotter error against logical gate count: {physics['qubits']}-qubit Ising chain "
        f"(J={_number(physics['coupling'])}, h={_number(physics['field'])}, t={_number(physics['time'])}, "
        f"{physics['boundary']})"
    )
    progress = record["progress"]
    if recommended:
        chosen = (
            f"selected: {ORDER_SHORT[recommended['order']]}, {recommended['steps']} step"
            f"{'s' if recommended['steps'] != 1 else ''}, {recommended['gate_counts']['total']} gates, "
            f"{format_percent(recommended['infidelity'])}"
        )
    elif selection.get("outcome") == "no_eligible_candidate":
        chosen = "no measured candidate is within the limit"
    else:
        chosen = "nothing measured"
    subtitle = (
        f"{progress['completed']} of {progress['planned']} candidates measured; "
        f"limit {_threshold_label(limit)}; {chosen}"
    )
    parts.append(f'<title id="lab-title">{escape(title)}</title>')
    parts.append(f'<desc id="lab-desc">{escape(subtitle)}. Experiment {escape(record["experimentId"])}.</desc>')
    parts.append(f'<text class="ink title" x="{LEFT}" y="28">{escape(title)}</text>')
    parts.append(f'<text class="ink2" x="{LEFT}" y="48">{escape(subtitle)}</text>')

    # Legend: one row, always present because there are two series.
    legend_x, legend_y = LEFT, 74
    for order in sorted({c["order"] for c in record["candidates"]}):
        parts.append(
            f'<line class="line series-{order}" x1="{legend_x}" y1="{legend_y}" x2="{legend_x + 22}" y2="{legend_y}"/>'
        )
        parts.append(_marker(order, legend_x + 11, legend_y))
        parts.append(f'<text class="ink2" x="{legend_x + 30}" y="{legend_y + 4}">{ORDER_NAMES[order]}</text>')
        legend_x += 46 + 6.4 * len(ORDER_NAMES[order])
    parts.append(f'<line class="limit" x1="{legend_x}" y1="{legend_y}" x2="{legend_x + 22}" y2="{legend_y}"/>')
    parts.append(f'<text class="ink2" x="{legend_x + 30}" y="{legend_y + 4}">limit</text>')
    legend_x += 76
    parts.append(f'<circle class="ring" cx="{legend_x + 8}" cy="{legend_y}" r="8"/>')
    parts.append(f'<text class="ink2" x="{legend_x + 24}" y="{legend_y + 4}">selected</text>')

    if not measured:
        parts.append(
            f'<text class="ink2" x="{(plot_left + plot_right) / 2}" y="{(plot_top + plot_bottom) / 2}" '
            f'text-anchor="middle">No candidate was measured, so there is nothing to plot.</text>'
        )
        parts.append("</svg>")
        return "\n".join(parts) + "\n"

    totals = [c["gate_counts"]["total"] for c in measured]
    log_x = min(totals) > 0
    x_low, x_high = min(totals), max(totals)
    if log_x:
        x_low, x_high = x_low / 1.15, x_high * 1.15
    else:
        x_high = max(x_high, 1) * 1.05

    values = [max(c["infidelity"], FLOOR) for c in measured]
    y_values = values + [limit] + ([previous_limit] if previous_limit else [])
    y_low_exp = math.floor(math.log10(min(y_values)))
    y_high_exp = math.ceil(math.log10(max(y_values)))
    if y_high_exp == y_low_exp:
        y_high_exp += 1

    def x_of(total: float) -> float:
        if log_x:
            fraction = (math.log10(total) - math.log10(x_low)) / (math.log10(x_high) - math.log10(x_low))
        else:
            fraction = (total - x_low) / (x_high - x_low) if x_high > x_low else 0.5
        return plot_left + fraction * (plot_right - plot_left)

    def y_of(infidelity: float) -> float:
        fraction = (math.log10(max(infidelity, FLOOR)) - y_low_exp) / (y_high_exp - y_low_exp)
        return plot_bottom - fraction * (plot_bottom - plot_top)

    # Grid and ticks. Recessive: hairlines, muted labels.
    decade_step = max(1, math.ceil((y_high_exp - y_low_exp) / 8))
    for exponent in range(y_low_exp, y_high_exp + 1, decade_step):
        y = y_of(10.0**exponent)
        parts.append(f'<line class="grid" x1="{plot_left}" y1="{y:.1f}" x2="{plot_right}" y2="{y:.1f}"/>')
        parts.append(
            f'<text class="muted tick" x="{plot_left - 8}" y="{y + 4:.1f}" text-anchor="end">{_decade_label(exponent)}</text>'
        )
    if log_x:
        gate_ticks = _gate_ticks(x_low, x_high)
    else:
        step = max(1, round((x_high - x_low) / 6))
        gate_ticks = list(range(int(x_low), int(x_high) + 1, step))
    for tick in gate_ticks:
        x = x_of(tick)
        parts.append(f'<line class="grid" x1="{x:.1f}" y1="{plot_top}" x2="{x:.1f}" y2="{plot_bottom}"/>')
        parts.append(
            f'<text class="muted tick" x="{x:.1f}" y="{plot_bottom + 16}" text-anchor="middle">{tick}</text>'
        )
    parts.append(f'<line class="axis" x1="{plot_left}" y1="{plot_bottom}" x2="{plot_right}" y2="{plot_bottom}"/>')
    parts.append(f'<line class="axis" x1="{plot_left}" y1="{plot_top}" x2="{plot_left}" y2="{plot_bottom}"/>')
    parts.append(
        f'<text class="ink2" x="{(plot_left + plot_right) / 2}" y="{HEIGHT - 16}" text-anchor="middle">'
        f"Total logical gates (RX + RZZ{', adjacent layers merged' if record['definitions']['cost']['merge_adjacent_layers'] else ', layers not merged'}), log scale</text>"
    )
    parts.append(
        f'<text class="ink2" transform="translate(18 {(plot_top + plot_bottom) / 2}) rotate(-90)" text-anchor="middle">'
        "Infidelity 1 - |&lt;exact|Trotter&gt;|^2, log scale</text>"
    )

    # Limits. The previous one, when there is a parent, is thinner and muted.
    if previous_limit and previous_limit != limit:
        y = y_of(previous_limit)
        parts.append(f'<line class="limit-previous" x1="{plot_left}" y1="{y:.1f}" x2="{plot_right}" y2="{y:.1f}"/>')
        parts.append(
            f'<text class="muted" x="{plot_right + 8}" y="{y + 4:.1f}">previous limit {_threshold_label(previous_limit)}</text>'
        )
    y = y_of(limit)
    parts.append(f'<line class="limit" x1="{plot_left}" y1="{y:.1f}" x2="{plot_right}" y2="{y:.1f}"/>')
    parts.append(f'<text class="ink2" x="{plot_right + 8}" y="{y + 4:.1f}">limit {_threshold_label(limit)}</text>')

    # Series: a 2px line through the measured points of each order, then the markers.
    end_labels: list[tuple[float, float, int]] = []
    for order in sorted({c["order"] for c in measured}):
        points = sorted((c for c in measured if c["order"] == order), key=lambda c: c["steps"])
        path = " ".join(
            f"{'M' if index == 0 else 'L'}{x_of(c['gate_counts']['total']):.1f},{y_of(c['infidelity']):.1f}"
            for index, c in enumerate(points)
        )
        parts.append(f'<path class="line series-{order}" d="{path}"/>')
        end_labels.append((x_of(points[-1]["gate_counts"]["total"]), y_of(points[-1]["infidelity"]), order))
    for candidate in sorted(measured, key=lambda c: (c["order"], c["steps"])):
        x, y = x_of(candidate["gate_counts"]["total"]), y_of(candidate["infidelity"])
        counts = candidate["gate_counts"]
        tooltip = (
            f"{ORDER_SHORT[candidate['order']]}, {candidate['steps']} step{'s' if candidate['steps'] != 1 else ''}: "
            f"{counts['total']} gates ({counts['one_qubit']} one-qubit + {counts['two_qubit']} two-qubit), "
            f"infidelity {format_percent(candidate['infidelity'])}"
        )
        parts.append(f"<g><title>{escape(tooltip)}</title>{_marker(candidate['order'], x, y)}</g>")

    # Direct labels at the line ends, kept apart when the lines end close together.
    end_labels.sort(key=lambda item: item[1])
    for index in range(1, len(end_labels)):
        if end_labels[index][1] - end_labels[index - 1][1] < 16:
            x, _, order = end_labels[index]
            end_labels[index] = (x, end_labels[index - 1][1] + 16, order)
    for x, y, order in end_labels:
        parts.append(f'<text class="ink2" x="{x + 10:.1f}" y="{y + 4:.1f}">{ORDER_SHORT[order]}</text>')

    def annotate(candidate: Mapping[str, Any], ring_class: str, text_class: str, label: str) -> None:
        x, y = x_of(candidate["gate_counts"]["total"]), y_of(candidate["infidelity"])
        parts.append(f'<circle class="{ring_class}" cx="{x:.1f}" cy="{y:.1f}" r="9"/>')
        # Error falls as gates rise, so the space below and to the left of a point is empty.
        # A point too close to the left edge is labelled above and to the right instead.
        width = 6.6 * len(label)
        if x - 16 - width >= plot_left + 4 and y + 24 <= plot_bottom - 4:
            anchor, label_x, label_y = "end", x - 14, y + 24
        else:
            anchor, label_x, label_y = "start", x + 14, max(y - 16, plot_top + 12)
        parts.append(
            f'<text class="{text_class}" x="{label_x:.1f}" y="{label_y:.1f}" text-anchor="{anchor}">{escape(label)}</text>'
        )

    def short(candidate: Mapping[str, Any]) -> str:
        # The ring sits on its order's line, so the label only adds what the position cannot show.
        return (
            f"{candidate['steps']} step{'s' if candidate['steps'] != 1 else ''}, "
            f"{candidate['gate_counts']['total']} gates"
        )

    same_choice = bool(
        previous and recommended and (previous["order"], previous["steps"]) == (recommended["order"], recommended["steps"])
    )
    if previous and not same_choice:
        match = [c for c in measured if (c["order"], c["steps"]) == (previous["order"], previous["steps"])]
        if match:
            annotate(match[0], "ring-previous", "muted", f"previous: {short(previous)}")
    if recommended:
        annotate(
            recommended,
            "ring",
            "ink",
            f"selected: {short(recommended)}" + (" (same as previous)" if same_choice else ""),
        )

    parts.append("</svg>")
    return "\n".join(parts) + "\n"


def _marker(order: int, x: float, y: float) -> str:
    """Circle for first order, square for second: identity never rests on colour alone."""
    if order == 1:
        return f'<circle class="mark mark-1" cx="{x:.1f}" cy="{y:.1f}" r="4.5"/>'
    return f'<rect class="mark mark-{order}" x="{x - 4:.1f}" y="{y - 4:.1f}" width="8" height="8" rx="1"/>'

