#!/usr/bin/env python3
"""Check whether local upstream checkouts drifted from UPSTREAM_LOCK.json (dev-only tool)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    repo = Path(__file__).resolve().parents[1]
    lock = json.loads((repo / "UPSTREAM_LOCK.json").read_text(encoding="utf-8"))
    report = []
    drifted = False
    for name, info in lock["upstreams"].items():
        base = Path(info.get("local_audit_path", ""))
        for item in info.get("adapted_files", []):
            src = base / item["source"]
            if not src.exists():
                report.append({"upstream": name, "source": item["source"], "status": "unavailable"})
                continue
            actual = sha256(src)
            ok = actual == item["sha256"]
            target_ok = True
            target_status = "adapted"
            if item.get("vendored_exact"):
                tgt = repo / item["target"]
                if not tgt.exists():
                    target_ok = False
                    target_status = "missing_vendor"
                else:
                    target_ok = sha256(tgt) == item["sha256"]
                    target_status = "exact_match" if target_ok else "vendor_modified"
            if not ok or not target_ok:
                drifted = True
            report.append({
                "upstream": name,
                "source": item["source"],
                "target": item["target"],
                "mode": target_status,
                "status": "match" if (ok and target_ok) else "drifted",
            })
    print(json.dumps({"drifted": drifted, "files": report}, indent=2))
    if drifted:
        sys.exit(1)


if __name__ == "__main__":
    main()
