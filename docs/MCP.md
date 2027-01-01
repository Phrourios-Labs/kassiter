# MCP endpoint

Kassiter serves a local read-only MCP endpoint at:

```
http://127.0.0.1:8768/mcp
```

Add it to Claude Code:

```sh
claude mcp add --transport http kassiter http://127.0.0.1:8768/mcp
```

The endpoint speaks stateless JSON-RPC 2.0 over Streamable HTTP (`POST /mcp`). It supports `initialize`, `ping`, `tools/list`, `tools/call` and notifications (HTTP 202 with an empty body). There are no sessions.

## Tools

| Tool | Arguments | Returns |
|---|---|---|
| `list_boards` | none | Board names, template ids, logic voltage, supplies and pins with use |
| `list_parts` | none | Supported part kinds with pins, fields, choices and draft defaults |
| `list_modules` | none | Bench module catalog: id, name, category, interface, supply and logic limits, pins with positions and use, size, source and notes |
| `list_projects` | none | Saved projects: id, name, mode, revision and updated_at |
| `read_project` | `project_id` | The saved project document |
| `check_circuit` | `project_id` | Solver status, warnings, nets (id, label, kind), supply, part readings, module readings and probes |
| `build_steps` | `project_id` | The guided build steps JSON |
| `bom_csv` | `project_id` | The BOM CSV text |

## Limits

- Read-only. No tool edits, saves or deletes a project, and there are no mutation routes.
- Local only. The endpoint uses the same loopback and tailnet binding and security headers as the rest of the API.
- No account or token. The endpoint has the same trust as the Kassiter API.
- Saved projects only. Tools read `project.json` through the project store; unsaved browser edits are not visible.
- Tool failures (missing project, bad arguments) return `isError: true` with a plain text message. Unknown tools return JSON-RPC error `-32602`, unknown methods `-32601`, invalid JSON `-32700` and a bad request object `-32600`.
