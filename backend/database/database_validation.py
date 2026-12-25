import json

from collections import Counter
from contextlib import closing

from psycopg2.extras import RealDictCursor

from backend.database.connection import get_connection

from backend.database.data_validation import (
    load_and_validate,
    normalize,
    hospital_key,
    doctor_key
)


# ==========================================
# 1. COMMON VALIDATION FUNCTIONS
# ==========================================

def canonical_json(row):

    return json.dumps(
        row,
        ensure_ascii=False,
        sort_keys=True
    )


def fetch(cursor, query):

    cursor.execute(query)

    return cursor.fetchall()


def compare(label, expected, actual):

    expected = Counter(expected)
    actual = Counter(actual)

    if expected != actual:

        missing = sum(
            (expected - actual).values()
        )

        unexpected = sum(
            (actual - expected).values()
        )

        raise ValueError(
            f"{label} validation failed. "
            f"Missing: {missing}, "
            f"Unexpected: {unexpected}"
        )

    print(
        f"[PASSED] {label}: "
        f"{sum(actual.values())}"
    )


def check_count(cursor, table, expected):

    cursor.execute(
        f"SELECT COUNT(*) AS total FROM public.{table}"
    )

    actual = cursor.fetchone()["total"]

    if actual != expected:

        raise ValueError(
            f"{table}: Expected {expected}, found {actual}"
        )

    print(f"[PASSED] {table}: {actual}")


# ==========================================
# 2. LOAD EXPECTED CLEANED DATA
# ==========================================

def combine_data(data):

    combined = {
        "hospitals": [],
        "doctors": [],
        "hospital_specializations": [],
        "doctor_specializations": [],
        "missing_doctors": []
    }

    for batch in data["batches"].values():

        for name in combined:

            combined[name].extend(batch[name])

    return combined


# ==========================================
# 3. VALIDATE DATABASE COUNTS
# ==========================================

def validate_counts(cursor, data, combined):

    print("\nDATABASE RECORD COUNTS")

    counts = {
        "hospitals": len(combined["hospitals"]),
        "hospital_sources": len(combined["hospitals"]),
        "hospital_doctors": len(combined["doctors"]),
        "doctor_sources": len(combined["doctors"]),
        "specializations": len(data["specializations"]),
        "hospital_specializations": len(
            combined["hospital_specializations"]
        ),
        "doctor_specializations": len(
            combined["doctor_specializations"]
        ),
        "missing_doctor_records": len(
            combined["missing_doctors"]
        )
    }

    for table, expected in counts.items():

        check_count(cursor, table, expected)


# ==========================================
# 4. VALIDATE SPECIALIZATION MASTER
# ==========================================

def validate_specializations(cursor, data):

    rows = fetch(cursor, """
        SELECT
            specialization_code,
            specialization_name,
            category_type
        FROM public.specializations
    """)

    expected = [
        (
            row["specialization_id"].strip(),
            row["specialization_name"].strip(),
            row["category_type"].strip()
        )
        for row in data["specializations"]
    ]

    actual = [
        (
            row["specialization_code"],
            row["specialization_name"],
            row["category_type"]
        )
        for row in rows
    ]

    compare(
        "Specialization master",
        expected,
        actual
    )


# ==========================================
# 5. VALIDATE HOSPITAL SOURCE RECORDS
# ==========================================

def validate_hospitals(cursor, hospitals):

    rows = fetch(cursor, """
        SELECT
            hs.external_hospital_id,
            hs.source_system,
            hs.source_data,
            h.hospital_name,
            h.hospital_type,
            h.full_address,
            h.contact_number,
            h.established_year,
            h.publication_status,
            h.location_status,
            l.locality_name,
            d.district_name
        FROM public.hospital_sources hs
        JOIN public.hospitals h
            ON h.id = hs.hospital_id
        LEFT JOIN public.localities l
            ON l.id = h.locality_id
        LEFT JOIN public.districts d
            ON d.id = l.district_id
    """)

    expected = [
        (
            hospital_key(row),
            row["data_source"].strip(),
            canonical_json(row)
        )
        for row in hospitals
    ]

    actual = [
        (
            row["external_hospital_id"],
            row["source_system"],
            canonical_json(row["source_data"])
        )
        for row in rows
    ]

    compare(
        "Hospital source information",
        expected,
        actual
    )

    source_index = {
        hospital_key(row): row
        for row in hospitals
    }

    for row in rows:

        original = source_index[
            row["external_hospital_id"]
        ]

        for field in [
            "hospital_name",
            "hospital_type",
            "full_address",
            "contact_number"
        ]:

            if (row[field] or "").strip() != original[field].strip():

                raise ValueError(
                    f"Hospital field mismatch: "
                    f"{row['external_hospital_id']}, {field}"
                )

        year = original["established_year"].strip()

        expected_year = int(year) if year else None

        if row["established_year"] != expected_year:

            raise ValueError("Established year mismatch.")

        proposed = original["proposed_district"].strip()

        conflict = (
            bool(proposed)
            and normalize(proposed)
            != normalize(original["district"])
        )

        unresolved = (
            conflict
            or not original["city"].strip()
            or not original["district"].strip()
        )

        if unresolved:

            if (
                row["locality_name"] is not None
                or row["location_status"] != "PENDING_VERIFICATION"
            ):

                raise ValueError(
                    "Unresolved location incorrectly assigned."
                )

        else:

            if normalize(row["locality_name"]) != normalize(
                original["city"]
            ):

                raise ValueError("Hospital city mismatch.")

            if normalize(row["district_name"]) != normalize(
                original["district"]
            ):

                raise ValueError("Hospital district mismatch.")

            if row["location_status"] != original["location_status"]:

                raise ValueError("Location status mismatch.")

        if row["publication_status"] != "DRAFT":

            raise ValueError(
                "Unexpected publication during initial import."
            )

    print("[PASSED] Hospital details and location handling")


# ==========================================
# 6. VALIDATE DOCTORS
# ==========================================

def validate_doctors(cursor, doctors):

    rows = fetch(cursor, """
        SELECT
            hs.external_hospital_id,
            hd.doctor_name,
            hd.is_active,
            ds.source_system,
            ds.source_data
        FROM public.hospital_doctors hd
        JOIN public.hospital_sources hs
            ON hs.hospital_id = hd.hospital_id
        JOIN public.doctor_sources ds
            ON ds.doctor_id = hd.id
    """)

    expected = [
        (
            *doctor_key(row),
            row["data_source"].strip(),
            canonical_json(row),
            True
        )
        for row in doctors
    ]

    actual = [
        (
            row["external_hospital_id"],
            normalize(row["doctor_name"]),
            row["source_system"],
            canonical_json(row["source_data"]),
            row["is_active"]
        )
        for row in rows
    ]

    compare(
        "Hospital-doctor records",
        expected,
        actual
    )


# ==========================================
# 7. VALIDATE HOSPITAL SPECIALIZATIONS
# ==========================================

def validate_hospital_specializations(cursor, records):

    rows = fetch(cursor, """
        SELECT
            hs.external_hospital_id,
            s.specialization_code,
            hsp.source_data,
            hsp.is_active
        FROM public.hospital_specializations hsp
        JOIN public.hospital_sources hs
            ON hs.hospital_id = hsp.hospital_id
        JOIN public.specializations s
            ON s.id = hsp.specialization_id
    """)

    expected = [
        (
            hospital_key(row),
            row["specialization_id"].strip(),
            canonical_json(row),
            True
        )
        for row in records
    ]

    actual = [
        (
            row["external_hospital_id"],
            row["specialization_code"],
            canonical_json(row["source_data"]),
            row["is_active"]
        )
        for row in rows
    ]

    compare(
        "Hospital-specialization relationships",
        expected,
        actual
    )


# ==========================================
# 8. VALIDATE DOCTOR SPECIALIZATIONS
# ==========================================

def validate_doctor_specializations(cursor, records):

    rows = fetch(cursor, """
        SELECT
            hs.external_hospital_id,
            hd.doctor_name,
            s.specialization_code,
            ds.source_data,
            ds.is_active
        FROM public.doctor_specializations ds
        JOIN public.hospital_doctors hd
            ON hd.id = ds.doctor_id
            AND hd.hospital_id = ds.hospital_id
        JOIN public.hospital_sources hs
            ON hs.hospital_id = ds.hospital_id
        JOIN public.specializations s
            ON s.id = ds.specialization_id
    """)

    expected = [
        (
            *doctor_key(row),
            row["specialization_id"].strip(),
            canonical_json(row),
            True
        )
        for row in records
    ]

    actual = [
        (
            row["external_hospital_id"],
            normalize(row["doctor_name"]),
            row["specialization_code"],
            canonical_json(row["source_data"]),
            row["is_active"]
        )
        for row in rows
    ]

    compare(
        "Doctor-specialization relationships",
        expected,
        actual
    )


# ==========================================
# 9. VALIDATE MISSING DOCTOR RECORDS
# ==========================================

def validate_missing_doctors(cursor, records, aliases):

    rows = fetch(cursor, """
        SELECT
            hs.external_hospital_id,
            s.specialization_code,
            m.source_system,
            m.source_data
        FROM public.missing_doctor_records m
        JOIN public.hospital_sources hs
            ON hs.hospital_id = m.hospital_id
        JOIN public.specializations s
            ON s.id = m.specialization_id
    """)

    expected = [
        (
            hospital_key(row),
            aliases[normalize(row["specialization"])],
            row["data_source"].strip(),
            canonical_json(row)
        )
        for row in records
    ]

    actual = [
        (
            row["external_hospital_id"],
            row["specialization_code"],
            row["source_system"],
            canonical_json(row["source_data"])
        )
        for row in rows
    ]

    compare(
        "Missing doctor-name records",
        expected,
        actual
    )


# ==========================================
# 10. VALIDATE SOURCE SNAPSHOTS
# ==========================================

def validate_snapshots(cursor, data, combined):

    mapping = {
        "SPECIALIZATION_MASTER": data["specializations"],
        "HOSPITAL": combined["hospitals"],
        "DOCTOR": combined["doctors"],
        "HOSPITAL_SPECIALIZATION": combined[
            "hospital_specializations"
        ],
        "DOCTOR_SPECIALIZATION": combined[
            "doctor_specializations"
        ],
        "MISSING_DOCTOR": combined["missing_doctors"]
    }

    expected = [
        (
            record_type,
            canonical_json(row)
        )
        for record_type, records in mapping.items()
        for row in records
    ]

    rows = fetch(cursor, """
        SELECT record_type, record_data
        FROM public.source_snapshots
    """)

    actual = [
        (
            row["record_type"],
            canonical_json(row["record_data"])
        )
        for row in rows
    ]

    compare(
        "Preserved source snapshots",
        expected,
        actual
    )


# ==========================================
# 11. VALIDATE IMPORT REPORT
# ==========================================

def validate_import_report(cursor, data):

    rows = fetch(cursor, """
        SELECT status, import_summary
        FROM public.import_runs
    """)

    if len(rows) != 1:

        raise ValueError(
            "Unexpected initial import run count."
        )

    if rows[0]["status"] != "SUCCESS":

        raise ValueError(
            "Initial import was not successful."
        )

    summary = rows[0]["import_summary"]

    if summary["validation"] != data["summary"]:

        raise ValueError(
            "Import summary does not match cleaned data."
        )

    print("[PASSED] Import report consistency")


# ==========================================
# 12. DISPLAY REVIEW SUMMARY
# ==========================================

def show_review_summary(cursor):

    print("\nDATA REVIEW SUMMARY")

    rows = fetch(cursor, """
        SELECT
            review_type,
            status,
            COUNT(*) AS total
        FROM public.data_reviews
        GROUP BY review_type, status
        ORDER BY review_type, status
    """)

    for row in rows:

        print(
            row["review_type"],
            "|",
            row["status"],
            "|",
            row["total"]
        )

    rows = fetch(cursor, """
        SELECT
            location_status,
            publication_status,
            COUNT(*) AS total
        FROM public.hospitals
        GROUP BY location_status, publication_status
        ORDER BY location_status
    """)

    print("\nHOSPITAL PUBLICATION AND LOCATION STATUS")

    for row in rows:

        print(
            row["location_status"],
            "|",
            row["publication_status"],
            "|",
            row["total"]
        )


# ==========================================
# 13. MAIN VALIDATION
# ==========================================

def main():

    print("=" * 65)
    print("SUPABASE FINAL DATABASE VALIDATION")
    print("=" * 65)

    data = load_and_validate(verbose=False)

    combined = combine_data(data)

    with closing(get_connection()) as connection:

        connection.set_session(
            readonly=True,
            isolation_level="REPEATABLE READ"
        )

        with connection.cursor(
            cursor_factory=RealDictCursor
        ) as cursor:

            validate_counts(cursor, data, combined)

            print("\nDATABASE RELATIONSHIP VALIDATION")

            validate_specializations(cursor, data)

            validate_hospitals(
                cursor,
                combined["hospitals"]
            )

            validate_doctors(
                cursor,
                combined["doctors"]
            )

            validate_hospital_specializations(
                cursor,
                combined["hospital_specializations"]
            )

            validate_doctor_specializations(
                cursor,
                combined["doctor_specializations"]
            )

            validate_missing_doctors(
                cursor,
                combined["missing_doctors"],
                data["specialization_aliases"]
            )

            validate_snapshots(
                cursor,
                data,
                combined
            )

            validate_import_report(cursor, data)

            show_review_summary(cursor)

    print("\n" + "=" * 65)
    print("FINAL DATABASE VALIDATION: PASSED")
    print("CSV information preservation: PASSED")
    print("Hospital and doctor relationships: PASSED")
    print("Database records: UNCHANGED")
    print("Cleaning and import modules: NOT RERUN")
    print("=" * 65)


if __name__ == "__main__":
    main()