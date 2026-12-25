import argparse
import json
import shutil
import subprocess
import sys

from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from backend.scraping.config import DISTRICTS


BASE_DIR = Path(__file__).resolve().parents[2]

RUNS_DIR = BASE_DIR / "data" / "monitoring" / "runs"


def collect(districts, limit=None, run_id=None):

    run_id = run_id or (
        datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        + "_"
        + uuid4().hex[:8]
    )

    run_dir = RUNS_DIR / run_id

    run_dir.mkdir(parents=True, exist_ok=False)

    # Create an isolated scraping workspace.

    backend_dir = run_dir / "backend"

    backend_dir.mkdir()

    (backend_dir / "__init__.py").touch()

    shutil.copytree(
        BASE_DIR / "backend" / "scraping",
        backend_dir / "scraping",
        ignore=shutil.ignore_patterns(
            "__pycache__",
            "*.pyc",
            ".env"
        )
    )

    # Execute the original scraper inside the new workspace.

    child_code = """
import json
import sys

from pathlib import Path

from backend.scraping import config
from backend.scraping.main_scraper import MainScraper

root = Path.cwd().resolve()

if config.BASE_DIR.resolve() != root:
    raise RuntimeError("Workspace isolation failed.")

if config.RAW_DATA_DIR.resolve() != root / "data" / "raw":
    raise RuntimeError("Unsafe output directory.")

print("Workspace isolation: PASSED", flush=True)

settings = json.loads(sys.argv[1])

scraper = MainScraper()

reports = scraper.run(
    districts=settings["districts"],
    refresh_ids=True,
    limit=settings["limit"]
)

Path("collection_summary.json").write_text(
    json.dumps(reports, indent=4),
    encoding="utf-8"
)

if len(reports) != len(settings["districts"]):
    sys.exit(1)

if any(r["status"] == "FAILED" for r in reports):
    sys.exit(1)

if settings["limit"] is None:
    if any(r["status"] != "SUCCESS" for r in reports):
        sys.exit(2)
"""

    settings = {
        "districts": districts,
        "limit": limit
    }

    print("=" * 60)
    print("CUROPLUS AUTOMATED MONITORING")
    print("=" * 60)

    print("Run ID:", run_id)
    print("Districts:", ", ".join(districts))
    print("Mode:", "SAMPLE TEST" if limit else "FULL COLLECTION")
    print("Workspace:", run_dir)

    result = subprocess.run(
        [
            sys.executable,
            "-c",
            child_code,
            json.dumps(settings)
        ],
        cwd=run_dir
    )

    summary_file = run_dir / "collection_summary.json"

    reports = []

    if summary_file.exists():
        reports = json.loads(
            summary_file.read_text(encoding="utf-8")
        )

    if result.returncode == 0:
        status = "SAMPLE_COMPLETED" if limit else "SUCCESS"
    elif result.returncode == 2:
        status = "PARTIAL"
    else:
        status = "FAILED"

    manifest = {
        "run_id": run_id,
        "status": status,
        "districts": districts,
        "test_mode": limit is not None,
        "limit": limit,
        "reports": reports,
        "finished_at": datetime.now(timezone.utc).isoformat()
    }

    (run_dir / "monitoring_manifest.json").write_text(
        json.dumps(manifest, indent=4),
        encoding="utf-8"
    )

    print("\n" + "=" * 60)
    print("MONITORING COLLECTION RESULT")
    print("=" * 60)

    print("Status:", status)
    print("Output:", run_dir)
    print("Existing raw records: NOT TARGETED")
    print("Existing cleaned records: NOT TARGETED")
    print("Supabase records: UNCHANGED")

    return result.returncode


def main():

    parser = argparse.ArgumentParser(
        description="CUROPLUS Monitoring Collector"
    )

    parser.add_argument(
        "--district",
        choices=list(DISTRICTS),
        default=None
    )

    parser.add_argument(
        "--limit",
        type=int,
        default=None
    )

    args = parser.parse_args()

    if args.limit is not None and args.limit <= 0:
        parser.error("--limit must be greater than zero.")

    districts = (
        [args.district]
        if args.district
        else list(DISTRICTS)
    )

    return collect(districts, args.limit)


if __name__ == "__main__":
    sys.exit(main())
