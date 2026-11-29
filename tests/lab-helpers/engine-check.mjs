/**
 * Read OpenQASM 3 on stdin, and report what the TypeScript engine makes of it:
 * its gate counts and the final statevector.
 *
 * Used by python/tests/test_lab.py. The Lab's gate sequence is written, counted
 * and simulated in Python; this parses the exported circuit with the QASM
 * reader and simulates it with the statevector engine in `src/`, which share no
 * code with the Python package. Agreement is evidence that the sequence that
 * was counted is the circuit that was simulated.
 */
import { parseQasm3 } from "../../dist/circuit/qasm3.js"
import { gateCount, totalQubits, twoQubitGateCount } from "../../dist/circuit/graph.js"
import { simulateStatevector } from "../../dist/engine/statevector.js"

let source = ""
process.stdin.setEncoding("utf8")
for await (const chunk of process.stdin) source += chunk

const { circuit } = parseQasm3(source)
const simulated = simulateStatevector(circuit)
process.stdout.write(
  JSON.stringify({
    qubits: totalQubits(circuit),
    gate_count: gateCount(circuit),
    two_qubit_gate_count: twoQubitGateCount(circuit),
    statevector: simulated.statevector,
  }),
)
