# Amretra Engineering, Simulation & Autonomous Systems — Master Development Ledger

Updated: 2026-12-29 (full non-TPU execution pass)
Public PLE Harness Repo: `/home/devone/Projects/megas-moves-physical` (remote public submission branch: `Amretra-Dynamics/megasmoves:ple-submission`; `main` untouched at `90a699c3fec9eb38c5bcb1d5c973d7642c4e7df2`)
Private Regressions & Kaggle Kits: `/home/devone/Projects/megas-physical-private-regressions`
Amretra Simulation (local source): `/home/devone/Documents/ChatGPT/devnetsim` (`amretra_sim/` v`0.2.0` + `devnetsim/` PySide6 UI `0.1.0`, local git `master` uncommitted)
Official PLE Kit Audit Clone: `/home/devone/.gemini/antigravity/scratch/ple-audit/ple` (`40357c967e22240509792623c54ffd4a61e044d3`, re-verified HEAD via `ls-remote` 2026-12-29)

## Host Resources & Kaggle Quota (Rechecked 2026-12-29 15:08 IST)

- **Disk**: `/` (`678G` total): **`651G` used / `27G` free (`97%`)** — NEVER download 55–114 GB model weights locally.
- **RAM**: `30Gi` total (`13Gi` used / **`16Gi` available**); swap `4.0Gi` (`3.7Gi` used).
- **Kaggle Quota (`build4mbottom`)**:
  - `GPU T4 x2`: `0.07h` used / **`29.93h` remaining** (`refreshAt 2027-01-02T00:00:00Z`).
  - `TPU v5e-8`: `0.00h` used / **`20.00h` remaining** (`refreshAt 2027-01-02T00:00:00Z`).
  - Private Datasets: `No datasets found` (`0 B` used of `214.75 GB` quota).
- **Active Queued Kaggle Jobs (NOT canceled/resubmitted)**:
  - `build4mbottom/amretra-tpu-qwen-compat-probe` (`TpuV5E8`, `QUEUED`, `0.00h` consumed).
  - `build4mbottom/amretra-rl-generalization-v3-t4` (`NvidiaTeslaT4`, `QUEUED`, 3-seed Conv2D DDQN on 200 held-out 12×12 maps + FP32 unicycle CPU/GPU bench).

---

## 1. Acceptance Matrix (Strict Evaluation Taxonomy)

| Workstream / Category | Status | Verified Evidence |
|---|---|---|
| **Megas Moves Physical contracts** (`megas/physical/contracts.py`) | **Verified (simulated only)** | Fail-closed `PhysicalObservation` (rejects empty `kind`, non-finite nested values), `validate_observation_units()`, finite-checked `SensorSynchronizer`, `admit_and_check_action()` gate, pre/post-dispatch `cancel()` & `check_timeout()`, bool-vs-int & `NaN` guards in `verify_physical_outcome()`, strict `replay_trace()`. `PHYSICAL_EXECUTION_ENABLED = False` |
| **Open-weight loopback backend** (`megas/models/open_weight.py`) | **Verified (loopback HTTP/SSE)** | `OpenWeightProvider` extends `ModelProvider`; rejects `trycloudflare.com`/`ngrok`/empty Bearer keys/non-loopback hosts; `classify_failure()` across `model`/`harness`/`simulation`/`runtime_backend`; tested against real ephemeral `127.0.0.1` HTTP server (`401`, `400` `stream_options` fallback, truncated SSE retry, bad tool JSON) |
| **Megas Moves Physical suite** | **Verified** | `PYTHONPATH=. .venv/bin/pytest -q`: **`52 passed in 9.01s`**; drift `14/14 match` (`2 exact_match`); `crlf_scripts: []`; `key_scan_hits: {}`; `12/12` PLE `checks` context benchmark `77.38s` / `0` errors / `296.5 MB` max RSS |
| **Amretra Simulation & ModernGuru** (`/home/devone/Documents/ChatGPT/devnetsim`) | **Verified (CPU + headless Qt)** | `20` solvers (`19` API-callable + UI cell), `16` components, `thermal_rc_2node`, browser lab HTML export button (`devnetsim_engineering_lab_v3.png`), MCP roundtrip OK, **`11/11 unittest OK in 0.410s`** |
| **Six private regressions** (`/home/devone/Projects/megas-physical-private-regressions`) | **Verified (`6/6` deterministic/scripted)** | `run_all.py` -> **`6 / 6 regression_passed: true`** (`results/reg6_report.json`): fixed real `food_delivery` battery mutation bug + IEEE-754 N+1 tolerance in `datacenter`; added `replay_trace`, negative/fault/boundary/held-out cases across all 6 scenarios. (`datacenter`/`construction` intentionally report `verifier_overall_status: "failed"` for caught conflicts!) |
| **GPU physics & small-grid RL (T4 v2)** | **Verified (real `2× Tesla T4`)** | `262,144 × 200` drop-contact FP32 `2.51B` env-steps/s (`7.81×` vs CPU, `max_err=0.0`); FP16 rejected (`0.0397 m` contact drift, `2.275 °C` thermal RC err); warmed Dual-T4 `458.1M` env-steps/s (`0.1145 s`); DDQN v2 **`50/50`** on small `6×6` unseen maps (`reload max_diff=0.0`). *Does NOT establish broad RL generalization!* |
| **Hard 12×12 + continuous RL baselines (v3 CPU)** | **Verified (CPU reference)** | `results/v3_cpu_baselines.json` (`1.08 s`, `200` disjoint `12×12` maps + `30` unicycle scenes): `u_trap`: `BFS 100%`, `Greedy 0%`, `Wall-Follow 0%`, `Tabular Q 0%`; `rand_d15`: `Greedy 46%`, `Tabular Q 0%`; `noisy_d15` (`10%` flip): `Greedy 92%` (`55` blocked collisions); unicycle FP64 ref (`374k steps/s`, `0.0` bound violations): `naive 43.3%` (`7,875` collisions) vs `repulsive_bounded 90.0%` (`427` collisions). Neural Conv-DDQN v3 `QUEUED` on `T4 x2` |
| **Open-weight model-driven sim inference (TPU v5e-8)** | **Blocked (external queue)** | `amretra-tpu-qwen-compat-probe` `QUEUED` (`0.00h` consumed); `amretra_tpu_qwen_sim_bench.ipynb` prepared & dry-run verified (`68.8 KiB`, 19 live files, `replay_trace` passed), live Qwen inference **unverified**. Qwen4 BF16 (`105.84 GiB`) HBM-tight; Qwen4 FP8 incompatible natively on v5e; Qwen3.8-27B BF16 (`51.75 GiB`) baseline |
| **Official PLE competition (`eval/run.py`, `artifacts/`)** | **Blocked (no eligible LLM endpoint)** | `kit validate`: `ok` (`google-cloud/gemini-helium`, `egress none`). Prior Docker `kit check --no-smoke --cancel-test` exited `0` on `4703edd` (local stub proxy; re-run pending final SHA via Docker group/sudo). **`kit artifacts`: `REFUSED — 0 of 29 dev tasks usable, 29 missing`**. Qwen models are **ineligible for Stage 2 judging** |
| **Real physical hardware execution** | **Disabled by design** | `PHYSICAL_EXECUTION_ENABLED = False`; `AmretraOSContract` `amretra.os-contract/1.1` refuses hardware envelopes |

---

## 2. Bugs Found & Fixed in This Pass (2026-12-29)

1. **`food_delivery/scenario.py` candidate-selection mutation bug**: mutated `ag["battery_pct"] = 100.0` for losing/blocked candidate agents during dispatch search. Refactored side-effect-free so only the selected safe agent recharges; added `airspace_cap_1`, `held_out_seed_97` repeatability, `NaN` wind rejection, and live `replay_trace()` check.
2. **`datacenter/scenario.py` IEEE-754 boundary check**: `10800.0 * 1.1 == 11880.000000000002 > 4 * 2970.0`. Added `1e-6` kW tolerance, verified corrupt JSON rejection, and confirmed `12 MW` growth exceeds `4`-chiller duty capacity.
3. **`megas/physical/contracts.py` gaps closed**: nested `NaN`/`Inf` & empty-`kind` validation on `PhysicalObservation`, `validate_observation_units()`, finite checks on `SensorSynchronizer`, `admit_and_check_action()` fail-closed gate, `cancel()`/`check_timeout()` distinguishing pre- vs post-dispatch abort, `bool`-vs-`int` and `NaN` checks in `verify_physical_outcome()`, and malformed-event guards in `replay_trace()`.

---

## 3. Concrete Remaining Blockers (After Exhausting Independent Work)

1. **No authorized zero-cost / Vertex `google-cloud/*` endpoint for official Dockerized PLE `eval/run.py`** (`artifacts/` = `0/29`, deadline **Jan 6, 2027 05:29 GMT+5:30**). Antigravity/`agy` requires `GEMINI_API_KEY`; `kaggle b quota` (`$10/day`, `$100/mo`) is scoped to Kaggle Community Benchmarks, not PLE external harnesses.
2. **Kaggle `TPU v5e-8` queue backlog**: `build4mbottom/amretra-tpu-qwen-compat-probe` remains `QUEUED` (preserved untouched; no live Qwen inference verified yet).
3. **Kaggle `GPU T4 x2` v3 run**: `build4mbottom/amretra-rl-generalization-v3-t4` pushed & `QUEUED` for 3-seed Conv2D DDQN + batched FP32 unicycle benchmark.
4. **Host Docker socket permission & `/` disk (`27G` free / `97%`)**: `docker system df` returned permission denied without `sudo`/docker group; re-run final `kit check` on the final submission SHA after freeing disk if needed.
5. **Confirm on Kaggle Discussion** whether `google-cloud/gemini-helium` (12th model in `40357c9`) is accepted for Stage 2 judging vs the 11 listed on Kaggle's table.
