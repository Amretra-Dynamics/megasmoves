# Model List Reconciliation (`AGENTS.md` vs Kaggle vs `google-research/ple`)

Checked live on **2026-12-23 / 2026-12-24** on Kaggle:

| Source | Models Listed | Status |
|---|---|---|
| `https://ple-bench.com/agents.md` (saved verbatim as `AGENTS.md`) | 8 models (`claude-opus-5-5`, `gemini-3.1-pro-preview`, `gemini-3.8-flash`, `gemini-4-argon`, `gemma-4-26b`, `glm-5.2`, `gpt-oss-120b`, `llama-4-maverick`) | Static older snapshot |
| `https://ple-bench.com/competition/guide` | Same 8 models | Static older snapshot |
| Live Kaggle Overview (`physical-engineerings-last-exam`, checked 2026-12-24) | Text states "11 Google-sponsored foundation models" | Likely 1 commit behind `40357c9` (prior to Gemini Helium addition) |
| `https://github.com/google-research/ple` @ `40357c967e22240509792623c54ffd4a61e044d3` (2026-12-21, `kit/models.py`, `docs/models.md`, `kit/model_proxy/config.yaml`) | **12 models**: the 8 above + `gemini-4-carbon`, `gemini-4-neon`, `gemini-4-hydrogen`, `gemini-helium` | Latest upstream commit (`"Add Gemini Helium and point rules to Kaggle."`) |

## Operational Decision

1. `AGENTS.md` is preserved verbatim from `https://ple-bench.com/agents.md`.
2. `megas/models/provider.py` supports **all 12** `google-cloud/*` models cleanly with zero code changes.
3. Because the Kaggle Overview text still says "11" while `google-research/ple` HEAD (`40357c9`, Dec 21) added the 12th model (`gemini-helium`), confirm on Kaggle before final submission whether `google-cloud/gemini-helium` is accepted for judging — and compare models empirically once Docker, HF gated access, and Vertex billing are enabled.
4. `google-cloud/gemini-helium` in `submission.yaml` is **provisional** — it has NOT yet been benchmarked or selected as strongest.
