#!/usr/bin/env node
import { serveStdio } from "./transport.js";
/**
 * Entry point for `ketqat-mcp` (ketqat-sdk#163).
 *
 * Deliberately tiny. Everything testable lives in `transport.ts`, so this file
 * has nothing in it that a test would want to reach.
 *
 * `--lab` is the one option (ketqat-sdk#309): it adds the KetQat Lab tools,
 * which run the local `ketqat lab` CLI and save experiments under KETQAT_HOME.
 * Without it the server is the read-only one it has always been. An argument
 * that is not understood stops the server rather than being ignored, so a typo
 * cannot silently leave Lab mode off, or on.
 */
const flags = process.argv.slice(2);
const unknown = flags.filter((flag) => flag !== "--lab");
if (unknown.length > 0) {
    process.stderr.write(`ketqat-mcp: unknown argument ${unknown.join(" ")}. The only option is --lab.\n`);
    process.exit(2);
}
serveStdio({ lab: flags.includes("--lab") }).catch((error) => {
    // stderr, never stdout: stdout carries protocol frames and a stray line
    // corrupts the stream for the client.
    process.stderr.write(`ketqat-mcp failed: ${error.message}\n`);
    process.exitCode = 1;
});
//# sourceMappingURL=bin.js.map