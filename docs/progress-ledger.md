# Megas Moves Physical — Engineering Progress Ledger

Updated: 2026-12-24
Repository: `/home/devone/Projects/megas-moves-physical` (`main`, prior commit `b5bddf2f6332a3c463e88d53950be0f21c537dac`; see `git log -1` for current HEAD after commit)
Architecture: Independent physical harness (`docs/capability-reuse-matrix.md`); reuses compatible Megas Moves Digital software utilities verbatim (`megas/vendor/`) and via thin MCP tool bridge (`megas/adapters/digital_tools.py`, disabled in PLE).
Private Regressions: `/home/devone/Projects/megas-physical-private-regressions`
Official PLE Audit Clone: `/home/devone/.gemini/antigravity/scratch/ple-audit/ple` (`40357c967e22240509792623c54ffd4a61e044d3`)
Upstream Read-Only Checkouts: `megasmoves` (`a4c229a534025d31bcbad00fdab0e377a103ff93`), `MatterPkg` (`db16f23`), `devnetsim` (`/home/devone/Documents/ChatGPT/devnetsim`, uncommitted local source)

## Architectural Correction Log (2026-12-24)

- Audited `megasmoves` (`worker/megas/`) for real reusable software capabilities: confirmed **zero** `openpyxl`/`python-docx`/`pypdf`/CAD/BIM/robotics integrations exist in Digital.
- **Direct verbatim reuse (`megas/vendor/`, `exact_match` SHA-256 locked)**:
  - `worker/megas/mcp/validation.py` -> `megas/vendor/mcp_validation.py` (wired into `ToolRegistry.execute` MCP calls and `DigitalCapabilityBridge`).
  - `worker/megas/bounded_io.py` -> `megas/vendor/bounded_io.py` (wired into `LocalWorkspaceAdapter.read_file` with 10 MB PLE limit).
- **Guard reused**: `worker/megas/mcp/protocol.py:_listed` cursor-cycle & 4096-tool cap applied to `megas/adapters/ple/mcp.py:list_tools`.
- **Thin adapter added**: `megas/adapters/digital_tools.py` (`DigitalCapabilityBridge`) invokes Digital MCP tools (`linux_ui_*`, `browser_*`, `terminal_*`, `megas_work_document_*`, `megas_plugin_call`, `megas_skill_*`) in non-PLE environments with zero Digital orchestration imports; raises `DigitalBridgeDisabledInPLEError` when `environment == "ple"`.
- **Verification**: `PYTHONPATH=. .venv/bin/pytest -v` -> **40 passed in 5.57s**; `scripts/check_upstream_drift.py` -> exit 0, `"drifted": false` (14/14 entries match, 2 `exact_match`); `resources`: `0.558 s`, `56.68 MiB` RSS, `0.486 MiB` source; `kit validate`, `crlf_scripts: []`, `key_scan_hits: {}` all green.
- **Full matrix**: [docs/capability-reuse-matrix.md](capability-reuse-matrix.md).

## Live Browser, Docker & CLI Auth Verification (2026-12-25)

- **GitHub CLI (`gh`)**: signed in; push/admin verified on existing public `Amretra-Dynamics/megasmoves` repo (published as orphan branch `ple-submission`, leaving `main` untouched).
- **Kaggle (Browser)**: signed in; **rules already accepted** for `physical-engineerings-last-exam`; deadline **Jan 6, 2027 05:29 GMT+5:30**. Overview requires Writeup (≤ 2,000 words), cover image, 3 figures, 40-char SHA, `artifacts/`, `kit check`, `kit artifacts`, and lists "11 `google-cloud/*` models" (1 commit behind `40357c9`'s Dec 21 Gemini Helium addition).
- **Kaggle CLI (`2.2.5`)**: **not logged in** (`~/.config/kaggle` empty; optional since Writeup submission is web-based).
- **Hugging Face (`google/physical-engineerings-last-exam`)**: `gated: auto` — **access request submitted and GRANTED** (`956 MB`, commit `a10b6d1` unlocked). Creating a read token at `/settings/tokens` hit protected `/security-checkup` password prompt; `HF_TOKEN` unset.
- **Docker**: `29.1.3` (`overlayfs`) installed and running. Official `kit check --no-smoke --cancel-test` exited **0** (note: `model` stage used a **local stub proxy**, NOT live Vertex AI):
  - `[PASS] submission.yaml: megas-moves-physical: google-cloud/gemini-helium, egress none`
  - `[PASS] files: 85 files`
  - `[PASS] build: bundle 122 MiB, built in 37 s; image plebench-serve:eb0abf59e7bdd27d`
  - `[PASS] model: Gemini Helium answered in 0.0 s through the egress proxy` (stub)
  - `[PASS] listen: websocket accepted 2 s after start`
  - `[PASS] cancel: done within 10 s of the cancel`
  - `[WARN] artifacts: no artifacts/ yet`
- **Google Cloud (`gcloud`)**: CLI active; `application_default_credentials.json` absent; `aiplatform.googleapis.com` not enabled on any existing project.
- **Disk caveat**: `64G` free (`89%` used on 581G `/dev/root`) after Docker install/build. Prune images between task batches.

## Verification Taxonomy (Strict Separation)

| Category | Status | Evidence Summary |
|---|---|---|
| 1. Deterministic calculator tests | **Verified** | All original + 9 new discipline calcs (`psychrometrics`, `pipe_diameter_for_velocity`, `dc_voltage_drop`, `transformer_fault_ka`, `der_voltage_rise`, `mannings_normal_depth`, `retaining_wall_stability`, `collector_force`, `footing_shear`) tested directly & via `EngineeringResolver.invoke`; missing inputs return `uncertain` |
| 2. Mocked / scripted model execution | **Tested** | `tests/integration/test_full_lifecycle.py` (broken JSON artifact detected & repaired), `tests/unit/test_phase3_upgrades.py` (`list_files` -> `read_file` -> `matterpkg_list` -> `matterpkg_resolve` -> `plan_update` -> `matterpkg_run` -> `context_record` -> `context_query` -> `write_file` -> `verify_artifact`), `tests/integration/test_serve_e2e_mock.py` (subprocess mock HTTP SSE + real Streamable HTTP MCP) |
| 3. Actual model-driven engineering execution | **Blocked** | Not executed — blocked on Docker, `HF_TOKEN`, GCP Vertex ADC/billing, and budget approval |
| 4. Real engineering artifact generation | **Tested** | `.json`, `.md`, `.xlsx`, `.docx` (paragraphs+tables), `.pdf` (`pypdf`), `.ifc`, `.dxf`, `.csv`, `.yaml`, `.py`, `.zip` generated and parsed in tests and private industrial regressions |
| 5. Independent deterministic validation | **Tested** | `megas/verification/engine.py` distinguishes `passed`, `failed`, `uncertain`, `not_applicable`; cross-discipline conflicts fire on mismatched `it_load_kw` (`10000` vs `11500`) and `live_load_psf` (`50` vs `60`); prompt injections flagged |
| 6. Official PLE benchmark scoring & `artifacts/` | **Blocked** | Not executed — `kit artifacts` returns `REFUSED: 0 of 29 dev tasks usable, 29 missing` |

## Defects Found & Fixed

1. **`engineering/structural/calculations.py` duplicate functions (Phase 3 fix)**: previous edit pasted `footing_shear_checks` and `diaphragm_collector_force` 7 times (lines 51, 152, 243, 414, 529, 629, 717) due to repeated target match. Deduplicated cleanly (-396 lines); confirmed 11 unique `def` entries.
2. **`megas/context/policy.py` root-rm regex tightened**: updated `rm` pattern from `/(?:\s|$|\*)` to `/(?:\s|$|\*|;|&&|\|)` so chained `rm -rf /; ...` and `rm -rf /&& ...` are blocked while benign `rm -rf /tmp/...` remains allowed.
3. **`megas/tools/registry.py` `list_files` filter**: added `-type f` to `find` so directories are not indexed as `file_type="other"` files.
4. **`matterpkg/runtime/schema.py` docstring**: corrected stale `schema 3` wording to `schema 2 base + amretra.engineering/1-draft extension`.
5. **Relocated `.venv` stale shebangs & `pyvenv.cfg`**: moving repo from scratch storage left old paths in 14 `.venv` text files (`pyvenv.cfg`, `bin/pytest`, `bin/activate`, etc.); repaired in place and verified `.venv/bin/pytest` runs cleanly.
6. **Private regression `run_all.py` stale repo path**: updated `MEGAS_REPO` to `/home/devone/Projects/megas-moves-physical`.
7. **New test assertion mismatches (`tests/unit/test_phase3_upgrades.py`)**: fixed keyword-only `EngineeringTaskGraph(mission_id=...)`, catalog op name `pipe_diameter_for_velocity`, and lock key `lock["schema"]`.
8. **Prior session defect (`megas/runtime/engine.py`)**: reset `independent_review_verdict` and `independent_review_notes` before each fresh verification round so repair round 2 does not retain stale `"FAIL"`.

## Executed Commands & Exact Outputs (2026-12-23)

| Command | Result |
|---|---|
| `PYTHONPATH=. .venv/bin/pytest -v` | **35 passed in 5.56s** (exit 0) |
| `.venv/bin/python scripts/check_upstream_drift.py` | **exit 0**, `"drifted": false` (11/11 pinned upstream file mappings match `UPSTREAM_LOCK.json`) |
| `.venv/bin/python scripts/measure_resources.py` | `startup_latency_sec: 0.558` (limit 120), `rss_mib: 57.27` (limit 4096), `source_size_mib: 0.443` (limit 1024), `venv_size_mib: 105.95` (limit 2048 packed) |
| `kit validate /home/devone/Projects/megas-moves-physical` | `ok: megas-moves-physical, google-cloud/gemini-helium (Gemini Helium); egress none` |
| `kit.check.crlf_scripts` & `kit.check.key_lines` | `{"crlf_scripts": [], "key_scan_hits": {}}` |
| `kit artifacts /home/devone/Projects/megas-moves-physical` | `REFUSED — 0 of 29 dev tasks usable, 29 missing` (expected before live eval) |
| `/home/devone/.local/bin/uv --version` | `uv 0.11.23 (x86_64-unknown-linux-gnu)` |
| `/home/devone/.local/bin/harbor --version` | `0.20.0` |
| `run_all.py` (private regressions, `driver: scripted_deterministic_workflow`) | **3/3 `regression_passed: true`**: `datacenter` (27 tools, conflict `it_load_kw` caught, injection flagged, real `devnetsim.simulation.Cell` passed: 22.72 °C / `Complete` / gate-block verified, 5 valid artifacts, verifier 10 pass / 1 fail conflict); `construction` (21 tools, `bearing` & `retaining_wall` `uncertain`, conflict `live_load_psf` caught, injection flagged, out-of-order assembly blocked, 3 valid artifacts, verifier 6 pass / 1 fail conflict); `mining` (15 tools, 104.0 t moved, overweight 52 t on 40 t truck refused, `admit_placement` verified, water balance closed, 3 valid artifacts, verifier 7 pass / 0 fail) |
| Earlier read-only upstream baselines | `MatterPkg`: `npm test` 97 pass / 0 fail / 1 skipped; `megasmoves/worker`: targeted pytest 46 pass / 2 pre-existing fails (`test_development_continuity.py`); `devnetsim`: `unittest` 4/4 OK |

## Milestone Status

| Milestone | Status | Evidence / Remaining Blocker |
|---|---|---|
| M1: Source-grounded audit | Verified | `docs/reuse-matrix.md`, `UPSTREAM_LOCK.json`, DevNetSim source found, drift check clean |
| M2: Reference harness baseline | Blocked | Docker (`sudo`), `HF_TOKEN`, GCP Vertex ADC/billing |
| M3: Portable runtime & PLE adapter | Tested | `serve.py`, `megas/adapters/ple/`, 35/35 pytest, `kit validate` + non-Docker `kit` checks pass; Docker `kit check` blocked |
| M4: Engineering, context & MatterPkg | Tested | 14 offline packages, 9 new calcs, PDF/DOCX/XLSX extractors, `lock.mjs` + `native.mjs` cross-language parity |
| M5: Independent verification | Tested | Numerical/unit/physical/requirements/cross-discipline/artifact checks + repair loop |
| M6: Representative public benchmark | Blocked | Docker (`sudo`), `HF_TOKEN`, GCP Vertex ADC/billing |
| M7: Private industrial regressions | Tested | 3/3 autonomous-workflow regressions (`scripted_deterministic_workflow`) + real `devnetsim.simulation.Cell` |
| M8: Full 29-task dev benchmark | Blocked | Docker (`sudo`), `HF_TOKEN`, GCP Vertex ADC/billing (94 GiB free disk noted) |
| M9: Submission readiness | In progress / Blocked on M2, M6, M8 | Clean committed repo & non-Docker checks ready; Docker `kit check`, live model comparison, and `artifacts/` pending |
