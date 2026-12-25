import argparse
import hashlib
import json

from uuid import uuid4
from datetime import datetime, timezone
from collections import defaultdict, Counter
from contextlib import closing

from psycopg2.extras import Json, execute_values

from backend.database.connection import get_connection

from backend.database.data_validation import (
    load_and_validate,
    normalize,
    hospital_key,
    doctor_key
)


# ==========================================
# 1. DATABASE TABLE INSERTION ORDER
# ==========================================

TABLE_ORDER = [
    "import_runs",
    "districts",
    "localities",
    "specializations",
    "hospitals",
    "hospital_sources",
    "hospital_doctors",
    "doctor_sources",
    "hospital_specializations",
    "doctor_specializations",
    "missing_doctor_records",
    "source_snapshots",
    "data_reviews"
]


# ==========================================
# 2. COMMON FUNCTIONS
# ==========================================

def new_id():
    return str(uuid4())


def current_time():
    return datetime.now(timezone.utc)


def optional_text(value):

    value = str(value or "").strip()

    return value or None


def optional_integer(value):

    value = optional_text(value)

    return int(value) if value else None


def stable_key(*values):

    content = json.dumps(
        values,
        ensure_ascii=False,
        sort_keys=True
    )

    return hashlib.sha256(
        content.encode("utf-8")
    ).hexdigest()


def source_name(row):

    return row["data_source"].strip()


def has_value(row, field):

    return bool(
        str(row.get(field, "")).strip()
    )


# ==========================================
# 3. PREPARE IMPORT DATA
# ==========================================

def prepare_import(data, state_name):

    plan = defaultdict(list)

    run_id = new_id()

    district_ids = {}
    locality_ids = {}
    specialization_ids = {}
    hospital_ids = {}
    doctor_ids = {}

    missing_occurrences = Counter()

    def add(table, **values):

        plan[table].append(values)

    def snapshot(record_type, record_key, row):

        add(
            "source_snapshots",
            id=new_id(),
            import_run_id=run_id,
            record_type=record_type,
            source_record_key=record_key,
            record_data=Json(row)
        )

    def review(
        hospital_id,
        review_key,
        review_type,
        issue_code,
        row,
        doctor_id=None
    ):

        add(
            "data_reviews",
            id=new_id(),
            hospital_id=hospital_id,
            doctor_id=doctor_id,
            review_key=review_key,
            review_type=review_type,
            issue_code=issue_code,
            review_details=Json(row),
            status="PENDING"
        )

    # ======================================
    # 4. SPECIALIZATION MASTER
    # ======================================

    for row in data["specializations"]:

        code = row["specialization_id"].strip()

        spec_id = new_id()

        specialization_ids[code] = spec_id

        add(
            "specializations",
            id=spec_id,
            specialization_code=code,
            specialization_name=row[
                "specialization_name"
            ].strip(),
            category_type=row["category_type"].strip()
        )

        snapshot(
            "SPECIALIZATION_MASTER",
            stable_key(code),
            row
        )

    # ======================================
    # 5. HOSPITALS AND LOCATION MASTER DATA
    # ======================================

    for district_folder, batch in data["batches"].items():

        for row in batch["hospitals"]:

            external_id = hospital_key(row)

            hospital_id = new_id()

            hospital_ids[external_id] = hospital_id

            district_name = row["district"].strip()

            city_name = row["city"].strip()

            proposed_district = row[
                "proposed_district"
            ].strip()

            location_status = row[
                "location_status"
            ].strip()

            district_conflict = (
                bool(proposed_district)
                and normalize(proposed_district)
                != normalize(district_name)
            )

            locality_id = None

            if district_name:

                dkey = normalize(district_name)

                if dkey not in district_ids:

                    district_ids[dkey] = new_id()

                    add(
                        "districts",
                        id=district_ids[dkey],
                        district_name=district_name,
                        state_name=state_name
                    )

                # Do not assign an unresolved
                # city to the wrong district.

                if city_name and not district_conflict:

                    lkey = (
                        dkey,
                        normalize(city_name)
                    )

                    if lkey not in locality_ids:

                        locality_ids[lkey] = new_id()

                        add(
                            "localities",
                            id=locality_ids[lkey],
                            district_id=district_ids[dkey],
                            locality_name=city_name
                        )

                    locality_id = locality_ids[lkey]

            if not locality_id:

                location_status = "PENDING_VERIFICATION"

            add(
                "hospitals",
                id=hospital_id,
                hospital_name=row["hospital_name"].strip(),
                hospital_type=row["hospital_type"].strip(),
                locality_id=locality_id,
                full_address=optional_text(
                    row.get("full_address")
                ),
                contact_number=optional_text(
                    row.get("contact_number")
                ),
                established_year=optional_integer(
                    row.get("established_year")
                ),
                location_status=location_status,
                publication_status="DRAFT"
            )

            source_key = stable_key(
                source_name(row),
                external_id
            )

            add(
                "hospital_sources",
                id=new_id(),
                hospital_id=hospital_id,
                source_system=source_name(row),
                external_hospital_id=external_id,
                source_data=Json(row),
                collected_at=optional_text(
                    row.get("collected_at")
                )
            )

            snapshot(
                "HOSPITAL",
                source_key,
                row
            )

            requires_review = (
                district_conflict
                or not locality_id
                or not has_value(row, "full_address")
                or has_value(row, "review_flags")
                or has_value(row, "hospital_quality_flags")
                or has_value(row, "duplicate_review_flags")
            )

            if requires_review:

                issue = (
                    "DISTRICT_CONFLICT"
                    if district_conflict
                    else "HOSPITAL_QUALITY_REVIEW"
                )

                review(
                    hospital_id,
                    stable_key("HOSPITAL_REVIEW", source_key),
                    "HOSPITAL",
                    issue,
                    row
                )

    # ======================================
    # 6. DOCTOR RECORDS
    # ======================================

    for batch in data["batches"].values():

        for row in batch["doctors"]:

            dkey = doctor_key(row)

            doctor_id = new_id()

            doctor_ids[dkey] = doctor_id

            hospital_id = hospital_ids[
                hospital_key(row)
            ]

            add(
                "hospital_doctors",
                id=doctor_id,
                hospital_id=hospital_id,
                doctor_name=row["doctor_name"].strip(),
                is_active=True
            )

            source_key = stable_key(
                source_name(row),
                *dkey
            )

            add(
                "doctor_sources",
                id=new_id(),
                doctor_id=doctor_id,
                source_system=source_name(row),
                source_record_key=source_key,
                source_data=Json(row),
                collected_at=optional_text(
                    row.get("collected_at")
                )
            )

            snapshot(
                "DOCTOR",
                source_key,
                row
            )

            if has_value(row, "doctor_quality_flags"):

                review(
                    hospital_id,
                    stable_key("DOCTOR_REVIEW", source_key),
                    "DOCTOR",
                    "DOCTOR_QUALITY_REVIEW",
                    row,
                    doctor_id=doctor_id
                )

    # ======================================
    # 7. HOSPITAL SPECIALIZATION RELATIONS
    # ======================================

    for batch in data["batches"].values():

        for row in batch["hospital_specializations"]:

            external_id = hospital_key(row)

            code = row["specialization_id"].strip()

            add(
                "hospital_specializations",
                hospital_id=hospital_ids[external_id],
                specialization_id=specialization_ids[code],
                is_active=True,
                source_data=Json(row)
            )

            snapshot(
                "HOSPITAL_SPECIALIZATION",
                stable_key(
                    source_name(row),
                    external_id,
                    code
                ),
                row
            )

    # ======================================
    # 8. DOCTOR SPECIALIZATION RELATIONS
    # ======================================

    for batch in data["batches"].values():

        for row in batch["doctor_specializations"]:

            external_id = hospital_key(row)

            dkey = doctor_key(row)

            code = row["specialization_id"].strip()

            add(
                "doctor_specializations",
                hospital_id=hospital_ids[external_id],
                doctor_id=doctor_ids[dkey],
                specialization_id=specialization_ids[code],
                is_active=True,
                source_data=Json(row)
            )

            snapshot(
                "DOCTOR_SPECIALIZATION",
                stable_key(
                    source_name(row),
                    *dkey,
                    code
                ),
                row
            )

    # ======================================
    # 9. MISSING DOCTOR-NAME RECORDS
    # ======================================

    aliases = data["specialization_aliases"]

    for batch in data["batches"].values():

        for row in batch["missing_doctors"]:

            external_id = hospital_key(row)

            code = aliases[
                normalize(row["specialization"])
            ]

            occurrence_key = (
                source_name(row),
                external_id,
                code
            )

            missing_occurrences[occurrence_key] += 1

            record_key = stable_key(
                "MISSING_DOCTOR",
                *occurrence_key,
                missing_occurrences[occurrence_key]
            )

            add(
                "missing_doctor_records",
                id=new_id(),
                hospital_id=hospital_ids[external_id],
                specialization_id=specialization_ids[code],
                source_system=source_name(row),
                source_record_key=record_key,
                source_data=Json(row),
                collected_at=optional_text(
                    row.get("collected_at")
                )
            )

            snapshot(
                "MISSING_DOCTOR",
                record_key,
                row
            )

    # ======================================
    # 10. IMPORT RUN INFORMATION
    # ======================================

    import_summary = {
        "validation": data["summary"],
        "table_counts": {
            table: len(rows)
            for table, rows in plan.items()
        }
    }

    add(
        "import_runs",
        id=run_id,
        source_system="CLEANED_CSV",
        import_scope=Json({
            "state": state_name,
            "districts": data["districts"],
            "import_type": "INITIAL_IMPORT"
        }),
        status="RUNNING",
        is_complete_snapshot=False,
        import_summary=Json(import_summary)
    )

    return run_id, plan


# ==========================================
# 11. BULK INSERT FUNCTION
# ==========================================

def insert_records(cursor, table, records):

    if not records:

        return 0

    if table not in TABLE_ORDER:
        raise ValueError(
            f"Unexpected table: {table}"
        )

    columns = list(records[0].keys())

    for row in records:

        if set(row) != set(columns):
            raise ValueError(
                f"Inconsistent insert columns: {table}"
            )

    values = [
        tuple(row[column] for column in columns)
        for row in records
    ]

    # Table and column names are defined internally,
    # not supplied by CSV records or users.

    query = (
        f"INSERT INTO public.{table} "
        f"({', '.join(columns)}) VALUES %s"
    )

    execute_values(
        cursor,
        query,
        values,
        page_size=500
    )

    return len(records)


# ==========================================
# 12. PROTECT EXISTING DATABASE RECORDS
# ==========================================

def validate_empty_tables(cursor):

    # Prevent concurrent writes during the initial import.

    cursor.execute(
        "LOCK TABLE "
        + ", ".join(
            f"public.{table}"
            for table in TABLE_ORDER
        )
        + " IN SHARE ROW EXCLUSIVE MODE"
    )

    nonempty = {}

    for table in TABLE_ORDER:

        cursor.execute(
            f"SELECT COUNT(*) FROM public.{table}"
        )

        count = cursor.fetchone()[0]

        if count:

            nonempty[table] = count

    if nonempty:

        raise RuntimeError(
            "Initial import requires empty target tables. "
            "Existing data will not be overwritten: "
            + json.dumps(nonempty)
        )


# ==========================================
# 13. VALIDATE INSERTED RECORD COUNTS
# ==========================================

def validate_inserted_counts(cursor, plan):

    for table in TABLE_ORDER:

        expected = len(plan.get(table, []))

        cursor.execute(
            f"SELECT COUNT(*) FROM public.{table}"
        )

        actual = cursor.fetchone()[0]

        if actual != expected:

            raise ValueError(
                f"Import count mismatch: {table}. "
                f"Expected {expected}, found {actual}"
            )


# ==========================================
# 14. EXECUTE TRANSACTION
# ==========================================

def execute_import(run_id, plan, apply_changes):

    with closing(get_connection()) as connection:

        try:

            with connection.cursor() as cursor:

                validate_empty_tables(cursor)

                print("\n" + "=" * 65)
                print("SUPABASE DATA IMPORT TEST")
                print("=" * 65)

                for table in TABLE_ORDER:

                    count = insert_records(
                        cursor,
                        table,
                        plan.get(table, [])
                    )

                    print(
                        f"{table}: {count} records"
                    )

                validate_inserted_counts(
                    cursor,
                    plan
                )

                cursor.execute("""
                    UPDATE public.import_runs
                    SET status = 'SUCCESS',
                        completed_at = %s
                    WHERE id = %s
                """, (
                    current_time(),
                    run_id
                ))

            if apply_changes:

                connection.commit()

                print("\nIMPORT: COMMITTED")
                print("Records saved to Supabase.")

            else:

                connection.rollback()

                print("\nDRY RUN: PASSED")
                print("All test inserts rolled back.")
                print("Supabase records: UNCHANGED")

        except Exception:

            connection.rollback()

            print("\nIMPORT FAILED")
            print("Transaction rolled back.")
            print("No partial import saved.")

            raise


# ==========================================
# 15. MAIN EXECUTION
# ==========================================

def main():

    parser = argparse.ArgumentParser(
        description="Initial cleaned data import"
    )

    parser.add_argument(
        "--state",
        required=True,
        help="State represented by the cleaned dataset"
    )

    parser.add_argument(
        "--apply",
        action="store_true",
        help="Commit data instead of rolling back"
    )

    args = parser.parse_args()

    state_name = args.state.strip()

    if not state_name:
        raise ValueError("State name is required.")

    print("=" * 65)
    print("SUPABASE INITIAL DATA IMPORT")
    print("=" * 65)

    print("State:", state_name)

    print(
        "Mode:",
        "ACTUAL IMPORT" if args.apply else "DRY RUN"
    )

    data = load_and_validate(verbose=False)

    print("\nPre-import validation: PASSED")

    print(json.dumps(
        data["summary"],
        indent=4
    ))

    run_id, plan = prepare_import(
        data,
        state_name
    )

    execute_import(
        run_id,
        plan,
        args.apply
    )

    print("\nOriginal CSV files: UNCHANGED")
    print("Existing cleaning modules: UNCHANGED")


if __name__ == "__main__":
    main()