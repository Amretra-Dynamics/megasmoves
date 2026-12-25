# Copyright 2026 Amretra Dynamics
"""Verbatim vendored pure-Python software utilities reused from Megas Moves Digital.

Why vendored: the Kaggle PLE evaluation harness (`/opt/harness`) runs offline in
an isolated container and cannot import `/home/devone/Projects/megasmoves` at
runtime. Exact SHA-256 digests are pinned in `UPSTREAM_LOCK.json` and verified by
`scripts/check_upstream_drift.py` so these files never silently drift or get
reimplemented.

Do NOT place Megas Moves Digital reasoning, planning, or orchestration code here.
"""
