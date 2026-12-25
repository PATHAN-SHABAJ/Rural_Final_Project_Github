
import csv
import json
import re
import unicodedata

from pathlib import Path
from collections import defaultdict


# ==========================================
# 1. CONFIGURATION
# ==========================================

BASE_DIR = Path(__file__).resolve().parents[2]

INPUT_DIR = BASE_DIR / "data" / "matched_v2"

OUTPUT_DIR = BASE_DIR / "data" / "location_cleaned_v2"

MANUAL_FILE = (
    BASE_DIR
    / "data"
    / "manual"
    / "hospital_location_updates.csv"
)

VERSION = "V3"

MISSING_VALUES = {
    "",
    "--NA--",
    "NA",
    "N/A",
    "NULL",
    "NONE",
    "-",
    ",",
    "NOT AVAILABLE",
    "UNKNOWN"
}

VALID_MANUAL_STATUSES = {
    "PROVISIONAL",
    "PENDING_VERIFICATION",
    "VERIFIED"
}

REQUIRED_MANUAL_COLUMNS = {
    "hospital_id",
    "hospital_name",
    "city",
    "district",
    "full_address",
    "source_url",
    "verification_status",
    "notes"
}

REQUIRED_INPUT_COLUMNS = {
    "hospital_id",
    "hospital_name",
    "district",
    "portal_city",
    "portal_address",
    "house_no",
    "municipality",
    "candidate_city",
    "location_flags",
    "duplicate_status",
    "duplicate_candidate_ids",
    "duplicate_review_flags"
}

LOCATION_COLUMNS = [
    "city",
    "district_cleaned",
    "full_address",
    "city_source",
    "address_source",
    "original_city",
    "original_address",
    "original_district",
    "proposed_district",
    "manual_update_applied",
    "manual_source_url",
    "manual_verification_status",
    "manual_notes",
    "location_status",
    "review_flags"
]


# ==========================================
# 2. BASIC TEXT CLEANING
# ==========================================

def clean_text(value):

    if value is None:
        return ""

    value = unicodedata.normalize(
        "NFKC",
        str(value)
    )

    # Remove Excel encoded line breaks.

    value = re.sub(
        r"_x000[DA]_",
        ", ",
        value,
        flags=re.IGNORECASE
    )

    # Replace actual line breaks.

    value = re.sub(
        r"[\r\n]+",
        ", ",
        value
    )

    value = " ".join(value.split())

    value = re.sub(
        r"\s*,\s*",
        ", ",
        value
    )

    value = re.sub(
        r"(,\s*)+",
        ", ",
        value
    ).strip(" ,")

    if value.upper() in MISSING_VALUES:
        return ""

    return value


def normalize_name(value):

    value = clean_text(value).casefold()

    return "".join(
        character
        for character in value
        if character.isalnum()
    )


def normalize_id(value):

    return clean_text(value).upper()


def split_flags(value):

    return {
        flag.strip()
        for flag in str(value or "").split("|")
        if flag.strip()
    }


# ==========================================
# 3. UNIVERSAL CITY CLEANING
# ==========================================

def clean_city(value):

    value = clean_text(value)

    if not value:
        return ""

    # Remove administrative suffixes.
    #
    # Examples:
    # Town (Urban)
    # Town (Rural)
    # Town - U
    # Town - R

    value = re.sub(
        r"\s*(?:"
        r"\(\s*(?:Urban|Rural)\s*\)"
        r"|-\s*[UR]"
        r")\s*$",
        "",
        value,
        flags=re.IGNORECASE
    ).strip(" ,-")

    if value.upper() in MISSING_VALUES:
        return ""

    return value.title()


def clean_district(value):

    value = clean_text(value)

    value = re.sub(
        r"\s+(?:District|Dist\.?)\s*$",
        "",
        value,
        flags=re.IGNORECASE
    )

    return clean_city(value)


def is_valid_city(value):

    value = clean_city(value)

    if not value:
        return False

    # Ward numbers are not city names.

    if re.fullmatch(
        r"(?:\d+(?:st|nd|rd|th)?\s*ward"
        r"|ward\s*[-:]?\s*\d+)",
        value,
        flags=re.IGNORECASE
    ):
        return False

    # Reject values without letters.

    if not any(
        character.isalpha()
        for character in value
    ):
        return False

    return True


# ==========================================
# 4. DISCOVER AVAILABLE DISTRICTS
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
            folder / "matched_hospitals.csv"
        )

        if input_file.is_file():

            districts[folder.name] = input_file

    if not districts:

        raise ValueError(
            "No matched hospital datasets found"
        )

    return districts


# ==========================================
# 5. READ CSV DATA
# ==========================================

def read_csv(path, required_columns=None):

    with path.open(
        encoding="utf-8-sig",
        newline=""
    ) as file:

        reader = csv.DictReader(file)

        columns = list(
            reader.fieldnames or []
        )

        if not columns:

            raise ValueError(
                f"Missing CSV header: {path}"
            )

        if len(columns) != len(set(columns)):

            raise ValueError(
                f"Duplicate CSV columns: {path}"
            )

        if required_columns:

            missing = (
                set(required_columns)
                - set(columns)
            )

            if missing:

                raise ValueError(
                    f"Missing columns in {path}: "
                    f"{sorted(missing)}"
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
                    f"Invalid CSV row {row_number}: "
                    f"{path}"
                )

            records.append(row)

    return records, columns


# ==========================================
# 6. LOAD MANUAL LOCATION UPDATES
# ==========================================

def load_manual_updates():

    if not MANUAL_FILE.exists():

        print(
            "Manual location file not found. "
            "Continuing without manual updates."
        )

        return {}

    records, _ = read_csv(
        MANUAL_FILE,
        REQUIRED_MANUAL_COLUMNS
    )

    updates = {}

    for row in records:

        hospital_id = normalize_id(
            row.get("hospital_id")
        )

        if not hospital_id:

            raise ValueError(
                "Missing hospital ID in manual data"
            )

        if hospital_id in updates:

            raise ValueError(
                f"Duplicate manual update: "
                f"{hospital_id}"
            )

        hospital_name = clean_text(
            row.get("hospital_name")
        )

        city = clean_city(
            row.get("city")
        )

        district = clean_district(
            row.get("district")
        )

        address = clean_text(
            row.get("full_address")
        )

        status = clean_text(
            row.get("verification_status")
        ).upper()

        source_url = str(
            row.get("source_url") or ""
        ).strip()

        if not hospital_name:

            raise ValueError(
                f"Missing manual hospital name: "
                f"{hospital_id}"
            )

        if not any([city, district, address]):

            raise ValueError(
                f"Empty manual correction: "
                f"{hospital_id}"
            )

        if status not in VALID_MANUAL_STATUSES:

            raise ValueError(
                f"Invalid manual status: "
                f"{hospital_id} - {status}"
            )

        # A verified label without a source
        # must not be accepted as verified.

        if status == "VERIFIED":

            if not source_url.startswith(
                ("https://", "http://")
            ):

                status = "PENDING_VERIFICATION"

        updates[hospital_id] = {
            "hospital_name": hospital_name,
            "city": city,
            "district": district,
            "full_address": address,
            "source_url": source_url,
            "verification_status": status,
            "notes": clean_text(
                row.get("notes")
            )
        }

    print(
        "Manual location updates loaded:",
        len(updates)
    )

    return updates


# ==========================================
# 7. BUILD DISTRICT NAME REFERENCE
# ==========================================

def build_district_reference(batches):

    """
    Build a district spelling reference from
    the existing matched dataset folders.

    Folder names are configuration labels,
    not independent geographic verification.
    """

    aliases = defaultdict(set)

    for district, records in batches.items():

        display_name = clean_district(
            district.replace("_", " ")
        )

        aliases[
            normalize_name(display_name)
        ].add(display_name)

        for record in records:

            original = clean_district(
                record.get("district")
            )

            if original:

                aliases[
                    normalize_name(original)
                ].add(display_name)

    return {
        key: next(iter(values))
        for key, values in aliases.items()
        if len(values) == 1
    }


def standardize_district(value, reference):

    value = clean_district(value)

    return reference.get(
        normalize_name(value),
        value
    )


# ==========================================
# 8. BUILD CITY SPELLING REFERENCE
# ==========================================

def build_city_reference(
    batches,
    manual_updates,
    district_reference
):

    """
    Use existing district aliases to normalize
    corresponding city spelling variations.

    No specific city names are hardcoded.
    """

    reference = dict(district_reference)

    for update in manual_updates.values():

        city = clean_city(
            update.get("city")
        )

        key = normalize_name(city)

        if key and key not in reference:

            reference[key] = city

    return reference


def standardize_city(value, reference):

    value = clean_city(value)

    return reference.get(
        normalize_name(value),
        value
    )


# ==========================================
# 9. BUILD LOCATION EVIDENCE INDEX
# ==========================================

def build_location_index(
    batches,
    manual_updates,
    city_reference,
    district_reference
):

    """
    Collect city-district evidence.

    Only manually verified records are used
    as geographic reference evidence.

    Unverified portal records are not treated
    as confirmed geographic facts.
    """

    index = defaultdict(set)

    for records in batches.values():

        for record in records:

            hospital_id = normalize_id(
                record.get("hospital_id")
            )

            update = manual_updates.get(
                hospital_id
            )

            if not update:
                continue

            if (
                update["verification_status"]
                != "VERIFIED"
            ):
                continue

            if (
                normalize_name(
                    record.get("hospital_name")
                )
                != normalize_name(
                    update["hospital_name"]
                )
            ):
                continue

            city = standardize_city(
                update["city"],
                city_reference
            )

            district = standardize_district(
                update["district"],
                district_reference
            )

            if is_valid_city(city) and district:

                index[
                    normalize_name(city)
                ].add(district)

    return index


# ==========================================
# 10. SELECT CITY USING GENERAL RULES
# ==========================================

def select_city(
    raw,
    city_reference,
    flags
):

    portal_city = standardize_city(
        raw.get("portal_city"),
        city_reference
    )

    municipality = standardize_city(
        raw.get("municipality"),
        city_reference
    )

    candidate_city = standardize_city(
        raw.get("candidate_city"),
        city_reference
    )

    portal_valid = is_valid_city(
        portal_city
    )

    municipality_valid = is_valid_city(
        municipality
    )

    candidate_valid = is_valid_city(
        candidate_city
    )

    # Detect disagreements between sources.

    if portal_valid and municipality_valid:

        if (
            normalize_name(portal_city)
            != normalize_name(municipality)
        ):

            flags.add("CITY_CONFLICT")

    if portal_valid and candidate_valid:

        if (
            normalize_name(portal_city)
            != normalize_name(candidate_city)
        ):

            flags.add(
                "CITY_CANDIDATE_CONFLICT"
            )

    # If a government hospital's town candidate
    # agrees with its municipality, prefer that
    # candidate provisionally.

    if (
        candidate_valid
        and municipality_valid
        and normalize_name(candidate_city)
        == normalize_name(municipality)
    ):

        if (
            not portal_valid
            or normalize_name(candidate_city)
            != normalize_name(portal_city)
        ):

            flags.add(
                "CITY_CORRECTION_PENDING_VERIFICATION"
            )

            return (
                candidate_city,
                "PROPOSED_CITY_CORRECTION"
            )

    # Prefer portal city if usable.

    if portal_valid:

        return portal_city, "PORTAL_CITY"

    # Use municipality when portal city
    # is missing or invalid.

    if municipality_valid:

        flags.add(
            "CITY_CORRECTION_PENDING_VERIFICATION"
        )

        return municipality, "RAW_MUNICIPALITY"

    # Use the town extracted from the
    # hospital name only as a candidate.

    if candidate_valid:

        flags.add(
            "CITY_CORRECTION_PENDING_VERIFICATION"
        )

        return (
            candidate_city,
            "PROPOSED_CITY_CORRECTION"
        )

    flags.add("CITY_UNRESOLVED")

    return "", ""


# ==========================================
# 11. ADDRESS CLEANING
# ==========================================

def select_address(raw, flags):

    portal_address = clean_text(
        raw.get("portal_address")
    )

    if portal_address:

        return (
            portal_address,
            "PORTAL_ADDRESS"
        )

    parts = []

    seen = set()

    for field in (
        "house_no",
        "street",
        "locality",
        "municipality"
    ):

        value = clean_text(
            raw.get(field)
        )

        key = normalize_name(value)

        if value and key not in seen:

            parts.append(value)

            seen.add(key)

    if parts:

        flags.add("PARTIAL_ADDRESS")

        return (
            ", ".join(parts),
            "RAW_ADDRESS_COMPONENTS"
        )

    flags.add("MISSING_ADDRESS")

    return "", ""


def is_partial_address(address, city, district):

    address = clean_text(address)

    if not address:
        return False

    address_key = normalize_name(address)

    city_key = normalize_name(city)

    district_key = normalize_name(district)

    # City-only or district-only addresses
    # are incomplete.

    if address_key in {
        city_key,
        district_key,
        city_key + district_key,
        district_key + city_key
    }:

        return True

    # A door number without location details
    # is an incomplete address.

    if not any(
        character.isalpha()
        for character in address
    ):

        return True

    return False


# ==========================================
# 12. PROPOSE DISTRICT CORRECTION
# ==========================================

def propose_district(
    city,
    current_district,
    location_index,
    district_reference,
    flags
):

    if not city:
        return ""

    city_key = normalize_name(city)

    candidates = location_index.get(
        city_key,
        set()
    )

    # Multiple districts may contain places
    # with the same name.

    if len(candidates) > 1:

        flags.add(
            "AMBIGUOUS_CITY_DISTRICT_REFERENCE"
        )

        return ""

    if len(candidates) == 1:

        candidate = next(iter(candidates))

        if (
            normalize_name(candidate)
            != normalize_name(current_district)
        ):

            flags.add(
                "DISTRICT_CORRECTION_PENDING_VERIFICATION"
            )

            return candidate

    # A city name matching another district
    # name is only a review signal.

    district_name_candidate = (
        district_reference.get(city_key)
    )

    if district_name_candidate:

        if (
            normalize_name(
                district_name_candidate
            )
            != normalize_name(current_district)
        ):

            flags.add("DISTRICT_CITY_REVIEW")

            flags.add(
                "DISTRICT_CORRECTION_PENDING_VERIFICATION"
            )

            return district_name_candidate

    return ""


# ==========================================
# 13. CLEAN ONE HOSPITAL RECORD
# ==========================================

def clean_record(
    raw,
    district,
    manual_updates,
    city_reference,
    district_reference,
    location_index
):

    # Preserve all original fields,
    # including duplicate detection columns.

    row = dict(raw)

    hospital_id = normalize_id(
        raw.get("hospital_id")
    )

    flags = split_flags(
        raw.get("location_flags")
    )

    # Preserve original source values.

    original_city = str(
        raw.get("portal_city") or ""
    )

    original_address = str(
        raw.get("portal_address") or ""
    )

    original_district = str(
        raw.get("district") or ""
    )

    district_cleaned = standardize_district(
        original_district or district,
        district_reference
    )

    # Select and clean city.

    city, city_source = select_city(
        raw,
        city_reference,
        flags
    )

    # Select and clean address.

    address, address_source = select_address(
        raw,
        flags
    )

    manual_update_applied = "NO"

    manual_source_url = ""

    manual_notes = ""

    manual_verification_status = ""

    location_status = "UNVERIFIED"

    manual_district = ""

    # --------------------------------------
    # Apply manual corrections.
    # --------------------------------------

    update = manual_updates.get(hospital_id)

    if update:

        manual_source_url = update[
            "source_url"
        ]

        manual_notes = update["notes"]

        manual_verification_status = update[
            "verification_status"
        ]

        same_hospital_name = (
            normalize_name(
                raw.get("hospital_name")
            )
            == normalize_name(
                update["hospital_name"]
            )
        )

        if not same_hospital_name:

            # Do not apply corrections to a
            # potentially different hospital.

            flags.add(
                "MANUAL_HOSPITAL_NAME_REVIEW"
            )

            flags.add(
                "HOSPITAL_IDENTITY_REVIEW"
            )

            manual_verification_status = (
                "PENDING_VERIFICATION"
            )

        else:

            manual_city = standardize_city(
                update["city"],
                city_reference
            )

            if is_valid_city(manual_city):

                if (
                    normalize_name(manual_city)
                    != normalize_name(city)
                ):

                    flags.add(
                        "CITY_CORRECTION_PENDING_VERIFICATION"
                    )

                city = manual_city

                city_source = (
                    "MANUAL_LOCATION_UPDATE"
                )

            if update["full_address"]:

                if (
                    address
                    and normalize_name(address)
                    != normalize_name(
                        update["full_address"]
                    )
                ):

                    flags.add(
                        "MANUAL_ADDRESS_CHANGED"
                    )

                address = update["full_address"]

                address_source = (
                    "MANUAL_LOCATION_UPDATE"
                )

                flags.discard("PARTIAL_ADDRESS")

            manual_district = (
                standardize_district(
                    update["district"],
                    district_reference
                )
            )

            manual_update_applied = "YES"

            # A manual status alone does not
            # independently establish accuracy.

            location_status = (
                "PENDING_VERIFICATION"
            )

            flags.add(
                "MANUAL_LOCATION_PENDING_VERIFICATION"
            )

            if not manual_source_url:

                flags.add(
                    "MANUAL_SOURCE_URL_MISSING"
                )

    # --------------------------------------
    # Determine proposed district.
    # --------------------------------------

    proposed_district = propose_district(
        city,
        district_cleaned,
        location_index,
        district_reference,
        flags
    )

    # A manual district correction is stored
    # separately from the original district.

    if manual_district:

        if (
            normalize_name(manual_district)
            != normalize_name(district_cleaned)
        ):

            if (
                proposed_district
                and normalize_name(proposed_district)
                != normalize_name(manual_district)
            ):

                flags.add(
                    "DISTRICT_REFERENCE_CONFLICT"
                )

            proposed_district = manual_district

    if proposed_district:

        flags.add(
            "DISTRICT_CORRECTION_PENDING_VERIFICATION"
        )

    # --------------------------------------
    # Final city validation.
    # --------------------------------------

    if is_valid_city(city):

        flags.discard("MISSING_CITY")

        flags.discard("CITY_UNRESOLVED")

    else:

        city = ""

        city_source = ""

        flags.add("MISSING_CITY")

    # --------------------------------------
    # Final address validation.
    # --------------------------------------

    if address:

        flags.discard("MISSING_ADDRESS")

        if is_partial_address(
            address,
            city,
            district_cleaned
        ):

            flags.add("PARTIAL_ADDRESS")

    else:

        flags.add("MISSING_ADDRESS")

    # --------------------------------------
    # Preserve duplicate review information.
    # --------------------------------------

    duplicate_status = clean_text(
        raw.get("duplicate_status")
    )

    if duplicate_status in {
        "STRONG_DUPLICATE_CANDIDATE",
        "POSSIBLE_DUPLICATE",
        "REPEATED_NAME_REVIEW"
    }:

        flags.add("HOSPITAL_DUPLICATE_REVIEW")

    # --------------------------------------
    # Determine final review status.
    # --------------------------------------

    if flags:

        location_status = (
            "PENDING_VERIFICATION"
        )

    # --------------------------------------
    # Store cleaned fields.
    # --------------------------------------

    row.update({
        "hospital_id": hospital_id,

        "city": city,

        "district_cleaned": district_cleaned,

        "full_address": address,

        "city_source": city_source,

        "address_source": address_source,

        "original_city": original_city,

        "original_address": original_address,

        "original_district": original_district,

        "proposed_district": proposed_district,

        "manual_update_applied":
            manual_update_applied,

        "manual_source_url":
            manual_source_url,

        "manual_verification_status":
            manual_verification_status,

        "manual_notes": manual_notes,

        "location_status": location_status,

        "review_flags": "|".join(
            sorted(flags)
        )
    })

    return row


# ==========================================
# 14. VALIDATE CLEANED DATA
# ==========================================

def validate_cleaned_records(
    original_records,
    cleaned_records
):

    if (
        len(original_records)
        != len(cleaned_records)
    ):

        raise ValueError(
            "Hospital record count changed "
            "during location cleaning"
        )

    original_ids = {
        normalize_id(
            record.get("hospital_id")
        )
        for record in original_records
    }

    cleaned_ids = [
        record["hospital_id"]
        for record in cleaned_records
    ]

    if len(cleaned_ids) != len(set(cleaned_ids)):

        raise ValueError(
            "Duplicate hospital IDs detected"
        )

    if original_ids != set(cleaned_ids):

        raise ValueError(
            "Hospital IDs changed during cleaning"
        )

    original_lookup = {
        normalize_id(record["hospital_id"]):
            record
        for record in original_records
    }

    for record in cleaned_records:

        hospital_id = record["hospital_id"]

        original = original_lookup[hospital_id]

        # Preserve duplicate information.

        for field in (
            "duplicate_status",
            "duplicate_candidate_ids",
            "duplicate_review_flags"
        ):

            if (
                record.get(field, "")
                != original.get(field, "")
            ):

                raise ValueError(
                    f"Duplicate information changed: "
                    f"{hospital_id} - {field}"
                )

        if not record["district_cleaned"]:

            raise ValueError(
                f"Missing district: {hospital_id}"
            )

        flags = split_flags(
            record["review_flags"]
        )

        if not record["city"]:

            if "MISSING_CITY" not in flags:

                raise ValueError(
                    f"Missing city review flag: "
                    f"{hospital_id}"
                )

        if not record["full_address"]:

            if "MISSING_ADDRESS" not in flags:

                raise ValueError(
                    f"Missing address review flag: "
                    f"{hospital_id}"
                )

        if record["proposed_district"]:

            if (
                "DISTRICT_CORRECTION_PENDING_VERIFICATION"
                not in flags
            ):

                raise ValueError(
                    f"Missing district review flag: "
                    f"{hospital_id}"
                )

    return True


# ==========================================
# 15. SAVE CSV FILES
# ==========================================

def save_csv(path, rows, columns):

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
            fieldnames=columns
        )

        writer.writeheader()

        writer.writerows(rows)

    temporary_path.replace(path)


# ==========================================
# 16. SAVE JSON REPORT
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
# 17. GENERATE DISTRICT REPORT
# ==========================================

def generate_report(rows):

    return {
        "hospitals": len(rows),

        "proposed_city_corrections": sum(
            "CITY_CORRECTION_PENDING_VERIFICATION"
            in split_flags(
                record["review_flags"]
            )
            for record in rows
        ),

        "standardized_city_records": sum(
            bool(record["original_city"])
            and record["city_source"] == "PORTAL_CITY"
            and record["original_city"]
            != record["city"]
            for record in rows
        ),

        "proposed_district_corrections": sum(
            bool(record["proposed_district"])
            for record in rows
        ),

        "manual_updates_applied": sum(
            record["manual_update_applied"]
            == "YES"
            for record in rows
        ),

        "manual_updates_pending_verification": sum(
            record["manual_update_applied"]
            == "YES"
            and record["location_status"]
            == "PENDING_VERIFICATION"
            for record in rows
        ),

        "manual_updates_without_source_url": sum(
            record["manual_update_applied"]
            == "YES"
            and not record["manual_source_url"]
            for record in rows
        ),

        "manual_identity_conflicts": sum(
            "MANUAL_HOSPITAL_NAME_REVIEW"
            in split_flags(
                record["review_flags"]
            )
            for record in rows
        ),

        "missing_addresses": sum(
            not record["full_address"]
            for record in rows
        ),

        "missing_cities": sum(
            not record["city"]
            for record in rows
        ),

        "partial_addresses": sum(
            "PARTIAL_ADDRESS"
            in split_flags(
                record["review_flags"]
            )
            for record in rows
        ),

        "duplicate_review_records": sum(
            record.get("duplicate_status") in {
                "STRONG_DUPLICATE_CANDIDATE",
                "POSSIBLE_DUPLICATE",
                "REPEATED_NAME_REVIEW"
            }
            for record in rows
        ),

        "pending_review": sum(
            bool(record["review_flags"])
            for record in rows
        ),

        "verified_locations": sum(
            record["location_status"]
            == "VERIFIED"
            for record in rows
        ),

        "deleted_hospital_records": 0,

        "automatically_merged_hospitals": 0
    }


# ==========================================
# 18. SAVE DISTRICT OUTPUTS
# ==========================================

def save_district_outputs(
    district,
    rows,
    input_columns
):

    folder = OUTPUT_DIR / district

    folder.mkdir(
        parents=True,
        exist_ok=True
    )

    columns = list(
        dict.fromkeys(
            input_columns + LOCATION_COLUMNS
        )
    )

    pending_review = [
        record
        for record in rows
        if record["review_flags"]
    ]

    missing_addresses = [
        record
        for record in rows
        if not record["full_address"]
    ]

    manual_records = [
        record
        for record in rows
        if record["manual_update_applied"]
        == "YES"
    ]

    district_review = [
        record
        for record in rows
        if record["proposed_district"]
    ]

    save_csv(
        folder / "location_cleaned_hospitals.csv",
        rows,
        columns
    )

    save_csv(
        folder / "pending_location_review.csv",
        pending_review,
        columns
    )

    save_csv(
        folder / "missing_addresses.csv",
        missing_addresses,
        columns
    )

    save_csv(
        folder / "manual_updates_applied.csv",
        manual_records,
        columns
    )

    save_csv(
        folder / "pending_district_corrections.csv",
        district_review,
        columns
    )

    report = generate_report(rows)

    save_json(
        folder / "location_report.json",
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

    print("Validation: PASSED")

    print("Output folder:", folder)

    return report


# ==========================================
# 19. MAIN EXECUTION
# ==========================================

def main():

    print("=" * 65)

    print("CUROPLUS LOCATION CLEANING VERSION 3")

    print("=" * 65)

    print("Input directory:", INPUT_DIR)

    print("Output directory:", OUTPUT_DIR)

    print("Dynamic district detection: ENABLED")

    print("Fixed hospital counts: DISABLED")

    print("Automatic hospital merging: DISABLED")

    # --------------------------------------
    # Step 1: Discover available districts.
    # --------------------------------------

    districts = discover_districts()

    print(
        "\nDistricts discovered:",
        len(districts)
    )

    for district in districts:

        print("-", district)

    # --------------------------------------
    # Step 2: Load manual updates.
    # --------------------------------------

    manual_updates = load_manual_updates()

    # --------------------------------------
    # Step 3: Read all matched datasets.
    # --------------------------------------

    original_batches = {}

    input_columns = {}

    seen_ids = set()

    for district, path in districts.items():

        records, columns = read_csv(
            path,
            REQUIRED_INPUT_COLUMNS
        )

        if not records:

            raise ValueError(
                f"Empty hospital dataset: {district}"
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
                    f"Repeated hospital ID: "
                    f"{hospital_id}"
                )

            if not clean_text(
                record.get("hospital_name")
            ):

                raise ValueError(
                    f"Missing hospital name: "
                    f"{hospital_id}"
                )

            seen_ids.add(hospital_id)

        original_batches[district] = records

        input_columns[district] = columns

        print(
            f"{district}: "
            f"{len(records)} hospitals loaded"
        )

    # --------------------------------------
    # Step 4: Build dynamic references.
    # --------------------------------------

    district_reference = (
        build_district_reference(
            original_batches
        )
    )

    city_reference = build_city_reference(
        original_batches,
        manual_updates,
        district_reference
    )

    location_index = build_location_index(
        original_batches,
        manual_updates,
        city_reference,
        district_reference
    )

    print(
        "\nDistrict reference entries:",
        len(district_reference)
    )

    print(
        "City reference entries:",
        len(city_reference)
    )

    print(
        "Verified-source city-district references:",
        len(location_index)
    )

    # --------------------------------------
    # Step 5: Clean all hospital locations.
    # --------------------------------------

    cleaned_batches = {}

    applied_ids = set()

    for district, records in (
        original_batches.items()
    ):

        cleaned_records = []

        for raw in records:

            record = clean_record(
                raw,
                district,
                manual_updates,
                city_reference,
                district_reference,
                location_index
            )

            cleaned_records.append(record)

            if (
                record["manual_update_applied"]
                == "YES"
            ):

                applied_ids.add(
                    record["hospital_id"]
                )

        # Validate before saving.

        validate_cleaned_records(
            records,
            cleaned_records
        )

        cleaned_batches[district] = (
            cleaned_records
        )

    # --------------------------------------
    # Step 6: Validate global record counts.
    # --------------------------------------

    total_input = sum(
        len(records)
        for records in original_batches.values()
    )

    total_cleaned = sum(
        len(records)
        for records in cleaned_batches.values()
    )

    if total_input != total_cleaned:

        raise ValueError(
            "Global hospital count mismatch"
        )

    cleaned_ids = {
        record["hospital_id"]
        for records in cleaned_batches.values()
        for record in records
    }

    if cleaned_ids != seen_ids:

        raise ValueError(
            "Global hospital ID validation failed"
        )

    # Manual updates may become unused when
    # hospitals disappear from future inputs.
    # Report them rather than stopping the run.

    unused_updates = (
        set(manual_updates) - applied_ids
    )

    print("\nAll hospital records validated.")

    print("Total input hospitals:", total_input)

    print("Total cleaned hospitals:", total_cleaned)

    print("Manual updates applied:", len(applied_ids))

    print("Unused manual updates:", len(unused_updates))

    if unused_updates:

        print("\nUnused manual update IDs:")

        for hospital_id in sorted(unused_updates):

            print("-", hospital_id)

    # --------------------------------------
    # Step 7: Save existing output files.
    # --------------------------------------

    total = {}

    for district, rows in cleaned_batches.items():

        report = save_district_outputs(
            district,
            rows,
            input_columns[district]
        )

        for key, value in report.items():

            total[key] = (
                total.get(key, 0) + value
            )

    # --------------------------------------
    # Step 8: Final summary.
    # --------------------------------------

    total["location_cleaning_version"] = VERSION

    total["districts_processed"] = len(districts)

    total["input_hospitals"] = total_input

    total["manual_updates_loaded"] = len(
        manual_updates
    )

    total["unused_manual_updates"] = len(
        unused_updates
    )

    total["unused_manual_update_ids"] = sorted(
        unused_updates
    )

    total["validation_status"] = "PASSED"

    summary_file = (
        OUTPUT_DIR / "location_summary.json"
    )

    save_json(
        summary_file,
        total
    )

    print("\n" + "=" * 65)

    print("CUROPLUS LOCATION CLEANING V3 SUMMARY")

    print("=" * 65)

    print(
        json.dumps(
            total,
            indent=4
        )
    )

    print("\nHospital count validation: PASSED")

    print("Hospital ID preservation: PASSED")

    print("Duplicate information preservation: PASSED")

    print("\nLocation cleaning completed successfully.")

    print("Original raw files remain unchanged.")

    print("No hospitals were deleted.")

    print("No hospitals were merged.")

    print("Existing output folders updated.")

    print("Output directory:", OUTPUT_DIR)


if __name__ == "__main__":

    main()
