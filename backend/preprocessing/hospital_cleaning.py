
import csv
import json
import re
import unicodedata

from pathlib import Path
from datetime import datetime
from collections import Counter


# ==========================================
# 1. CONFIGURATION
# ==========================================

BASE_DIR = Path(__file__).resolve().parents[2]

INPUT_DIR = BASE_DIR / "data" / "location_cleaned_v2"

OUTPUT_DIR = BASE_DIR / "data" / "cleaned" / "hospital"

VERSION = "V3"

CURRENT_YEAR = datetime.now().year

MISSING_VALUES = {
    "",
    "--NA--",
    "NA",
    "N/A",
    "NONE",
    "NULL",
    "-",
    "NOT AVAILABLE",
    "UNKNOWN"
}

# General hospital abbreviations.
# These are formatting rules, not hospital names.

ACRONYMS = {
    "PHC", "CHC", "UPHC", "GGH",
    "AH", "KVR", "KIMS", "GSR",
    "SRM", "KVS", "ENT", "ESI",
    "RDT", "AIIMS", "SV", "KM",
    "ICU", "NICU", "PICU", "OPD",
    "IPD", "MRI", "CT"
}

HOSPITAL_TYPE_MAPPING = {
    "GOVERNMENT": "Government",
    "GOVT": "Government",
    "GOVT.": "Government",
    "CORPORATE": "Corporate",
    "PRIVATE": "Private"
}

VALID_DUPLICATE_STATUSES = {
    "NO_DUPLICATE_DETECTED",
    "STRONG_DUPLICATE_CANDIDATE",
    "POSSIBLE_DUPLICATE",
    "REPEATED_NAME_REVIEW"
}

DUPLICATE_COLUMNS = [
    "duplicate_status",
    "duplicate_candidate_ids",
    "duplicate_review_flags"
]

LOCATION_COLUMNS = [
    "location_status",
    "proposed_district",
    "city_source",
    "address_source",
    "manual_update_applied",
    "manual_source_url",
    "manual_verification_status",
    "manual_notes",
    "review_flags"
]

REQUIRED_COLUMNS = {
    "hospital_id",
    "hospital_name",
    "hospital_type",
    "city",
    "district_cleaned",
    "full_address",
    "portal_contact_number",
    "established_year",
    "data_source",
    "collected_at",
    "original_city",
    "original_address",
    "original_district"
} | set(LOCATION_COLUMNS) | set(DUPLICATE_COLUMNS)


# ==========================================
# 2. FINAL OUTPUT COLUMNS
# ==========================================

OUTPUT_COLUMNS = [

    # Main hospital details

    "hospital_id",
    "hospital_name",
    "hospital_type",
    "city",
    "district",
    "full_address",
    "contact_number",
    "established_year",
    "data_source",
    "collected_at",

    # Original information

    "original_hospital_name",
    "original_contact_number",
    "original_established_year",
    "original_city",
    "original_address",
    "original_district",

    # Location verification information

    "location_status",
    "proposed_district",
    "city_source",
    "address_source",
    "manual_update_applied",
    "manual_source_url",
    "manual_verification_status",
    "manual_notes",
    "review_flags",

    # Hospital quality information

    "hospital_quality_flags",

    # Duplicate detection information

    "duplicate_status",
    "duplicate_candidate_ids",
    "duplicate_review_flags"
]


# ==========================================
# 3. BASIC TEXT CLEANING
# ==========================================

def clean_text(value):

    if value is None:
        return ""

    value = unicodedata.normalize(
        "NFKC",
        str(value)
    )

    value = re.sub(
        r"_x000[DA]_",
        " ",
        value,
        flags=re.IGNORECASE
    )

    value = " ".join(value.split())

    if value.upper() in MISSING_VALUES:
        return ""

    return value


def normalize_id(value):

    return clean_text(value).upper()


def normalize_name(value):

    value = clean_text(value).casefold()

    return "".join(
        character
        for character in value
        if character.isalnum()
    )


def split_flags(value):

    return {
        flag.strip()
        for flag in str(value or "").split("|")
        if flag.strip()
    }


# ==========================================
# 4. UNIVERSAL HOSPITAL NAME CLEANING
# ==========================================

def clean_hospital_name(value):

    name = clean_text(value)

    if not name:
        return ""

    def format_word(match):

        word = match.group(0)

        if word.upper() in ACRONYMS:
            return word.upper()

        if len(word) == 1:
            return word.upper()

        # Preserve existing mixed-case names.

        if not word.isupper() and not word.islower():
            return word

        return word.title()

    name = re.sub(
        r"[A-Za-z]+",
        format_word,
        name
    )

    return name.strip()


# ==========================================
# 5. HOSPITAL TYPE CLEANING
# ==========================================

def clean_hospital_type(value):

    original = clean_text(value)

    if not original:
        return "", "MISSING_HOSPITAL_TYPE"

    hospital_type = original.upper()

    if hospital_type in HOSPITAL_TYPE_MAPPING:

        return (
            HOSPITAL_TYPE_MAPPING[hospital_type],
            ""
        )

    # Preserve unfamiliar hospital types
    # instead of silently deleting them.

    return original, "HOSPITAL_TYPE_REVIEW"


# ==========================================
# 6. CONTACT NUMBER CLEANING
# ==========================================

def clean_contact_number(value):

    if value is None:
        return "", "MISSING_CONTACT_NUMBER"

    original = unicodedata.normalize(
        "NFKC",
        str(value)
    ).strip()

    if not clean_text(original):

        return "", "MISSING_CONTACT_NUMBER"

    # Preserve line breaks as separators
    # before general whitespace cleaning.

    original = re.sub(
        r"_x000[DA]_",
        "|",
        original,
        flags=re.IGNORECASE
    )

    # Support multiple phone numbers.

    parts = re.split(
        r"[,;/|\r\n]+",
        original
    )

    valid_numbers = []

    invalid_found = False

    for part in parts:

        part = clean_text(part)

        if not part:
            continue

        # Remove Excel decimal formatting
        # from individual phone numbers.

        part = re.sub(
            r"^(\d+)\.0+$",
            r"\1",
            part
        )

        # Do not extract numbers from
        # unknown text or letters.

        if not re.fullmatch(
            r"\+?[\d\s().-]+",
            part
        ):

            invalid_found = True
            continue

        number = re.sub(
            r"\D",
            "",
            part
        )

        # Explicit Indian country code.

        if part.startswith("+"):

            if (
                len(number) == 12
                and number.startswith("91")
            ):

                number = number[2:]

            else:

                invalid_found = True
                continue

        elif (
            len(number) == 14
            and number.startswith("0091")
        ):

            number = number[4:]

        elif (
            len(number) == 12
            and number.startswith("91")
        ):

            number = number[2:]

        # Indian mobile number with leading zero.

        if (
            len(number) == 11
            and number.startswith("0")
            and number[1] in "6789"
        ):

            # A leading zero may also belong
            # to a landline STD code.
            # Preserve the original digits
            # and flag the ambiguity.

            if number not in valid_numbers:

                valid_numbers.append(number)

            invalid_found = True
            continue

        # Reject obvious placeholder numbers.

        if (
            not number
            or len(set(number)) == 1
            or number in {
                "1234567890",
                "0123456789",
                "9876543210"
            }
        ):

            invalid_found = True
            continue

        # Indian mobile number.

        if re.fullmatch(
            r"[6-9][0-9]{9}",
            number
        ):

            if number not in valid_numbers:

                valid_numbers.append(number)

        # Possible Indian landline
        # including the leading zero.

        elif re.fullmatch(
            r"0[1-9][0-9]{9}",
            number
        ):

            if number not in valid_numbers:

                valid_numbers.append(number)

        else:

            invalid_found = True

    if not valid_numbers:

        return "", "CONTACT_NUMBER_REVIEW"

    if invalid_found:

        return (
            " | ".join(valid_numbers),
            "PARTIAL_CONTACT_NUMBER_REVIEW"
        )

    return " | ".join(valid_numbers), ""


# ==========================================
# 7. ESTABLISHMENT YEAR CLEANING
# ==========================================

def clean_established_year(value):

    year = clean_text(value)

    if not year:

        return "", "MISSING_ESTABLISHED_YEAR"

    # Remove Excel decimal formatting.

    year = re.sub(
        r"^(\d{4})\.0+$",
        r"\1",
        year
    )

    if not re.fullmatch(
        r"[0-9]{4}",
        year
    ):

        return "", "INVALID_ESTABLISHED_YEAR"

    year = int(year)

    if not 1800 <= year <= CURRENT_YEAR:

        return "", "INVALID_ESTABLISHED_YEAR"

    return year, ""


# ==========================================
# 8. DISCOVER AVAILABLE DISTRICTS
# ==========================================

def discover_districts():

    if not INPUT_DIR.exists():

        raise FileNotFoundError(
            f"Input directory not found: {INPUT_DIR}"
        )

    districts = {}

    for folder in sorted(INPUT_DIR.iterdir()):

        if not folder.is_dir():
            continue

        input_file = (
            folder / "location_cleaned_hospitals.csv"
        )

        if input_file.is_file():

            districts[folder.name] = input_file

    if not districts:

        raise ValueError(
            "No location-cleaned hospital datasets found"
        )

    return districts


# ==========================================
# 9. READ DISTRICT DATA
# ==========================================

def read_district_data(district, input_file):

    if not input_file.is_file():

        raise FileNotFoundError(
            f"Input file not found: {input_file}"
        )

    with input_file.open(
        encoding="utf-8-sig",
        newline=""
    ) as file:

        reader = csv.DictReader(file)

        columns = list(
            reader.fieldnames or []
        )

        if not columns:

            raise ValueError(
                f"Missing CSV header: {district}"
            )

        if len(columns) != len(set(columns)):

            raise ValueError(
                f"Duplicate CSV columns: {district}"
            )

        missing_columns = (
            REQUIRED_COLUMNS - set(columns)
        )

        if missing_columns:

            raise ValueError(
                f"Missing columns in {district}: "
                f"{sorted(missing_columns)}"
            )

        records = []

        for row_number, row in enumerate(
            reader,
            2
        ):

            if None in row or any(
                value is None
                for value in row.values()
            ):

                raise ValueError(
                    f"Invalid CSV row: "
                    f"{district}, row {row_number}"
                )

            records.append(row)

    if not records:

        raise ValueError(
            f"Empty hospital dataset: {district}"
        )

    return records


# ==========================================
# 10. CLEAN INDIVIDUAL HOSPITAL RECORD
# ==========================================

def clean_hospital(raw):

    flags = set()

    hospital_id = normalize_id(
        raw.get("hospital_id")
    )

    if not hospital_id:

        raise ValueError(
            "Missing hospital ID"
        )

    # Current data source is WJHS.
    # Preserve its ID format validation.

    data_source = clean_text(
        raw.get("data_source")
    )

    if data_source.upper() == "WJHS":

        if not re.fullmatch(
            r"EHS[0-9]+",
            hospital_id
        ):

            raise ValueError(
                f"Invalid WJHS hospital ID: "
                f"{hospital_id}"
            )

    # Hospital name.

    hospital_name = clean_hospital_name(
        raw.get("hospital_name")
    )

    if not hospital_name:

        raise ValueError(
            f"Missing hospital name: {hospital_id}"
        )

    # Hospital type.

    hospital_type, type_flag = (
        clean_hospital_type(
            raw.get("hospital_type")
        )
    )

    if type_flag:

        flags.add(type_flag)

    # Contact number.

    contact_number, contact_flag = (
        clean_contact_number(
            raw.get("portal_contact_number")
        )
    )

    if contact_flag:

        flags.add(contact_flag)

    # Establishment year.

    established_year, year_flag = (
        clean_established_year(
            raw.get("established_year")
        )
    )

    if year_flag:

        flags.add(year_flag)

    # Preserve location cleaning results.
    # Do not recalculate city or district.

    city = str(
        raw.get("city") or ""
    )

    district = str(
        raw.get("district_cleaned") or ""
    )

    address = str(
        raw.get("full_address") or ""
    )

    if not clean_text(city):

        flags.add("MISSING_CITY")

    if not clean_text(district):

        raise ValueError(
            f"Missing district: {hospital_id}"
        )

    if not clean_text(address):

        flags.add("MISSING_ADDRESS")

    # Data source and collection timestamp.

    collected_at = clean_text(
        raw.get("collected_at")
    )

    if not data_source:

        flags.add("MISSING_DATA_SOURCE")

    if not collected_at:

        flags.add("MISSING_COLLECTION_TIMESTAMP")

    else:

        try:

            datetime.fromisoformat(
                collected_at.replace("Z", "+00:00")
            )

        except ValueError:

            flags.add(
                "COLLECTION_TIMESTAMP_REVIEW"
            )

    # Duplicate status validation.

    duplicate_status = raw.get(
        "duplicate_status",
        ""
    )

    if duplicate_status not in VALID_DUPLICATE_STATUSES:

        flags.add(
            "DUPLICATE_STATUS_REVIEW"
        )

    # Build final record.

    record = {

        # Main hospital details.

        "hospital_id": hospital_id,

        "hospital_name": hospital_name,

        "hospital_type": hospital_type,

        "city": city,

        "district": district,

        "full_address": address,

        "contact_number": contact_number,

        "established_year": established_year,

        "data_source": data_source,

        "collected_at": collected_at,

        # Original information.

        "original_hospital_name":
            raw.get("hospital_name", ""),

        "original_contact_number":
            raw.get("portal_contact_number", ""),

        "original_established_year":
            raw.get("established_year", ""),

        "original_city":
            raw.get("original_city", ""),

        "original_address":
            raw.get("original_address", ""),

        "original_district":
            raw.get("original_district", ""),

        # Hospital quality information.

        "hospital_quality_flags":
            "|".join(sorted(flags))
    }

    # Preserve all location verification fields.

    for field in LOCATION_COLUMNS:

        record[field] = raw.get(
            field,
            ""
        )

    # Preserve all duplicate detection fields.

    for field in DUPLICATE_COLUMNS:

        record[field] = raw.get(
            field,
            ""
        )

    return record


# ==========================================
# 11. VALIDATE CLEANED HOSPITAL RECORDS
# ==========================================

def validate_cleaned_records(
    original_records,
    cleaned_records,
    district
):

    # Hospital count must remain unchanged.

    if len(original_records) != len(cleaned_records):

        raise ValueError(
            f"Hospital count changed: {district}"
        )

    original_lookup = {}

    for record in original_records:

        hospital_id = normalize_id(
            record.get("hospital_id")
        )

        if not hospital_id:

            raise ValueError(
                f"Missing hospital ID: {district}"
            )

        if hospital_id in original_lookup:

            raise ValueError(
                f"Duplicate input hospital ID: "
                f"{hospital_id}"
            )

        original_lookup[hospital_id] = record

    cleaned_ids = [
        record["hospital_id"]
        for record in cleaned_records
    ]

    if len(cleaned_ids) != len(set(cleaned_ids)):

        raise ValueError(
            f"Duplicate cleaned hospital IDs: "
            f"{district}"
        )

    if set(original_lookup) != set(cleaned_ids):

        raise ValueError(
            f"Hospital IDs changed: {district}"
        )

    # Validate each cleaned record.

    for record in cleaned_records:

        hospital_id = record["hospital_id"]

        original = original_lookup[hospital_id]

        if set(record) != set(OUTPUT_COLUMNS):

            raise ValueError(
                f"Invalid output columns: {hospital_id}"
            )

        if not record["hospital_name"]:

            raise ValueError(
                f"Missing hospital name: {hospital_id}"
            )

        # Preserve the original district folder.
        # Proposed district corrections remain
        # separate until verified.

        if normalize_name(record["district"]) != (
            normalize_name(district)
        ):

            raise ValueError(
                f"District mismatch: {hospital_id}"
            )

        # Hospital cleaning must not undo
        # location cleaning corrections.

        if record["city"] != original["city"]:

            raise ValueError(
                f"City changed: {hospital_id}"
            )

        if record["district"] != original["district_cleaned"]:

            raise ValueError(
                f"District changed: {hospital_id}"
            )

        if record["full_address"] != original["full_address"]:

            raise ValueError(
                f"Address changed: {hospital_id}"
            )

        # Preserve all location review information.

        for field in LOCATION_COLUMNS:

            if record[field] != original[field]:

                raise ValueError(
                    f"Location information changed: "
                    f"{hospital_id}, {field}"
                )

        # Preserve all duplicate information.

        for field in DUPLICATE_COLUMNS:

            if record[field] != original[field]:

                raise ValueError(
                    f"Duplicate information changed: "
                    f"{hospital_id}, {field}"
                )

        # Preserve original source values.

        original_fields = {
            "original_hospital_name": "hospital_name",
            "original_contact_number": "portal_contact_number",
            "original_established_year": "established_year",
            "original_city": "original_city",
            "original_address": "original_address",
            "original_district": "original_district"
        }

        for output_field, input_field in (
            original_fields.items()
        ):

            if record[output_field] != original[input_field]:

                raise ValueError(
                    f"Original source value changed: "
                    f"{hospital_id}, {output_field}"
                )

        # Missing values must have review flags.

        quality_flags = split_flags(
            record["hospital_quality_flags"]
        )

        if not record["contact_number"]:

            if not quality_flags.intersection({
                "MISSING_CONTACT_NUMBER",
                "CONTACT_NUMBER_REVIEW"
            }):

                raise ValueError(
                    f"Missing contact review flag: "
                    f"{hospital_id}"
                )

        if record["established_year"] == "":

            if not quality_flags.intersection({
                "MISSING_ESTABLISHED_YEAR",
                "INVALID_ESTABLISHED_YEAR"
            }):

                raise ValueError(
                    f"Missing year review flag: "
                    f"{hospital_id}"
                )

    return True


# ==========================================
# 12. VALIDATE DUPLICATE REFERENCES
# ==========================================

def validate_duplicate_references(records):

    hospital_lookup = {
        record["hospital_id"]: record
        for record in records
    }

    candidate_lookup = {}

    for record in records:

        hospital_id = record["hospital_id"]

        candidates = {
            normalize_id(value)
            for value in record[
                "duplicate_candidate_ids"
            ].split("|")
            if normalize_id(value)
        }

        candidate_lookup[hospital_id] = candidates

        if hospital_id in candidates:

            raise ValueError(
                f"Hospital references itself: "
                f"{hospital_id}"
            )

        for candidate_id in candidates:

            if candidate_id not in hospital_lookup:

                raise ValueError(
                    f"Invalid duplicate candidate: "
                    f"{hospital_id} -> {candidate_id}"
                )

        if (
            record["duplicate_status"]
            == "NO_DUPLICATE_DETECTED"
            and candidates
        ):

            raise ValueError(
                f"Unexpected duplicate candidates: "
                f"{hospital_id}"
            )

        if (
            record["duplicate_status"] in {
                "STRONG_DUPLICATE_CANDIDATE",
                "POSSIBLE_DUPLICATE",
                "REPEATED_NAME_REVIEW"
            }
            and not candidates
        ):

            raise ValueError(
                f"Missing duplicate candidate IDs: "
                f"{hospital_id}"
            )

    # Duplicate references must be reciprocal.

    for hospital_id, candidates in (
        candidate_lookup.items()
    ):

        for candidate_id in candidates:

            if hospital_id not in candidate_lookup[
                candidate_id
            ]:

                raise ValueError(
                    f"Non-reciprocal duplicate reference: "
                    f"{hospital_id} -> {candidate_id}"
                )

    return True


# ==========================================
# 13. SAVE CLEANED CSV
# ==========================================

def save_csv(path, rows):

    temporary_path = path.with_name(
        path.name + ".tmp"
    )

    with temporary_path.open(
        "w",
        encoding="utf-8-sig",
        newline=""
    ) as file:

        writer = csv.DictWriter(
            file,
            fieldnames=OUTPUT_COLUMNS
        )

        writer.writeheader()

        writer.writerows(rows)

    temporary_path.replace(path)


# ==========================================
# 14. SAVE JSON REPORT
# ==========================================

def save_json(path, data):

    temporary_path = path.with_name(
        path.name + ".tmp"
    )

    temporary_path.write_text(
        json.dumps(
            data,
            indent=4,
            ensure_ascii=False
        ),
        encoding="utf-8"
    )

    temporary_path.replace(path)


# ==========================================
# 15. GENERATE CLEANING REPORT
# ==========================================

def generate_report(rows):

    hospital_types = Counter(
        row["hospital_type"] or "Unknown"
        for row in rows
    )

    quality_flags = Counter(
        flag
        for row in rows
        for flag in split_flags(
            row["hospital_quality_flags"]
        )
    )

    location_flags = Counter(
        flag
        for row in rows
        for flag in split_flags(
            row["review_flags"]
        )
    )

    duplicate_flags = Counter(
        flag
        for row in rows
        for flag in split_flags(
            row["duplicate_review_flags"]
        )
    )

    duplicate_status_counts = Counter(
        row["duplicate_status"] or "Unknown"
        for row in rows
    )

    name_counts = Counter(
        (
            normalize_name(row["district"]),
            normalize_name(row["hospital_name"])
        )
        for row in rows
    )

    duplicate_pairs = set()

    for row in rows:

        hospital_id = row["hospital_id"]

        for candidate_id in row[
            "duplicate_candidate_ids"
        ].split("|"):

            candidate_id = normalize_id(
                candidate_id
            )

            if candidate_id:

                duplicate_pairs.add(
                    tuple(sorted([
                        hospital_id,
                        candidate_id
                    ]))
                )

    return {

        "total_hospitals": len(rows),

        "government_hospitals":
            hospital_types.get("Government", 0),

        "corporate_hospitals":
            hospital_types.get("Corporate", 0),

        "private_hospitals":
            hospital_types.get("Private", 0),

        "unknown_hospital_types": sum(
            count
            for hospital_type, count in (
                hospital_types.items()
            )
            if hospital_type not in {
                "Government",
                "Corporate",
                "Private"
            }
        ),

        "hospital_type_counts":
            dict(hospital_types),

        "missing_contact_numbers": sum(
            not row["contact_number"]
            for row in rows
        ),

        "missing_established_years": sum(
            row["established_year"] == ""
            for row in rows
        ),

        "missing_cities": sum(
            not clean_text(row["city"])
            for row in rows
        ),

        "missing_addresses": sum(
            not clean_text(row["full_address"])
            for row in rows
        ),

        "missing_data_sources": sum(
            not row["data_source"]
            for row in rows
        ),

        "missing_collection_timestamps": sum(
            not row["collected_at"]
            for row in rows
        ),

        "repeated_hospital_name_records": sum(
            count
            for count in name_counts.values()
            if count > 1
        ),

        "manual_location_updates": sum(
            row["manual_update_applied"] == "YES"
            for row in rows
        ),

        "manual_updates_without_source_url": sum(
            row["manual_update_applied"] == "YES"
            and not row["manual_source_url"]
            for row in rows
        ),

        "pending_location_reviews": sum(
            bool(row["review_flags"])
            for row in rows
        ),

        "pending_district_corrections": sum(
            bool(row["proposed_district"])
            for row in rows
        ),

        "partial_addresses": sum(
            "PARTIAL_ADDRESS" in split_flags(
                row["review_flags"]
            )
            for row in rows
        ),

        "verified_locations": sum(
            row["location_status"] == "VERIFIED"
            for row in rows
        ),

        "hospital_quality_review_records": sum(
            bool(row["hospital_quality_flags"])
            for row in rows
        ),

        "duplicate_review_records": sum(
            row["duplicate_status"] in {
                "STRONG_DUPLICATE_CANDIDATE",
                "POSSIBLE_DUPLICATE",
                "REPEATED_NAME_REVIEW"
            }
            for row in rows
        ),

        "strong_duplicate_candidate_records":
            duplicate_status_counts.get(
                "STRONG_DUPLICATE_CANDIDATE",
                0
            ),

        "possible_duplicate_records":
            duplicate_status_counts.get(
                "POSSIBLE_DUPLICATE",
                0
            ),

        "repeated_name_review_records":
            duplicate_status_counts.get(
                "REPEATED_NAME_REVIEW",
                0
            ),

        "no_duplicate_detected_records":
            duplicate_status_counts.get(
                "NO_DUPLICATE_DETECTED",
                0
            ),

        "duplicate_candidate_pairs":
            len(duplicate_pairs),

        "duplicate_status_counts":
            dict(duplicate_status_counts),

        "total_records_requiring_review": sum(
            bool(
                row["review_flags"]
                or row["hospital_quality_flags"]
                or row["duplicate_review_flags"]
            )
            for row in rows
        ),

        "quality_flags":
            dict(quality_flags),

        "location_review_flags":
            dict(location_flags),

        "duplicate_review_flags":
            dict(duplicate_flags),

        "deleted_hospital_records": 0,

        "automatically_merged_hospitals": 0
    }


# ==========================================
# 16. SAVE DISTRICT OUTPUTS
# ==========================================

def save_district_outputs(
    district,
    rows,
    input_count
):

    folder = OUTPUT_DIR / district

    folder.mkdir(
        parents=True,
        exist_ok=True
    )

    output_file = (
        folder / "cleaned_hospitals.csv"
    )

    save_csv(
        output_file,
        rows
    )

    report = generate_report(rows)

    report["hospital_cleaning_version"] = VERSION

    report["input_hospitals"] = input_count

    report["output_hospitals"] = len(rows)

    report["validation_status"] = "PASSED"

    report_file = (
        folder / "hospital_cleaning_report.json"
    )

    save_json(
        report_file,
        report
    )

    print("\n" + "=" * 65)

    print(district.upper())

    print("=" * 65)

    print(
        json.dumps(
            report,
            indent=4
        )
    )

    print("\nValidation: PASSED")

    print("Output file:", output_file)

    return report


# ==========================================
# 17. MAIN EXECUTION
# ==========================================

def main():

    print("=" * 65)

    print("CUROPLUS HOSPITAL CLEANING VERSION 3")

    print("=" * 65)

    print("Input directory:", INPUT_DIR)

    print("Output directory:", OUTPUT_DIR)

    print("Dynamic district detection: ENABLED")

    print("Fixed hospital counts: DISABLED")

    print("Hospital-specific exclusions: DISABLED")

    print("Duplicate information preservation: ENABLED")

    print("Automatic hospital merging: DISABLED")

    # --------------------------------------
    # Step 1: Discover districts.
    # --------------------------------------

    districts = discover_districts()

    print(
        "\nDistricts discovered:",
        len(districts)
    )

    for district in districts:

        print("-", district)

    # --------------------------------------
    # Step 2: Read all input datasets.
    # --------------------------------------

    original_batches = {}

    cleaned_batches = {}

    seen_ids = set()

    for district, input_file in districts.items():

        records = read_district_data(
            district,
            input_file
        )

        for record in records:

            hospital_id = normalize_id(
                record.get("hospital_id")
            )

            if not hospital_id:

                raise ValueError(
                    f"Missing hospital ID: {district}"
                )

            if hospital_id in seen_ids:

                raise ValueError(
                    f"Duplicate hospital ID: "
                    f"{hospital_id}"
                )

            seen_ids.add(hospital_id)

        original_batches[district] = records

        print(
            f"{district}: "
            f"{len(records)} hospitals loaded"
        )

    # --------------------------------------
    # Step 3: Clean hospital records.
    # --------------------------------------

    for district, raw_records in (
        original_batches.items()
    ):

        cleaned_records = []

        for raw in raw_records:

            cleaned = clean_hospital(raw)

            cleaned_records.append(cleaned)

        validate_cleaned_records(
            raw_records,
            cleaned_records,
            district
        )

        cleaned_batches[district] = (
            cleaned_records
        )

    # --------------------------------------
    # Step 4: Global validation.
    # --------------------------------------

    total_input = sum(
        len(records)
        for records in original_batches.values()
    )

    all_records = [
        record
        for records in cleaned_batches.values()
        for record in records
    ]

    total_cleaned = len(all_records)

    if total_input != total_cleaned:

        raise ValueError(
            "Global hospital count mismatch"
        )

    cleaned_ids = {
        record["hospital_id"]
        for record in all_records
    }

    if cleaned_ids != seen_ids:

        raise ValueError(
            "Global hospital ID validation failed"
        )

    if len(cleaned_ids) != total_cleaned:

        raise ValueError(
            "Duplicate hospital IDs found"
        )

    # Validate all duplicate candidate references.

    validate_duplicate_references(
        all_records
    )

    print("\nAll hospital records validated.")

    print("Total input hospitals:", total_input)

    print("Total cleaned hospitals:", total_cleaned)

    # --------------------------------------
    # Step 5: Save district outputs.
    # --------------------------------------

    for district, rows in (
        cleaned_batches.items()
    ):

        save_district_outputs(
            district,
            rows,
            len(original_batches[district])
        )

    # --------------------------------------
    # Step 6: Generate combined summary.
    # --------------------------------------

    summary = generate_report(
        all_records
    )

    summary["hospital_cleaning_version"] = VERSION

    summary["districts_processed"] = len(districts)

    summary["input_hospitals"] = total_input

    summary["output_hospitals"] = total_cleaned

    summary["output_columns"] = len(OUTPUT_COLUMNS)

    summary["validation_status"] = "PASSED"

    summary["district_hospital_counts"] = {
        district: len(rows)
        for district, rows in (
            cleaned_batches.items()
        )
    }

    summary_file = (
        OUTPUT_DIR
        / "hospital_cleaning_summary.json"
    )

    save_json(
        summary_file,
        summary
    )

    print("\n" + "=" * 65)

    print("CUROPLUS HOSPITAL CLEANING V3 SUMMARY")

    print("=" * 65)

    print(
        json.dumps(
            summary,
            indent=4
        )
    )

    print("\nHospital count validation: PASSED")

    print("Hospital ID preservation: PASSED")

    print("Location information preservation: PASSED")

    print("Original source information preservation: PASSED")

    print("Duplicate information preservation: PASSED")

    print("Duplicate candidate reference validation: PASSED")

    print("\nHospital cleaning completed successfully.")

    print("Original input files remain unchanged.")

    print("No hospitals were deleted.")

    print("No hospitals were merged.")

    print("Existing output folders updated.")

    print("Output directory:", OUTPUT_DIR)


if __name__ == "__main__":

    main()
