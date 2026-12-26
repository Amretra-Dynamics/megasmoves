# Known Limitations and External Blockers

Updated: 2026-12-26. See [master-development-ledger.md](master-development-ledger.md) and [progress-ledger.md](progress-ledger.md) for exact command evidence and verification taxonomy.

## Resolved Environment Items

- **Docker installed & verified on `720269e`**: `docker.io` `29.1.3` (`storage=overlayfs`); real official `kit check --no-smoke --cancel-test` exited `0` (with local stub proxy for `model` — live inference NOT yet run): `[PASS] submission.yaml`, `[PASS] files: 89 files`, `[PASS] build: bundle 122 MiB, built in 76 s; image plebench-serve:deff31d08257579d`, `[PASS] model` (local stub), `[PASS] listen: websocket accepted 2 s after start`, `[PASS] cancel: done within 10 s of the cancel`.
- **Linux storage expanded**: `96G` free (`678G` total, `582G` used, `86%`). RAM headroom remains tight (`5.0Gi` available / `30Gi` total, swap `4.0Gi` full) — keep PLE `--trials 1`.
- **Hugging Face gated dataset access GRANTED**: `google/physical-engineerings-last-exam` (`956 MB`, commit `a10b6d1`) access request approved on the signed-in HF account.
- **Kaggle competition rules ACCEPTED**: deadline confirmed Jan 6, 2027 05:29 GMT+5:30.
- **`uv` installed** (user-space): `uv 0.11.23 (x86_64-unknown-linux-gnu)`.
- **`harbor` installed** (user-space): `0.20.0` (with `websockets==15.0.1`).
- **Permanent repo location**: moved from temporary Antigravity scratch storage to `/home/devone/Projects/megas-moves-physical` (private regressions at `/home/devone/Projects/megas-physical-private-regressions`); relocated `.venv/bin/*` and `pyvenv.cfg` repaired and verified.
- **DevNetSim source located**: pure-stdlib `devnetsim/simulation.py` found at `/home/devone/Documents/ChatGPT/devnetsim` (integrated read-only in the private regression suite; zero Qt dependency).
- **MatterPkg schema reconciled**: `matterpkg.engineering/3` renamed to canonical base `schema: 2` + `extension: "amretra.engineering/1-draft"` (`matterpkg/README.md`).

## Remaining External Blockers Requiring Owner Action

1. **Hugging Face read token (`HF_TOKEN`)**
   - Gated access to `google/physical-engineerings-last-exam` is **granted**, but creating a token at `https://huggingface.co/settings/tokens` redirected to Hugging Face's protected password confirmation page (`/security-checkup`).
   - Owner action: confirm password in the open Chrome tab, create a read-only token, and store it as `HF_TOKEN=...` in an uncommitted `local.env` (or save to Megas Credentials vault).
2. **Zero-cost dev inference key (`MODEL_API_KEY`) or Vertex AI billing decision**
   - Live Kaggle Evaluation (2026-12-26) explicitly confirms **no Google Cloud / Vertex AI billing account is required for local dev**: any self-hosted open-weight or personal API model may generate dev `artifacts/`.
   - A `GroqCloud Megas Auto free inference` entry exists in Megas Credentials (`authorized_scope`, no secret extracted or printed). The local host has no GPU, no local LLM server binary, and only `5.0Gi` available RAM.
   - Owner action: export your permitted free-tier `MODEL_API_KEY` into `local.env` outside the repo (or choose a GCP project + authorize budget if running `google-cloud/*` via `kit/model_proxy/start.sh`). No paid APIs were purchased or enabled, and Kaggle notebooks are not used as inference tunnels.
3. **Kaggle CLI credentials missing (browser rules already accepted!)**
   - Verified in Chrome: signed in on Kaggle, competition rules **already accepted** (`"You have accepted the rules for this competition. Good luck!"`), deadline confirmed **Jan 6, 2027 at 5:29 AM GMT+5:30** (`13 days to go`).
   - Also confirmed from live Kaggle Overview: final entry requires a **Kaggle Writeup (≤ 2,000 words)** covering all 5 Stage 1 rubric criteria, a cover image, 3 figures (architecture diagram, score-vs-cost plot, failure breakdown on 29 dev tasks), GitHub repo URL + 40-char commit SHA, `Apache-2.0` or `MIT` `LICENSE`, unpacked `artifacts/`, passing `kit check` and `kit artifacts`, and `ple-submission` GitHub App if private during competition.
   - Note: Kaggle Overview text says "11 `google-cloud/*` models" while `google-research/ple` `40357c9` (Dec 21) added `gemini-helium` as the 12th — see [model-list-reconciliation.md](model-list-reconciliation.md).
   - CLI status: `kaggle` CLI `2.2.5` is installed, `/home/devone/.config/kaggle` is empty (API calls require `kaggle auth login` or `KAGGLE_API_TOKEN`). `gh` CLI is already signed in as `abhinavmusrif`.
   - Owner action: run `kaggle auth login` (if CLI submission/polling is desired). Submission target: dedicated branch `ple-submission` in existing public `Amretra-Dynamics/megasmoves` repository (do not create a new repo).

## Known Technical Limitations

- **No `artifacts/` folder yet**: `kit artifacts` reports `REFUSED — 0 of 29 dev tasks usable, 29 missing`. Artifacts must be generated genuinely by `uv run python eval/run.py` once blockers 1–3 clear.
- **No live model evaluation yet**: All runtime tests and private industrial workflows executed to date use deterministic scripted mock providers (`scripted_mock_provider` / `scripted_deterministic_workflow`). Model quality comparison across the 12 eligible `google-cloud/*` models remains pending.
- **OpenAI Responses API**: `megas/models/provider.py` uses OpenAI-compatible Chat Completions streaming; Responses API fallback is not implemented because none of the 12 approved `google-cloud/*` models require it.
- **Native CAD / OCR limits**: `megas/context/extractors.py` extracts text/tables/formulas from `.pdf` (`pypdf`), `.docx` (`python-docx`), `.xlsx`/`.xlsm` (`openpyxl`), `.csv`, and `.json`. Scanned/image-only PDFs, native `.dwg`/`.rvt`, and 3D IFC boolean mesh checks rely on task-container libraries invoked via `bash` or MCP servers rather than heavy binaries inside `/opt/harness`.
- **Engineering scope**: Deterministic calculators flag missing inputs as `uncertain` and never fabricate soil, fault-current, or material specs; they do not substitute for licensed PE review, FEA/CFD solvers, or code-stamped certification.
- **Physical execution disabled**: `PHYSICAL_EXECUTION_ENABLED = False` unconditionally across `megas/adapters/base.py` and `megas/adapters/amretra_os.py`.
