import assert from "node:assert/strict"
import { spawnSync } from "node:child_process"
import { Client } from "@modelcontextprotocol/sdk/client/index.js"
import { StdioClientTransport } from "@modelcontextprotocol/sdk/client/stdio.js"

/**
 * KetQat Lab over MCP (ketqat-sdk#309).
 *
 * Lab tools write files and run a local computation, so the contract worth
 * testing is mostly about what does NOT change:
 *
 * - without `--lab` the server is exactly the read-only one it was;
 * - with `--lab` the original tools are unchanged and still read-only, and each
 *   added tool advertises its side effects;
 * - a Lab tool never computes anything in this process: it runs `ketqat lab`
 *   and relays the result, so these tests can stand in for Python with a stub
 *   and still cover everything this package is responsible for.
 *
 * The end-to-end run against the real Python package (same candidates,
 * recommendation and definitions from the CLI and from a real MCP client) is
 * python/tests/test_lab.py, in the CI job that has both runtimes.
 */

const READ_ONLY_TOOLS = [
  "check_circuit_equivalence",
  "compare_resource_scenarios",
  "convert_circuit",
  "estimate_resource_intelligence",
  "estimate_resources",
  "inspect_circuit",
  "optimize_with_zx",
  "simulate_circuit",
  "transpile_for_hardware",
  "verify_resource_intelligence_bundle",
]

// Listed by name, so a Lab tool that starts or stops writing has to change this table.
const LAB_TOOLS = {
  lab_branch_experiment: { readOnlyHint: false, destructiveHint: false, idempotentHint: false, openWorldHint: false },
  lab_create_experiment: { readOnlyHint: false, destructiveHint: false, idempotentHint: false, openWorldHint: false },
  lab_export_experiment: { readOnlyHint: false, destructiveHint: false, idempotentHint: true, openWorldHint: false },
  lab_get_experiment: { readOnlyHint: true, destructiveHint: false, idempotentHint: true, openWorldHint: false },
  lab_list_experiments: { readOnlyHint: true, destructiveHint: false, idempotentHint: true, openWorldHint: false },
  lab_reproduce_experiment: { readOnlyHint: false, destructiveHint: false, idempotentHint: false, openWorldHint: false },
}

async function connect(args, env = {}) {
  const client = new Client({ name: "ketqat-lab-test", version: "1.0.0" })
  await client.connect(
    new StdioClientTransport({ command: process.execPath, args: ["dist/mcp/bin.js", ...args], env: { ...process.env, ...env } }),
  )
  return client
}

// --- Default server: Lab is not there at all -------------------------------
{
  const client = await connect([])
  const listed = await client.listTools()
  assert.deepEqual(listed.tools.map((tool) => tool.name).sort(), READ_ONLY_TOOLS)
  const attempt = await client.callTool({ name: "lab_create_experiment", arguments: {} })
  assert.equal(attempt.isError, true, "a Lab tool must not be callable without --lab")
  assert.equal(JSON.parse(attempt.content[0].text).error, "unknown_tool")
  await client.close()
}

// --- Lab mode: the original tools unchanged, the Lab tools declared ---------
{
  // No Python on purpose: KETQAT_PYTHON points at nothing, so starting it must fail cleanly.
  const client = await connect(["--lab"], { KETQAT_PYTHON: "/nonexistent/ketqat-python" })
  const listed = await client.listTools()
  const names = listed.tools.map((tool) => tool.name).sort()
  assert.deepEqual(names, [...READ_ONLY_TOOLS, ...Object.keys(LAB_TOOLS)].sort())

  for (const tool of listed.tools) {
    assert.equal(tool.inputSchema.type, "object", `${tool.name} schema should be an object`)
    if (tool.name in LAB_TOOLS) {
      assert.deepEqual(tool.annotations, LAB_TOOLS[tool.name], `${tool.name} must declare its side effects`)
      // The description says what is written, not only the annotation.
      if (!LAB_TOOLS[tool.name].readOnlyHint) assert.match(tool.description, /Writes? /, `${tool.name} must say what it writes`)
    } else {
      assert.deepEqual(tool.annotations, { readOnlyHint: true }, `${tool.name} must be unchanged by --lab`)
    }
  }

  const create = listed.tools.find((tool) => tool.name === "lab_create_experiment")
  for (const field of ["goal", "qubits", "coupling", "field", "time", "orders", "steps_min", "steps_max", "max_error", "time_budget_seconds"]) {
    assert.ok(create.inputSchema.properties[field], `lab_create_experiment must accept ${field}`)
  }
  assert.equal(create.inputSchema.additionalProperties, false, "unknown parameters are refused, not ignored")

  // A read-only tool still works beside them.
  const inspected = await client.callTool({
    name: "inspect_circuit",
    arguments: { qasm: 'OPENQASM 3.0;\ninclude "stdgates.inc";\nqubit[2] q;\nh q[0];\ncx q[0], q[1];\n' },
  })
  assert.equal(inspected.structuredContent.two_qubit_gate_count, 1)

  // Input is checked here before any process is started.
  for (const bad of [{ max_error: 5 }, { qubits: 11 }, { orders: [3] }, { shots: 100 }, { time_budget_seconds: 1e9 }]) {
    const refused = await client.callTool({ name: "lab_create_experiment", arguments: bad })
    assert.equal(refused.isError, true, `${JSON.stringify(bad)} must be refused`)
    assert.equal(JSON.parse(refused.content[0].text).error, "invalid_input")
  }
  const traversal = await client.callTool({ name: "lab_get_experiment", arguments: { experiment_id: "../../etc/passwd" } })
  assert.equal(JSON.parse(traversal.content[0].text).error, "invalid_input")

  // The Python CLI is missing: a tool error that says how to fix it, and the session survives.
  const missing = await client.callTool({ name: "lab_create_experiment", arguments: { max_error: 0.01 } })
  assert.equal(missing.isError, true)
  const problem = JSON.parse(missing.content[0].text)
  assert.equal(problem.error, "lab_runtime_missing")
  assert.match(problem.message, /KETQAT_PYTHON/)
  await client.ping()
  await client.close()
}

// --- The bridge: what is passed to `ketqat lab`, and how its answer is read --
{
  const { handleRequestWith, handleRequest, toolManifest } = await import("../dist/mcp/transport.js")
  const { LAB_MCP_TOOLS, labCommand, listLabTools } = await import("../dist/mcp/lab.js")
  const { MCP_TOOLS } = await import("../dist/mcp/index.js")

  // Lab tools are not in the read-only list, by construction.
  assert.equal(MCP_TOOLS.length, 10)
  assert.ok(MCP_TOOLS.every((tool) => tool.readOnly === true && !tool.name.startsWith("lab_")))
  assert.equal(toolManifest().length, 10)
  assert.equal(toolManifest({ lab: true }).length, 10 + LAB_MCP_TOOLS.length)
  for (const tool of listLabTools()) {
    assert.equal(tool.readOnly, tool.sideEffects.writes.length === 0, `${tool.name}: readOnly must mean "writes nothing"`)
    assert.equal(tool.sideEffects.network, false)
    assert.equal(tool.sideEffects.destructive, false)
  }

  // The synchronous entry point never serves Lab, whatever is asked of it.
  const viaDefault = handleRequest({ jsonrpc: "2.0", id: 1, method: "tools/call", params: { name: "lab_list_experiments" } })
  assert.equal(viaDefault.result.isError, true)

  assert.deepEqual(labCommand({}), { command: "ketqat", args: ["lab"] })
  assert.deepEqual(labCommand({ KETQAT_PYTHON: " /venv/bin/python " }), {
    command: "/venv/bin/python",
    args: ["-m", "ketqat_runner.cli", "lab"],
  })

  const calls = []
  const stub = (reply) => async (args, options) => {
    calls.push({ args, options })
    return { code: 0, stdout: "", stderr: "", ...reply }
  }
  const call = (name, args, reply) =>
    handleRequestWith(
      { jsonrpc: "2.0", id: 7, method: "tools/call", params: { name, arguments: args } },
      { lab: true, labRunner: stub(reply) },
    )

  // create: structured parameters go to the CLI as JSON on stdin; only what was given is sent.
  const report = { experimentId: "lab-20261129T120000Z-1a2b3c4d", status: "complete", headline: { order: 2, steps: 3 } }
  const created = await call(
    "lab_create_experiment",
    { goal: "1% within 5 minutes", qubits: 4, max_error: 0.01, time_budget_seconds: 300 },
    { stdout: JSON.stringify(report) },
  )
  assert.equal(created.id, 7)
  assert.equal(created.result.isError, false)
  assert.deepEqual(created.result.structuredContent, report)
  assert.deepEqual(calls[0].args, ["create", "--spec", "-", "--json"])
  assert.deepEqual(JSON.parse(calls[0].options.stdin), {
    kind: "trotter-order-comparison",
    goal: "1% within 5 minutes",
    qubits: 4,
    max_error: 0.01,
    time_budget_seconds: 300,
  })
  // The bridge's own deadline sits beyond the experiment's budget, so the SDK stops first and saves.
  assert.equal(calls[0].options.timeoutMs, 300_000 + 60_000)

  // branch: `latest` by default, so a follow-up needs no ID and no earlier parameters.
  await call("lab_branch_experiment", { changes: { max_error: 0.001 } }, { stdout: JSON.stringify(report) })
  assert.deepEqual(calls[1].args, ["branch", "latest", "--changes", "-", "--json"])
  assert.deepEqual(JSON.parse(calls[1].options.stdin), { max_error: 0.001 })

  await call("lab_get_experiment", { experiment_id: report.experimentId, include_candidates: true }, { stdout: JSON.stringify(report) })
  assert.deepEqual(calls[2].args, ["show", report.experimentId, "--full"])
  await call("lab_export_experiment", { output_directory: "/tmp/out" }, { stdout: JSON.stringify({ experimentId: report.experimentId, artifacts: {} }) })
  assert.deepEqual(calls[3].args, ["export", "latest", "--output", "/tmp/out", "--json"])
  await call("lab_reproduce_experiment", { tolerance: 1e-9 }, { stdout: JSON.stringify(report) })
  assert.deepEqual(calls[4].args, ["reproduce", "latest", "--tolerance", "1e-9", "--json"])

  // Exit 1 with a report is a result (a failed or unreproduced experiment), not a transport error.
  const failed = await call("lab_create_experiment", {}, { code: 1, stdout: JSON.stringify({ ...report, status: "failed" }) })
  assert.equal(failed.result.isError, false)
  assert.equal(failed.result.structuredContent.status, "failed")

  // Exit 2 is a refusal: the SDK's message is relayed as a tool error.
  const refused = await call("lab_create_experiment", {}, { code: 2, stderr: "steps_min (9) is above steps_max (3).\n" })
  assert.equal(refused.result.isError, true)
  assert.deepEqual(JSON.parse(refused.result.content[0].text), {
    error: "lab_refused",
    message: "steps_min (9) is above steps_max (3).",
  })

  const crashed = await call("lab_list_experiments", {}, { code: 1, stderr: "Traceback ..." })
  assert.equal(JSON.parse(crashed.result.content[0].text).error, "lab_failed")
  const timedOut = await call("lab_create_experiment", {}, { code: null, timedOut: true })
  assert.equal(JSON.parse(timedOut.result.content[0].text).error, "lab_timed_out")
  // Output that is not the report it should be is an error, not something to pass along.
  const wrongShape = await call("lab_create_experiment", {}, { stdout: JSON.stringify({ unexpected: true }) })
  assert.equal(JSON.parse(wrongShape.result.content[0].text).error, "tool_failed")

  // With Lab on, a non-Lab name still reaches the read-only tools synchronously.
  const inspected = handleRequestWith(
    { jsonrpc: "2.0", id: 8, method: "tools/call", params: { name: "no_such_tool", arguments: {} } },
    { lab: true },
  )
  assert.ok(!(inspected instanceof Promise))
  assert.equal(inspected.result.isError, true)
}

// --- A long Lab call does not block the session ------------------------------
{
  const { serveStdio } = await import("../dist/mcp/transport.js")
  const { PassThrough } = await import("node:stream")
  const input = new PassThrough()
  const output = new PassThrough()
  const lines = []
  output.on("data", (chunk) => lines.push(...chunk.toString("utf8").split("\n").filter(Boolean)))
  let release
  const slow = () => new Promise((resolve) => (release = () => resolve({ code: 0, stdout: '{"experiments": []}', stderr: "" })))
  const done = serveStdio({ input, output, log: () => {}, lab: true, labRunner: slow })

  input.write(`${JSON.stringify({ jsonrpc: "2.0", id: 1, method: "tools/call", params: { name: "lab_list_experiments", arguments: {} } })}\n`)
  input.write(`${JSON.stringify({ jsonrpc: "2.0", id: 2, method: "ping" })}\n`)
  await new Promise((resolve) => setImmediate(resolve))
  assert.deepEqual(lines.map((line) => JSON.parse(line).id), [2], "ping must be answered while the Lab call is running")
  release()
  await new Promise((resolve) => setImmediate(resolve))
  assert.deepEqual(lines.map((line) => JSON.parse(line).id), [2, 1])
  input.end()
  await done
}

// --- An argument that is not understood stops the server ---------------------
{
  const typo = spawnSync(process.execPath, ["dist/mcp/bin.js", "--labs"], { encoding: "utf8", input: "" })
  assert.equal(typo.status, 2)
  assert.match(typo.stderr, /unknown argument --labs/)
  assert.equal(typo.stdout, "", "nothing but protocol frames may reach stdout")
}

console.log("MCP Lab: default server unchanged; --lab adds 6 declared tools; bridge arguments, refusals and deadlines covered.")
