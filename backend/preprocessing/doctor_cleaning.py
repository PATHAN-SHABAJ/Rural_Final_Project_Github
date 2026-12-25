
import csv
import json
import re
import unicodedata

from pathlib import Path
from collections import Counter, defaultdict


# ==========================================
# 1. CONFIGURATION
# ==========================================

BASE_DIR = Path(__file__).resolve().parents[2]

RAW_DIR = BASE_DIR / "data" / "raw"

HOSPITAL_DIR = (
    BASE_DIR / "data" / "cleaned" / "hospital"
)

OUTPUT_DIR = (
    BASE_DIR / "data" / "cleaned" / "doctor"
)

MATCHED_DIR = BASE_DIR / "data" / "matched_v2"

CLEANING_VERSION = "V4"

MULTIPLE_SPECIALIZATION_THRESHOLD = 5

HIGH_SPECIALIZATION_THRESHOLD = 10

MISSING_VALUES = {
    "",
    "--NA--",
    "NA",
    "N/A",
    "NULL",
    "NONE",
    "-",
    "NOT AVAILABLE",
    "DR",
    "DR."
}

REQUIRED_COLUMNS = {
    "hospital_id",
    "doctor_name",
    "specialization",
    "data_source",
    "collected_at"
}

OUTPUT_COLUMNS = [
    "hospital_id",
    "doctor_name",
    "specialization",
    "data_source",
    "collected_at",
    "original_doctor_name",
    "doctor_quality_flags"
]


# ==========================================
# 2. BASIC TEXT CLEANING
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


def clean_hospital_id(value):

    return clean_text(value).upper()


def validate_hospital_id(hospital_id):

    if not re.fullmatch(r"EHS\d+", hospital_id):

        raise ValueError(
            f"Invalid WJHS hospital ID: {hospital_id}"
        )


# ==========================================
# 3. DOCTOR NAME CLEANING
# ==========================================

def clean_doctor_name(value):

    name = clean_text(value)

    flags = set()

    if not name:
        return "", {"MISSING_DOCTOR_NAME"}

    has_prefix = False

    prefix_pattern = r"^dr(?:\.\s*|\s+)"

    if re.match(
        prefix_pattern,
        name,
        flags=re.I
    ):

        name = re.sub(
            prefix_pattern,
            "",
            name,
            count=1,
            flags=re.I
        ).strip()

        has_prefix = True

    elif re.match(r"^DR[A-Z]", name):

        name = name[2:].strip()

        has_prefix = True

        flags.add(
            "JOINED_DR_PREFIX_CORRECTED_PENDING_REVIEW"
        )

    elif name.upper().startswith("DR"):

        flags.add(
            "POSSIBLE_JOINED_DR_PREFIX"
        )

    name = clean_text(name)

    if not name:

        flags.add("MISSING_DOCTOR_NAME")

        return "", flags

    if re.search(
        r"\d|[@#$%&*/\\]",
        name
    ):

        flags.add(
            "SUSPICIOUS_NAME_CHARACTERS"
        )

    if len(name) < 3:

        flags.add("SHORT_DOCTOR_NAME")

    if not any(
        character.isalpha()
        for character in name
    ):

        flags.add("NAME_WITHOUT_LETTERS")

    name = name.title()

    if has_prefix:

        name = "Dr. " + name

    return name, flags


def doctor_name_key(name):

    return clean_text(name).casefold()


# ==========================================
# 4. SPECIALIZATION CLEANING
# ==========================================

def clean_specialization(value):

    return clean_text(value)


def specialization_display_name(value):

    value = clean_specialization(value)

    value = value.title()

    value = re.sub(
        r"\bEnt\b",
        "ENT",
        value
    )

    return value


def specialization_count(value):

    return len({

        item.strip().casefold()

        for item in str(value or "").split(",")

        if item.strip()
    })


# ==========================================
# 5. CSV READING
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

        missing_columns = (
            required_columns - set(columns)
        )

        if missing_columns:

            raise ValueError(
                f"Missing columns in {path}: "
                f"{sorted(missing_columns)}"
            )

        records = []

        for row_number, row in enumerate(
            reader,
            start=2
        ):

            if None in row or any(
                value is None
                for value in row.values()
            ):

                raise ValueError(
                    f"Invalid CSV row in {path}, "
                    f"row number {row_number}"
                )

            records.append(row)

        return records


# ==========================================
# 6. DYNAMIC DISTRICT DISCOVERY
# ==========================================

def discover_districts():

    if not HOSPITAL_DIR.is_dir():

        raise FileNotFoundError(
            f"Hospital directory missing: {HOSPITAL_DIR}"
        )

    districts = sorted(

        folder.name

        for folder in HOSPITAL_DIR.iterdir()

        if folder.is_dir()

        and (
            folder / "cleaned_hospitals.csv"
        ).is_file()
    )

    if not districts:

        raise ValueError(
            "No cleaned hospital districts found"
        )

    return districts


# ==========================================
# 7. LOAD ACCEPTED HOSPITAL IDS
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

        hospital_id = clean_hospital_id(
            row["hospital_id"]
        )

        validate_hospital_id(hospital_id)

        if hospital_id in hospital_ids:

            raise ValueError(
                f"Duplicate hospital ID: {hospital_id}"
            )

        hospital_ids.add(hospital_id)

    if not hospital_ids:

        raise ValueError(
            f"No accepted hospitals in {district}"
        )

    return hospital_ids


# ==========================================
# 8. LOAD UNMATCHED HOSPITAL IDS
# ==========================================

def load_unmatched_hospital_ids(district):

    path = (
        MATCHED_DIR
        / district
        / "unmatched_hospitals.csv"
    )

    records = read_csv(
        path,
        {"hospital_id"}
    )

    hospital_ids = set()

    for row in records:

        hospital_id = clean_hospital_id(
            row["hospital_id"]
        )

        validate_hospital_id(hospital_id)

        if hospital_id in hospital_ids:

            raise ValueError(
                f"Repeated unmatched hospital ID: "
                f"{hospital_id}"
            )

        hospital_ids.add(hospital_id)

    return hospital_ids


# ==========================================
# 9. DYNAMIC RAW FILE SELECTION
# ==========================================

def load_raw_doctor_data(
    district,
    accepted_ids,
    unmatched_ids
):

    folder = RAW_DIR / district

    expected_ids = (
        accepted_ids | unmatched_ids
    )

    if not expected_ids:

        raise ValueError(
            f"No expected hospital IDs: {district}"
        )

    candidates = []

    file_pairs = [

        (
            "raw_doctors.csv",
            "raw_hospitals.csv"
        ),

        (
            "partial_raw_doctors.csv",
            "partial_raw_hospitals.csv"
        )
    ]

    for doctor_filename, hospital_filename in file_pairs:

        doctor_path = folder / doctor_filename

        hospital_path = folder / hospital_filename

        if not (
            doctor_path.is_file()
            and hospital_path.is_file()
        ):

            continue

        raw_hospitals = read_csv(
            hospital_path,
            {"hospital_id"}
        )

        raw_hospital_ids = set()

        for row in raw_hospitals:

            hospital_id = clean_hospital_id(
                row["hospital_id"]
            )

            validate_hospital_id(hospital_id)

            if hospital_id in raw_hospital_ids:

                raise ValueError(
                    f"Duplicate raw hospital ID: "
                    f"{hospital_id} in {hospital_path}"
                )

            raw_hospital_ids.add(hospital_id)

        # The raw hospital snapshot must match
        # the hospital matching input.

        if raw_hospital_ids != expected_ids:

            continue

        raw_doctors = read_csv(
            doctor_path,
            REQUIRED_COLUMNS
        )

        doctor_hospital_ids = {

            clean_hospital_id(row["hospital_id"])

            for row in raw_doctors
        }

        invalid_ids = (
            doctor_hospital_ids
            - raw_hospital_ids
        )

        if invalid_ids:

            raise ValueError(
                f"Unknown raw doctor hospital IDs "
                f"in {doctor_path}: "
                f"{sorted(invalid_ids)}"
            )

        candidates.append({

            "path": doctor_path,

            "hospital_path": hospital_path,

            "records": raw_doctors
        })

    if not candidates:

        raise ValueError(
            f"No matching raw hospital and doctor "
            f"snapshot found for {district}"
        )

    # If both complete and partial snapshots
    # contain the same hospital IDs, do not
    # guess which doctor snapshot is correct.

    if len(candidates) > 1:

        first = candidates[0]["records"]

        second = candidates[1]["records"]

        if first != second:

            raise ValueError(
                f"Conflicting raw doctor snapshots "
                f"for {district}. Review complete "
                f"and partial files before continuing."
            )

    selected = candidates[0]

    print(
        f"{district}: "
        f"{selected['path'].name} selected"
    )

    return selected["records"], selected["path"]


# ==========================================
# 10. CLEAN INDIVIDUAL DOCTOR RECORD
# ==========================================

def clean_doctor_record(raw):

    hospital_id = clean_hospital_id(
        raw.get("hospital_id")
    )

    doctor_name, flags = clean_doctor_name(
        raw.get("doctor_name")
    )

    specialization = clean_specialization(
        raw.get("specialization")
    )

    if not specialization:

        flags.add("MISSING_SPECIALIZATION")

    data_source = clean_text(
        raw.get("data_source")
    )

    collected_at = clean_text(
        raw.get("collected_at")
    )

    if not data_source:

        flags.add("MISSING_DATA_SOURCE")

    if not collected_at:

        flags.add(
            "MISSING_COLLECTION_TIMESTAMP"
        )

    return {

        "hospital_id": hospital_id,

        "doctor_name": doctor_name,

        "specialization": specialization,

        "data_source": data_source,

        "collected_at": collected_at,

        "original_doctor_name":
            raw.get("doctor_name", ""),

        "doctor_quality_flags":
            "|".join(sorted(flags))
    }


# ==========================================
# 11. ASSOCIATION KEY
# ==========================================

def association_key(row):

    return (

        row["hospital_id"],

        doctor_name_key(
            row["doctor_name"]
        ),

        row["specialization"].casefold()
    )


# ==========================================
# 12. MERGE METADATA
# ==========================================

def merge_values(first, second):

    values = set()

    for value in (first, second):

        for item in str(value or "").split("|"):

            item = item.strip()

            if item:

                values.add(item)

    return " | ".join(sorted(values))


def merge_flags(first, second):

    flags = set()

    for value in (first, second):

        for flag in str(value or "").split("|"):

            flag = flag.strip()

            if flag:

                flags.add(flag)

    return "|".join(sorted(flags))


def merge_metadata(existing, incoming):

    for column in [

        "original_doctor_name",

        "data_source",

        "collected_at"
    ]:

        existing[column] = merge_values(

            existing[column],

            incoming[column]
        )

    existing["doctor_quality_flags"] = merge_flags(

        existing["doctor_quality_flags"],

        incoming["doctor_quality_flags"]
    )


# ==========================================
# 13. EXACT DUPLICATE ASSOCIATIONS
# ==========================================

def merge_duplicate_flags(existing, incoming):

    merge_metadata(existing, incoming)

    existing["doctor_quality_flags"] = merge_flags(

        existing["doctor_quality_flags"],

        "DUPLICATE_ASSOCIATION_MERGED"
    )


# ==========================================
# 14. SPECIALIZATION COUNT REVIEW
# ==========================================

def get_specialization_review_flag(count):

    if count >= HIGH_SPECIALIZATION_THRESHOLD:

        return "HIGH_SPECIALIZATION_COUNT_REVIEW"

    if count >= MULTIPLE_SPECIALIZATION_THRESHOLD:

        return "MULTIPLE_SPECIALIZATIONS_REVIEW"

    return ""


# ==========================================
# 15. GROUP DOCTOR RECORDS
# ==========================================

def group_doctor_records(named_records):

    grouped = {}

    for row in named_records:

        hospital_id = row["hospital_id"]

        doctor_name = row["doctor_name"]

        specialization = row["specialization"]

        if "," in specialization:

            raise ValueError(
                "Specialization contains a comma. "
                "Review category before grouping: "
                f"{specialization}"
            )

        if not specialization:

            raise ValueError(
                f"Missing specialization for "
                f"{doctor_name} at {hospital_id}"
            )

        key = (

            hospital_id,

            doctor_name_key(doctor_name)
        )

        if key not in grouped:

            grouped[key] = {

                "hospital_id": hospital_id,

                "doctor_name": doctor_name,

                "specialization": "",

                "data_source":
                    row["data_source"],

                "collected_at":
                    row["collected_at"],

                "original_doctor_name":
                    row["original_doctor_name"],

                "doctor_quality_flags":
                    row["doctor_quality_flags"],

                "_specializations": {}
            }

        record = grouped[key]

        spec_key = specialization.casefold()

        if spec_key not in record["_specializations"]:

            record["_specializations"][spec_key] = (
                specialization_display_name(
                    specialization
                )
            )

        merge_metadata(record, row)

    output = []

    for record in grouped.values():

        specializations = sorted(

            record["_specializations"].values(),

            key=str.casefold
        )

        record["specialization"] = ", ".join(
            specializations
        )

        count = len(specializations)

        review_flag = get_specialization_review_flag(
            count
        )

        if review_flag:

            record["doctor_quality_flags"] = merge_flags(

                record["doctor_quality_flags"],

                review_flag
            )

        del record["_specializations"]

        output.append(record)

    output.sort(

        key=lambda row: (

            row["hospital_id"],

            row["doctor_name"].casefold()
        )
    )

    return output


# ==========================================
# 16. VALIDATE GROUPED RECORDS
# ==========================================

def validate_grouped_records(
    named_records,
    grouped_records
):

    original_associations = {

        association_key(row)

        for row in named_records
    }

    final_associations = set()

    seen_doctor_pairs = set()

    for row in grouped_records:

        hospital_id = row["hospital_id"]

        name_key = doctor_name_key(
            row["doctor_name"]
        )

        pair = (
            hospital_id,
            name_key
        )

        if not name_key:

            raise ValueError(
                "Empty doctor name in grouped data"
            )

        if pair in seen_doctor_pairs:

            raise ValueError(
                f"Duplicate grouped doctor: {pair}"
            )

        seen_doctor_pairs.add(pair)

        specializations = [

            item.strip()

            for item in row["specialization"].split(",")

            if item.strip()
        ]

        if not specializations:

            raise ValueError(
                f"Missing specialization: {pair}"
            )

        specialization_keys = set()

        for specialization in specializations:

            key = specialization.casefold()

            if key in specialization_keys:

                raise ValueError(
                    f"Repeated specialization "
                    f"for {pair}: {specialization}"
                )

            specialization_keys.add(key)

            final_associations.add((

                hospital_id,

                name_key,

                key
            ))

        # Validate specialization review flags.

        expected_flag = (
            get_specialization_review_flag(
                len(specialization_keys)
            )
        )

        actual_flags = set(
            row["doctor_quality_flags"].split("|")
        )

        review_flags = {

            "MULTIPLE_SPECIALIZATIONS_REVIEW",

            "HIGH_SPECIALIZATION_COUNT_REVIEW"
        }

        actual_review_flags = (
            actual_flags & review_flags
        )

        expected_review_flags = (

            {expected_flag}

            if expected_flag

            else set()
        )

        if actual_review_flags != expected_review_flags:

            raise ValueError(
                f"Incorrect specialization review "
                f"flags: {pair}"
            )

    if original_associations != final_associations:

        missing = (
            original_associations
            - final_associations
        )

        unexpected = (
            final_associations
            - original_associations
        )

        raise ValueError(

            "Specialization relationship mismatch.\n"

            f"Missing relationships: {sorted(missing)}\n"

            f"Unexpected relationships: "
            f"{sorted(unexpected)}"
        )

    original_pairs = {

        (

            row["hospital_id"],

            doctor_name_key(row["doctor_name"])
        )

        for row in named_records
    }

    if original_pairs != seen_doctor_pairs:

        raise ValueError(
            "Doctor-name pairs changed during grouping"
        )

    return len(final_associations)


# ==========================================
# 17. VALIDATE HOSPITAL RELATIONSHIPS
# ==========================================

def validate_hospital_relationships(
    records,
    hospital_ids
):

    invalid_ids = {

        row["hospital_id"]

        for row in records

        if row["hospital_id"] not in hospital_ids
    }

    if invalid_ids:

        raise ValueError(
            f"Invalid hospital relationships: "
            f"{sorted(invalid_ids)}"
        )


# ==========================================
# 18. GENERATE CLEANING REPORT
# ==========================================

def generate_report(
    raw_count,
    excluded_count,
    named_records,
    grouped_records,
    missing_records,
    duplicates_removed,
    hospital_ids,
    excluded_hospital_counts
):

    name_pairs = set()

    name_specializations = defaultdict(set)

    specialization_counts = Counter()

    quality_flags = Counter()

    grouped_quality_flags = Counter()

    specialization_distribution = Counter()

    hospitals_with_doctors = set()

    hospitals_with_specializations = set()

    multiple_review_records = []

    high_review_records = []

    for row in named_records:

        hospital_id = row["hospital_id"]

        name_key = doctor_name_key(
            row["doctor_name"]
        )

        pair = (
            hospital_id,
            name_key
        )

        name_pairs.add(pair)

        hospitals_with_doctors.add(
            hospital_id
        )

        specialization = (
            row["specialization"].casefold()
        )

        if specialization:

            name_specializations[pair].add(
                specialization
            )

    all_records = (
        named_records + missing_records
    )

    for row in all_records:

        specialization = row["specialization"]

        if specialization:

            specialization_counts[
                specialization.casefold()
            ] += 1

            hospitals_with_specializations.add(
                row["hospital_id"]
            )

        for flag in row["doctor_quality_flags"].split("|"):

            if flag:

                quality_flags[flag] += 1

    # Analyze grouped doctor records.

    for row in grouped_records:

        count = specialization_count(
            row["specialization"]
        )

        specialization_distribution[count] += 1

        flags = set(
            row["doctor_quality_flags"].split("|")
        )

        for flag in flags:

            if flag:

                grouped_quality_flags[flag] += 1

        review_details = {

            "hospital_id": row["hospital_id"],

            "doctor_name": row["doctor_name"],

            "specialization_count": count,

            "specialization": row["specialization"]
        }

        if "HIGH_SPECIALIZATION_COUNT_REVIEW" in flags:

            high_review_records.append(
                review_details
            )

        elif "MULTIPLE_SPECIALIZATIONS_REVIEW" in flags:

            multiple_review_records.append(
                review_details
            )

    multiple_review_records.sort(

        key=lambda row: (

            -row["specialization_count"],

            row["hospital_id"],

            row["doctor_name"].casefold()
        )
    )

    high_review_records.sort(

        key=lambda row: (

            -row["specialization_count"],

            row["hospital_id"],

            row["doctor_name"].casefold()
        )
    )

    hospitals_without_doctors = sorted(

        hospital_ids - hospitals_with_doctors
    )

    hospitals_without_specializations = sorted(

        hospital_ids - hospitals_with_specializations
    )

    corrected_prefix_records = [

        row

        for row in named_records

        if (
            "JOINED_DR_PREFIX_CORRECTED_PENDING_REVIEW"

            in row["doctor_quality_flags"].split("|")
        )
    ]

    corrected_prefix_pairs = {

        (

            row["hospital_id"],

            doctor_name_key(row["doctor_name"])
        )

        for row in corrected_prefix_records
    }

    total_preserved = len(all_records)

    grouped_doctor_count = len(grouped_records)

    repeated_doctor_rows_combined = (

        len(named_records)

        - grouped_doctor_count
    )

    row_reduction_percentage = (

        round(

            repeated_doctor_rows_combined

            / len(named_records)

            * 100,

            2
        )

        if named_records

        else 0
    )

    doctor_name_completeness = (

        round(

            len(named_records)

            / total_preserved

            * 100,

            2
        )

        if total_preserved

        else 0
    )

    hospital_doctor_coverage = (

        round(

            len(hospitals_with_doctors)

            / len(hospital_ids)

            * 100,

            2
        )

        if hospital_ids

        else 0
    )

    preserved_relationships = validate_grouped_records(

        named_records,

        grouped_records
    )

    review_count = (

        len(multiple_review_records)

        + len(high_review_records)
    )

    return {

        "cleaning_version":
            CLEANING_VERSION,

        "total_hospitals":
            len(hospital_ids),

        "raw_records":
            raw_count,

        "excluded_hospital_records":
            excluded_count,

        "excluded_hospital_ids":
            sorted(excluded_hospital_counts),

        "excluded_hospital_record_counts":
            dict(sorted(
                excluded_hospital_counts.items()
            )),

        "records_after_exclusion":
            raw_count - excluded_count,

        "duplicates_removed_after_cleaning":
            duplicates_removed,

        "cleaned_doctor_associations":
            len(named_records),

        "grouped_doctor_records":
            grouped_doctor_count,

        "repeated_doctor_rows_combined":
            repeated_doctor_rows_combined,

        "row_reduction_percentage":
            row_reduction_percentage,

        "missing_doctor_name_records":
            len(missing_records),

        "total_preserved_records":
            total_preserved,

        "unique_hospital_doctor_name_pairs":
            len(name_pairs),

        "doctor_name_pairs_with_multiple_specializations":
            sum(

                len(specializations) > 1

                for specializations

                in name_specializations.values()
            ),

        "specialization_relationships_preserved":
            preserved_relationships,

        "specialization_relationships_lost":
            0,

        "unique_specialization_categories":
            len(specialization_counts),

        "hospitals_with_doctor_names":
            len(hospitals_with_doctors),

        "hospitals_without_doctor_names":
            len(hospitals_without_doctors),

        "hospitals_without_doctor_name_ids":
            hospitals_without_doctors,

        "hospitals_without_specialization_ids":
            hospitals_without_specializations,

        "missing_specialization_records":
            sum(

                not row["specialization"]

                for row in all_records
            ),

        "joined_dr_prefix_corrected_records":
            len(corrected_prefix_records),

        "joined_dr_prefix_corrected_name_pairs":
            len(corrected_prefix_pairs),

        "uncorrected_possible_joined_prefix_records":
            quality_flags.get(

                "POSSIBLE_JOINED_DR_PREFIX",

                0
            ),

        "doctor_name_review_records":
            sum(

                bool(row["doctor_quality_flags"])

                for row in named_records
            ),

        "grouped_doctor_review_records":
            sum(

                bool(row["doctor_quality_flags"])

                for row in grouped_records
            ),

        "doctor_name_completeness_percentage":
            doctor_name_completeness,

        "hospital_doctor_coverage_percentage":
            hospital_doctor_coverage,

        "multiple_specialization_review_records":
            len(multiple_review_records),

        "high_specialization_count_review_records":
            len(high_review_records),

        "total_specialization_count_review_records":
            review_count,

        "records_without_specialization_count_review":
            grouped_doctor_count - review_count,

        "maximum_specializations_per_doctor_record":
            max(

                specialization_distribution.keys(),

                default=0
            ),

        "specialization_count_distribution": {

            str(count): total

            for count, total

            in sorted(
                specialization_distribution.items()
            )
        },

        "specialization_review_thresholds": {

            "multiple_specializations":
                MULTIPLE_SPECIALIZATION_THRESHOLD,

            "high_specialization_count":
                HIGH_SPECIALIZATION_THRESHOLD
        },

        "multiple_specialization_review_details":
            multiple_review_records,

        "high_specialization_review_details":
            high_review_records,

        "invalid_hospital_relationships":
            0,

        "duplicate_grouped_doctor_records":
            0,

        "quality_flags":
            dict(quality_flags),

        "grouped_quality_flags":
            dict(grouped_quality_flags),

        "validation_status":
            "PASSED"
    }


# ==========================================
# 19. PROCESS DISTRICT
# ==========================================

def process_district(district, hospital_ids):

    unmatched_ids = load_unmatched_hospital_ids(
        district
    )

    overlapping_ids = (
        hospital_ids & unmatched_ids
    )

    if overlapping_ids:

        raise ValueError(
            f"Accepted hospitals also marked unmatched: "
            f"{sorted(overlapping_ids)}"
        )

    raw_records, input_file = load_raw_doctor_data(

        district,

        hospital_ids,

        unmatched_ids
    )

    named_records = []

    missing_records = []

    seen_associations = {}

    excluded_hospital_counts = Counter()

    duplicates_removed = 0

    for raw in raw_records:

        hospital_id = clean_hospital_id(
            raw.get("hospital_id")
        )

        validate_hospital_id(hospital_id)

        # Exclude only hospitals explicitly
        # present in the unmatched hospital file.

        if hospital_id in unmatched_ids:

            excluded_hospital_counts[
                hospital_id
            ] += 1

            continue

        # Unknown hospital IDs are errors.
        # Never silently discard them.

        if hospital_id not in hospital_ids:

            raise ValueError(
                f"Unknown hospital ID: "
                f"{hospital_id} in {district}"
            )

        cleaned = clean_doctor_record(raw)

        # Preserve missing doctor-name records.

        if not cleaned["doctor_name"]:

            missing_records.append(cleaned)

            continue

        key = association_key(cleaned)

        if key in seen_associations:

            duplicates_removed += 1

            merge_duplicate_flags(

                seen_associations[key],

                cleaned
            )

            continue

        seen_associations[key] = cleaned

        named_records.append(cleaned)

    named_records.sort(

        key=lambda row: (

            row["hospital_id"],

            row["doctor_name"].casefold(),

            row["specialization"].casefold()
        )
    )

    missing_records.sort(

        key=lambda row: (

            row["hospital_id"],

            row["specialization"].casefold()
        )
    )

    excluded_count = sum(
        excluded_hospital_counts.values()
    )

    accounted_records = (

        excluded_count

        + duplicates_removed

        + len(named_records)

        + len(missing_records)
    )

    if accounted_records != len(raw_records):

        raise ValueError(
            f"Record count mismatch in {district}"
        )

    grouped_records = group_doctor_records(
        named_records
    )

    preserved_relationships = validate_grouped_records(

        named_records,

        grouped_records
    )

    if preserved_relationships != len(named_records):

        raise ValueError(
            f"Relationship count mismatch: {district}"
        )

    validate_hospital_relationships(

        grouped_records + missing_records,

        hospital_ids
    )

    report = generate_report(

        raw_count=len(raw_records),

        excluded_count=excluded_count,

        named_records=named_records,

        grouped_records=grouped_records,

        missing_records=missing_records,

        duplicates_removed=duplicates_removed,

        hospital_ids=hospital_ids,

        excluded_hospital_counts=excluded_hospital_counts
    )

    report["district"] = district

    report["raw_input_file"] = str(input_file)

    report["output_columns"] = len(OUTPUT_COLUMNS)

    return {

        "named_records":
            named_records,

        "grouped_records":
            grouped_records,

        "missing_records":
            missing_records,

        "hospital_ids":
            hospital_ids,

        "unmatched_ids":
            unmatched_ids,

        "excluded_hospital_counts":
            excluded_hospital_counts,

        "report":
            report
    }


# ==========================================
# 20. SAVE CSV FILE
# ==========================================

def save_csv(path, records):

    path.parent.mkdir(

        parents=True,

        exist_ok=True
    )

    temporary_file = path.with_suffix(
        ".csv.tmp"
    )

    with temporary_file.open(

        "w",

        encoding="utf-8-sig",

        newline=""

    ) as file:

        writer = csv.DictWriter(

            file,

            fieldnames=OUTPUT_COLUMNS
        )

        writer.writeheader()

        writer.writerows(records)

    temporary_file.replace(path)


# ==========================================
# 21. SAVE JSON REPORT
# ==========================================

def save_json(path, report):

    path.parent.mkdir(

        parents=True,

        exist_ok=True
    )

    temporary_file = path.with_suffix(
        ".json.tmp"
    )

    temporary_file.write_text(

        json.dumps(

            report,

            indent=4,

            ensure_ascii=False
        ),

        encoding="utf-8"
    )

    temporary_file.replace(path)


# ==========================================
# 22. MAIN EXECUTION
# ==========================================

def main():

    print("=" * 65)

    print("CUROPLUS DOCTOR DATA CLEANING V4")

    print("=" * 65)

    print("Raw input directory:", RAW_DIR)

    print("Hospital directory:", HOSPITAL_DIR)

    print("Output directory:", OUTPUT_DIR)

    print("Dynamic district detection: ENABLED")

    print("Fixed hospital counts: DISABLED")

    print("Fixed doctor counts: DISABLED")

    print("Hardcoded hospital exclusions: DISABLED")

    print("Specialization count review: ENABLED")

    print("Cross-hospital doctor merging: DISABLED")

    districts = discover_districts()

    print("\nDistricts discovered:", len(districts))

    for district in districts:

        print("-", district)

    batches = {}

    all_hospital_ids = set()

    all_unmatched_ids = set()

    all_named_records = []

    all_grouped_records = []

    all_missing_records = []

    all_excluded_hospital_counts = Counter()

    total_raw = 0

    total_excluded = 0

    total_duplicates = 0

    # --------------------------------------
    # Process all districts.
    # --------------------------------------

    for district in districts:

        hospital_ids = load_hospital_ids(
            district
        )

        overlapping_ids = (

            all_hospital_ids & hospital_ids
        )

        if overlapping_ids:

            raise ValueError(

                "Hospital IDs repeated across districts: "

                f"{sorted(overlapping_ids)}"
            )

        all_hospital_ids.update(
            hospital_ids
        )

        result = process_district(

            district,

            hospital_ids
        )

        repeated_unmatched_ids = (

            all_unmatched_ids

            & result["unmatched_ids"]
        )

        if repeated_unmatched_ids:

            raise ValueError(
                "Unmatched IDs repeated across districts: "
                f"{sorted(repeated_unmatched_ids)}"
            )

        all_unmatched_ids.update(
            result["unmatched_ids"]
        )

        batches[district] = result

        all_named_records.extend(
            result["named_records"]
        )

        all_grouped_records.extend(
            result["grouped_records"]
        )

        all_missing_records.extend(
            result["missing_records"]
        )

        all_excluded_hospital_counts.update(
            result["excluded_hospital_counts"]
        )

        report = result["report"]

        total_raw += report["raw_records"]

        total_excluded += report[
            "excluded_hospital_records"
        ]

        total_duplicates += report[
            "duplicates_removed_after_cleaning"
        ]

    # --------------------------------------
    # Global hospital validation.
    # --------------------------------------

    conflicting_ids = (

        all_hospital_ids & all_unmatched_ids
    )

    if conflicting_ids:

        raise ValueError(
            "Hospital IDs accepted in one district "
            "and unmatched in another: "
            f"{sorted(conflicting_ids)}"
        )

    # --------------------------------------
    # Dynamic record conservation.
    # --------------------------------------

    accounted_records = (

        total_excluded

        + total_duplicates

        + len(all_named_records)

        + len(all_missing_records)
    )

    if accounted_records != total_raw:

        raise ValueError(
            "Global raw record count mismatch"
        )

    if total_excluded != sum(
        all_excluded_hospital_counts.values()
    ):

        raise ValueError(
            "Excluded record count mismatch"
        )

    # --------------------------------------
    # Validate all relationships.
    # --------------------------------------

    preserved_relationships = validate_grouped_records(

        all_named_records,

        all_grouped_records
    )

    if preserved_relationships != len(all_named_records):

        raise ValueError(
            "Specialization relationship count mismatch"
        )

    validate_hospital_relationships(

        all_grouped_records + all_missing_records,

        all_hospital_ids
    )

    # --------------------------------------
    # Generate overall summary.
    # --------------------------------------

    summary = generate_report(

        raw_count=total_raw,

        excluded_count=total_excluded,

        named_records=all_named_records,

        grouped_records=all_grouped_records,

        missing_records=all_missing_records,

        duplicates_removed=total_duplicates,

        hospital_ids=all_hospital_ids,

        excluded_hospital_counts=all_excluded_hospital_counts
    )

    summary["districts_processed"] = len(districts)

    summary["output_columns"] = len(OUTPUT_COLUMNS)

    summary["district_hospital_counts"] = {

        district: len(result["hospital_ids"])

        for district, result in batches.items()
    }

    summary["district_doctor_counts"] = {

        district: len(result["grouped_records"])

        for district, result in batches.items()
    }

    print("\nAll doctor records validated.")

    print("All accepted specialization relationships preserved.")

    # --------------------------------------
    # Save district output files.
    # --------------------------------------

    for district, result in batches.items():

        folder = OUTPUT_DIR / district

        save_csv(

            folder / "cleaned_doctors.csv",

            result["grouped_records"]
        )

        save_csv(

            folder / "missing_doctor_names.csv",

            result["missing_records"]
        )

        save_json(

            folder / "doctor_cleaning_report.json",

            result["report"]
        )

        print("\n" + "=" * 65)

        print(district.upper())

        print("=" * 65)

        print(

            json.dumps(

                result["report"],

                indent=4,

                ensure_ascii=False
            )
        )

        print("Validation: PASSED")

    # --------------------------------------
    # Save overall report.
    # --------------------------------------

    save_json(

        OUTPUT_DIR / "doctor_cleaning_summary.json",

        summary
    )

    print("\n" + "=" * 65)

    print("CUROPLUS DOCTOR CLEANING V4 SUMMARY")

    print("=" * 65)

    print(

        json.dumps(

            summary,

            indent=4,

            ensure_ascii=False
        )
    )

    print("\nRaw record conservation: PASSED")

    print("Hospital relationship validation: PASSED")

    print("Doctor-name pair validation: PASSED")

    print("Specialization relationship validation: PASSED")

    print("Specialization review flag validation: PASSED")

    print("\nDoctor cleaning V4 completed successfully.")

    print(

        "Final grouped doctor records:",

        summary["grouped_doctor_records"]
    )

    print(

        "Specialization relationships preserved:",

        summary["specialization_relationships_preserved"]
    )

    print(

        "Specialization relationships lost:",

        summary["specialization_relationships_lost"]
    )

    print(

        "Multiple specialization review records:",

        summary["multiple_specialization_review_records"]
    )

    print(

        "High specialization count review records:",

        summary["high_specialization_count_review_records"]
    )

    print("Original raw files remain unchanged.")

    print("Existing output folders updated.")

    print("Output directory:", OUTPUT_DIR)


if __name__ == "__main__":

    main()
