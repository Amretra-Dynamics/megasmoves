# Amretra Engineering, Simulation & Autonomous Systems — Master Development Ledger

Updated: 2026-12-27 (morning pass)
Public PLE Harness Repo: `/home/devone/Projects/megas-moves-physical` (remote public submission branch: `Amretra-Dynamics/megasmoves:ple-submission`; `main` untouched at `90a699c3fec9eb38c5bcb1d5c973d7642c4e7df2`)
Private Regressions & Kaggle Kit: `/home/devone/Projects/megas-physical-private-regressions`
Amretra Simulation (local source): `/home/devone/Documents/ChatGPT/devnetsim` (`amretra_sim/` v`0.2.0` + `devnetsim/` PySide6 UI `0.1.0`, local git `master` with no commits yet)
Official PLE Kit Audit Clone: `/home/devone/.gemini/antigravity/scratch/ple-audit/ple` (`40357c967e22240509792623c54ffd4a61e044d3`, confirmed HEAD via `ls-remote` 2026-12-26)
Read-Only Upstream References: `megasmoves` (`a4c229a534025d31bcbad00fdab0e377a103ff93`), `MatterPkg` (`db16f23`), `abhinavmusrif/modernguru` (inspected read-only)

## Host Resources (Rechecked 2026-12-27 07:13 IST)

- **Disk**: `/` (`/dev/root`, `678G` total): **`590G` used / `88G` free (`88%`)** — storage blocker resolved (includes `338M` downloaded PLE `checks` tasks).
- **CPU / RAM / Swap**: `8` CPUs; `30Gi` RAM (`26Gi` used / **`4.3Gi` available**); swap `4.0Gi` / `4.0Gi` full. Keep PLE evaluation concurrency at `--trials 1` to avoid OOM.
- **Docker**: `29.1.3` (`overlayfs`), `1.52GB` images (`510.1MB` reclaimable), `0` active containers.
- **Hugging Face & Kaggle CLI**: `HF_TOKEN` (`ple-dev-readonly`, saved encrypted in Megas Credentials & `0o600` locally) verified; **12/12 pure `checks` dev tasks downloaded** (`a10b6d1b56534e2b029615b9df903e13d0a20ad7`, `338M`, `814` files). `kaggle` CLI `2.2.5` authenticated as `build4mbottom` (`ACCESS_TOKEN`, `0o600`; recommend rotating both tokens after downloads finish since browser observe output showed them once).

---

## 1. Product Boundaries (Preserved)

| Product | Responsibility | Location & Boundary | Hardware Execution |
|---|---|---|---|
| **Megas Moves Digital** | Software interactions, apps, browsers, terminals, planning, document/web automation | Upstream `Amretra-Dynamics/megasmoves` (`main` untouched); compatible utilities vendored into `megas/vendor/` | N/A |
| **Megas Moves Physical** | Independent physical execution harness: observations, sensor sync, capability discovery, action FSM, equipment constraints, safety gates, fault detection, recovery, outcome verification, hash-chained replay, PLE protocol | `/home/devone/Projects/megas-moves-physical` (`Amretra-Dynamics/megasmoves:ple-submission`) | **DISABLED** (`PHYSICAL_EXECUTION_ENABLED = False`) |
| **MatterPkg** | Versioned reusable capability packages (`schema: 2` base + `amretra.engineering/1-draft` extension) | 14 bundled offline packages in `matterpkg/packages/` (no redundant wrappers added) | N/A |
| **Amretra Simulation** (formerly DevNetSim) | General-purpose physics, electrical, semiconductor-edu, digital/RTL, chip-layout-edu, electromechanical, MCU, thermal, rigid-contact & robotics simulation (`amretra_sim/` + `devnetsim/` PySide6 UI with new **Engineering lab** page) | Private local repo `/home/devone/Documents/ChatGPT/devnetsim` (excluded from public PLE branch) | **DISABLED** |
| **ModernGuru** | Educational web/mobile engineering labs consuming shared `amretra_sim` solvers (zero paid AI required) | Remote private `abhinavmusrif/modernguru` (audited read-only; no local solver existed yet) | N/A |
| **Amretra OS** | Future robotic operating system | Contract manifest only (`megas/adapters/amretra_os.py`, `amretra.os-contract/1.1`, 9 surfaces) | **DISABLED** (`hardware_execution_enabled: False`) |

---

## 2. Six-Category Evaluation Taxonomy (Strict Separation)

| Category | Current Status | Ground-Truth Evidence |
|---|---|---|
| **1. Deterministic correctness** | **Verified** | `megas-moves-physical`: `46 passed`; `amretra_sim` + `devnetsim` (incl. headless Qt UI): `11/11 OK in 0.562s`; analytical checks in Regression 6 (`dc_mna`, RC/RL/AC, Bode, MOSFET, CMOS, RTL, ALU, motor, thermal 1-node & 2-node) |
| **2. Agent-assisted execution** | **Tested (dev only)** | Edits, tests, audits, and UI screenshot verification executed by Antigravity — NOT counted as model-independent harness autonomy |
| **3. Model-driven harness execution** | **Blocked** | `0` live LLM PLE task runs completed (`artifacts/` missing). Docker `kit check` `model` stage used a **local HTTP stub proxy**, NOT genuine inference |
| **4. Learned physical policy performance** | **Tested (toy CPU gridworld)** | Tabular Q-learning (`350` eps, `31` states, checkpoint resume `150 -> 350`) matched BFS-optimal `10` steps (`0` collisions) on train map; neural DQN notebook generated & AST-validated, NOT yet run on Kaggle T4×2 |
| **5. Generalization** | **Honest negative (tabular RL)** | Held-out unseen obstacle map (`BFS optimal = 10`): tabular Q-learning failed zero-shot (`reached_goal: false`, `40` steps, `35` blocked collisions) |
| **6. Safety & recovery** | **Verified (simulated)** | Fail-closed `SafetyGuard` + latching e-stop, `EquipmentEnvelope`, `OperationRecoveryManager`, independent frame/clock/freshness outcome verification, SHA-256 hash-chained `TraceRecorder`/`replay_trace`, `PHYSICAL_EXECUTION_ENABLED = False` |

---

## 3. Verified Execution Evidence (2026-12-26)

### A. Megas Moves Physical (`/home/devone/Projects/megas-moves-physical`)

- **2026-12-27 general-purpose harness upgrades** (grounded in real PLE workspace inspection, zero task-specific hardcoding):
  - `megas/context/fabric.py`: added `doc_status` (`unclassified | governing | superseded | other_asset`), `superseded_by`, `asset_scope`, `mark_document_status()`, and `governing_documents()`. Fixed context starvation in `select_context()` via per-document excerpt capping — real `wind-diaphragm-shear` retrieval jumped from **`1` to `6/6` diverse documents** (`EOR-NDDC-A2-S01_Structural_Design_Criteria_Rev2.pdf`, `UFC_3-301-01`, `IFC`, `task.md`, `WT-2026-07`, and `Rev0_SUPERSEDED`) inside `4800` chars.
  - `megas/verification/engine.py`: added `verify_citation_register()` checking document existence, `superseded`/`other_asset` rejection, indexed clause presence, and precision threshold (`>= 0.60`).
  - `megas/execution/roles.py`: added early-complete deliverable checkpointing and revision-hygiene guidance across `project_analyst`, `execution_specialist`, and `verification_engineer`.
  - Added `tests/unit/test_revision_governance.py` (`45 passed in 5.64s`, drift `14/14 match`).
  - **AES-encrypted PDF defect caught & fixed**: cross-discipline stress test across all 12 downloaded `checks` tasks caught `pypdf` failing on AES-encrypted `EP_1110-1-8_2021.pdf` (`DependencyError: cryptography>=3.1`). Pinned `cryptography==49.0.0` in `requirements.txt` and `pyproject.toml`; re-test extracted **`110,365` chars (`pdf_text`)** cleanly with `0` errors across all 12 task workspaces (`tests/` strictly unread).
  - **Context ingestion performance fixes (`extractors.py`, `fabric.py`)**: stopped reading remaining PDF pages past `max_chars` (with omitted-page notice), closed `openpyxl` workbooks in `finally`, and replaced `O(N²)` JSON canon dedup in `EngineeringContextStore.record_item()` with `O(1)` `_index_canons`.
  - **Full 12/12 real PLE `checks` `EngineeringContextStore` benchmark** (`environment/` + `instruction.md` only, `tests/` strictly unread): **`TOTAL_TIME=77.38s`**, **`TOTAL_ERRS=0`**, **`MAX_RSS=296.5MB`**, `q_docs=8/...` on every task, `inj=0` false positives. Notable speedups vs prior `tracemalloc` baseline: `cooling-water-flush-plan` `58.22s → 5.59s`, `data-hall-device-takeoff` `43.03s → 7.60s`; largest task `division-26-specifications` (`127 files`, `126 indexed`, `1743 standards_references`) completed in `21.55s`.
- Prior `megas/models/provider.py` `stream_options` HTTP `400` adaptive fallback retained (`46 passed`).
- Real Docker `kit check --no-smoke --cancel-test` passed on `4703edd` (local HTTP stub proxy, NOT live LLM inference) -> **`KIT_CHECK_EXIT=0`**, `90 files`, `127 MiB`, `50 s`, `image plebench-serve:a39fa333cc3d93c6`, `listen: 2 s`, `cancel: within 10 s`, `[WARN] artifacts: no artifacts/ yet`.

### B. Amretra Simulation (`/home/devone/Documents/ChatGPT/devnetsim`)

- Expanded to **`20` solvers** (`19` API-callable + `inspection_cell_v1` UI cell, `16` components in `COMPONENT_CATALOG`): added `alu_4bit`, `browser_lab_export.py` (standalone zero-AI HTML/JS interactive EE lab; Node.js DOM-stubbed check verified `Vout = 6.0000 V`, `tau = 10.000 ms`, `XOR`), Crank-Nicolson coupled 2-node thermal RC solver **`thermal_rc_2node`** (analytical `T2_ss = 45.0 °C`, `T1_ss = 85.0 °C`, power-balance err `< 1e-12 W`), and synced `list_capabilities()` with `run_solver()`.
- Wired **`Export browser lab`** button and `Thermal RC 2-Node (Die + Heatsink)` preset into `devnetsim/lab_page.py`, visually verified via offscreen Qt screenshot (`devnetsim_engineering_lab_v3.png`, zero clipping/overflow).
- `QT_QPA_PLATFORM=offscreen .venv/bin/python -m unittest discover -s tests -q` -> **`Ran 11 tests in 0.562s — OK`**; stdio MCP roundtrip verified for `thermal_rc_2node`.

### C. Six Private Independent Regressions (`/home/devone/Projects/megas-physical-private-regressions`)

- `run_all.py` -> **`6 / 6 regression_passed: true`** (Regression 6 checks `alu_4bit`, browser lab HTML export, and `coupled_thermal_2node`; `datacenter` & `construction` intentionally emit `verifier_overall_status: "failed"` because seeded conflicts/missing geotech inputs are caught).

### D. Kaggle Dual-T4 GPU Execution Status (`build4mbottom`)

- Both private, internet-off notebooks pushed via Kaggle CLI with `--accelerator NvidiaTeslaT4 -t 900`:
  - `build4mbottom/amretra-dual-t4-physics-bench` — confirmed `GPU T4 x2`, status **`KernelWorkerStatus.QUEUED`** (~17 min in queue as of 07:13 IST, zero errors).
  - `build4mbottom/amretra-rl-generalization-t4` — `GPU T4 x2`, status **`KernelWorkerStatus.QUEUED`** (~17 min in queue, zero errors).
- Results will be pulled and analyzed once Kaggle allocates GPU workers.

---

## 4. Kaggle PLE Competition Readiness (Deadline: Jan 6, 2027 05:29 GMT+5:30)

- **Full 100-pt Stage 1 Writeup Rubric captured** — see [model-list-reconciliation.md](model-list-reconciliation.md) (Insight `25`, Reasoning `25`, Cross-Model Generalizability `15`, Efficiency & Scaling `20`, Clarity & Visuals `15`; `< 2,000` words, 3 required figures).
- **Live Evaluation wording confirms**: no GCP/Vertex billing account is required for local dev; **any self-hosted open-weight or personal API model** may generate dev `artifacts/`.
- **HF gated access & download DONE**: `google/physical-engineerings-last-exam` (`a10b6d1`, `GATED: auto`) read-only token `ple-dev-readonly` active; **12/12 pure `checks` tasks downloaded** (`338M`, `814` files).
- **Inference constraints (no paid AI / no external key prerequisite)**: Verified Antigravity SDK (`google-antigravity`) requires `GEMINI_API_KEY` (no documented subscription-backed OpenAI-compatible HTTP proxy). Local host lacks GPU and has only `4.3Gi` available RAM, so local CPU weights are impractical; no paid APIs were purchased or enabled, and Kaggle notebooks are NOT used as inference tunnels. `GroqCloud` free inference remains strictly optional if ever explicitly authorized — not a prerequisite.
- **Dev set structure (`eval/dev_set.yaml`)**: `12` pure `checks` tasks (downloaded, no judge LLM required), `3` `checks-judge` tasks, and `14` `rubric` tasks (`12` with ~17 GB world images).

### Remaining Actions Blocking Genuine `artifacts/`

1. **Choose a permitted zero-cost/open-weight or owner-authorized endpoint for Dockerized `eval/run.py --trials 1`** (starting on the 12 downloaded pure `checks` tasks); or run a separate self-contained offline open-weight model probe inside a Kaggle `GPU T4 x2` notebook (non-official research data, separate from Dockerized `eval/run.py`).
2. **Wait for Kaggle `GPU T4 x2` worker allocation** for `amretra-dual-t4-physics-bench` & `amretra-rl-generalization-t4`, pull outputs, and iterate on real measured results.
3. **Confirm on Kaggle Discussion** whether `google-cloud/gemini-helium` (12th model in `40357c9`) is accepted for Stage 2 judging vs the 11 listed on Kaggle's table.
4. **Rotate temporary tokens** (`ple-dev-readonly`, `amretra-gpu-research-cli`) after downloads/runs complete (browser tool output displayed them once).
5. **After genuine `artifacts/` exist**: generate the 3 required Writeup figures + cover image, draft the `< 2,000`-word Writeup, run `kit check` + `kit artifacts`, and publish final 40-char SHA.
