import { z } from "zod";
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
    code: number | null;
    stdout: string;
    stderr: string;
    /** Set when the process could not be started at all. */
    spawnError?: string;
    timedOut?: boolean;
}
/** Runs `ketqat lab <args>`. Injectable so tests need no Python. */
export type LabRunner = (args: string[], options?: {
    stdin?: string;
    timeoutMs?: number;
}) => Promise<LabRunResult>;
export interface LabSideEffects {
    /** What the tool writes, in words a person can check. Empty for a tool that only reads. */
    writes: string[];
    /** Never: Lab runs on this machine only. Present so the declaration is explicit. */
    network: false;
    /** Never: nothing is overwritten or deleted. */
    destructive: false;
    /** True when calling twice leaves the same state as calling once. */
    idempotent: boolean;
}
export interface McpLabToolDefinition {
    name: string;
    title: string;
    description: string;
    inputSchema: z.ZodType<unknown>;
    outputSchema: z.ZodType<unknown>;
    readOnly: boolean;
    sideEffects: LabSideEffects;
    handler: (input: unknown, run: LabRunner) => Promise<unknown>;
}
export interface McpLabToolError {
    error: string;
    message: string;
}
/**
 * How to start the Python CLI.
 *
 * `KETQAT_PYTHON` names an interpreter that has `ketqat[algorithms]` installed
 * (a virtual environment's `bin/python`); otherwise `ketqat` is taken from PATH.
 * Nothing is installed or downloaded on the user's behalf.
 */
export declare function labCommand(env?: Record<string, string | undefined>): {
    command: string;
    args: string[];
};
export declare const runLabCli: LabRunner;
/** Ask every running Lab process to stop and save. Called when the client goes away. */
export declare function stopActiveLabRuns(): void;
export declare const labCreateExperimentTool: McpLabToolDefinition;
export declare const labBranchExperimentTool: McpLabToolDefinition;
export declare const labGetExperimentTool: McpLabToolDefinition;
export declare const labListExperimentsTool: McpLabToolDefinition;
export declare const labExportExperimentTool: McpLabToolDefinition;
export declare const labReproduceExperimentTool: McpLabToolDefinition;
export declare const LAB_MCP_TOOLS: McpLabToolDefinition[];
/** Invoke a Lab tool by name with validated input and output. Returns undefined for a name that is not a Lab tool. */
export declare function callLabTool(name: string, input: unknown, run?: LabRunner): Promise<unknown | McpLabToolError> | undefined;
/** Tool listing for a host deciding what to expose, with the declared side effects. */
export declare function listLabTools(): Array<{
    name: string;
    title: string;
    description: string;
    readOnly: boolean;
    sideEffects: LabSideEffects;
}>;
//# sourceMappingURL=lab.d.ts.map