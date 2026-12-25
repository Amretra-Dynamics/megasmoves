# Megas Moves Physical

Portable physical-engineering intelligence harness built by Amretra Dynamics for [Google's Physical-Engineering's Last Exam (PLE)](https://www.kaggle.com/competitions/physical-engineerings-last-exam) competition.

This repository (`/home/devone/Projects/megas-moves-physical`) is an independently executable competition entry (`submission.yaml`, `serve.py`, `megas/`, `matterpkg/`, `engineering/`) designed to reuse and extend Amretra Dynamics' existing **Megas Moves** and **MatterPkg** foundations while keeping proprietary **DevNetSim** and **Amretra OS** implementations outside the public submission repository.

## Architecture Overview

1. **Layer 1 — Megas Moves portable agent runtime (`megas/`)**
   - `megas/runtime/engine.py`: 14-step autonomous lifecycle state machine with deadline-aware budgeting, repair loop (resetting stale review verdicts before each round), and checkpoint cleanup.
   - `megas/planning/task_graph.py`: Dependency-aware DAG with SQLite persistence, cycle detection, protected historical nodes, and dynamic downstream invalidation on revised engineering evidence (adapted from `Amretra-Dynamics/megasmoves` `worker/megas/auto_task_graph.py`, `task_dependencies.py`, `work_planning.py`; drift-checked by `scripts/check_upstream_drift.py` against `UPSTREAM_LOCK.json`).
   - `megas/context/`: Workspace inventory, real binary/structured document extractors (`extractors.py` for `.pdf` via `pypdf`, `.docx` paragraphs+tables via `python-docx`, `.xlsx`/`.xlsm` formulas+values via `openpyxl`, `.csv`, `.json`, text/binary fallback), progressive budget-aware retrieval, 11 structured engineering indexes, conflict detection, secret redaction, command screening, and untrusted-data prompt-injection framing.
   - `megas/recovery/`: Exponential-backoff `RetryGate` (adapted from `worker/megas/auto_retry_gate.py`), atomic `ExecutionCheckpoint` with SHA-256 tamper detection, and `ProgressLoopDetector`.
   - `megas/models/provider.py`: OpenAI-compatible Chat Completions streaming client supporting all 12 approved `google-cloud/<id>` models (pinned `google-research/ple` commit `40357c967e22240509792623c54ffd4a61e044d3`), Claude `cache_control` breakpoints and parameter hygiene, Gemini 4/Helium thinking-level & `extra_content` thought-signature preservation, provider-hosted tool blocking, automatic 400 parameter adaptation/compaction, and token usage accounting.
   - `megas/execution/roles.py`: Shared-state reasoning roles (`project_analyst`, `chief_engineer`, `execution_specialist`, `verification_engineer`, `final_reviewer`) with `list_files`/`search_files`/`read_file` discovery and `matterpkg_list`/`matterpkg_resolve`/`matterpkg_run` execution.
2. **Layer 2 — Engineering intelligence (`engineering/`)**
   - `engineering/common/`: SI/US dimensional analysis (`Quantity`, 7-base-dimension vectors), provenance/evidence model, conservation checks, NPV LCC, and PLE constraint-objective score preview (`s = 0.4p + 0.6GO'`).
   - `engineering/mechanical/`: Heat transfer, LMTD, water/air loads, moist-air psychrometrics, pipe diameter for target velocity, Reynolds/Haaland/Darcy-Weisbach, pump power, NPSHa, flushing velocity/turbulence, cooling plant & tower water balances, 3D AABB clash/clearance, equipment comparison.
   - `engineering/electrical/`: AC power triangle, 1-phase/3-phase current, load schedules, AC impedance & DC two-wire voltage drop, ampacity derating & cable sizing, transformer/breaker ratings & secondary bolted fault approximation (missing fault current = `uncertain`), k-out-of-n redundancy, DER/PV voltage rise & hosting screening, BOM reconciliation.
   - `engineering/civil/`: Site coverage/impervious/FAR, average-end-area/prismoidal/grid cut-fill earthworks, slope, rational runoff, Manning's channel & normal depth solver, broad-crested weir/emergency spillway, Terzaghi bearing capacity, 1D clay consolidation settlement & retaining wall stability (missing soil/friction params = `uncertain`), Rankine shoring pressures, Proctor compaction acceptance, cost estimate audit.
   - `engineering/structural/`: ASCE 7 LRFD/ASD load combinations, flexible diaphragm shear/chord & collector forces, seismic base shear, steel roof deck checks, compact beam flexure/shear/deflection, AISC E3 buckling, bolted connection capacity, simplified ACI 318 footing one-way & punching shear (missing inputs = `uncertain`).
3. **Layer 3 — MatterPkg (`matterpkg/`)**
   - Reconciled with canonical `Amretra-Dynamics/MatterPkg` (Apache-2.0, commit `db16f23`; see [matterpkg/README.md](matterpkg/README.md)): schema 1 & 2 resolution, `verify_task_outcome`, `admit_placement`, `native_identity_digest` / `verify_native_identity`, and cross-language SHA-256 parity tests against both `src/lock.mjs` and `src/native.mjs`.
   - Engineering extension uses canonical base `schema: 2` + explicit `extension: "amretra.engineering/1-draft"` (`format: "matterpkg.engineering-extension/1-draft"`, lock schema `matterpkg.engineering-extension-lock/1-draft`) — **not** claiming an unmerged upstream schema 3. Bundles 14 offline capability packages with JSON Schema I/O validation and cycle detection.
4. **Layer 4 — Environment adapters (`megas/adapters/`)**
   - `ple/`: Official PLE serve protocol v1 WebSocket server (`ping_interval=None`, 16 MiB frames, max 8 concurrent requests, chunked `write_file`, Streamable HTTP MCP client with SSE/JSON/pagination, `cancel` grace handling).
   - `simulation.py`: Headless `SimulationAdapter` contract (wrapped around real `devnetsim.simulation.Cell` in the separate private regression repo).
   - `amretra_os.py`: Versioned `AmretraOSContract` (`1.0.0`) with **physical execution unconditionally disabled**.
   - `local_workspace.py`: Sandboxed local filesystem/shell adapter for automated tests and private regressions.
5. **Layer 5 — Independent verification (`megas/verification/`)**
   - Numerical, unit/dimensional, physical/conservation, requirements coverage, cross-discipline conflict, and artifact format checks (`.json`, `.yaml`, `.py`, `.csv`, `.xlsx`, `.docx` incl. tables, `.pdf` text & section checks, `.zip`, `.ifc`, `.dxf`, `.md`, `.txt`) plus isolated fresh-context review and repair loop.
   - Distinguishes `passed`, `failed`, `uncertain`, and `not_applicable`; unexecuted checks are never marked `passed`.

## Model Selection Note

`submission.yaml` provisionally declares `google-cloud/gemini-helium` from pinned `google-research/ple` (`40357c967e22240509792623c54ffd4a61e044d3`, 12 approved models). See [docs/model-list-reconciliation.md](docs/model-list-reconciliation.md) for the discrepancy against the older 8-model static page saved as `AGENTS.md`. Comparative live model evaluation has **not** yet been run (blocked on Docker, `HF_TOKEN`, and GCP Vertex billing authorization — see [docs/limitations-and-blockers.md](docs/limitations-and-blockers.md)).

## Setup, Tests & Maintenance

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt pytest pytest-asyncio
PYTHONPATH=. .venv/bin/pytest -v
.venv/bin/python scripts/check_upstream_drift.py
.venv/bin/python scripts/measure_resources.py
```

## Official PLE Validation & Evaluation Commands (requires Docker + HF_TOKEN + Vertex proxy)

`uv 0.11.23` and `harbor 0.20.0` are installed on the development host; Docker Engine still requires sudo installation.

```bash
uv run python -m kit validate /path/to/megas-moves-physical
uv run python -m kit check /path/to/megas-moves-physical --cancel-test
uv run python eval/run.py /path/to/megas-moves-physical --env-file local.env
uv run python -m kit artifacts /path/to/megas-moves-physical
```

## Docs & Records

- [docs/capability-reuse-matrix.md](docs/capability-reuse-matrix.md) — Verified capability reuse matrix (independent harnesses + reused software infrastructure)
- [docs/reuse-matrix.md](docs/reuse-matrix.md) — Upstream provenance index & drift strategy
- [docs/progress-ledger.md](docs/progress-ledger.md) — Exact commands, verification categories, outputs, and defects fixed
- [docs/limitations-and-blockers.md](docs/limitations-and-blockers.md) — Current host blockers, GCP billing matrix, and technical limitations
- [docs/model-list-reconciliation.md](docs/model-list-reconciliation.md) — 8-model `AGENTS.md` vs 12-model `google-research/ple`
- [matterpkg/README.md](matterpkg/README.md) — MatterPkg schema 2 base + `amretra.engineering/1-draft` reconciliation

## License & Provenance

Apache-2.0 (`LICENSE`). Megas Moves Digital and Megas Moves Physical maintain **independent harness architectures** while reusing compatible Digital software utilities verbatim (`megas/vendor/`) and via thin MCP tool bridging (`megas/adapters/digital_tools.py`, disabled inside PLE); exact digests are pinned in `UPSTREAM_LOCK.json` and mapped in [docs/capability-reuse-matrix.md](docs/capability-reuse-matrix.md). Reused MatterPkg ports (`Amretra-Dynamics/MatterPkg`, Apache-2.0) and `google-research/ple` references (Apache-2.0) are likewise documented. No private credentials, proprietary simulators, or benchmark task data are included.

**Engineering Disclaimer:** Outputs are engineering deliverables for evaluation and qualified professional review only. They do not constitute regulatory certification, professional engineering (PE) approval, or authorization to energize equipment or operate physical machinery.
