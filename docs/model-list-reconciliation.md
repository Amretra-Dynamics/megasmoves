# Model List Reconciliation (`AGENTS.md` vs Kaggle vs `google-research/ple`)

Checked live on **2026-12-23 / 2026-12-26** on Kaggle:

| Source | Models Listed | Status |
|---|---|---|
| `https://ple-bench.com/agents.md` (saved verbatim as `AGENTS.md`) | 8 models (`claude-opus-5-5`, `gemini-3.1-pro-preview`, `gemini-3.8-flash`, `gemini-4-argon`, `gemma-4-26b`, `glm-5.2`, `gpt-oss-120b`, `llama-4-maverick`) | Static older snapshot |
| `https://ple-bench.com/competition/guide` | Same 8 models | Static older snapshot |
| Live Kaggle Evaluation prose (`overview/evaluation`, checked 2026-12-26) | Minimum Requirements item 3 says "one of the 8 official `google-cloud/<id>` models"; explicitly allows local open-weight or personal API models to generate dev `artifacts/` | Slightly stale count prose |
| Live Kaggle Overview & Sponsored Models table (`overview/evaluation`, checked 2026-12-26) | **11 models**: adds `gemini-4-carbon`, `gemini-4-neon`, `gemini-4-hydrogen` post-launch; does not yet list `gemini-helium` | 1 commit behind `40357c9` |
| `https://github.com/google-research/ple` @ `40357c967e22240509792623c54ffd4a61e044d3` (2026-12-21, `kit/models.py`, `docs/models.md`, `kit/model_proxy/config.yaml`) | **12 models**: the 11 above + `gemini-helium` | Latest upstream commit (verified via `ls-remote` 2026-12-26) |

## Operational Decision

1. `AGENTS.md` is preserved verbatim from `https://ple-bench.com/agents.md`.
2. `megas/models/provider.py` supports **all 12** `google-cloud/*` models cleanly with zero code changes.
3. Because the Kaggle Overview/Evaluation table lists **11** models while `google-research/ple` HEAD (`40357c9`, Dec 21) added the 12th (`gemini-helium`), confirm on Kaggle Discussion before final submission whether `google-cloud/gemini-helium` is accepted for Stage 2 judging — and compare models empirically using zero-cost/authorized endpoints first (Kaggle Evaluation explicitly allows any self-hosted open-weight or personal API model for generating dev `artifacts/`).
4. `google-cloud/gemini-helium` in `submission.yaml` is **provisional** — it has NOT yet been benchmarked or selected as strongest.

## Live Stage 1 Writeup Rubric (Captured 2026-12-26)

| Criterion | Points | Requirement |
|---|---|---|
| 1. Insight & Failure Analysis | 25 | Dev-set failure breakdown & root-cause insights |
| 2. Engineering Reasoning | 25 | General-purpose engineering harness methodology |
| 3. Cross-Model Generalizability | 15 | ≥2 models (incl. local open-weight or personal APIs), accuracy vs token cost |
| 4. Efficiency & Scaling | 20 | Score vs compute budget plot, plateau & remaining headroom |
| 5. Clarity & Visuals | 15 | For ML researchers; headline finding near top; 3 figures; < 2,000 words |
| **Total** | **100** | Top 100 advance to Stage 2 (56 hidden tasks: 6 Struct, 9 Civil, 18 Elec, 23 Mech) |
