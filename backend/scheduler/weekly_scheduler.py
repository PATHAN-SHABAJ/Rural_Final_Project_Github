import argparse
import csv
import json

from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from backend.scraping.config import (
    DISTRICTS,
    HOSPITAL_COLUMNS,
    DOCTOR_COLUMNS
)

from backend.database.connection import get_connection

from backend.scheduler.monitoring_collector import collect

from backend.scheduler.change_detector import detect_changes

from backend.scheduler.database_sync import synchronize


BASE_DIR = Path(__file__).resolve().parents[2]

RUNS_DIR = BASE_DIR / "data" / "monitoring" / "runs"


def write_csv(path, columns, rows):

    with path.open(
        "w",
        encoding="utf-8-sig",
        newline=""
    ) as file:

        writer = csv.DictWriter(
            file,
            fieldnames=columns
        )

        writer.writeheader()
        writer.writerows(rows)


def prepare_baseline(districts, output_dir):

    with closing(get_connection()) as connection:

        with connection.cursor() as cursor:

            for district in districts:

                cursor.execute("""
                    SELECT id
                    FROM public.import_runs

                    WHERE source_system = 'WJHS_MONITORING'
                    AND status = 'SUCCESS'
                    AND is_complete_snapshot = TRUE
                    AND import_scope->'districts' ? %s

                    ORDER BY completed_at DESC, id DESC

                    LIMIT 1

                """, (district,))

                previous = cursor.fetchone()

                if previous is None:

                    print(
                        district,
                        "| Baseline: ORIGINAL RAW DATA"
                    )

                    continue

                cursor.execute("""
                    SELECT record_type, record_data
                    FROM public.source_snapshots

                    WHERE import_run_id = %s
                    AND record_data->>'district' = %s

                    AND record_type IN (
                        'MONITORING_HOSPITAL_RAW',
                        'MONITORING_DOCTOR_RAW'
                    )

                """, (
                    previous[0],
                    district
                ))

                hospitals = []
                doctors = []

                for record_type, data in cursor.fetchall():

                    if record_type == "MONITORING_HOSPITAL_RAW":
                        hospitals.append(data["record"])

                    else:
                        doctors.append(data["record"])

                if not hospitals:
                    raise RuntimeError(
                        f"Latest baseline is invalid: {district}"
                    )

                folder = output_dir / district

                folder.mkdir(parents=True, exist_ok=True)

                write_csv(
                    folder / "raw_hospitals.csv",
                    HOSPITAL_COLUMNS,
                    hospitals
                )

                write_csv(
                    folder / "raw_doctors.csv",
                    DOCTOR_COLUMNS,
                    doctors
                )

                print(
                    district,
                    "| Baseline: LATEST DATABASE SNAPSHOT"
                )


def process_run(run_id, apply=False):

    manifest = json.loads(
        (
            RUNS_DIR / run_id / "monitoring_manifest.json"
        ).read_text(encoding="utf-8")
    )

    with TemporaryDirectory() as temporary:

        baseline_dir = Path(temporary)

        prepare_baseline(
            manifest["districts"],
            baseline_dir
        )

        detect_changes(
            run_id,
            baseline_root=baseline_dir
        )

        synchronize(
            run_id,
            apply=apply
        )


def weekly_run(districts):

    failures = []

    for district in districts:

        run_id = (
            datetime.now(timezone.utc)
            .strftime("%Y%m%d_%H%M%S")
            + "_"
            + uuid4().hex[:8]
        )

        print("\nMonitoring district:", district)

        result = collect(
            districts=[district],
            run_id=run_id
        )

        if result != 0:

            failures.append(district)

            manifest = json.loads(
                (
                    RUNS_DIR / run_id
                    / "monitoring_manifest.json"
                ).read_text(encoding="utf-8")
            )

            reports = manifest["reports"]

            print(
                "Collection incomplete. Previous baseline preserved:",
                district
            )

            if (
                result != 2
                or not reports
                or any(
                    report.get("access_blocked") is not False
                    for report in reports
                )
            ):

                print("Stopping further collection.")
                break

            continue

        process_run(
            run_id,
            apply=True
        )

    print("\nIncomplete or failed districts:", failures)

    return 1 if failures else 0


def main():

    parser = argparse.ArgumentParser(
        description="CUROPLUS Weekly Monitoring"
    )

    parser.add_argument("--run-id")

    parser.add_argument(
        "--district",
        choices=list(DISTRICTS)
    )

    parser.add_argument(
        "--apply",
        action="store_true"
    )

    args = parser.parse_args()

    print("=" * 60)
    print("CUROPLUS WEEKLY AUTOMATION")
    print("=" * 60)

    if args.run_id:

        if args.apply:
            parser.error(
                "Existing run tests must use rollback mode."
            )

        process_run(
            args.run_id,
            apply=False
        )

        print("Weekly pipeline test: COMPLETED")

        return 0

    if not args.apply:
        parser.error(
            "Use --run-id for testing or --apply for full collection."
        )

    districts = (
        [args.district]
        if args.district
        else list(DISTRICTS)
    )

    return weekly_run(districts)


if __name__ == "__main__":
    raise SystemExit(main())
