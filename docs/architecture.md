# Architecture

See [README.md](../README.md) and [reuse-matrix.md](reuse-matrix.md) for the complete architecture and provenance mapping.

## Runtime Flow

```text
Evaluator WebSocket (v1, <=16 MiB, <=8 in-flight, ping_interval=None)
  |
  v
serve.py -> PLESessionAdapter (megas/adapters/ple/)
  |            +-- StreamableMCPClient (JSON/SSE, pagination, session ID)
  v
MegasPhysicalRuntime (megas/runtime/engine.py)
  +-- EngineeringContextStore (inventory, 11 indexes, conflicts, untrusted framing)
  +-- EngineeringTaskGraph (DAG, SQLite option, protected nodes, dynamic invalidation)
  +-- MatterPkg EngineeringResolver (14 offline packages, JSON Schema, SHA-256 locks)
  +-- ModelProvider (12 google-cloud/* models, streaming, RetryGate, compaction, no hosted tools)
  +-- ToolRegistry (bash, read/write/edit, MCP, MatterPkg, context, plan, verify)
  +-- VerificationReport (numerical, physical, requirements, cross-discipline, artifact + independent review)
  +-- ExecutionCheckpoint (atomic write + SHA-256 digest; deleted on exit for task-content compliance)
```

## Security & Compliance Boundaries

- Task container files are accessed solely over the authorized WebSocket protocol (`exec`, `read_file`, `write_file`, `http`), never from the harness filesystem.
- Project file text is wrapped in `<untrusted_project_evidence>` tags with injection detection and secret redaction.
- Provider-hosted tools (Google Search, URL context, web search/fetch, code execution, etc.) are rejected before API calls leave the harness.
- Temporary checkpoint files under `/tmp/megas-moves-physical/` are removed in `finally:` when a session ends.
- Physical actuation is disabled unconditionally (`PHYSICAL_EXECUTION_ENABLED = false`).
- DevNetSim headless bridge and private industrial regression scenarios live outside this repository.
