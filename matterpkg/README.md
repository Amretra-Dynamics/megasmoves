# MatterPkg Integration & Extension Note

This package aligns with canonical **`Amretra-Dynamics/MatterPkg`** (`db16f23`, Apache-2.0):

- **Canonical compatibility (`matterpkg/runtime/compat.py`)**: Python port of `src/matterpkg.mjs` (schema 1 & 2 workcell resolution, load-evidence provenance, `run_fixture`, `verify_task_outcome`), `src/admission.mjs` (`admit_placement`), `src/native.mjs` (`canonical_json`, `native_identity_digest`, `verify_native_identity`), and `src/lock.mjs` (`matterpkg.fixture-lock/1`, verified byte-for-byte against Node.js).
- **Proposed engineering extension (`matterpkg/runtime/schema.py`)**: Uses `schema: 2` envelope metadata paired with `"extension": "amretra.engineering/1-draft"` and `"format": "matterpkg.engineering-extension/1-draft"`. **This is a proposed backwards-compatible extension draft, not yet merged upstream into `Amretra-Dynamics/MatterPkg`.** It does NOT replace canonical schema 1/2 or introduce an incompatible competing lock format.
- Each capability package binds its canonical `identityDigest` (`sha256:<hex>`) over `id`, `version`, `discipline`, `operations`, `dependencies`, and `resources`, matching `src/native.mjs`.
- All 14 engineering capability packages run strictly offline with `requiresPhysical: false`.
