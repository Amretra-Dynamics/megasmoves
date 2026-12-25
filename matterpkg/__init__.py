"""MatterPkg Python-compatible runtime, deterministic resolver, and bundled engineering packages.

Preserves compatibility with Amretra-Dynamics/MatterPkg (Apache-2.0, commit db16f23):
  - Schema 1 & 2 workcell capability/evidence checks (`matterpkg.runtime.compat`)
  - Canonical SHA-256 lockfiles (`matterpkg.fixture-lock/1` and `matterpkg.engineering-lock/1`)
  - Schema 3 engineering capability packages (`matterpkg.engineering/3`)
"""

__all__ = ["runtime", "resolver", "packages"]
