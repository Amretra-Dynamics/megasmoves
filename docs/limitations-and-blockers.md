# Known Limitations and External Blockers

Updated: 2026-12-27. See [master-development-ledger.md](master-development-ledger.md) and [progress-ledger.md](progress-ledger.md) for exact command evidence and verification taxonomy.

## Resolved Environment Items

- **Docker installed & verified on `4703edd`**: `docker.io` `29.1.3` (`storage=overlayfs`); real official `kit check --no-smoke --cancel-test` exited `0` (with local stub proxy for `model` — live inference NOT yet run): `[PASS] submission.yaml`, `[PASS] files: 90 files`, `[PASS] build: bundle 127 MiB, built in 50 s; image plebench-serve:a39fa333cc3d93c6`, `[PASS] model` (local stub), `[PASS] listen: websocket accepted 2 s after start`, `[PASS] cancel: done within 10 s of the cancel`.
- **12/12 `checks` workspace context benchmark verified**: `EngineeringContextStore` ingested all 12 downloaded `checks` tasks (`environment/` + `instruction.md` only, `tests/` strictly unread) in **`77.38 s`**, **`0` errors**, **`296.5 MB` max RSS**, `q_docs=8/...` diverse documents per task, `0` false-positive injections.
- **Hugging Face `HF_TOKEN` resolved & 12 pure `checks` tasks downloaded**: read-only token minted (`ple-dev-readonly`, saved encrypted in Megas Credentials & `0o600` locally, never committed); `HfApi.whoami()` verified; **12/12 `checks` dev tasks** downloaded at `a10b6d1b56534e2b029615b9df903e13d0a20ad7` (`338M`, `814` files; disk `88G` free).
- **Kaggle CLI enabled (`ACCESS_TOKEN`)**: `build4mbottom` authenticated; both private internet-off research notebooks pushed to real free `GPU T4 x2` (`--accelerator NvidiaTeslaT4`).
- **Linux storage expanded**: `88G` free (`678G` total, `590G` used, `88%`). RAM headroom remains tight (`4.3Gi` available / `30Gi` total, swap `4.0Gi` full) — keep PLE `--trials 1`.
- **Hugging Face gated dataset access GRANTED**: `google/physical-engineerings-last-exam` (`956 MB`, commit `a10b6d1`) access request approved on the signed-in HF account.
- **Kaggle competition rules ACCEPTED**: deadline confirmed Jan 6, 2027 05:29 GMT+5:30.
- **`uv` installed** (user-space): `uv 0.11.23 (x86_64-unknown-linux-gnu)`.
- **`harbor` installed** (user-space): `0.20.0` (with `websockets==15.0.1`).
- **Permanent repo location**: moved from temporary Antigravity scratch storage to `/home/devone/Projects/megas-moves-physical` (private regressions at `/home/devone/Projects/megas-physical-private-regressions`); relocated `.venv/bin/*` and `pyvenv.cfg` repaired and verified.
- **DevNetSim source located**: pure-stdlib `devnetsim/simulation.py` found at `/home/devone/Documents/ChatGPT/devnetsim` (integrated read-only in the private regression suite; zero Qt dependency).
- **MatterPkg schema reconciled**: `matterpkg.engineering/3` renamed to canonical base `schema: 2` + `extension: "amretra.engineering/1-draft"` (`matterpkg/README.md`).

## Remaining External Blockers Requiring Owner Action

1. **No free, policy-compliant OpenAI-compatible dev endpoint wired for Dockerized `eval/run.py`**
   - Live Kaggle Evaluation (2026-12-26) explicitly confirms **no Google Cloud / Vertex AI billing account is required for local dev**: any self-hosted open-weight or personal API model may generate dev `artifacts/`.
   - Verified Antigravity SDK (`google-antigravity`) requires `GEMINI_API_KEY` — no documented subscription-backed OpenAI-compatible HTTP proxy exists.
   - Local host has no GPU, no local LLM server binary, and only `4.3Gi` free RAM. Kaggle `GPU T4 x2` cannot run nested Docker for `eval/run.py` and must NOT be used as an inference tunnel.
   - Optional path (no paid spending): supply a permitted zero-cost `MODEL_API_KEY` (or run an offline self-contained open-weight model experiment on Kaggle T4×2 against a single public dev task). No paid APIs were purchased or enabled.
2. **Kaggle Dual-T4 GPU Suites & Writeup finalization**
   - `kaggle` CLI `2.2.5` is authenticated (`ACCESS_TOKEN`). **Round 1 & Round 2 BOTH `COMPLETE`** on real `2× Tesla T4` (`0.07h / 30.00h` cumulative GPU used; `2.51B` env-steps/s FP32 at `262,144`, `7.81×` speedup; thermal RC FP16 rejected at `2.275 °C` err; Double-DQN v2 **`50/50` (`100.0%`)** unseen 6×6 maps vs `30.0%` v1 / `0%` tabular, reload `max_diff=0.0`).
   - Live Kaggle Overview requires a Writeup (`< 2,000` words, 5 rubric criteria — all 100 pts captured), cover image, 3 figures, 40-char SHA, `artifacts/`, `kit check`, and `kit artifacts`. Confirm on Kaggle Discussion whether `google-cloud/gemini-helium` (12th model in `40357c9`) is accepted for Stage 2 judging vs the 11 listed on Kaggle's table.

## Known Technical Limitations

- **No `artifacts/` folder yet**: `kit artifacts` reports `REFUSED — 0 of 29 dev tasks usable, 29 missing`. Artifacts must be generated genuinely by `uv run python eval/run.py` once blockers 1–3 clear.
- **No live model evaluation yet**: All runtime tests and private industrial workflows executed to date use deterministic scripted mock providers (`scripted_mock_provider` / `scripted_deterministic_workflow`). Model quality comparison across the 12 eligible `google-cloud/*` models remains pending.
- **OpenAI Responses API**: `megas/models/provider.py` uses OpenAI-compatible Chat Completions streaming; Responses API fallback is not implemented because none of the 12 approved `google-cloud/*` models require it.
- **Native CAD / OCR limits**: `megas/context/extractors.py` extracts text/tables/formulas from `.pdf` (`pypdf`), `.docx` (`python-docx`), `.xlsx`/`.xlsm` (`openpyxl`), `.csv`, and `.json`. Scanned/image-only PDFs, native `.dwg`/`.rvt`, and 3D IFC boolean mesh checks rely on task-container libraries invoked via `bash` or MCP servers rather than heavy binaries inside `/opt/harness`.
- **Engineering scope**: Deterministic calculators flag missing inputs as `uncertain` and never fabricate soil, fault-current, or material specs; they do not substitute for licensed PE review, FEA/CFD solvers, or code-stamped certification.
- **Physical execution disabled**: `PHYSICAL_EXECUTION_ENABLED = False` unconditionally across `megas/adapters/base.py` and `megas/adapters/amretra_os.py`.
