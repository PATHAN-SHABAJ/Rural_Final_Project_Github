import argparse
import csv
import json
import hashlib

from contextlib import closing
from pathlib import Path
from uuid import uuid5, NAMESPACE_URL

from psycopg2.extras import Json

from backend.database.connection import get_connection


BASE_DIR = Path(__file__).resolve().parents[2]

RUNS_DIR = BASE_DIR / "data" / "monitoring" / "runs"

SOURCE = "WJHS_MONITORING"


def fingerprint(data):

    return hashlib.sha256(
        json.dumps(
            data,
            sort_keys=True,
            ensure_ascii=False
        ).encode("utf-8")
    ).hexdigest()


def read_csv(path):

    with path.open(
        encoding="utf-8-sig",
        newline=""
    ) as file:

        return list(csv.DictReader(file))


def save_snapshot(cursor, import_id, record_type, data):

    cursor.execute("""
        INSERT INTO public.source_snapshots (
            import_run_id,
            record_type,
            source_record_key,
            record_data
        )
        VALUES (%s, %s, %s, %s)

        ON CONFLICT (
            import_run_id,
            record_type,
            source_record_key
        )
        DO NOTHING

    """, (
        import_id,
        record_type,
        fingerprint(data),
        Json(data)
    ))

    return cursor.rowcount


def find_hospital(cursor, external_id):

    cursor.execute("""
        SELECT hospital_id
        FROM public.hospital_sources
        WHERE source_system = 'WJHS'
        AND external_hospital_id = %s
    """, (external_id,))

    row = cursor.fetchone()

    return row[0] if row else None


def synchronize(run_id, apply=False):

    if Path(run_id).name != run_id:
        raise ValueError("Invalid run ID")

    run_dir = RUNS_DIR / run_id

    manifest = json.loads(
        (run_dir / "monitoring_manifest.json")
        .read_text(encoding="utf-8")
    )

    report = json.loads(
        (run_dir / "change_report.json")
        .read_text(encoding="utf-8")
    )

    if manifest["run_id"] != run_id:
        raise RuntimeError("Manifest mismatch")

    if report["run_id"] != run_id:
        raise RuntimeError("Change report mismatch")

    if manifest["status"] not in (
        "SUCCESS",
        "SAMPLE_COMPLETED"
    ):
        raise RuntimeError("Collection not suitable for synchronization")

    if apply and (
        manifest["test_mode"]
        or manifest["status"] != "SUCCESS"
    ):
        raise RuntimeError(
            "Only complete production collections can be saved."
        )

    import_id = str(
        uuid5(
            NAMESPACE_URL,
            SOURCE + ":" + run_id
        )
    )

    summary = {
        "hospital_snapshots": 0,
        "doctor_snapshots": 0,
        "change_snapshots": 0,
        "change_logs": 0,
        "review_requests": 0,
        "unmatched_hospital_changes": 0
    }

    print("=" * 60)
    print("CUROPLUS DATABASE SYNCHRONIZATION")
    print("=" * 60)

    print("Mode:", "APPLY" if apply else "ROLLBACK TEST")

    with closing(get_connection()) as connection:

        try:

            with connection.cursor() as cursor:

                cursor.execute("""
                    INSERT INTO public.import_runs (
                        id,
                        source_system,
                        import_scope,
                        status,
                        is_complete_snapshot
                    )
                    VALUES (%s, %s, %s, 'RUNNING', %s)

                    ON CONFLICT (id) DO NOTHING

                    RETURNING id

                """, (
                    import_id,
                    SOURCE,
                    Json({
                        "run_id": run_id,
                        "districts": manifest["districts"],
                        "test_mode": manifest["test_mode"]
                    }),
                    not manifest["test_mode"]
                    and manifest["status"] == "SUCCESS"
                ))

                if cursor.fetchone() is None:

                    print("Monitoring run already processed.")
                    return

                # SAVE ORIGINAL SOURCE RECORDS

                for district_report in manifest["reports"]:

                    district = district_report["district"]

                    folder = (
                        run_dir / "data" / "raw" / district
                    )

                    if manifest["test_mode"]:
                        folder = folder / "test_run"

                    prefix = (
                        ""
                        if district_report["status"] == "SUCCESS"
                        else "partial_"
                    )

                    hospitals = read_csv(
                        folder / (prefix + "raw_hospitals.csv")
                    )

                    doctors = read_csv(
                        folder / (prefix + "raw_doctors.csv")
                    )

                    for row in hospitals:

                        summary["hospital_snapshots"] += save_snapshot(
                            cursor,
                            import_id,
                            "MONITORING_HOSPITAL_RAW",
                            {"district": district, "record": row}
                        )

                    for row in doctors:

                        summary["doctor_snapshots"] += save_snapshot(
                            cursor,
                            import_id,
                            "MONITORING_DOCTOR_RAW",
                            {"district": district, "record": row}
                        )

                # SAVE DETECTED CHANGES

                for change in report["changes"]:

                    summary["change_snapshots"] += save_snapshot(
                        cursor,
                        import_id,
                        "MONITORING_CHANGE",
                        change
                    )

                    hospital_id = find_hospital(
                        cursor,
                        change["hospital_id"]
                    )

                    if hospital_id is None:

                        summary["unmatched_hospital_changes"] += 1

                        # Preserve evidence without creating
                        # an unverified public hospital.

                        continue

                    review_key = (
                        SOURCE + ":" + fingerprint(change)
                    )

                    cursor.execute("""
                        INSERT INTO public.data_reviews (
                            hospital_id,
                            review_key,
                            review_type,
                            issue_code,
                            review_details,
                            status
                        )
                        VALUES (
                            %s, %s, 'MONITORING',
                            %s, %s, 'PENDING'
                        )

                        ON CONFLICT (review_key)
                        DO NOTHING

                        RETURNING id

                    """, (
                        hospital_id,
                        review_key,
                        change["change_type"],
                        Json({
                            **change,
                            "import_run_id": import_id,
                            "requires_verification": True
                        })
                    ))

                    review = cursor.fetchone()

                    if review is None:
                        continue

                    summary["review_requests"] += 1

                    change_type = (
                        "ADDED"
                        if change["change_type"] in (
                            "NEW_DOCTOR_OBSERVED",
                            "DOCTOR_SPECIALIZATION_ADDED",
                            "SPECIALIZATION_NEWLY_OBSERVED",
                            "HOSPITAL_NEWLY_OBSERVED"
                        )
                        else "UPDATED"
                    )

                    cursor.execute("""
                        INSERT INTO public.data_change_log (
                            hospital_id,
                            import_run_id,
                            entity_type,
                            entity_key,
                            change_type,
                            new_data,
                            source_system
                        )
                        VALUES (
                            %s, %s, %s,
                            %s, %s, %s, %s
                        )

                    """, (
                        hospital_id,
                        import_id,
                        "SOURCE_OBSERVATION",
                        Json({
                            "external_hospital_id":
                                change["hospital_id"]
                        }),
                        change_type,
                        Json({
                            **change,
                            "verification_status": "PENDING"
                        }),
                        SOURCE
                    ))

                    summary["change_logs"] += 1

                # COMPLETE THE MONITORING RUN

                cursor.execute("""
                    UPDATE public.import_runs

                    SET status = 'SUCCESS',
                        import_summary = %s,
                        completed_at = now()

                    WHERE id = %s

                """, (
                    Json(summary),
                    import_id
                ))

            if apply:

                connection.commit()

                print("Database synchronization: SAVED")

            else:

                connection.rollback()

                print("Database synchronization test: PASSED")
                print("Test transaction: ROLLED BACK")

            for key, value in summary.items():

                print(f"{key}: {value}")

            print("Canonical hospital records: UNCHANGED")
            print("Canonical doctor records: UNCHANGED")
            print("Automatic deletion: DISABLED")
            print("Automatic publication: DISABLED")

        except Exception:

            connection.rollback()

            raise


if __name__ == "__main__":

    parser = argparse.ArgumentParser()

    parser.add_argument("--run-id", required=True)

    parser.add_argument(
        "--apply",
        action="store_true"
    )

    args = parser.parse_args()

    synchronize(
        args.run_id,
        args.apply
    )
