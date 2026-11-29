/**
 * Drive `ketqat-mcp` with the official MCP client over a real stdio pipe.
 *
 * stdin: {"lab": true|false, "calls": [{"name": ..., "arguments": {...}}, ...]}
 * stdout: {"tools": [{name, annotations}], "results": [{isError, structuredContent, text}]}
 *
 * The environment (KETQAT_HOME, KETQAT_PYTHON) is passed through to the server.
 * Used by python/tests/test_lab.py to compare what an MCP client receives with
 * what the CLI prints for the same parameters.
 */
import { dirname, resolve } from "node:path"
import { fileURLToPath } from "node:url"
import { Client } from "@modelcontextprotocol/sdk/client/index.js"
import { StdioClientTransport } from "@modelcontextprotocol/sdk/client/stdio.js"

let text = ""
process.stdin.setEncoding("utf8")
for await (const chunk of process.stdin) text += chunk
const request = JSON.parse(text)

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..", "..")
const client = new Client({ name: "ketqat-lab-parity-test", version: "1.0.0" })
await client.connect(
  new StdioClientTransport({
    command: process.execPath,
    args: [resolve(root, "dist/mcp/bin.js"), ...(request.lab ? ["--lab"] : [])],
    env: { ...process.env },
  }),
)

const listed = await client.listTools()
const results = []
for (const call of request.calls ?? []) {
  const outcome = await client.callTool({ name: call.name, arguments: call.arguments ?? {} }, undefined, {
    timeout: 600_000,
  })
  results.push({
    isError: outcome.isError ?? false,
    structuredContent: outcome.structuredContent ?? null,
    text: outcome.content?.[0]?.text ?? null,
  })
}
await client.close()

process.stdout.write(
  JSON.stringify({
    tools: listed.tools.map((tool) => ({ name: tool.name, annotations: tool.annotations ?? null })),
    results,
  }),
)
