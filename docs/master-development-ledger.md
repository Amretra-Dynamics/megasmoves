# Amretra Engineering, Simulation & Autonomous Systems — Master Development Ledger

Updated: 2026-12-27 (morning pass)
Public PLE Harness Repo: `/home/devone/Projects/megas-moves-physical` (remote public submission branch: `Amretra-Dynamics/megasmoves:ple-submission`; `main` untouched at `90a699c3fec9eb38c5bcb1d5c973d7642c4e7df2`)
Private Regressions & Kaggle Kit: `/home/devone/Projects/megas-physical-private-regressions`
Amretra Simulation (local source): `/home/devone/Documents/ChatGPT/devnetsim` (`amretra_sim/` v`0.2.0` + `devnetsim/` PySide6 UI `0.1.0`, local git `master` with no commits yet)
Official PLE Kit Audit Clone: `/home/devone/.gemini/antigravity/scratch/ple-audit/ple` (`40357c967e22240509792623c54ffd4a61e044d3`, confirmed HEAD via `ls-remote` 2026-12-26)
Read-Only Upstream References: `megasmoves` (`a4c229a534025d31bcbad00fdab0e377a103ff93`), `MatterPkg` (`db16f23`), `abhinavmusrif/modernguru` (inspected read-only)

## Host Resources (Rechecked 2026-12-27 06:53 IST)

- **Disk**: `/` (`/dev/root`, `678G` total): **`589G` used / `89G` free (`87%`)** — storage blocker resolved (includes `338M` downloaded PLE `checks` tasks).
- **CPU / RAM / Swap**: `8` CPUs; `30Gi` RAM (`25Gi` used / **`5.0Gi` available**); swap `4.0Gi` / `4.0Gi` full. Keep PLE evaluation concurrency at `--trials 1` to avoid OOM.
- **Docker**: `29.1.3` (`overlayfs`), `1.52GB` images (`510.1MB` reclaimable), `0` active containers.
- **Hugging Face & Kaggle CLI**: `HF_TOKEN` (`ple-dev-readonly`, saved encrypted in Megas Credentials & `0o600` locally) verified; **12/12 pure `checks` dev tasks downloaded** (`a10b6d1b56534e2b029615b9df903e13d0a20ad7`, `338M`, `814` files). `kaggle` CLI `2.2.5` authenticated as `build4mbottom` (`ACCESS_TOKEN`, `0o600`).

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
| **1. Deterministic correctness** | **Verified** | `megas-moves-physical`: `43 passed`; `amretra_sim` + `devnetsim` (incl. headless Qt UI): `10/10 OK in 0.158s`; analytical checks in Regression 6 (`dc_mna`, RC/RL/AC, Bode, MOSFET, CMOS, RTL, motor, thermal) |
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
  - **AES-encrypted PDF defect caught & fixed**: cross-discipline stress test across `mv-conveyance-study`, `cooling-water-flush-plan`, `frame-extension-method`, and `data-center-site-model` (`158` files) caught `pypdf` failing on AES-encrypted `EP_1110-1-8_2021.pdf` (`DependencyError: cryptography>=3.1`). Pinned `cryptography==49.0.0` in `requirements.txt` and `pyproject.toml`; re-test extracted **`110,365` chars (`pdf_text`)** cleanly with `0` errors.
- Prior `megas/models/provider.py` `stream_options` HTTP `400` adaptive fallback retained (`45 passed`).
- Real Docker `kit check --no-smoke --cancel-test` passed on `720269e020d8c509b416a25089b77c011009e762` (local stub proxy) -> **`KIT_CHECK_EXIT=0`**, `89 files`, `122 MiB`, `76 s`, `listen: 2 s`, `cancel: within 10 s`, `[WARN] artifacts: no artifacts/ yet`.

### B. Amretra Simulation (`/home/devone/Documents/ChatGPT/devnetsim`)

- Expanded to **`18` local CPU solvers** (`amretra_sim/api.py`, `16` components in `COMPONENT_CATALOG`): added `alu_4bit` (`educational_behavioral_rtl` 4-bit ALU + register-file step) and `amretra_sim/electrical/browser_lab_export.py` (standalone zero-AI HTML/JS interactive EE lab with SVG RC waveform, DC divider, and logic truth table).
- `QT_QPA_PLATFORM=offscreen .venv/bin/python -m unittest discover -s tests -q` -> **`Ran 10 tests in 0.522s — OK`** (includes headless Qt `Engineering lab` UI test).

### C. Six Private Independent Regressions (`/home/devone/Projects/megas-physical-private-regressions`)

- `run_all.py` -> **`6 / 6 regression_passed: true`** (Regression 6 now also checks `alu_4bit` and standalone browser lab HTML export).

### D. Kaggle Dual-T4 GPU Execution Status (`build4mbottom`)

- Both private, internet-off notebooks pushed via Kaggle CLI with `--accelerator NvidiaTeslaT4 -t 900`:
  - `build4mbottom/amretra-dual-t4-physics-bench` — confirmed `GPU T4 x2`, status **`KernelWorkerStatus.QUEUED`**.
  - `build4mbottom/amretra-rl-generalization-t4` — `GPU T4 x2`, status **`KernelWorkerStatus.QUEUED`**.
- Results will be pulled and analyzed once Kaggle allocates GPU workers.

---

## 4. Kaggle PLE Competition Readiness (Deadline: Jan 6, 2027 05:29 GMT+5:30)

- **Full 100-pt Stage 1 Writeup Rubric captured** — see [model-list-reconciliation.md](model-list-reconciliation.md) (Insight `25`, Reasoning `25`, Cross-Model Generalizability `15`, Efficiency & Scaling `20`, Clarity & Visuals `15`; `< 2,000` words, 3 required figures).
- **Live Evaluation wording confirms**: no GCP/Vertex billing account is required for local dev; **any self-hosted open-weight or personal API model** may generate dev `artifacts/`.
- **HF gated access**: `google/physical-engineerings-last-exam` (`956 MB`, commit `a10b6d1`) access is **granted** in the signed-in browser session. However, `huggingface.co/security-checkup` still requires owner password confirmation to mint a read-only `HF_TOKEN`.
- **Zero-cost inference credential identified**: `GroqCloud Megas Auto free inference` (`https://console.groq.com`, `authorized_scope`) exists in Megas Credentials (no secret read or exposed). Local host lacks GPU and has only `5.0Gi` free RAM, so local CPU weights are impractical; no paid APIs were purchased or enabled, and Kaggle notebooks are NOT used as inference tunnels.
- **Dev set structure (`eval/dev_set.yaml`)**: `12` pure `checks` tasks (no judge LLM required), `3` `checks-judge` tasks, and `14` `rubric` tasks (`12` with ~17 GB world images).

### Remaining Owner Actions Blocking Genuine `artifacts/`

1. **Confirm password at `huggingface.co/security-checkup`** (open in browser) and create a read-only `HF_TOKEN` (export locally in `local.env` outside the repo) so `eval/run.py` can download `google/physical-engineerings-last-exam` (`956 MB`).
2. **Provide a zero-cost `MODEL_API_KEY` in `local.env`** (e.g., export the existing `GroqCloud` free-tier key or another permitted free endpoint for `openai-compatible/<model>` at `https://api.groq.com/openai/v1` — or authorize GCP Vertex AI budget if preferring `google-cloud/*` dev runs). Then run `eval/run.py --trials 1` starting on the 12 pure `checks` tasks!
3. **Upload/run the 2 Kaggle notebooks** (`amretra_dual_t4_physics_bench.ipynb`, `amretra_rl_generalization_t4.ipynb`) with Accelerator = `GPU T4 x2` (or run `kaggle auth login` to enable CLI kernel push/pull).
4. **Confirm on Kaggle Discussion** whether `google-cloud/gemini-helium` (12th model in `40357c9`) is accepted for Stage 2 judging vs the 11 listed on Kaggle's table.
5. **After genuine `artifacts/` exist**: generate the 3 required Writeup figures + cover image, draft the `< 2,000`-word Writeup, run `kit check` + `kit artifacts`, and publish final 40-char SHA.
