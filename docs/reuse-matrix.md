# Source-Grounded Reuse Matrix & Upstream Maintenance Strategy

> **Architectural Clarification (2026-12-24):** Megas Moves Digital and Megas Moves Physical maintain **independent harness architectures** (no forced shared core runtime). Reusable software infrastructure from Digital is reused verbatim (`megas/vendor/`) or via thin tool bridging (`megas/adapters/digital_tools.py`, disabled in PLE). See the full capability-level audit in **[docs/capability-reuse-matrix.md](capability-reuse-matrix.md)**.

Updated on 2026-12-24 against the local development machine and GitHub repositories.
Upstream file hashes are pinned in [UPSTREAM_LOCK.json](../UPSTREAM_LOCK.json) and verified via `scripts/check_upstream_drift.py`.

## Reuse Matrix

| Component | Repository & Path | Upstream Commit / State | Status | Reused / Integrated Into | Gaps / Notes |
|---|---|---|---|---|---|
| Actions & Tasks store | `Amretra-Dynamics/megasmoves` `/home/devone/Projects/megasmoves/worker/megas/agent_tasks.py`, `actions.py` | `a4c229a5` (dirty unrelated files preserved) | Implemented (existing tests: 46/48 pass; 2 pre-existing fails in `test_development_continuity.py` asserting `'queued'` vs `'open'`) | Atomic temp-write + continuity concepts adapted in `megas/recovery/checkpoint.py` | Coupled to Windows/desktop operator home & Chitraagni scopes |
| Goal DAG & revision | `Amretra-Dynamics/megasmoves` `worker/megas/auto_task_graph.py`, `task_dependencies.py`, `work_planning.py` | `a4c229a5` | Implemented & tested | Adapted & extended in `megas/planning/task_graph.py` | Extended with engineering disciplines & downstream invalidation |
| Recovery circuit breaker | `Amretra-Dynamics/megasmoves` `worker/megas/auto_retry_gate.py` | `a4c229a5` | Implemented & tested | Generalized in `megas/recovery/retry_gate.py` | Original limited to 3 auth failure categories |
| Continuity & checkpoint | `Amretra-Dynamics/megasmoves` `worker/megas/development_continuity.py` | `a4c229a5` | Partially tested (2 existing test mismatches noted) | Checkpoint digest & non-replay design adapted in `megas/recovery/checkpoint.py` | Original binds to local Git repo roots via `megas.devtool` |
| Context fabric & policy | `Amretra-Dynamics/megasmoves` `worker/megas/auto_context_fabric.py`, `policy.py` | `a4c229a5` | Implemented & tested | Adapted in `megas/context/fabric.py`, `megas/context/policy.py` | Extended with `.pdf`/`.docx`/`.xlsx` extractors, 11 indexes & conflict detector |
| Model provider layer | `Amretra-Dynamics/megasmoves` `worker/megas/ai_provider_connections.py` | `a4c229a5` | Implemented (local/OpenAI/ChatGPT only) | Replaced cleanly for PLE in `megas/models/provider.py` | Supports all 12 approved `google-cloud/*` models, Claude cache breakpoints, Gemini thought signatures, hosted-tool blocking |
| Megas MCP server | `Amretra-Dynamics/megasmoves` `worker/megas/service.py`, `agent_messaging.py` | `a4c229a5` | Implemented (desktop operator) | Not embedded directly; PLE uses evaluator-authorized WebSocket + MCP client (`megas/adapters/ple/mcp.py`) | Host-coupled; excluded from isolated PLE serve bundle |
| MatterPkg reference resolver | `Amretra-Dynamics/MatterPkg` `/home/devone/Documents/Kiroween/MatterPkg/src/{matterpkg,lock,admission,native}.mjs` | `db16f23` (97/98 npm tests pass, 1 skipped) | Implemented & tested (Apache-2.0) | Ported to Python in `matterpkg/runtime/compat.py`, `matterpkg/resolver/resolver.py`; **cross-language parity verified against `lock.mjs` and `native.mjs`** | Engineering extension reconciled as `schema: 2` + `extension: "amretra.engineering/1-draft"` (see `matterpkg/README.md`) |
| DevNetSim source repository | `/home/devone/Documents/ChatGPT/devnetsim` (`devnetsim/simulation.py`, `connections.py`; also frozen GUI binary `0.1.0` at `/home/devone/.local/share/devnetsim`) | Uncommitted local git repo (`master` has no commits yet); `unittest` 4/4 OK | Pure-stdlib kinematic simulation (`Cell`, `Observation`, `DEVICES`, `H_ROUTE`, `R_ROUTE`) | Contract only in `megas/adapters/simulation.py`; **real `Cell` wrapped read-only** in private repo `/home/devone/Projects/megas-physical-private-regressions/devnetsim_bridge/real_cell_adapter.py` | Zero Qt dependency in `simulation.py`; kept outside public PLE submission repo |
| Chitraagni docs | `/home/devone/Projects/chitraagni/breakpoint-v1/docs/chitraagni-thehumanoidtech-boundary.md` | `breakpoint-v1` | Spec/boundary documented | Respected boundary (simulation separate from visualization/control intelligence) | Not synced automatically without owner authorization |
| Other Amretra repos | `abhinavmusrif/patchproof-sandbox`, `industrial-edge-controller`, `HTS`, `Kinetic-OS`, `Embodied-AI-Simulator`, `workIOT`; `Amretra-Dynamics/sim2real` (private, empty) | GitHub inspected read-only | Inventoried | Not copied into public submission repo | Separate scopes / private repos |
| Official PLE kit | `google-research/ple` | `40357c967e22240509792623c54ffd4a61e044d3` | Cloned & audited | `AGENTS.md`, `kit/protocol.py` validator tested against `serve.py`, `kit validate` + `crlf_scripts` + `key_lines` passed | Docker-backed stages blocked on host (see blockers) |

## Upstream Integration & Drift Strategy

Because the PLE evaluation container requires a self-contained, offline, ≤ 1 GiB Python repository with zero external host dependencies, `megas-moves-physical` vendors portable Python adaptations rather than importing desktop-coupled monorepo code at runtime. To prevent silent fork drift:

1. `UPSTREAM_LOCK.json` pins exact upstream commit SHAs and SHA-256 digests of every adapted source file across `megasmoves`, `MatterPkg`, and `google-research/ple`.
2. `scripts/check_upstream_drift.py` checks every pinned source hash against local upstream checkouts (exiting non-zero on drift) and is enforced in `tests/unit/test_phase3_upgrades.py`.
3. Upstream `Amretra-Dynamics/megasmoves` and `Amretra-Dynamics/MatterPkg` remain untouched; any future shared improvement can be promoted upstream via dedicated PRs and re-pinned in `UPSTREAM_LOCK.json`.
