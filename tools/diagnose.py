r"""Explain every conflict and coverage gap of a month, with root causes, and save them as CSV files.

Read-only: it never changes the database.

    python tools/diagnose.py 2027 1          (PowerShell: python tools\diagnose.py 2027 1)

Writes diagnostics/conflicts_YYYY-MM.csv and diagnostics/gaps_YYYY-MM.csv and prints a summary.
"""
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from database.db import DATABASE_URL, SessionLocal  # noqa: E402
from services import reports  # noqa: E402
from scheduler.validation import coverage_report, coverage_summary, detect_conflicts  # noqa: E402


def main(year, month):
    out = ROOT / "diagnostics"
    out.mkdir(exist_ok=True)
    db = SessionLocal()
    try:
        conflicts = detect_conflicts(db, year, month)
        cov = coverage_report(db, year, month)
        gaps = [r for r in cov if r["status"] == "Gap"]
        s = coverage_summary(cov)
        print(f"Database: {DATABASE_URL.split('///')[-1]}")
        print(f"Month {year}-{month:02d}: coverage {s['coverage_pct']}%  |  conflicts {len(conflicts)}  |  gaps {len(gaps)}  |  open process-days {s['process_days']}")
        print("\nCONFLICTS by rule:", dict(Counter(c["type"] for c in conflicts)) or "none")
        for c in conflicts[:25]:
            print(f"  - {c['date']} {c['employee']} (id {c['employee_id']}) {c['brand']}/{c['process']}: {c['reason']}\n      root cause: {c['root_cause']}")
        if len(conflicts) > 25:
            print(f"  ... {len(conflicts) - 25} more (see CSV)")
        print("\nGAPS by reason:")
        for k, v in Counter(g["reason_category"] for g in gaps).most_common():
            print(f"  {v:4d}  {k}")
        print("GAPS by brand:", dict(Counter(g["brand"] for g in gaps)))
        print("Gaps that had an eligible/available employee or Active backup (would be a scheduler bug):",
              sum(1 for g in gaps if g["available_employees"] or g["backup_options"]))
        reports.conflicts_df(db, year, month).to_csv(out / f"conflicts_{year}-{month:02d}.csv", index=False)
        reports.gaps_df(db, year, month).to_csv(out / f"gaps_{year}-{month:02d}.csv", index=False)
        print(f"\nCSV files written to {out}")
    finally:
        db.close()


if __name__ == "__main__":
    y, m = (int(sys.argv[1]), int(sys.argv[2])) if len(sys.argv) > 2 else (2027, 1)
    main(y, m)
