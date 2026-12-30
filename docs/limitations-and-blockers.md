# Known Limitations and External Blockers

Updated: 2026-12-30. See [master-development-ledger.md](master-development-ledger.md) and [progress-ledger.md](progress-ledger.md) for exact command evidence and verification taxonomy.

## Resolved Environment & Verification Items (2026-12-30)

- **Docker official `kit check` verified on `8088b57`**: Docker `29.1.3` works directly (`devone` in `docker` group); `kit check --rebuild --no-smoke --cancel-test` exited `0` (local stub proxy for `model` — **not** live LLM inference): `[PASS] submission.yaml`, `[PASS] files: 92 files`, `[PASS] build: bundle 127 MiB, built in 52 s; image plebench-serve:3638a38f1aa9061d`, `[PASS] model` (stub), `[PASS] listen: websocket accepted 2 s after start`, `[PASS] cancel: done within 10 s of the cancel`, `[WARN] artifacts: no artifacts/ yet`.
- **Disk expanded**: `/` has `112G` free (`774G` total, `663G` used, `86%`).
- **Real Databricks trial model-driven evaluations verified (`ple_stage2_eligible: false`)**: native in-RAM auth (`dbutils_context`, zero PAT printed/exported). `system.ai.gpt-oss-120b` (`3985103521696087`): **`8/8` PASS** (`22` calls / `20,317` in / `4,592` out / `12,928` cache_read, `replay_tamper_rejected_all: true`). `system.ai.qwen35-122b-a10b` originally failed due to harness `TypeError` on streaming list content blocks (`called=[]`, not model inability); fixed in `megas/models/provider.py` (`a63e7f8` / `ac008e4`, `53/53` pytest) and rerun (`3985103521696091`): **`tools_ok: 8/8`, `replay_ok: 8/8`, `7/8` PASS**, `replay_tamper_rejected_all: true` (`16` calls / `22,751` in / `7,077` out / `2,112` cache_read, `sum_latency_s=72.80`; `datacenter` `ans_ok=false` with `excerpt[:300]` cut off inside the opening cooling-plant JSON block).
- **Real T4 open-weight model-driven evaluation verified**: `build4mbottom/amretra-t4-openweight-sim-bench` v2 (`COMPLETE` on `2× Tesla T4`, `Qwen/Qwen2.5-7B-Instruct` FP16, loopback `127.0.0.1:8000` SSE, zero tunnels): `tools_ok: 8/8`, `replay_ok: 8/8`, `bad_auth_rejected_401: true`, `replay_tamper_rejected_all: true`, raw strict substring `6/8` (2 literal-substring misses: `"not provided"` vs `"unknown"`, `"No"` vs `"false"`).
- **Hard `12×12` + OOD `16×16` RL v4 verified**: `build4mbottom/amretra-rl-generalization-v4-t4` (`COMPLETE`, 3 seeds, `reload max_diff=0.0`): `u_trap` `100.0% ± 0.0%`, `rand_d15` `91.3%/97.3%`, `rand_d25` `68.0%/89.3%`, `noisy_d15` `99.3%`, zero-shot `16×16` OOD `98.7%/96.7%`. Continuous 2D unicycle vanilla `REINFORCE` recorded honest negative `2.8%` safe success vs `repulsive_bounded` `84.7%`.
- **Interactive TPU draft cancelled**: cancelled `Interactive Session with TPU v5e-8` (queue `#1916`) to avoid unattended quota burn; preserved batch `build4mbottom/amretra-tpu-qwen-compat-probe` (`QUEUED`, untouched).
- **Modernguru `/labs` local build & tests**: extended `backend/app/electrical_lab.py` with 6 new fail-closed shared-solver endpoints (`10/10` tests, `74` total compatible backend tests), added `EngineeringLabBench.tsx` + `/labs/page.tsx` (`tsc --noEmit` 0 errors, static guards pass, `next build --webpack` prerendered `labs.html`).
- **Amretra Simulation offline export**: upgraded `amretra_sim/electrical/browser_lab_export.py` to 7 interactive offline labs (`8,000` B HTML); `11/11` tests OK, MCP stdio OK.
- **Earlier resolved items retained**: HF dataset access granted (`google/physical-engineerings-last-exam`, `a10b6d1`, 12 pure `checks` tasks downloaded); Kaggle rules accepted (deadline Jan 6, 2027 05:29 GMT+5:30); `uv 0.11.23`, `harbor 0.20.0`, MatterPkg schema reconciled (`schema: 2` + `amretra.engineering/1-draft`).

## Remaining External Blockers Requiring Owner Action

1. **No authorized zero-cost / Vertex `google-cloud/*` endpoint for official Dockerized PLE `eval/run.py`** (`artifacts/` = `0/29`, `kit artifacts` returns `REFUSED`). Private Kaggle Qwen runs and private Databricks trial inference are **not** official PLE Stage 2 eligible endpoints.
2. **Databricks external API token provisioning**: retained MCP connection has no `databricks` provider. Owner reports private release `databricks-4917add` (`4917add`, manifest `3495b8ad...`) is live on Linux and exposes `provider: "databricks"` + `credentials_databricks_infer` on a fresh `core serve` (`protocol 2025-11-25`), with no key enrolled and old Overview GUI singleton refusing exit `2`. Owner tab `1333639842` (`Amretra development inference`, 14-day, `ai-gateway` only) remains ungenerated and untouched; external PAT is not required for in-workspace notebook runs.
3. **Kaggle TPU v5e-8 queue**: `build4mbottom/amretra-tpu-qwen-compat-probe` remains `QUEUED` (preserved untouched).
4. **Modernguru local toolchain**: `gradle` / JDK / Android SDK absent (blocks Android version tests and signed APK/AAB assembly); Modernguru's own backend venv with `alembic`/`uvicorn`/newer FastAPI absent (blocks migration/mentor/coursebook/offline/product_surface/privacy test files).

## Known Technical Limitations

- **No `artifacts/` folder yet**: must be generated genuinely by `uv run python eval/run.py` once an authorized eligible endpoint is wired.
- **Continuous-kinematics unicycle RL**: vanilla undiscounted full-horizon REINFORCE collapsed to `2.8%` safe success (`84.7%` for `repulsive_bounded`); future v5 should use PPO/GAE or behavior-cloning warmstart + safety barrier.
- **OpenWeight wrapper bug fixed locally**: `SafetyGuard.evaluate()` returns `"checks"`, not `"violations"`; fixed in local notebook builders after T4 v2 run.
- **Physical execution disabled**: `PHYSICAL_EXECUTION_ENABLED = False` unconditionally across `megas/adapters/base.py` and `megas/adapters/amretra_os.py`.
