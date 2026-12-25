
import csv
import json
import re
import hashlib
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
OUTPUT_DIR = CLEANED_DIR / "specialization"

CLEANING_VERSION = "V3"
REQUIRED_DOCTOR_VERSION = "V4"

MISSING_VALUES = {
    "", "--NA--", "NA", "N/A",
    "NULL", "NONE", "-", "NOT AVAILABLE"
}

MULTIPLE_REVIEW_FLAG = (
    "MULTIPLE_SPECIALIZATIONS_REVIEW"
)

HIGH_REVIEW_FLAG = (
    "HIGH_SPECIALIZATION_COUNT_REVIEW"
)


# ==========================================
# 2. SPECIALIZATION MASTER MAPPING
# ==========================================
# Permanent reference IDs.
# Do not renumber existing categories.
# ==========================================

SPECIALIZATION_MAPPING = {

    "POLY TRAUMA": (
        "SPEC001",
        "Polytrauma Care",
        "TREATMENT_CATEGORY"
    ),

    "GENERAL SURGERY": (
        "SPEC002",
        "General Surgery",
        "SURGICAL_SPECIALTY"
    ),

    "GYNAECOLOGY AND OBSTETRICS SURGERY": (
        "SPEC003",
        "Obstetrics and Gynaecology",
        "MEDICAL_SURGICAL_SPECIALTY"
    ),

    "ORTHOPEDIC SURGERY AND PROCEDURES": (
        "SPEC004",
        "Orthopedic Surgery and Procedures",
        "SURGICAL_SPECIALTY"
    ),

    "GENERAL MEDICINE": (
        "SPEC005",
        "General Medicine",
        "MEDICAL_SPECIALTY"
    ),

    "DENTAL SURGERY": (
        "SPEC006",
        "Dental Surgery",
        "DENTAL_SPECIALTY"
    ),

    "CRITICAL CARE": (
        "SPEC007",
        "Critical Care",
        "MEDICAL_SPECIALTY"
    ),

    "GENITO URINARY SURGERIES": (
        "SPEC008",
        "Urological Surgery",
        "SURGICAL_SPECIALTY"
    ),

    "OPHTHALMOLOGY SURGERY": (
        "SPEC009",
        "Ophthalmic Surgery",
        "SURGICAL_SPECIALTY"
    ),

    "EPIDEMIC DISEASE": (
        "SPEC010",
        "Epidemic Diseases",
        "DISEASE_CATEGORY"
    ),

    "ENT SURGERY": (
        "SPEC011",
        "ENT Surgery",
        "SURGICAL_SPECIALTY"
    ),

    "PEDIATRICS": (
        "SPEC012",
        "Pediatrics",
        "MEDICAL_SPECIALTY"
    ),

    "NEUROSURGERY": (
        "SPEC013",
        "Neurosurgery",
        "SURGICAL_SPECIALTY"
    ),

    "CARDIAC AND CARDIOTHORACIC SURGERY": (
        "SPEC014",
        "Cardiac and Cardiothoracic Surgery",
        "SURGICAL_SPECIALTY"
    ),

    "PEDIATRIC SURGERIES": (
        "SPEC015",
        "Pediatric Surgery",
        "SURGICAL_SPECIALTY"
    ),

    "PLASTIC SURGERY": (
        "SPEC016",
        "Plastic Surgery",
        "SURGICAL_SPECIALTY"
    ),

    "NEPHROLOGY": (
        "SPEC017",
        "Nephrology",
        "MEDICAL_SPECIALTY"
    ),

    "PULMONOLOGY": (
        "SPEC018",
        "Pulmonology",
        "MEDICAL_SPECIALTY"
    ),

    "CARDIOLOGY": (
        "SPEC019",
        "Cardiology",
        "MEDICAL_SPECIALTY"
    ),

    "SURGICAL ONCOLOGY": (
        "SPEC020",
        "Surgical Oncology",
        "SURGICAL_SPECIALTY"
    ),

    "INFECTIOUS DISEASES": (
        "SPEC021",
        "Infectious Diseases",
        "MEDICAL_SPECIALTY"
    ),

    "NEUROLOGY": (
        "SPEC022",
        "Neurology",
        "MEDICAL_SPECIALTY"
    ),

    "RADIATION ONCOLOGY": (
        "SPEC023",
        "Radiation Oncology",
        "MEDICAL_SPECIALTY"
    ),

    "MEDICAL ONCOLOGY": (
        "SPEC024",
        "Medical Oncology",
        "MEDICAL_SPECIALTY"
    ),

    "SURGICAL GASTRO ENTEROLOGY": (
        "SPEC025",
        "Surgical Gastroenterology",
        "SURGICAL_SPECIALTY"
    ),

    "GASTROENTEROLOGY": (
        "SPEC026",
        "Gastroenterology",
        "MEDICAL_SPECIALTY"
    ),

    "DERMATOLOGY": (
        "SPEC027",
        "Dermatology",
        "MEDICAL_SPECIALTY"
    ),

    "ENDOCRINOLOGY": (
        "SPEC028",
        "Endocrinology",
        "MEDICAL_SPECIALTY"
    ),

    "RHEUMATOLOGY": (
        "SPEC029",
        "Rheumatology",
        "MEDICAL_SPECIALTY"
    ),

    "PSYCHIATRY": (
        "SPEC030",
        "Psychiatry",
        "MEDICAL_SPECIALTY"
    ),

    "COCHLEAR IMPLANT SURGERY": (
        "SPEC031",
        "Cochlear Implant Surgery",
        "PROCEDURE_CATEGORY"
    ),

    "PROSTHESES": (
        "SPEC032",
        "Prostheses",
        "MEDICAL_DEVICE_CATEGORY"
    )
}


# ==========================================
# 3. INPUT AND OUTPUT COLUMNS
# ==========================================

DOCTOR_REQUIRED_COLUMNS = {
    "hospital_id",
    "doctor_name",
    "specialization",
    "data_source",
    "collected_at",
    "original_doctor_name",
    "doctor_quality_flags"
}

SPECIALIZATION_COLUMNS = [
    "specialization_id",
    "specialization_name",
    "original_specialization",
    "category_type",
    "mapping_status"
]

HOSPITAL_SPECIALIZATION_COLUMNS = [
    "hospital_id",
    "specialization_id",
    "specialization_name",
    "category_type",
    "original_specialization",
    "doctor_details_available",
    "doctor_name_count",
    "missing_doctor_name_records",
    "data_source",
    "collected_at",
    "specialization_quality_flags"
]

DOCTOR_SPECIALIZATION_COLUMNS = [
    "hospital_id",
    "doctor_name",
    "specialization_id",
    "specialization_name",
    "category_type",
    "original_specialization",
    "original_doctor_name",
    "data_source",
    "collected_at",
    "doctor_quality_flags",
    "specialization_quality_flags"
]


# ==========================================
# 4. BASIC TEXT CLEANING
# ==========================================

def clean_text(value):

    value = str(value or "").strip()

    value = unicodedata.normalize(
        "NFC", value
    )

    value = re.sub(
        r"_x000[DA]_",
        " ",
        value,
        flags=re.I
    )

    value = " ".join(value.split())

    if value.upper() in MISSING_VALUES:
        return ""

    return value


def specialization_key(value):

    value = clean_text(value).upper()

    value = re.sub(
        r"[^A-Z0-9]+",
        " ",
        value
    )

    return " ".join(value.split())


def split_flags(value):

    return {
        item.strip()
        for item in str(value or "").split("|")
        if item.strip()
    }


def merge_values(first, second):

    return " | ".join(
        sorted(
            split_flags(first)
            | split_flags(second)
        )
    )


# ==========================================
# 5. BUILD SPECIALIZATION LOOKUP
# ==========================================

def build_specialization_lookup():

    lookup = {}
    used_ids = set()

    for original, details in (
        SPECIALIZATION_MAPPING.items()
    ):

        specialization_id, name, category = details

        if specialization_id in used_ids:

            raise ValueError(
                f"Duplicate specialization ID: "
                f"{specialization_id}"
            )

        used_ids.add(specialization_id)

        record = {
            "specialization_id":
                specialization_id,

            "specialization_name":
                name,

            "original_specialization":
                original,

            "category_type":
                category,

            "mapping_status":
                "STANDARDIZED"
        }

        keys = {
            specialization_key(original),
            specialization_key(name)
        }

        for key in keys:

            if not key:

                raise ValueError(
                    "Empty specialization mapping key"
                )

            if key in lookup:

                if lookup[key]["specialization_id"] != (
                    specialization_id
                ):

                    raise ValueError(
                        f"Conflicting mapping: {key}"
                    )

            lookup[key] = record

    return lookup


SPECIALIZATION_LOOKUP = (
    build_specialization_lookup()
)


# ==========================================
# 6. STABLE UNKNOWN SPECIALIZATION ID
# ==========================================

def generate_unknown_id(value):

    normalized = clean_text(value).casefold()

    digest = hashlib.sha256(
        normalized.encode("utf-8")
    ).hexdigest()

    return "UNSPEC_" + digest[:16].upper()


# ==========================================
# 7. CLEAN INDIVIDUAL SPECIALIZATION
# ==========================================

def clean_specialization(value):

    original = clean_text(value)

    if not original:

        raise ValueError(
            "Missing specialization found"
        )

    key = specialization_key(original)

    if key in SPECIALIZATION_LOOKUP:

        result = dict(
            SPECIALIZATION_LOOKUP[key]
        )

        result["specialization_quality_flags"] = ""

        return result

    # Preserve unknown categories.
    # Do not guess their medical meaning.

    return {
        "specialization_id":
            generate_unknown_id(original),

        "specialization_name":
            original,

        "original_specialization":
            original,

        "category_type":
            "UNCLASSIFIED",

        "mapping_status":
            "PENDING_REVIEW",

        "specialization_quality_flags":
            "UNKNOWN_SPECIALIZATION"
    }


# ==========================================
# 8. READ CSV
# ==========================================

def read_csv(path, required_columns):

    if not path.is_file():

        raise FileNotFoundError(
            f"File not found: {path}"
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

        missing = required_columns - set(columns)

        if missing:

            raise ValueError(
                f"Missing columns in {path}: "
                f"{sorted(missing)}"
            )

        records = []

        for number, row in enumerate(
            reader, start=2
        ):

            if None in row or any(
                value is None
                for value in row.values()
            ):

                raise ValueError(
                    f"Invalid CSV row {number}: {path}"
                )

            records.append(row)

    return records


# ==========================================
# 9. DYNAMIC DISTRICT DISCOVERY
# ==========================================

def discover_districts():

    if not HOSPITAL_DIR.is_dir():

        raise FileNotFoundError(
            f"Hospital directory missing: "
            f"{HOSPITAL_DIR}"
        )

    if not DOCTOR_DIR.is_dir():

        raise FileNotFoundError(
            f"Doctor directory missing: "
            f"{DOCTOR_DIR}"
        )

    hospital_districts = {
        folder.name

        for folder in HOSPITAL_DIR.iterdir()

        if folder.is_dir()

        and (
            folder / "cleaned_hospitals.csv"
        ).is_file()
    }

    doctor_districts = {
        folder.name

        for folder in DOCTOR_DIR.iterdir()

        if folder.is_dir()

        and (
            folder / "cleaned_doctors.csv"
        ).is_file()
    }

    if not hospital_districts:

        raise ValueError(
            "No cleaned hospital districts found"
        )

    if hospital_districts != doctor_districts:

        raise ValueError(
            "Hospital and doctor district mismatch.\n"
            f"Missing doctor districts: "
            f"{sorted(hospital_districts - doctor_districts)}\n"
            f"Extra doctor districts: "
            f"{sorted(doctor_districts - hospital_districts)}"
        )

    districts = sorted(hospital_districts)

    for district in districts:

        required_files = [
            HOSPITAL_DIR / district
            / "cleaned_hospitals.csv",

            DOCTOR_DIR / district
            / "cleaned_doctors.csv",

            DOCTOR_DIR / district
            / "missing_doctor_names.csv",

            DOCTOR_DIR / district
            / "doctor_cleaning_report.json"
        ]

        for path in required_files:

            if not path.is_file():

                raise FileNotFoundError(
                    f"Required input missing: {path}"
                )

    # Prevent stale district outputs.

    if OUTPUT_DIR.is_dir():

        existing_districts = {
            folder.name

            for folder in OUTPUT_DIR.iterdir()

            if folder.is_dir()

            and any(
                (folder / filename).is_file()

                for filename in [
                    "hospital_specializations.csv",
                    "doctor_specializations.csv",
                    "specialization_cleaning_report.json"
                ]
            )
        }

        stale = (
            existing_districts - hospital_districts
        )

        if stale:

            raise ValueError(
                "Stale specialization districts: "
                f"{sorted(stale)}"
            )

    return districts


# ==========================================
# 10. LOAD VALID HOSPITAL IDS
# ==========================================

def load_hospital_ids(district):

    path = (
        HOSPITAL_DIR
        / district
        / "cleaned_hospitals.csv"
    )

    records = read_csv(
        path,
        {"hospital_id"}
    )

    hospital_ids = set()

    for row in records:

        hospital_id = row["hospital_id"]

        if not re.fullmatch(
            r"EHS\d+", hospital_id
        ):

            raise ValueError(
                f"Invalid hospital ID: {hospital_id}"
            )

        if hospital_id in hospital_ids:

            raise ValueError(
                f"Duplicate hospital ID: {hospital_id}"
            )

        hospital_ids.add(hospital_id)

    if not hospital_ids:

        raise ValueError(
            f"No hospitals in {district}"
        )

    return hospital_ids


# ==========================================
# 11. LOAD GROUPED DOCTOR DATA
# ==========================================

def load_doctor_data(district):

    folder = DOCTOR_DIR / district

    named_records = read_csv(
        folder / "cleaned_doctors.csv",
        DOCTOR_REQUIRED_COLUMNS
    )

    missing_records = read_csv(
        folder / "missing_doctor_names.csv",
        DOCTOR_REQUIRED_COLUMNS
    )

    seen_doctors = set()

    for row in named_records:

        name = clean_text(row["doctor_name"])

        if not name:

            raise ValueError(
                f"Empty doctor name in {district}"
            )

        key = (
            row["hospital_id"],
            name.casefold()
        )

        if key in seen_doctors:

            raise ValueError(
                f"Duplicate grouped doctor: {key}"
            )

        seen_doctors.add(key)

    for row in missing_records:

        if clean_text(row["doctor_name"]):

            raise ValueError(
                "Unexpected name in missing-name file"
            )

        if not clean_text(row["specialization"]):

            raise ValueError(
                "Missing specialization in "
                "missing-name file"
            )

    return named_records, missing_records


# ==========================================
# 12. EXPAND GROUPED SPECIALIZATIONS
# ==========================================

def expand_doctor_specializations(
    grouped_records
):

    expanded_records = []

    for row in grouped_records:

        combined = clean_text(
            row["specialization"]
        )

        if not combined:

            raise ValueError(
                f"Missing specialization: "
                f"{row['doctor_name']}"
            )

        specializations = [
            clean_text(item)

            for item in combined.split(",")
        ]

        seen = set()

        for specialization in specializations:

            if not specialization:

                raise ValueError(
                    "Empty specialization item"
                )

            key = specialization.casefold()

            if key in seen:

                raise ValueError(
                    "Repeated specialization for "
                    f"{row['doctor_name']}: "
                    f"{specialization}"
                )

            seen.add(key)

            expanded = dict(row)

            expanded["specialization"] = (
                specialization
            )

            expanded_records.append(expanded)

    return expanded_records


# ==========================================
# 13. VALIDATE DOCTOR QUALITY FLAGS
# ==========================================

def validate_doctor_quality_flags(
    grouped_records
):

    counts = Counter()

    distribution = Counter()

    multiple_review_records = 0

    high_review_records = 0

    flagged_doctor_records = 0

    for row in grouped_records:

        flags = split_flags(
            row["doctor_quality_flags"]
        )

        specialization_count = len(
            row["specialization"].split(",")
        )

        distribution[specialization_count] += 1

        if flags:

            flagged_doctor_records += 1

        counts.update(flags)

        expected = set()

        if specialization_count >= 10:

            expected.add(HIGH_REVIEW_FLAG)

            high_review_records += 1

        elif specialization_count >= 5:

            expected.add(MULTIPLE_REVIEW_FLAG)

            multiple_review_records += 1

        actual = flags & {
            MULTIPLE_REVIEW_FLAG,
            HIGH_REVIEW_FLAG
        }

        if actual != expected:

            raise ValueError(
                "Specialization count flag mismatch: "
                f"{row['hospital_id']} - "
                f"{row['doctor_name']}. "
                f"Expected {sorted(expected)}, "
                f"found {sorted(actual)}"
            )

    return {
        "grouped_doctor_quality_flags":
            dict(counts),

        "grouped_doctors_with_quality_flags":
            flagged_doctor_records,

        "multiple_specialization_review_records":
            multiple_review_records,

        "high_specialization_count_review_records":
            high_review_records,

        "total_specialization_count_review_records":
            multiple_review_records
            + high_review_records,

        "specialization_count_distribution":
            dict(sorted(distribution.items())),

        "maximum_specializations_per_doctor_record":
            max(distribution, default=0)
    }


# ==========================================
# 14. VALIDATE DOCTOR CLEANING REPORT
# ==========================================

def validate_doctor_cleaning_report(
    district,
    grouped_records,
    expanded_records,
    missing_records,
    quality_report
):

    path = (
        DOCTOR_DIR
        / district
        / "doctor_cleaning_report.json"
    )

    report = json.loads(
        path.read_text(
            encoding="utf-8-sig"
        )
    )

    if report.get("cleaning_version") != (
        REQUIRED_DOCTOR_VERSION
    ):

        raise ValueError(
            f"{district}: Doctor Cleaning "
            f"{REQUIRED_DOCTOR_VERSION} required"
        )

    if report.get("validation_status") != "PASSED":

        raise ValueError(
            f"Doctor validation not passed: "
            f"{district}"
        )

    checks = {
        "grouped_doctor_records":
            len(grouped_records),

        "cleaned_doctor_associations":
            len(expanded_records),

        "specialization_relationships_preserved":
            len(expanded_records),

        "missing_doctor_name_records":
            len(missing_records),

        "specialization_relationships_lost":
            0,

        "multiple_specialization_review_records":
            quality_report[
                "multiple_specialization_review_records"
            ],

        "high_specialization_count_review_records":
            quality_report[
                "high_specialization_count_review_records"
            ],

        "total_specialization_count_review_records":
            quality_report[
                "total_specialization_count_review_records"
            ]
    }

    for field, actual in checks.items():

        expected = report.get(field)

        if expected != actual:

            raise ValueError(
                f"{district}: Report mismatch for "
                f"{field}. Expected {expected}, "
                f"found {actual}"
            )


# ==========================================
# 15. ADD CATEGORY TO MASTER
# ==========================================

def add_to_master(master, specialization):

    specialization_id = specialization[
        "specialization_id"
    ]

    record = {
        column: specialization[column]

        for column in SPECIALIZATION_COLUMNS
    }

    if specialization_id not in master:

        master[specialization_id] = record

        return

    existing = master[specialization_id]

    for column in [
        "specialization_name",
        "category_type",
        "mapping_status"
    ]:

        if existing[column] != record[column]:

            # Unknown categories with identical
            # casefold names may share an ID.

            if (
                column == "specialization_name"

                and existing["mapping_status"]
                == "PENDING_REVIEW"

                and existing[column].casefold()
                == record[column].casefold()
            ):

                existing[column] = min(
                    existing[column],
                    record[column]
                )

                continue

            raise ValueError(
                f"Conflicting specialization ID: "
                f"{specialization_id}"
            )

    existing["original_specialization"] = (
        merge_values(
            existing["original_specialization"],
            record["original_specialization"]
        )
    )


# ==========================================
# 16. RELATIONSHIP KEYS
# ==========================================

def hospital_relationship_key(row):

    return (
        row["hospital_id"],
        row["specialization_id"]
    )


def doctor_relationship_key(row):

    return (
        row["hospital_id"],
        clean_text(row["doctor_name"]).casefold(),
        row["specialization_id"]
    )


def input_hospital_key(row):

    return (
        row["hospital_id"],

        clean_specialization(
            row["specialization"]
        )["specialization_id"]
    )


def input_doctor_key(row):

    return (
        row["hospital_id"],

        clean_text(
            row["doctor_name"]
        ).casefold(),

        clean_specialization(
            row["specialization"]
        )["specialization_id"]
    )


# ==========================================
# 17. PROCESS DISTRICT
# ==========================================

def process_district(district):

    hospital_ids = load_hospital_ids(
        district
    )

    grouped_records, missing_records = (
        load_doctor_data(district)
    )

    named_records = (
        expand_doctor_specializations(
            grouped_records
        )
    )

    quality_report = (
        validate_doctor_quality_flags(
            grouped_records
        )
    )

    validate_doctor_cleaning_report(
        district,
        grouped_records,
        named_records,
        missing_records,
        quality_report
    )

    all_records = (
        named_records + missing_records
    )

    master = {}

    hospital_specializations = {}

    doctor_specializations = {}

    unknown_categories = Counter()

    duplicate_associations = 0

    for row in all_records:

        hospital_id = row["hospital_id"]

        if hospital_id not in hospital_ids:

            raise ValueError(
                f"Invalid hospital relationship: "
                f"{hospital_id} in {district}"
            )

        doctor_name = clean_text(
            row["doctor_name"]
        )

        original = clean_text(
            row["specialization"]
        )

        specialization = clean_specialization(
            original
        )

        specialization_id = specialization[
            "specialization_id"
        ]

        name = specialization[
            "specialization_name"
        ]

        category = specialization[
            "category_type"
        ]

        flags = specialization[
            "specialization_quality_flags"
        ]

        source = clean_text(
            row["data_source"]
        )

        collected_at = clean_text(
            row["collected_at"]
        )

        if specialization["mapping_status"] == (
            "PENDING_REVIEW"
        ):

            unknown_categories[original] += 1

        add_to_master(
            master,
            specialization
        )

        # Hospital-specialization relationship.

        hospital_key = (
            hospital_id,
            specialization_id
        )

        if hospital_key not in (
            hospital_specializations
        ):

            hospital_specializations[
                hospital_key
            ] = {
                "hospital_id":
                    hospital_id,

                "specialization_id":
                    specialization_id,

                "specialization_name":
                    name,

                "category_type":
                    category,

                "original_specialization":
                    original,

                "doctor_details_available":
                    "NO",

                "doctor_name_count":
                    0,

                "missing_doctor_name_records":
                    0,

                "data_source":
                    source,

                "collected_at":
                    collected_at,

                "specialization_quality_flags":
                    flags,

                "_doctor_names":
                    set()
            }

        hospital_record = (
            hospital_specializations[
                hospital_key
            ]
        )

        merge_fields = {
            "original_specialization":
                original,

            "data_source":
                source,

            "collected_at":
                collected_at,

            "specialization_quality_flags":
                flags
        }

        for column, value in merge_fields.items():

            hospital_record[column] = (
                merge_values(
                    hospital_record[column],
                    value
                )
            )

        # Missing doctor name:
        # preserve hospital category only.

        if not doctor_name:

            hospital_record[
                "missing_doctor_name_records"
            ] += 1

            continue

        doctor_name_key = doctor_name.casefold()

        hospital_record[
            "_doctor_names"
        ].add(doctor_name_key)

        hospital_record[
            "doctor_details_available"
        ] = "YES"

        doctor_key = (
            hospital_id,
            doctor_name_key,
            specialization_id
        )

        doctor_record = {
            "hospital_id":
                hospital_id,

            "doctor_name":
                doctor_name,

            "specialization_id":
                specialization_id,

            "specialization_name":
                name,

            "category_type":
                category,

            "original_specialization":
                original,

            "original_doctor_name":
                row["original_doctor_name"],

            "data_source":
                source,

            "collected_at":
                collected_at,

            "doctor_quality_flags":
                row["doctor_quality_flags"],

            "specialization_quality_flags":
                flags
        }

        # Collapse only identical mapped
        # relationship keys.

        if doctor_key in doctor_specializations:

            duplicate_associations += 1

            existing = doctor_specializations[
                doctor_key
            ]

            for column in [
                "original_specialization",
                "original_doctor_name",
                "data_source",
                "collected_at",
                "doctor_quality_flags",
                "specialization_quality_flags"
            ]:

                existing[column] = merge_values(
                    existing[column],
                    doctor_record[column]
                )

            existing[
                "specialization_quality_flags"
            ] = merge_values(
                existing[
                    "specialization_quality_flags"
                ],
                "DUPLICATE_ASSOCIATION_MERGED"
            )

        else:

            doctor_specializations[
                doctor_key
            ] = doctor_record

    hospital_output = []

    for record in (
        hospital_specializations.values()
    ):

        record["doctor_name_count"] = len(
            record.pop("_doctor_names")
        )

        hospital_output.append(record)

    doctor_output = list(
        doctor_specializations.values()
    )

    # Use consistent master category names.

    for row in hospital_output + doctor_output:

        category_record = master[
            row["specialization_id"]
        ]

        row["specialization_name"] = (
            category_record["specialization_name"]
        )

    hospital_output.sort(
        key=lambda row: (
            row["hospital_id"],
            row["specialization_name"].casefold()
        )
    )

    doctor_output.sort(
        key=lambda row: (
            row["hospital_id"],
            row["doctor_name"].casefold(),
            row["specialization_name"].casefold()
        )
    )

    validate_relationships(
        hospital_ids,
        grouped_records,
        named_records,
        missing_records,
        hospital_output,
        doctor_output,
        master,
        duplicate_associations
    )

    report = generate_district_report(
        district,
        hospital_ids,
        grouped_records,
        named_records,
        missing_records,
        hospital_output,
        doctor_output,
        master,
        unknown_categories,
        duplicate_associations,
        quality_report
    )

    original_categories = {
        specialization_key(
            clean_specialization(
                row["specialization"]
            )["original_specialization"]
        )

        for row in all_records
    }

    return {
        "hospital_ids":
            hospital_ids,

        "original_categories":
            original_categories,

        "specialization_master":
            master,

        "hospital_specializations":
            hospital_output,

        "doctor_specializations":
            doctor_output,

        "report":
            report
    }


# ==========================================
# 18. VALIDATE ALL RELATIONSHIPS
# ==========================================

def validate_relationships(
    hospital_ids,
    grouped_records,
    named_records,
    missing_records,
    hospital_output,
    doctor_output,
    master,
    duplicate_associations
):

    expected_hospital_keys = {
        input_hospital_key(row)

        for row in named_records + missing_records
    }

    actual_hospital_keys = {
        hospital_relationship_key(row)

        for row in hospital_output
    }

    if len(actual_hospital_keys) != len(
        hospital_output
    ):

        raise ValueError(
            "Duplicate hospital specialization"
        )

    if expected_hospital_keys != (
        actual_hospital_keys
    ):

        raise ValueError(
            "Hospital specialization relationships "
            "were changed or lost"
        )

    expected_doctor_keys = {
        input_doctor_key(row)

        for row in named_records
    }

    actual_doctor_keys = {
        doctor_relationship_key(row)

        for row in doctor_output
    }

    if len(actual_doctor_keys) != len(
        doctor_output
    ):

        raise ValueError(
            "Duplicate doctor specialization"
        )

    if expected_doctor_keys != actual_doctor_keys:

        raise ValueError(
            "Doctor specialization relationships "
            "were changed or lost"
        )

    if (
        len(doctor_output)
        + duplicate_associations
        != len(named_records)
    ):

        raise ValueError(
            "Doctor association count mismatch"
        )

    # Validate every missing-name relationship.

    expected_missing = Counter(
        input_hospital_key(row)

        for row in missing_records
    )

    actual_missing = Counter()

    for row in hospital_output:

        count = row[
            "missing_doctor_name_records"
        ]

        if count:

            actual_missing[
                hospital_relationship_key(row)
            ] = count

    if expected_missing != actual_missing:

        raise ValueError(
            "Missing-name relationships changed"
        )

    # Validate exact doctor-name pairs.

    expected_doctors = {
        (
            row["hospital_id"],
            clean_text(
                row["doctor_name"]
            ).casefold()
        )

        for row in grouped_records
    }

    actual_doctors = {
        (
            row["hospital_id"],
            row["doctor_name"].casefold()
        )

        for row in doctor_output
    }

    if expected_doctors != actual_doctors:

        raise ValueError(
            "Grouped doctor-name pairs changed"
        )

    # Validate doctor quality flags.

    expected_flags = defaultdict(set)

    for row in named_records:

        expected_flags[
            input_doctor_key(row)
        ].update(
            split_flags(
                row["doctor_quality_flags"]
            )
        )

    for row in doctor_output:

        key = doctor_relationship_key(row)

        actual_flags = split_flags(
            row["doctor_quality_flags"]
        )

        if actual_flags != expected_flags[key]:

            raise ValueError(
                f"Doctor quality flags changed: {key}"
            )

    # Validate category-level doctor counts.

    expected_names = defaultdict(set)

    for row in doctor_output:

        key = hospital_relationship_key(row)

        if key not in actual_hospital_keys:

            raise ValueError(
                f"Missing hospital category: {key}"
            )

        if not row["doctor_name"]:

            raise ValueError(
                "Empty doctor name in output"
            )

        expected_names[key].add(
            row["doctor_name"].casefold()
        )

    for row in hospital_output:

        key = hospital_relationship_key(row)

        expected_count = len(
            expected_names[key]
        )

        if row["doctor_name_count"] != (
            expected_count
        ):

            raise ValueError(
                f"Incorrect doctor count: {key}"
            )

        expected_available = (
            "YES" if expected_count else "NO"
        )

        if row["doctor_details_available"] != (
            expected_available
        ):

            raise ValueError(
                f"Incorrect doctor availability: {key}"
            )

    # Validate hospital IDs and master IDs.

    for row in hospital_output + doctor_output:

        if row["hospital_id"] not in hospital_ids:

            raise ValueError(
                "Invalid output hospital ID"
            )

        specialization_id = row[
            "specialization_id"
        ]

        if specialization_id not in master:

            raise ValueError(
                "Invalid output specialization ID"
            )

        category = master[specialization_id]

        for column in [
            "specialization_name",
            "category_type"
        ]:

            if row[column] != category[column]:

                raise ValueError(
                    "Specialization master mismatch"
                )

    return True


# ==========================================
# 19. GENERATE DISTRICT REPORT
# ==========================================

def generate_district_report(
    district,
    hospital_ids,
    grouped_records,
    named_records,
    missing_records,
    hospital_output,
    doctor_output,
    master,
    unknown_categories,
    duplicate_associations,
    quality_report
):

    all_records = (
        named_records + missing_records
    )

    hospitals_with_specializations = {
        row["hospital_id"]

        for row in hospital_output
    }

    hospitals_with_doctors = {
        row["hospital_id"]

        for row in doctor_output
    }

    unique_doctors = {
        (
            row["hospital_id"],
            row["doctor_name"].casefold()
        )

        for row in doctor_output
    }

    original_categories = {
        specialization_key(
            clean_specialization(
                row["specialization"]
            )["original_specialization"]
        )

        for row in all_records
    }

    report = {
        "cleaning_version":
            CLEANING_VERSION,

        "doctor_cleaning_version":
            REQUIRED_DOCTOR_VERSION,

        "district":
            district,

        "total_hospitals":
            len(hospital_ids),

        "input_grouped_doctor_records":
            len(grouped_records),

        "input_named_doctor_records":
            len(named_records),

        "expanded_doctor_specialization_records":
            len(named_records),

        "additional_relationship_rows_after_expansion":
            len(named_records)
            - len(grouped_records),

        "input_missing_doctor_name_records":
            len(missing_records),

        "total_input_csv_rows":
            len(grouped_records)
            + len(missing_records),

        "total_input_records":
            len(all_records),

        "original_specialization_categories":
            len(original_categories),

        "cleaned_specialization_categories":
            len(master),

        "known_specialization_categories":
            sum(
                row["mapping_status"]
                == "STANDARDIZED"

                for row in master.values()
            ),

        "unknown_specialization_categories":
            sum(
                row["mapping_status"]
                == "PENDING_REVIEW"

                for row in master.values()
            ),

        "unknown_specialization_records":
            sum(unknown_categories.values()),

        "unique_hospital_specialization_relationships":
            len(hospital_output),

        "repeated_hospital_specialization_rows_collapsed":
            len(all_records)
            - len(hospital_output),

        "doctor_specialization_relationships":
            len(doctor_output),

        "duplicate_doctor_associations_merged":
            duplicate_associations,

        "unique_hospital_doctor_name_pairs":
            len(unique_doctors),

        "specialization_relationships_lost":
            0,

        "hospital_specializations_with_doctor_names":
            sum(
                row["doctor_details_available"]
                == "YES"

                for row in hospital_output
            ),

        "hospital_specializations_without_doctor_names":
            sum(
                row["doctor_details_available"]
                == "NO"

                for row in hospital_output
            ),

        "missing_doctor_name_records_preserved":
            sum(
                row["missing_doctor_name_records"]

                for row in hospital_output
            ),

        "hospitals_with_specializations":
            len(hospitals_with_specializations),

        "hospitals_without_specializations":
            len(
                hospital_ids
                - hospitals_with_specializations
            ),

        "hospitals_without_specialization_ids":
            sorted(
                hospital_ids
                - hospitals_with_specializations
            ),

        "hospitals_with_doctor_names":
            len(hospitals_with_doctors),

        "hospitals_without_doctor_names":
            len(
                hospital_ids
                - hospitals_with_doctors
            ),

        "hospitals_without_doctor_name_ids":
            sorted(
                hospital_ids
                - hospitals_with_doctors
            ),

        "invalid_hospital_relationships":
            0,

        "category_type_counts":
            dict(
                Counter(
                    row["category_type"]

                    for row in master.values()
                )
            ),

        "unknown_categories":
            dict(unknown_categories),

        "doctor_quality_flags_preserved":
            True,

        "validation_status":
            "PASSED"
    }

    report.update(quality_report)

    return report


# ==========================================
# 20. GENERATE OVERALL SUMMARY
# ==========================================

def generate_summary(batches, master):

    all_hospital_ids = set()

    original_categories = set()

    hospital_relationships = []

    doctor_relationships = []

    unknown_categories = Counter()

    doctor_quality_flags = Counter()

    distribution = Counter()

    for district, result in batches.items():

        ids = result["hospital_ids"]

        if all_hospital_ids & ids:

            raise ValueError(
                "Hospital IDs repeated across districts"
            )

        all_hospital_ids.update(ids)

        original_categories.update(
            result["original_categories"]
        )

        hospital_relationships.extend(
            result["hospital_specializations"]
        )

        doctor_relationships.extend(
            result["doctor_specializations"]
        )

        report = result["report"]

        unknown_categories.update(
            report["unknown_categories"]
        )

        doctor_quality_flags.update(
            report["grouped_doctor_quality_flags"]
        )

        distribution.update(
            report[
                "specialization_count_distribution"
            ]
        )

    sum_fields = [
        "input_grouped_doctor_records",

        "input_named_doctor_records",

        "expanded_doctor_specialization_records",

        "additional_relationship_rows_after_expansion",

        "input_missing_doctor_name_records",

        "total_input_csv_rows",

        "total_input_records",

        "unknown_specialization_records",

        "unique_hospital_specialization_relationships",

        "repeated_hospital_specialization_rows_collapsed",

        "doctor_specialization_relationships",

        "duplicate_doctor_associations_merged",

        "unique_hospital_doctor_name_pairs",

        "specialization_relationships_lost",

        "hospital_specializations_with_doctor_names",

        "hospital_specializations_without_doctor_names",

        "missing_doctor_name_records_preserved",

        "invalid_hospital_relationships",

        "grouped_doctors_with_quality_flags",

        "multiple_specialization_review_records",

        "high_specialization_count_review_records",

        "total_specialization_count_review_records"
    ]

    summary = {
        "cleaning_version":
            CLEANING_VERSION,

        "doctor_cleaning_version":
            REQUIRED_DOCTOR_VERSION,

        "total_districts":
            len(batches),

        "districts_processed":
            sorted(batches),

        "total_hospitals":
            len(all_hospital_ids)
    }

    for field in sum_fields:

        summary[field] = sum(
            result["report"][field]

            for result in batches.values()
        )

    hospital_keys = {
        hospital_relationship_key(row)

        for row in hospital_relationships
    }

    doctor_keys = {
        doctor_relationship_key(row)

        for row in doctor_relationships
    }

    if len(hospital_keys) != len(
        hospital_relationships
    ):

        raise ValueError(
            "Global duplicate hospital relationship"
        )

    if len(doctor_keys) != len(
        doctor_relationships
    ):

        raise ValueError(
            "Global duplicate doctor relationship"
        )

    for row in doctor_relationships:

        if hospital_relationship_key(row) not in (
            hospital_keys
        ):

            raise ValueError(
                "Global hospital relationship missing"
            )

    used_master_ids = {
        row["specialization_id"]

        for row in hospital_relationships
    }

    if used_master_ids != set(master):

        raise ValueError(
            "Specialization master ID mismatch"
        )

    unique_doctors = {
        (
            row["hospital_id"],
            row["doctor_name"].casefold()
        )

        for row in doctor_relationships
    }

    if len(unique_doctors) != summary[
        "input_grouped_doctor_records"
    ]:

        raise ValueError(
            "Global grouped doctor count mismatch"
        )

    if (
        len(doctor_relationships)

        + summary[
            "duplicate_doctor_associations_merged"
        ]

        != summary[
            "input_named_doctor_records"
        ]
    ):

        raise ValueError(
            "Global doctor association mismatch"
        )

    if summary[
        "input_missing_doctor_name_records"
    ] != summary[
        "missing_doctor_name_records_preserved"
    ]:

        raise ValueError(
            "Global missing-name count mismatch"
        )

    if summary["total_input_records"] != (
        summary["input_named_doctor_records"]

        + summary[
            "input_missing_doctor_name_records"
        ]
    ):

        raise ValueError(
            "Global input record count mismatch"
        )

    if summary["total_input_csv_rows"] != (
        summary["input_grouped_doctor_records"]

        + summary[
            "input_missing_doctor_name_records"
        ]
    ):

        raise ValueError(
            "Global physical CSV row mismatch"
        )

    hospitals_with_specializations = {
        row["hospital_id"]

        for row in hospital_relationships
    }

    hospitals_with_doctors = {
        row["hospital_id"]

        for row in doctor_relationships
    }

    summary.update({

        "original_specialization_categories":
            len(original_categories),

        "cleaned_specialization_categories":
            len(master),

        "known_specialization_categories":
            sum(
                row["mapping_status"]
                == "STANDARDIZED"

                for row in master.values()
            ),

        "unknown_specialization_categories":
            sum(
                row["mapping_status"]
                == "PENDING_REVIEW"

                for row in master.values()
            ),

        "hospitals_with_specializations":
            len(hospitals_with_specializations),

        "hospitals_without_specializations":
            len(
                all_hospital_ids
                - hospitals_with_specializations
            ),

        "hospitals_without_specialization_ids":
            sorted(
                all_hospital_ids
                - hospitals_with_specializations
            ),

        "hospitals_with_doctor_names":
            len(hospitals_with_doctors),

        "hospitals_without_doctor_names":
            len(
                all_hospital_ids
                - hospitals_with_doctors
            ),

        "hospitals_without_doctor_name_ids":
            sorted(
                all_hospital_ids
                - hospitals_with_doctors
            ),

        "category_type_counts":
            dict(
                Counter(
                    row["category_type"]

                    for row in master.values()
                )
            ),

        "unknown_categories":
            dict(unknown_categories),

        "grouped_doctor_quality_flags":
            dict(doctor_quality_flags),

        "specialization_count_distribution":
            dict(sorted(distribution.items())),

        "maximum_specializations_per_doctor_record":
            max(distribution, default=0),

        "district_hospital_counts":
            {
                district: len(result["hospital_ids"])

                for district, result in batches.items()
            },

        "district_doctor_relationship_counts":
            {
                district: len(
                    result["doctor_specializations"]
                )

                for district, result in batches.items()
            },

        "doctor_quality_flags_preserved":
            True,

        "validation_status":
            "PASSED"
    })

    return summary


# ==========================================
# 21. SAVE CSV
# ==========================================

def save_csv(path, records, columns):

    path.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    temporary = path.with_suffix(
        ".csv.tmp"
    )

    with temporary.open(
        "w",
        encoding="utf-8-sig",
        newline=""
    ) as file:

        writer = csv.DictWriter(
            file,
            fieldnames=columns,
            extrasaction="raise"
        )

        writer.writeheader()

        writer.writerows(records)

    temporary.replace(path)


# ==========================================
# 22. SAVE JSON
# ==========================================

def save_json(path, report):

    path.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    temporary = path.with_suffix(
        ".json.tmp"
    )

    temporary.write_text(
        json.dumps(
            report,
            indent=4,
            ensure_ascii=False
        ),
        encoding="utf-8"
    )

    temporary.replace(path)


# ==========================================
# 23. MAIN EXECUTION
# ==========================================

def main():

    print("=" * 65)

    print(
        "CUROPLUS SPECIALIZATION CLEANING V3"
    )

    print("=" * 65)

    print("Hospital directory:", HOSPITAL_DIR)

    print("Doctor directory:", DOCTOR_DIR)

    print("Output directory:", OUTPUT_DIR)

    print("Dynamic district discovery: ENABLED")

    print("Dynamic record counts: ENABLED")

    print("Stable specialization IDs: ENABLED")

    print("Doctor quality flag validation: ENABLED")

    print("Unknown category preservation: ENABLED")

    print("Hardcoded hospital IDs: DISABLED")

    print("Hardcoded doctor names: DISABLED")

    print(
        "Configured specialization categories:",
        len(SPECIALIZATION_MAPPING)
    )

    districts = discover_districts()

    print("\nDistricts discovered:", len(districts))

    print("Districts:", districts)

    batches = {}

    master = {}

    all_hospital_ids = set()

    # Process all districts before saving.

    for district in districts:

        print("\nProcessing:", district.upper())

        result = process_district(district)

        overlapping_ids = (
            all_hospital_ids
            & result["hospital_ids"]
        )

        if overlapping_ids:

            raise ValueError(
                "Hospital IDs repeated across districts: "
                f"{sorted(overlapping_ids)}"
            )

        all_hospital_ids.update(
            result["hospital_ids"]
        )

        batches[district] = result

        for specialization in result[
            "specialization_master"
        ].values():

            add_to_master(
                master,
                specialization
            )

        print("District validation: PASSED")

    # Apply consistent global category names.

    for result in batches.values():

        for row in (
            result["hospital_specializations"]
            + result["doctor_specializations"]
        ):

            specialization = master[
                row["specialization_id"]
            ]

            row["specialization_name"] = (
                specialization["specialization_name"]
            )

            row["category_type"] = (
                specialization["category_type"]
            )

    summary = generate_summary(
        batches,
        master
    )

    print("\n" + "=" * 65)

    print("VALIDATION RESULTS")

    print("=" * 65)

    print("Hospital IDs: PASSED")

    print("Grouped doctor records: PASSED")

    print("Hospital specialization relationships: PASSED")

    print("Doctor specialization relationships: PASSED")

    print("Missing doctor-name preservation: PASSED")

    print("Doctor quality flag preservation: PASSED")

    print("Specialization count review flags: PASSED")

    print("Specialization master IDs: PASSED")

    print("Global relationship validation: PASSED")

    # Save district output files.

    for district, result in batches.items():

        folder = OUTPUT_DIR / district

        save_csv(
            folder / "hospital_specializations.csv",

            result["hospital_specializations"],

            HOSPITAL_SPECIALIZATION_COLUMNS
        )

        save_csv(
            folder / "doctor_specializations.csv",

            result["doctor_specializations"],

            DOCTOR_SPECIALIZATION_COLUMNS
        )

        save_json(
            folder / "specialization_cleaning_report.json",

            result["report"]
        )

        print("\n" + "=" * 65)

        print(district.upper())

        print("=" * 65)

        print(
            json.dumps(
                result["report"],
                indent=4
            )
        )

    # Save specialization master.

    master_records = sorted(
        master.values(),

        key=lambda row: row[
            "specialization_id"
        ]
    )

    save_csv(
        OUTPUT_DIR / "specializations.csv",
        master_records,
        SPECIALIZATION_COLUMNS
    )

    save_json(
        OUTPUT_DIR / "specialization_summary.json",
        summary
    )

    print("\n" + "=" * 65)

    print(
        "CUROPLUS SPECIALIZATION CLEANING V3 SUMMARY"
    )

    print("=" * 65)

    print(
        json.dumps(
            summary,
            indent=4
        )
    )

    if summary[
        "unknown_specialization_categories"
    ]:

        print(
            "\nWARNING: Unknown specialization "
            "categories require review."
        )

    if summary[
        "total_specialization_count_review_records"
    ]:

        print(
            "\nWARNING: Some doctor specialization "
            "associations require verification."
        )

    print("\nSpecialization Cleaning V3 completed.")

    print(
        "Grouped doctor records:",
        summary["input_grouped_doctor_records"]
    )

    print(
        "Doctor-specialization relationships:",
        summary["doctor_specialization_relationships"]
    )

    print(
        "Hospital-specialization relationships:",
        summary[
            "unique_hospital_specialization_relationships"
        ]
    )

    print(
        "Specialization relationships lost:",
        summary["specialization_relationships_lost"]
    )

    print("Existing hospital and doctor files unchanged.")

    print("Output directory:", OUTPUT_DIR)


if __name__ == "__main__":

    main()
