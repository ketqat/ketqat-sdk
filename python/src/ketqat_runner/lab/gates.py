"""The logical gate sequence of the Ising product formulas, and how it is counted.

`ketqat_runner.trotter` applies each Trotter step to the amplitudes directly: the
whole ZZ term as one diagonal rephasing, the field as one loop over qubits. That
is the right way to measure Trotter error and it has no gates in it to count.

This module writes the same evolution as an explicit list of gates, so that the
number reported as a cost is the length of a list that was actually applied to a
state. The list is simulated here, gate by gate, and the result is compared with
the product's own evolution for every candidate a Lab experiment measures; the
tests additionally rebuild small circuits as dense matrices that share no code
with either.

The gate set (`COST_DEFINITION` is the same statement as data):

- ``rx(theta)`` on one qubit, ``RX(theta) = exp(-i theta X / 2)``: one 1-qubit gate.
- ``rzz(theta)`` on one bond, ``RZZ(theta) = exp(-i theta Z Z / 2)``: one 2-qubit gate.

A field layer over an interval ``tau`` is ``rx(-2 h tau)`` on every qubit; a
coupling layer is ``rzz(-2 J tau)`` on every bond. The signs follow from
``H = -J sum Z Z - h sum X``.

Two rules decide what is in the list:

- **Zero angles are not gates.** A rotation whose angle is exactly ``0.0`` is not
  emitted (``J = 0``, ``h = 0`` or ``t = 0``). An angle that happens to be a
  multiple of 2 pi is still emitted and counted; nothing is simplified modulo
  the period.
- **Adjacent layers of the same kind are merged** when ``merge_adjacent_layers``
  is true (the default). The gates within a layer commute with each other and
  with the same kind of layer next to them, so ``rx(a) rx(b) = rx(a + b)``
  exactly. In the second-order formula this fuses the trailing half field step
  of one Trotter step with the leading half field step of the next, which is how
  the circuit would be written by hand. With the flag false every layer of every
  step is counted as written.

Nothing here knows about hardware. The count has no routing, no decomposition
into a device's native gates and no noise in it.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Sequence

GATE_NAMES = ("rx", "rzz")


class GateSequenceError(ValueError):
    """A gate sequence that could not be built as specified."""


@dataclass(frozen=True)
class Gate:
    """One logical gate: ``rx(angle)`` on one qubit or ``rzz(angle)`` on two."""

    name: str
    qubits: tuple[int, ...]
    angle: float


@dataclass(frozen=True)
class Layer:
    """The same rotation applied across every qubit (``rx``) or every bond (``rzz``)."""

    name: str
    angle: float


def chain_bonds(qubits: int, periodic: bool) -> list[tuple[int, int]]:
    """Nearest-neighbour bonds; a ring of fewer than three sites is left open.

    Restated here rather than imported from `ketqat_runner.trotter`, so that an
    error in one bond list shows up as a state mismatch instead of cancelling.
    """
    bonds = [(site, site + 1) for site in range(qubits - 1)]
    if periodic and qubits > 2:
        bonds.append((qubits - 1, 0))
    return bonds


def product_formula_layers(
    *,
    coupling: float,
    field: float,
    time: float,
    steps: int,
    order: int,
) -> list[Layer]:
    """The layers of ``steps`` Trotter steps, in the order they are applied, unmerged.

    Matches `ketqat_runner.trotter.trotter_evolution`: first order applies the
    coupling and then the field in each step; second order is the Strang
    splitting, half a field step either side of the coupling.
    """
    if order not in (1, 2):
        raise GateSequenceError(f"Only first- and second-order formulas are implemented, not order {order}.")
    if isinstance(steps, bool) or not isinstance(steps, int) or steps < 1:
        raise GateSequenceError(f"A product formula needs at least one step, not {steps!r}.")
    dt = time / steps
    coupling_layer = Layer("rzz", -2.0 * coupling * dt)
    if order == 1:
        field_layer = Layer("rx", -2.0 * field * dt)
        step = [coupling_layer, field_layer]
    else:
        half_field_layer = Layer("rx", -2.0 * field * (dt / 2))
        step = [half_field_layer, coupling_layer, half_field_layer]
    return step * steps


def reduce_layers(layers: Sequence[Layer], *, has_bonds: bool, merge_adjacent_layers: bool) -> list[Layer]:
    """Apply the two counting rules: drop what is not a gate, then merge neighbours.

    A coupling layer on a chain with no bonds (one qubit) contains no gates, so
    it is dropped before merging and does not keep two field layers apart.
    """
    kept = [
        layer
        for layer in layers
        if layer.angle != 0.0 and (layer.name != "rzz" or has_bonds)
    ]
    if not merge_adjacent_layers:
        return kept
    merged: list[Layer] = []
    for layer in kept:
        if merged and merged[-1].name == layer.name:
            merged[-1] = Layer(layer.name, merged[-1].angle + layer.angle)
        else:
            merged.append(layer)
    return [layer for layer in merged if layer.angle != 0.0]


def trotter_gate_sequence(
    qubits: int,
    *,
    coupling: float,
    field: float,
    time: float,
    steps: int,
    order: int,
    periodic: bool = False,
    merge_adjacent_layers: bool = True,
) -> list[Gate]:
    """Every logical gate of the Trotter circuit, in application order."""
    if isinstance(qubits, bool) or not isinstance(qubits, int) or qubits < 1:
        raise GateSequenceError(f"A chain needs at least one qubit, not {qubits!r}.")
    bonds = chain_bonds(qubits, periodic)
    layers = reduce_layers(
        product_formula_layers(coupling=coupling, field=field, time=time, steps=steps, order=order),
        has_bonds=bool(bonds),
        merge_adjacent_layers=merge_adjacent_layers,
    )
    gates: list[Gate] = []
    for layer in layers:
        if layer.name == "rx":
            gates.extend(Gate("rx", (qubit,), layer.angle) for qubit in range(qubits))
        else:
            gates.extend(Gate("rzz", bond, layer.angle) for bond in bonds)
    return gates


def planned_gate_counts(
    qubits: int,
    *,
    coupling: float,
    field: float,
    time: float,
    steps: int,
    order: int,
    periodic: bool = False,
    merge_adjacent_layers: bool = True,
) -> dict[str, int]:
    """The gate count a candidate will have, by arithmetic on its layers.

    Used to plan an experiment before anything runs. A measured candidate is
    counted again from the gate list that was simulated (`count_gates`), and the
    two must agree.
    """
    bonds = chain_bonds(qubits, periodic)
    layers = reduce_layers(
        product_formula_layers(coupling=coupling, field=field, time=time, steps=steps, order=order),
        has_bonds=bool(bonds),
        merge_adjacent_layers=merge_adjacent_layers,
    )
    one_qubit = qubits * sum(1 for layer in layers if layer.name == "rx")
    two_qubit = len(bonds) * sum(1 for layer in layers if layer.name == "rzz")
    return {"total": one_qubit + two_qubit, "one_qubit": one_qubit, "two_qubit": two_qubit}


def count_gates(gates: Sequence[Gate]) -> dict[str, int]:
    """Total and 1-/2-qubit breakdown, by counting the list."""
    one_qubit = sum(1 for gate in gates if len(gate.qubits) == 1)
    two_qubit = sum(1 for gate in gates if len(gate.qubits) == 2)
    if one_qubit + two_qubit != len(gates):
        raise GateSequenceError("A gate acts on neither one nor two qubits; the count would not add up.")
    return {"total": len(gates), "one_qubit": one_qubit, "two_qubit": two_qubit}


def simulate_gate_sequence(gates: Sequence[Gate], qubits: int, initial: Any = None) -> Any:
    """Apply the gates, one at a time, to ``|0...0>`` (or ``initial``).

    Qubit ``q`` is bit ``q`` of the basis index, as in `ketqat_runner.trotter`.
    """
    import numpy as np

    size = 1 << qubits
    if initial is None:
        state = np.zeros(size, dtype=np.complex128)
        state[0] = 1.0
    else:
        state = np.array(initial, dtype=np.complex128)
        if state.shape != (size,):
            raise GateSequenceError(f"A {qubits}-qubit state needs {size} amplitudes, got shape {state.shape}.")

    basis = np.arange(size)
    signs: dict[tuple[int, int], Any] = {}

    for gate in gates:
        if any(not 0 <= qubit < qubits for qubit in gate.qubits):
            raise GateSequenceError(f"{gate.name} on {gate.qubits} is outside a {qubits}-qubit register.")
        if gate.name == "rx" and len(gate.qubits) == 1:
            (target,) = gate.qubits
            cos_half, sin_half = math.cos(gate.angle / 2), math.sin(gate.angle / 2)
            pairs = state.reshape(-1, 2, 1 << target)
            zero = pairs[:, 0, :].copy()
            one = pairs[:, 1, :].copy()
            pairs[:, 0, :] = cos_half * zero - 1j * sin_half * one
            pairs[:, 1, :] = cos_half * one - 1j * sin_half * zero
        elif gate.name == "rzz" and len(gate.qubits) == 2:
            left, right = gate.qubits
            if left == right:
                raise GateSequenceError("rzz needs two different qubits.")
            key = (left, right)
            if key not in signs:
                signs[key] = (1 - 2 * ((basis >> left) & 1)) * (1 - 2 * ((basis >> right) & 1))
            state *= np.exp(-0.5j * gate.angle * signs[key])
        else:
            raise GateSequenceError(f"{gate.name!r} on {len(gate.qubits)} qubit(s) is not in the gate set {GATE_NAMES}.")
    return state


def to_openqasm3(gates: Sequence[Gate], qubits: int) -> str:
    """The sequence as OpenQASM 3.

    ``rzz`` is not in ``stdgates.inc``, so it is declared here with its standard
    definition. A reader that inlines the declaration sees three gates per
    ``rzz`` (two CX and one RZ); the Lab cost counts each ``rzz`` once.
    """
    lines = [
        "OPENQASM 3.0;",
        'include "stdgates.inc";',
        "gate rzz(theta) a, b { cx a, b; rz(theta) b; cx a, b; }",
        f"qubit[{qubits}] q;",
    ]
    for gate in gates:
        operands = ", ".join(f"q[{qubit}]" for qubit in gate.qubits)
        lines.append(f"{gate.name}({gate.angle!r}) {operands};")
    return "\n".join(lines) + "\n"


def cost_definition(*, merge_adjacent_layers: bool) -> dict[str, Any]:
    """The cost metric, as data that is stored with every experiment."""
    return {
        "metric": "total_logical_gates",
        "gate_set": {
            "rx": "RX(theta) = exp(-i theta X / 2) on one qubit; one 1-qubit gate",
            "rzz": "RZZ(theta) = exp(-i theta Z Z / 2) on one bond; one 2-qubit gate",
        },
        "counting": "each gate in the simulated sequence counts once; total = one_qubit + two_qubit",
        "zero_angle_gates": "omitted when the angle is exactly 0.0; angles are not reduced modulo 2 pi",
        "merge_adjacent_layers": merge_adjacent_layers,
        "merging": (
            "adjacent layers of the same gate are fused by adding their angles (exact, the gates commute); "
            "in the second-order formula this joins the half field steps of neighbouring Trotter steps"
            if merge_adjacent_layers
            else "no merging; every layer of every Trotter step is counted as written"
        ),
        "excludes": [
            "qubit connectivity and routing",
            "decomposition into a device's native gates",
            "noise and error correction",
            "state preparation and measurement",
        ],
    }
