# Amretra Engineering, Simulation & Autonomous Systems — Master Development Ledger

Updated: 2026-12-30 (free Kaggle T4 v4 RL + Qwen2.5-7B open-weight eval + Docker `kit check` + Modernguru `/labs` + Databricks trial notebook)
Public PLE Harness Repo: `/home/devone/Projects/megas-moves-physical` (remote public submission branch: `Amretra-Dynamics/megasmoves:ple-submission`; `main` untouched at `90a699c3fec9eb38c5bcb1d5c973d7642c4e7df2`)
Private Regressions & Cloud Kits: `/home/devone/Projects/megas-physical-private-regressions`
Amretra Simulation (local source): `/home/devone/Documents/ChatGPT/devnetsim` (`amretra_sim/` v`0.2.0` + `devnetsim/` PySide6 UI `0.1.0`, local git `master` uncommitted)
Official PLE Kit Audit Clone: `/home/devone/.gemini/antigravity/scratch/ple-audit/ple` (`40357c967e22240509792623c54ffd4a61e044d3`, re-verified HEAD via `ls-remote` 2026-12-30)

## Host Resources & Compute Quota (Rechecked 2026-12-30)

- **Disk**: `/` (`774G` total): **`663G` used / `112G` free (`86%`)**. Still avoid downloading 55–114 GB weights locally.
- **Docker**: `29.1.3` accessible directly (`devone` is in `docker` group; `/var/run/docker.sock`).
- **Kaggle (`build4mbottom`)**:
  - `build4mbottom/amretra-tpu-qwen-compat-probe` (`TpuV5E8`): **`QUEUED`** (preserved untouched; interactive draft session `#1916` **Cancelled** to prevent unattended quota burn).
  - `build4mbottom/amretra-rl-generalization-v4-t4` (`NvidiaTeslaT4`): **`COMPLETE`** (`367.95 s`, `133.16 MiB` VRAM, `rl_mem_conv_ddqn_v4_seed11.pt` `731,605` B).
  - `build4mbottom/amretra-t4-openweight-sim-bench` v2 (`NvidiaTeslaT4`): **`COMPLETE`** (`451.75 s`, `0.1255h`, peak VRAM `9,799.2 / 9,778.7 MiB`, `Qwen/Qwen2.5-7B-Instruct` FP16).
  - Earlier v1/v2/v3 GPU runs: `0.22h` cumulative prior + `~0.14h` v1 error + `~0.13h` v2 + `~0.10h` v4 ≈ `~0.59h / 30.00h` free GPU quota (exact billing synced on Kaggle Settings).
- **Databricks No-Card Trial (`7474658411997989`, private owner account)**:
  - `Manage Trial`: **`$400 remaining out of $400`** (lagged 16 min before run). No card, no AWS Marketplace, no billing upgrade.
  - Notebook `/Users/<owner>/amretra_databricks_sim_bench` (`tabId: 1333639839`) running on Serverless with native in-RAM auth (`system.ai.gpt-oss-120b` + `system.ai.qwen35-122b-a10b`; output capture pending completion).
  - External PAT vault gate verified: `credentials_provider_list`/`credentials_request_provider_save` exclude `databricks`; `credentials_capture` supports `password`/`totp`/`recovery_codes` only. Token tab `1333639842` preserved untouched.

---

## 1. Acceptance Matrix (Strict Evaluation Taxonomy)

| Workstream / Category | Status | Verified Evidence |
|---|---|---|
| **Megas Moves Physical contracts & tests** | **Verified (simulated only)** | `PYTHONPATH=. .venv/bin/pytest -q`: **`52 passed in 8.30s`**; drift `14/14 match`; added `Qwen/Qwen2.5-7B-Instruct` profile (`fp16`, `ple_stage2_eligible=False`). `PHYSICAL_EXECUTION_ENABLED = False` |
| **Official PLE Docker `kit check` (`8088b57`)** | **Verified (stub proxy only)** | `kit check --rebuild --no-smoke --cancel-test` → **`KIT_CHECK_EXIT=0`** (`92 files`, `127 MiB`, `52 s`, image `plebench-serve:3638a38f1aa9061d`, websocket accepted `2 s`, cancel done within `10 s`, `[WARN] artifacts`). `kit validate`: `ok` (`google-cloud/gemini-helium`, `egress none`) |
| **Official PLE `artifacts/` (`eval/run.py`)** | **Blocked (no eligible LLM endpoint)** | `kit artifacts`: **`REFUSED — 0 of 29 dev tasks usable, 29 missing`**. Deadline **Jan 6, 2027 05:29 GMT+5:30**. Qwen & private Databricks inference are **NOT** official PLE Stage 2 eligible endpoints |
| **Model-driven T4 open-weight eval (`Qwen/Qwen2.5-7B-Instruct`)** | **Verified (real `2× T4`, private)** | `sha: a09a35458c702b33eeacc393d103063234e8bc28`, loopback `127.0.0.1:8000` SSE (`post_generation_sse_chunks`), `17` calls / `19,246` in / `3,296` out / `9.9 tok/s`, `bad_auth_rejected_401: true`, `replay_tamper_rejected_all: true`, **`tools_ok: 8/8`**, **`replay_ok: 8/8`**, raw strict substring **`6/8`** (`datacenter`: `"not provided"` vs `"unknown"`; `sensor_skew_overload_refusal`: `"No"` vs `"false"`). Fixed `SafetyGuard` `"checks"` vs `"violations"` wrapper key bug |
| **Databricks trial model eval (`gpt-oss-120b` & `qwen35-122b-a10b`)** | **In progress (executing)** | Imported & executing on Serverless (`tabId: 1333639839`, in-RAM native auth, 34 live files `sha256: 23fddb49879ebc1b...`, `ple_stage2_eligible: false`). Result retrieval pending completion |
| **Amretra Simulation (`devnetsim`)** | **Verified (CPU + headless Qt + MCP)** | `20` solvers (`19` API-callable + UI cell), `16` components, upgraded `browser_lab_export.py` to 7 interactive offline labs (`8,000` B HTML), MCP stdio `2` tools OK, **`11/11 unittest OK in 0.181s`** |
| **Modernguru (`/labs` + shared solvers)** | **Verified (local candidate)** | Extended `backend/app/electrical_lab.py` with 6 new fail-closed endpoints (`/catalog`, `/rc-transient`, `/rc-lowpass-bode`, `/cmos-inverter`, `/logic-gate`, `/alu-4bit`, `/thermal-rc-2node`), preserving `/voltage-divider`; **`10/10`** lab tests + **`74`** total unique compatible backend tests passed. Added `EngineeringLabBench.tsx` + `/labs/page.tsx`: `tsc --noEmit` 0 errors, `a11y:static` (35 routes), `offline:static`, `pwa:static` (3/3), `workspace:static`, `test:api-routing` (9/9) PASS, `next build --webpack` prerendered `labs.html` (`13,676` B). Android `verify_native_contract.py` PASS (`8` topics, `com.amretra.modernguru`, `targetSdk 36`); `gradle` absent locally |
| **Six private regressions** | **Verified (`6/6` scripted)** | `run_all.py` → **`6/6 regression_passed: true`** (`datacenter`/`construction` intentionally report `verifier_overall_status: "failed"` for caught conflicts) |
| **RL v4 (`MemConvDDQN` + unicycle `REINFORCE`)** | **Verified (real T4 FP32)** | 3 seeds (`11, 22, 33`), `reload max_diff=0.0`, exact `12×12` maps: `u_trap` **`100.0% ± 0.0%`** (vs v3 `11.3%`, Greedy `0%`), `rand_d15` **`91.3% / 97.3%`**, `rand_d25` **`68.0% / 89.3%`**, `noisy_d15` **`99.3%`**; zero-shot **`16×16` OOD**: `rand_d20` **`98.7%`**, `u_trap` **`96.7%`**. Continuous unicycle (`2,048` fields — honest negative for vanilla REINFORCE): `naive` `38.5%` safe (`61.5%` collision), `repulsive_bounded` **`84.7%`** safe (`0.05%` collision), `reinforce_actor` **`2.8%`** safe |
| **Open-weight TPU v5e-8 (`Qwen3.8-27B`/`Qwen4`)** | **Blocked (external queue)** | Preserved batch `amretra-tpu-qwen-compat-probe` `QUEUED`; interactive draft `#1916` cancelled |
| **Real physical hardware execution** | **Disabled by design** | `PHYSICAL_EXECUTION_ENABLED = False`; `AmretraOSContract` `amretra.os-contract/1.1` refuses hardware envelopes |

---

## 2. Concrete Remaining Blockers

1. **No authorized zero-cost / Vertex `google-cloud/*` endpoint for official Dockerized PLE `eval/run.py`** (`artifacts/` = `0/29`, deadline **Jan 6, 2027 05:29 GMT+5:30**).
2. **Databricks external API PAT**: Megas vault lacks a `databricks` typed provider (`credentials_request_provider_save` enum excludes it); owner must click **Generate** in tab `1333639842` and store locally (`0o600`) if external CLI/local API access is wanted.
3. **Modernguru local host tools**: `gradle` / JDK / Android SDK absent (blocks `test_lab_version.py`, `test_release_version.py`, APK/AAB build); Modernguru's own backend venv with `alembic`/`uvicorn`/newer FastAPI absent (blocks `test_migration_install.py`, `test_product_surface.py`, `test_coursebooks.py`, `test_offline.py`, `test_mentor*.py`, `test_privacy.py`).
4. **Kaggle TPU v5e-8 queue backlog**: `build4mbottom/amretra-tpu-qwen-compat-probe` remains `QUEUED` (preserved untouched).
