import { spawn } from "node:child_process"
import { z } from "zod"

/**
 * MCP tools for KetQat Lab: local comparisons that are saved and continued
 * (ketqat-sdk#309).
 *
 * A third module, beside `index.ts` (read-only, pure) and `execution.ts`
 * (queues remote jobs), because Lab tools are a third kind of thing: they run a
 * computation on this machine and **write files under `KETQAT_HOME`**. They are
 * not in `MCP_TOOLS`, so the default `ketqat-mcp` server lists and serves
 * exactly the read-only tools it always has. They are served only when the
 * server is started with `--lab`.
 *
 * Nothing is computed in this file. Every tool runs the Python package's
 * `ketqat lab ... --json` and returns what it printed, so a request from an
 * agent and the same command typed in a terminal are one implementation, and
 * the re-run line a result carries is the code path that produced it.
 *
 * Each tool states what it writes (`sideEffects`), and the manifest turns that
 * into MCP annotations: `readOnlyHint` is false for anything that creates an
 * experiment or files, `destructiveHint` is false throughout (records are
 * created, never replaced or deleted), and `openWorldHint` is false (no
 * network, no account, no hardware).
 *
 * Interpreting the user's sentence is the calling agent's job. These tools take
 * checked, structured parameters; the Python side checks them again and is the
 * authority on limits.
 */

export interface LabRunResult {
  /** Process exit status; null when it was killed. */
  code: number | null
  stdout: string
  stderr: string
  /** Set when the process could not be started at all. */
  spawnError?: string
  timedOut?: boolean
}

/** Runs `ketqat lab <args>`. Injectable so tests need no Python. */
export type LabRunner = (args: string[], options?: { stdin?: string; timeoutMs?: number }) => Promise<LabRunResult>

export interface LabSideEffects {
  /** What the tool writes, in words a person can check. Empty for a tool that only reads. */
  writes: string[]
  /** Never: Lab runs on this machine only. Present so the declaration is explicit. */
  network: false
  /** Never: nothing is overwritten or deleted. */
  destructive: false
  /** True when calling twice leaves the same state as calling once. */
  idempotent: boolean
}

export interface McpLabToolDefinition {
  name: string
  title: string
  description: string
  inputSchema: z.ZodType<unknown>
  outputSchema: z.ZodType<unknown>
  readOnly: boolean
  sideEffects: LabSideEffects
  handler: (input: unknown, run: LabRunner) => Promise<unknown>
}

export interface McpLabToolError {
  error: string
  message: string
}

/**
 * How to start the Python CLI.
 *
 * `KETQAT_PYTHON` names an interpreter that has `ketqat[algorithms]` installed
 * (a virtual environment's `bin/python`); otherwise `ketqat` is taken from PATH.
 * Nothing is installed or downloaded on the user's behalf.
 */
export function labCommand(env: Record<string, string | undefined> = process.env): { command: string; args: string[] } {
  const python = env.KETQAT_PYTHON?.trim()
  if (python) return { command: python, args: ["-m", "ketqat_runner.cli", "lab"] }
  return { command: "ketqat", args: ["lab"] }
}

const KILL_GRACE_MS = 10_000

export const runLabCli: LabRunner = (args, options = {}) =>
  new Promise((resolve) => {
    const { command, args: prefix } = labCommand()
    let child
    try {
      child = spawn(command, [...prefix, ...args], { stdio: ["pipe", "pipe", "pipe"] })
    } catch (error) {
      resolve({ code: null, stdout: "", stderr: "", spawnError: (error as Error).message })
      return
    }
    let stdout = ""
    let stderr = ""
    let timedOut = false
    let settled = false
    const timers: Array<ReturnType<typeof setTimeout>> = []
    const finish = (result: LabRunResult) => {
      if (settled) return
      settled = true
      timers.forEach(clearTimeout)
      activeChildren.delete(child)
      resolve(result)
    }
    activeChildren.add(child)
    if (options.timeoutMs !== undefined) {
      timers.push(
        setTimeout(() => {
          timedOut = true
          // SIGTERM first: the CLI turns it into a clean stop and saves what it measured.
          child.kill("SIGTERM")
          timers.push(setTimeout(() => child.kill("SIGKILL"), KILL_GRACE_MS))
        }, options.timeoutMs),
      )
    }
    child.stdout.setEncoding("utf8")
    child.stderr.setEncoding("utf8")
    child.stdout.on("data", (chunk: string) => (stdout += chunk))
    child.stderr.on("data", (chunk: string) => (stderr += chunk))
    child.on("error", (error: Error) => finish({ code: null, stdout, stderr, spawnError: error.message }))
    child.on("close", (code: number | null) => finish({ code, stdout, stderr, timedOut }))
    child.stdin.on("error", () => {})
    child.stdin.end(options.stdin ?? "")
  })

const activeChildren = new Set<{ kill(signal?: NodeJS.Signals): boolean }>()

/** Ask every running Lab process to stop and save. Called when the client goes away. */
export function stopActiveLabRuns(): void {
  for (const child of activeChildren) child.kill("SIGTERM")
}

const ExperimentId = z
  .string()
  .regex(/^(latest|lab-[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8})$/, "an experiment ID such as lab-20261129T120000Z-1a2b3c4d, or latest")
  .default("latest")
  .describe("An experiment ID from an earlier result, or `latest` for the most recent experiment.")

/** The parameters of a Trotter order comparison. Every field is optional; the SDK's defaults fill the rest. */
const TrotterFields = {
  goal: z
    .string()
    .max(2000)
    .optional()
    .describe("The user's request in their own words. Stored with the experiment; not interpreted."),
  qubits: z.number().int().min(1).max(10).optional().describe("Chain length. Default 4."),
  coupling: z.number().min(-100).max(100).optional().describe("J in H = -J sum ZZ - h sum X. Default 1."),
  field: z.number().min(-100).max(100).optional().describe("h, the transverse field. Default 1."),
  time: z.number().min(0).max(100).optional().describe("Evolution time t. Default 1."),
  periodic: z.boolean().optional().describe("Close the chain into a ring. Default false (open boundary)."),
  orders: z
    .array(z.union([z.literal(1), z.literal(2)]))
    .min(1)
    .max(2)
    .optional()
    .describe("Product-formula orders to compare. Default [1, 2]."),
  steps_min: z.number().int().min(1).max(10_000).optional().describe("Smallest step count. Default 1."),
  steps_max: z.number().int().min(1).max(10_000).optional().describe("Largest step count. Default 32."),
  max_error: z
    .number()
    .gt(0)
    .max(1)
    .optional()
    .describe("Largest acceptable infidelity 1 - |<exact|trotter>|^2, as a fraction: 1% is 0.01, 0.1% is 0.001. Default 0.01."),
  merge_adjacent_layers: z
    .boolean()
    .optional()
    .describe("Count adjacent layers of the same gate as one layer (default true). False counts every layer as written."),
  time_budget_seconds: z
    .number()
    .gt(0)
    .max(3600)
    .optional()
    .describe("Wall-clock budget for the whole experiment. Default 300. 'Within 5 minutes' is 300."),
}

// Strict: a parameter this tool does not know is refused, never dropped silently.
const CreateInput = z.strictObject({
  kind: z.literal("trotter-order-comparison").default("trotter-order-comparison"),
  ...TrotterFields,
})

const BranchInput = z.strictObject({
  experiment_id: ExperimentId,
  changes: z
    .strictObject(TrotterFields)
    .describe("Only the fields that differ from the parent, e.g. {\"max_error\": 0.001}. Everything else is inherited."),
})

const GetInput = z.strictObject({
  experiment_id: ExperimentId,
  include_candidates: z
    .boolean()
    .default(false)
    .describe("Return the stored record with every candidate row instead of the report."),
})

const ExportInput = z.strictObject({
  experiment_id: ExperimentId,
  output_directory: z
    .string()
    .min(1)
    .optional()
    .describe("Directory to write into. Defaults to the experiment's own exports/ directory under KETQAT_HOME."),
})

const ReproduceInput = z.strictObject({
  experiment_id: ExperimentId,
  tolerance: z.number().min(0).optional().describe("Absolute infidelity tolerance. Default 1e-9."),
})

/** The report is defined by the Python package; here it is checked only for the fields every caller relies on. */
const ReportOutput = z.looseObject({
  experimentId: z.string(),
  status: z.string(),
})

const REPORT_GUIDE =
  "The result is a structured report. Lead with `headline` (order, steps, measured infidelity, gate counts); " +
  "then `reason`, `runner_up` and `closest_cheaper_rejected` for why this and not the next candidate; then " +
  "`examined` for how many candidates were measured. State optimality only as `examined.claim` does: among the " +
  "completed candidates. `status` is complete, partial (stopped early; see `stopReason`) or failed, and `outcome` " +
  "is selected, no_eligible_candidate or not_evaluated. `artifacts` holds paths to the figure (SVG), table and " +
  "candidate JSON; `rerun` holds a command and a Python snippet. The gate count is a logical count " +
  "(`definitions.cost`): no hardware routing, native-gate decomposition or noise."

function parseReport(result: LabRunResult, what: string): unknown | McpLabToolError {
  if (result.spawnError !== undefined) {
    return {
      error: "lab_runtime_missing",
      message:
        `Could not start the KetQat Python CLI (${result.spawnError}). Lab tools run \`ketqat lab\` from the ` +
        'Python package: install it with `pip install "ketqat[algorithms]"` and either put `ketqat` on PATH or ' +
        "set KETQAT_PYTHON to that environment's python.",
    }
  }
  const text = result.stdout.trim()
  if (text.length > 0) {
    try {
      const parsed: unknown = JSON.parse(text)
      if (result.timedOut && typeof parsed === "object" && parsed !== null) {
        return { ...parsed, bridge_note: "The run was stopped at the bridge deadline; the record holds what finished." }
      }
      return parsed
    } catch {
      // fall through to the error below
    }
  }
  const detail = result.stderr.trim() || text || `exit status ${result.code}`
  if (result.timedOut) {
    return {
      error: "lab_timed_out",
      message: `${what} was stopped at its deadline before reporting. Use lab_get_experiment with \`latest\` to see what it saved. ${detail}`,
    }
  }
  return { error: result.code === 2 ? "lab_refused" : "lab_failed", message: detail }
}

const DEADLINE_GRACE_MS = 60_000
const MAX_BUDGET_MS = 3_600_000

export const labCreateExperimentTool: McpLabToolDefinition = {
  name: "lab_create_experiment",
  title: "Run a local comparison and recommend a setting",
  description:
    "Run a new KetQat Lab experiment on this machine: measure first- and second-order Trotter formulas for a " +
    "transverse-field Ising chain over a range of step counts against the exact state, then select the candidate " +
    "with the fewest logical gates among those with infidelity <= max_error. All candidates run under identical " +
    "conditions. Local numerical simulation only: no account, no network, no quantum hardware. " +
    "Writes an experiment record, exports and one run record per candidate under KETQAT_HOME. " +
    REPORT_GUIDE,
  inputSchema: CreateInput,
  outputSchema: ReportOutput,
  readOnly: false,
  sideEffects: {
    writes: [
      "$KETQAT_HOME/lab/experiments/<experiment-id>/experiment.json and exports/",
      "$KETQAT_HOME/runs/<run-id>/record.json, one per measured candidate",
    ],
    network: false,
    destructive: false,
    idempotent: false,
  },
  handler: async (raw, run) => {
    const input = CreateInput.parse(raw)
    const spec = Object.fromEntries(Object.entries(input).filter(([, value]) => value !== undefined))
    const budgetMs = (input.time_budget_seconds ?? 300) * 1000
    return parseReport(
      await run(["create", "--spec", "-", "--json"], {
        stdin: JSON.stringify(spec),
        timeoutMs: budgetMs + DEADLINE_GRACE_MS,
      }),
      "The experiment",
    )
  },
}

export const labBranchExperimentTool: McpLabToolDefinition = {
  name: "lab_branch_experiment",
  title: "Continue from a saved experiment with changed conditions",
  description:
    "Create a follow-up experiment from a saved one, changing only the fields in `changes`. Use this for a " +
    "follow-up such as 'same model, but within 0.1%': experiment_id `latest` and changes {\"max_error\": 0.001}; " +
    "the user does not need to repeat the earlier parameters. The parent is never modified. Measurements are " +
    "reused when the physics, definitions and implementation versions are unchanged (a new limit alone runs " +
    "nothing again); otherwise every candidate is measured again. The result includes `comparison_with_parent` " +
    "and `comparison_with_parent_markdown`: the previous and new limits and recommendations side by side, and " +
    "their difference. Writes a new experiment record and exports under KETQAT_HOME. " +
    REPORT_GUIDE,
  inputSchema: BranchInput,
  outputSchema: ReportOutput,
  readOnly: false,
  sideEffects: {
    writes: [
      "$KETQAT_HOME/lab/experiments/<new-experiment-id>/experiment.json and exports/",
      "$KETQAT_HOME/runs/<run-id>/record.json for each candidate that had to be measured",
    ],
    network: false,
    destructive: false,
    idempotent: false,
  },
  handler: async (raw, run) => {
    const input = BranchInput.parse(raw)
    const changes = Object.fromEntries(Object.entries(input.changes).filter(([, value]) => value !== undefined))
    const budgetMs = input.changes.time_budget_seconds !== undefined ? input.changes.time_budget_seconds * 1000 : MAX_BUDGET_MS
    return parseReport(
      await run(["branch", input.experiment_id, "--changes", "-", "--json"], {
        stdin: JSON.stringify(changes),
        timeoutMs: budgetMs + DEADLINE_GRACE_MS,
      }),
      "The follow-up experiment",
    )
  },
}

export const labGetExperimentTool: McpLabToolDefinition = {
  name: "lab_get_experiment",
  title: "Open a saved experiment",
  description:
    "Read a saved Lab experiment by ID, or the most recent one with `latest`. Returns the same report the " +
    "experiment produced when it ran, or with include_candidates the stored record with every candidate row. " +
    "An experiment whose process was interrupted is reported with status `interrupted`; its completed " +
    "candidates are still listed. Reads only. " +
    REPORT_GUIDE,
  inputSchema: GetInput,
  outputSchema: ReportOutput,
  readOnly: true,
  sideEffects: { writes: [], network: false, destructive: false, idempotent: true },
  handler: async (raw, run) => {
    const input = GetInput.parse(raw)
    return parseReport(
      await run(["show", input.experiment_id, input.include_candidates ? "--full" : "--json"], { timeoutMs: 60_000 }),
      "Reading the experiment",
    )
  },
}

export const labListExperimentsTool: McpLabToolDefinition = {
  name: "lab_list_experiments",
  title: "List saved experiments",
  description:
    "List saved Lab experiments, newest first: ID, status, limit, recommendation, parent. Use it to find the " +
    "experiment a follow-up question refers to. Reads only.",
  inputSchema: z.strictObject({}),
  outputSchema: z.looseObject({ experiments: z.array(z.looseObject({ experimentId: z.string() })) }),
  readOnly: true,
  sideEffects: { writes: [], network: false, destructive: false, idempotent: true },
  handler: async (_input, run) => parseReport(await run(["list", "--json"], { timeoutMs: 60_000 }), "Listing experiments"),
}

export const labExportExperimentTool: McpLabToolDefinition = {
  name: "lab_export_experiment",
  title: "Write an experiment's table, figure and re-run scripts",
  description:
    "Write the exports of a saved experiment: the record, the candidate list as JSON, a readable comparison " +
    "table (Markdown), a figure of infidelity against logical gate count (SVG; both orders, the limit and the " +
    "selected candidate marked), re-run scripts and the selected circuit as OpenQASM 3. Every file is generated " +
    "from the one stored record. Writes into output_directory, or the experiment's exports/ directory.",
  inputSchema: ExportInput,
  outputSchema: z.looseObject({ experimentId: z.string(), artifacts: z.record(z.string(), z.string()) }),
  readOnly: false,
  sideEffects: {
    writes: ["the export files, in output_directory or $KETQAT_HOME/lab/experiments/<experiment-id>/exports/"],
    network: false,
    destructive: false,
    idempotent: true,
  },
  handler: async (raw, run) => {
    const input = ExportInput.parse(raw)
    return parseReport(
      await run(
        ["export", input.experiment_id, ...(input.output_directory ? ["--output", input.output_directory] : []), "--json"],
        { timeoutMs: 60_000 },
      ),
      "The export",
    )
  },
}

export const labReproduceExperimentTool: McpLabToolDefinition = {
  name: "lab_reproduce_experiment",
  title: "Run a saved experiment again and compare",
  description:
    "Run a saved experiment's specification again as a new experiment and compare it with the saved " +
    "measurements candidate by candidate: gate counts must be equal, infidelities within the tolerance, and the " +
    "recommendation the same. The verdict is in `reproduction.reproduced`. Writes a new experiment record, " +
    "exports and run records under KETQAT_HOME.",
  inputSchema: ReproduceInput,
  outputSchema: ReportOutput,
  readOnly: false,
  sideEffects: {
    writes: [
      "$KETQAT_HOME/lab/experiments/<new-experiment-id>/experiment.json and exports/",
      "$KETQAT_HOME/runs/<run-id>/record.json, one per measured candidate",
    ],
    network: false,
    destructive: false,
    idempotent: false,
  },
  handler: async (raw, run) => {
    const input = ReproduceInput.parse(raw)
    return parseReport(
      await run(
        [
          "reproduce",
          input.experiment_id,
          ...(input.tolerance !== undefined ? ["--tolerance", String(input.tolerance)] : []),
          "--json",
        ],
        { timeoutMs: MAX_BUDGET_MS + DEADLINE_GRACE_MS },
      ),
      "The reproduction",
    )
  },
}

export const LAB_MCP_TOOLS: McpLabToolDefinition[] = [
  labCreateExperimentTool,
  labBranchExperimentTool,
  labGetExperimentTool,
  labListExperimentsTool,
  labExportExperimentTool,
  labReproduceExperimentTool,
]

function isLabToolError(value: unknown): value is McpLabToolError {
  return typeof value === "object" && value !== null && "error" in value && "message" in value
}

/** Invoke a Lab tool by name with validated input and output. Returns undefined for a name that is not a Lab tool. */
export function callLabTool(
  name: string,
  input: unknown,
  run: LabRunner = runLabCli,
): Promise<unknown | McpLabToolError> | undefined {
  const tool = LAB_MCP_TOOLS.find((candidate) => candidate.name === name)
  if (!tool) return undefined
  let parsed: unknown
  try {
    parsed = tool.inputSchema.parse(input)
  } catch (error) {
    if (error instanceof z.ZodError) {
      return Promise.resolve({
        error: "invalid_input",
        message: error.issues.map((issue) => `${issue.path.join(".") || "input"}: ${issue.message}`).join("; "),
      })
    }
    return Promise.resolve({ error: "invalid_input", message: (error as Error).message })
  }
  return tool.handler(parsed, run).then(
    (output) => {
      if (isLabToolError(output)) return output
      const checked = tool.outputSchema.safeParse(output)
      return checked.success
        ? checked.data
        : { error: "tool_failed", message: `${name} returned an unexpected shape: ${checked.error.issues[0]?.message}` }
    },
    (error: unknown) => ({ error: "tool_failed", message: (error as Error).message }),
  )
}

/** Tool listing for a host deciding what to expose, with the declared side effects. */
export function listLabTools(): Array<{
  name: string
  title: string
  description: string
  readOnly: boolean
  sideEffects: LabSideEffects
}> {
  return LAB_MCP_TOOLS.map((tool) => ({
    name: tool.name,
    title: tool.title,
    description: tool.description,
    readOnly: tool.readOnly,
    sideEffects: tool.sideEffects,
  }))
}
