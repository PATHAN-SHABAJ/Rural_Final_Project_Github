import csv
import json
import unicodedata

from pathlib import Path
from collections import Counter, defaultdict


# ==========================================
# 1. CONFIGURATION
# ==========================================

BASE_DIR = Path(__file__).resolve().parents[2]

CLEANED_DIR = BASE_DIR / "data" / "cleaned"

HOSPITAL_DIR = CLEANED_DIR / "hospital"
DOCTOR_DIR = CLEANED_DIR / "doctor"
SPECIALIZATION_DIR = CLEANED_DIR / "specialization"

MISSING_NAMES = {
    "", "--NA--", "NA", "N/A",
    "NULL", "NONE", "-", "DR", "DR."
}


# ==========================================
# 2. COMMON FUNCTIONS
# ==========================================

def normalize(value):

    value = unicodedata.normalize(
        "NFKC",
        str(value or "")
    )

    return " ".join(value.split()).casefold()


def read_csv(path, required_columns):

    if not path.is_file():
        raise FileNotFoundError(
            f"Required file not found: {path}"
        )

    with path.open(
        encoding="utf-8-sig",
        newline=""
    ) as file:

        reader = csv.DictReader(file)

        columns = reader.fieldnames or []

        if len(columns) != len(set(columns)):
            raise ValueError(
                f"Duplicate CSV columns: {path}"
            )

        missing = set(required_columns) - set(columns)

        if missing:
            raise ValueError(
                f"Missing columns in {path}: {sorted(missing)}"
            )

        rows = list(reader)

    for number, row in enumerate(rows, 2):

        if None in row or any(
            value is None for value in row.values()
        ):
            raise ValueError(
                f"Invalid CSV row: {path}, line {number}"
            )

    return rows


def require_values(row, columns, context):

    for column in columns:

        if not str(row.get(column, "")).strip():
            raise ValueError(
                f"Missing {column}: {context}"
            )


def unique_index(rows, key_function, label):

    result = {}

    for row in rows:

        key = key_function(row)

        if key in result:
            raise ValueError(
                f"Duplicate {label}: {key}"
            )

        result[key] = row

    return result


# ==========================================
# 3. DISCOVER DISTRICTS DYNAMICALLY
# ==========================================

def discover_districts():

    directories = [
        HOSPITAL_DIR,
        DOCTOR_DIR,
        SPECIALIZATION_DIR
    ]

    district_sets = []

    for directory in directories:

        if not directory.is_dir():
            raise FileNotFoundError(directory)

        district_sets.append({
            path.name
            for path in directory.iterdir()
            if path.is_dir()
        })

    expected = district_sets[0]

    if not expected:
        raise ValueError(
            "No cleaned district folders found."
        )

    for districts in district_sets[1:]:

        if districts != expected:
            raise ValueError(
                "Hospital, doctor and specialization "
                "district folders do not match."
            )

    return sorted(expected)


# ==========================================
# 4. SPECIALIZATION MASTER
# ==========================================

def load_specializations():

    rows = read_csv(
        SPECIALIZATION_DIR / "specializations.csv",
        {
            "specialization_id",
            "specialization_name",
            "original_specialization",
            "category_type",
            "mapping_status"
        }
    )

    if not rows:
        raise ValueError("Specialization master is empty.")

    for row in rows:

        require_values(
            row,
            [
                "specialization_id",
                "specialization_name",
                "category_type"
            ],
            "Specialization master"
        )

    by_id = unique_index(
        rows,
        lambda row: row["specialization_id"].strip(),
        "specialization ID"
    )

    unique_index(
        rows,
        lambda row: normalize(
            row["specialization_name"]
        ),
        "specialization name"
    )

    aliases = {}

    for spec_id, row in by_id.items():

        for value in (
            row["specialization_name"],
            row["original_specialization"]
        ):

            key = normalize(value)

            if not key:
                continue

            if key in aliases and aliases[key] != spec_id:
                raise ValueError(
                    f"Conflicting specialization alias: {value}"
                )

            aliases[key] = spec_id

    return rows, by_id, aliases


# ==========================================
# 5. LOAD DISTRICT CSV FILES
# ==========================================

def load_district(district):

    hospitals = read_csv(
        HOSPITAL_DIR / district / "cleaned_hospitals.csv",
        {
            "hospital_id",
            "hospital_name",
            "hospital_type",
            "city",
            "district",
            "full_address",
            "data_source",
            "location_status",
            "proposed_district"
        }
    )

    doctors = read_csv(
        DOCTOR_DIR / district / "cleaned_doctors.csv",
        {
            "hospital_id",
            "doctor_name",
            "specialization",
            "data_source"
        }
    )

    missing_doctors = read_csv(
        DOCTOR_DIR / district / "missing_doctor_names.csv",
        {
            "hospital_id",
            "doctor_name",
            "specialization",
            "data_source"
        }
    )

    hospital_specs = read_csv(
        SPECIALIZATION_DIR / district
        / "hospital_specializations.csv",
        {
            "hospital_id",
            "specialization_id",
            "specialization_name",
            "category_type",
            "doctor_name_count",
            "missing_doctor_name_records",
            "data_source"
        }
    )

    doctor_specs = read_csv(
        SPECIALIZATION_DIR / district
        / "doctor_specializations.csv",
        {
            "hospital_id",
            "doctor_name",
            "specialization_id",
            "specialization_name",
            "category_type",
            "data_source"
        }
    )

    return {
        "hospitals": hospitals,
        "doctors": doctors,
        "missing_doctors": missing_doctors,
        "hospital_specializations": hospital_specs,
        "doctor_specializations": doctor_specs
    }


# ==========================================
# 6. VALIDATE HOSPITAL AND DOCTOR KEYS
# ==========================================

def hospital_key(row):

    return row["hospital_id"].strip()


def doctor_key(row):

    return (
        hospital_key(row),
        normalize(row["doctor_name"])
    )


def hospital_spec_key(row):

    return (
        hospital_key(row),
        row["specialization_id"].strip()
    )


def doctor_spec_key(row):

    return (
        *doctor_key(row),
        row["specialization_id"].strip()
    )


# ==========================================
# 7. VALIDATE ONE DISTRICT
# ==========================================

def validate_district(district, data, master, aliases):

    hospitals = data["hospitals"]
    doctors = data["doctors"]
    missing = data["missing_doctors"]

    hospital_specs = data["hospital_specializations"]
    doctor_specs = data["doctor_specializations"]

    if not hospitals:
        raise ValueError(
            f"No hospital records: {district}"
        )

    for row in hospitals:

        require_values(
            row,
            [
                "hospital_id",
                "hospital_name",
                "hospital_type",
                "data_source",
                "location_status"
            ],
            district
        )

        if row["location_status"] not in {
            "UNVERIFIED",
            "PENDING_VERIFICATION",
            "VERIFIED"
        }:
            raise ValueError(
                f"Unknown location status: {row['hospital_id']}"
            )

    hospital_index = unique_index(
        hospitals,
        hospital_key,
        "hospital ID"
    )

    doctor_index = unique_index(
        doctors,
        doctor_key,
        "hospital-doctor record"
    )

    hospital_spec_index = unique_index(
        hospital_specs,
        hospital_spec_key,
        "hospital-specialization relationship"
    )

    doctor_spec_index = unique_index(
        doctor_specs,
        doctor_spec_key,
        "doctor-specialization relationship"
    )

    # Validate hospital references and source information.

    for records in (
        doctors,
        missing,
        hospital_specs,
        doctor_specs
    ):

        for row in records:

            require_values(
                row,
                ["hospital_id", "data_source"],
                district
            )

            hid = hospital_key(row)

            if hid not in hospital_index:
                raise ValueError(
                    f"Invalid hospital relationship: {hid}"
                )

            if normalize(row["data_source"]) != normalize(
                hospital_index[hid]["data_source"]
            ):
                raise ValueError(
                    f"Data source conflict: {hid}"
                )

    # Validate specialization master relationships.

    for row in hospital_specs + doctor_specs:

        spec_id = row["specialization_id"].strip()

        if spec_id not in master:
            raise ValueError(
                f"Unknown specialization ID: {spec_id}"
            )

        reference = master[spec_id]

        if normalize(row["specialization_name"]) != normalize(
            reference["specialization_name"]
        ):
            raise ValueError(
                f"Specialization name conflict: {spec_id}"
            )

        if normalize(row["category_type"]) != normalize(
            reference["category_type"]
        ):
            raise ValueError(
                f"Specialization category conflict: {spec_id}"
            )

    # Validate every doctor-specialization relationship.

    actual_links = defaultdict(set)
    named_counts = Counter()

    for row in doctor_specs:

        dkey = doctor_key(row)
        hkey = hospital_spec_key(row)

        if dkey not in doctor_index:
            raise ValueError(
                f"Unknown doctor relationship: {dkey}"
            )

        if hkey not in hospital_spec_index:
            raise ValueError(
                f"Missing hospital specialization: {hkey}"
            )

        actual_links[dkey].add(
            row["specialization_id"].strip()
        )

        named_counts[hkey] += 1

    # Confirm grouped doctor specializations were preserved.

    for row in doctors:

        dkey = doctor_key(row)

        if row["doctor_name"].strip().upper() in MISSING_NAMES:
            raise ValueError(
                f"Missing name in cleaned doctors: {dkey}"
            )

        expected_links = set()

        for value in row["specialization"].split(","):

            key = normalize(value)

            if not key or key not in aliases:
                raise ValueError(
                    f"Unknown grouped specialization: {value}"
                )

            expected_links.add(aliases[key])

        if expected_links != actual_links[dkey]:
            raise ValueError(
                f"Doctor specialization mismatch: {dkey}"
            )

    # Preserve missing doctor-name observations.

    missing_counts = Counter()

    for row in missing:

        if row["doctor_name"].strip().upper() not in MISSING_NAMES:
            raise ValueError(
                "Named doctor found in missing-name dataset."
            )

        key = normalize(row["specialization"])

        if key not in aliases:
            raise ValueError(
                f"Unknown missing-name specialization: {key}"
            )

        hkey = (
            hospital_key(row),
            aliases[key]
        )

        if hkey not in hospital_spec_index:
            raise ValueError(
                f"Missing-name hospital relationship: {hkey}"
            )

        missing_counts[hkey] += 1

    # Validate reported counts against actual relationships.

    for hkey, row in hospital_spec_index.items():

        if int(row["doctor_name_count"]) != named_counts[hkey]:
            raise ValueError(
                f"Doctor count mismatch: {hkey}"
            )

        if int(row["missing_doctor_name_records"]) != missing_counts[hkey]:
            raise ValueError(
                f"Missing-name count mismatch: {hkey}"
            )

    hospitals_with_doctors = {
        hospital_key(row) for row in doctors
    }

    hospitals_with_specs = {
        hospital_key(row) for row in hospital_specs
    }

    return {
        "hospitals": len(hospitals),
        "doctors": len(doctors),
        "hospital_specializations": len(hospital_spec_index),
        "doctor_specializations": len(doctor_spec_index),
        "missing_doctor_records": len(missing),
        "hospitals_without_doctors": len(
            set(hospital_index) - hospitals_with_doctors
        ),
        "hospitals_without_specializations": len(
            set(hospital_index) - hospitals_with_specs
        ),
        "pending_district_corrections": sum(
            bool(row["proposed_district"].strip())
            for row in hospitals
        ),
        "missing_addresses": sum(
            not row["full_address"].strip()
            for row in hospitals
        ),
        "verified_locations": sum(
            row["location_status"] == "VERIFIED"
            for row in hospitals
        ),
        "invalid_relationships": 0
    }


# ==========================================
# 8. GLOBAL DATA VALIDATION
# ==========================================

def load_and_validate(verbose=True):

    districts = discover_districts()

    specializations, master, aliases = load_specializations()

    batches = {}
    reports = {}
    seen_hospitals = set()

    totals = Counter()

    for district in districts:

        data = load_district(district)

        report = validate_district(
            district,
            data,
            master,
            aliases
        )

        ids = {
            hospital_key(row)
            for row in data["hospitals"]
        }

        repeated = ids & seen_hospitals

        if repeated:
            raise ValueError(
                f"Hospital IDs repeated across districts: "
                f"{sorted(repeated)}"
            )

        seen_hospitals.update(ids)

        batches[district] = data
        reports[district] = report

        totals.update(report)

        if verbose:

            print("\n" + "=" * 60)
            print(district.upper())
            print("=" * 60)

            print(json.dumps(report, indent=4))
            print("Validation: PASSED")

    summary = {
        "districts": len(districts),
        "specialization_categories": len(specializations),
        **dict(totals),
        "validation_status": "PASSED"
    }

    return {
        "districts": districts,
        "specializations": specializations,
        "specialization_aliases": aliases,
        "batches": batches,
        "reports": reports,
        "summary": summary
    }


# ==========================================
# 9. MAIN EXECUTION
# ==========================================

def main():

    print("=" * 60)
    print("DATABASE PRE-IMPORT DATA VALIDATION")
    print("=" * 60)

    data = load_and_validate()

    print("\n" + "=" * 60)
    print("FINAL PRE-IMPORT VALIDATION SUMMARY")
    print("=" * 60)

    print(json.dumps(data["summary"], indent=4))

    print("\nAll validations completed.")
    print("Original CSV files: UNCHANGED")
    print("Supabase database: UNCHANGED")
    print("Data import: NOT STARTED")


if __name__ == "__main__":

    main()