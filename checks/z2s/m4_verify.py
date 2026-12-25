"""Z2S container-side M4 verification script.

Run inside the Z2S `shiqu` container after uploading 0.4.0:
  python /shiqu/m4_verify.py
Verifies:
1. 24-source catalog two-round collection using container's native DNS (isolated temp dir).
2. Retention cleanup + bounded media cache + consistent backup + safe isolated restore drill.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, "/app")
sys.path.insert(0, "/shiqu")

from checks.verify_catalog import verify_catalog
from checks.verify_restore import run_drill


def main() -> int:
    catalog = Path("/app/catalog/sources.json")
    if not catalog.is_file():
        catalog = Path("/shiqu/catalog/sources.json")
    print("=== [1/2] Z2S NATIVE DNS CATALOG VERIFY ===")
    rc1 = verify_catalog(str(catalog), use_doh=False, sample_links=6)
    print("=== [2/2] Z2S CLEANUP & BACKUP/RESTORE DRILL ===")
    rc2 = run_drill()
    print(f"Z2S M4 VERIFY catalog_rc={rc1} restore_rc={rc2}")
    return 0 if (rc1 == 0 and rc2 == 0) else 1


if __name__ == "__main__":
    raise SystemExit(main())
