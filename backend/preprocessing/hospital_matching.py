
import csv
import json
import re
import unicodedata

from pathlib import Path
from collections import defaultdict, Counter

from openpyxl import load_workbook


# ==========================================
# 1. CONFIGURATION
# ==========================================

BASE_DIR = Path(__file__).resolve().parents[2]

RAW_DIR = BASE_DIR / "data" / "raw"

EXPORT_DIR = BASE_DIR / "data" / "portal_exports"

MATCHED_DIR = BASE_DIR / "data" / "matched_v2"

MATCHING_VERSION = "V4"

DISTRICT_REFERENCE = {}

MISSING_VALUES = {
    "",
    "--NA--",
    "NA",
    "N/A",
    "NULL",
    "NONE",
    "-",
    ",",
    "NOT AVAILABLE"
}

EXPORT_COLUMNS = [
    "hospital_name",
    "hospital_type",
    "contact_number",
    "address",
    "city",
    "district",
    "state",
    "specialities"
]

REQUIRED_RAW_COLUMNS = {
    "hospital_id",
    "hospital_name",
    "hospital_type",
    "district",
    "house_no",
    "municipality",
    "established_year"
}

MATCHED_EXTRA_COLUMNS = [
    "portal_hospital_name",
    "portal_city",
    "portal_address",
    "portal_contact_number",
    "portal_row",
    "matching_method",
    "candidate_city",
    "location_flags",
    "contact_flags",
    "location_status",
    "duplicate_status",
    "duplicate_candidate_ids",
    "duplicate_review_flags"
]

DUPLICATE_STATUS_PRIORITY = {
    "NO_DUPLICATE_DETECTED": 0,
    "REPEATED_NAME_REVIEW": 1,
    "POSSIBLE_DUPLICATE": 2,
    "STRONG_DUPLICATE_CANDIDATE": 3
}


# ==========================================
# 2. BASIC TEXT CLEANING
# ==========================================

def clean_text(value):

    if value is None:
        return ""

    value = " ".join(str(value).split())

    if value.upper() in MISSING_VALUES:
        return ""

    return value


def normalize(value):

    value = clean_text(value)

    value = unicodedata.normalize(
        "NFKC", value
    )

    value = value.upper()

    return re.sub(
        r"[^A-Z0-9]",
        "",
        value
    )


def normalize_district(value):

    key = normalize(value)

    return DISTRICT_REFERENCE.get(
        key,
        key.lower()
    )


def normalize_city(value):

    value = clean_text(value)

    value = re.sub(
        r"\s*(?:\(\s*(?:Urban|Rural)\s*\)|-\s*[UR])\s*$",
        "",
        value,
        flags=re.IGNORECASE
    )

    key = normalize(value)

    district = DISTRICT_REFERENCE.get(key)

    if district:
        return normalize(district)

    return key


# ==========================================
# 3. READ RAW HOSPITAL DATA
# ==========================================

def read_raw_data(path):

    if not path.is_file():

        raise FileNotFoundError(
            f"Raw hospital file not found: {path}"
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
            REQUIRED_RAW_COLUMNS - set(columns)
        )

        if missing_columns:

            raise ValueError(
                f"Missing raw columns in {path}: "
                f"{sorted(missing_columns)}"
            )

        records = []

        for row_number, record in enumerate(
            reader,
            start=2
        ):

            if None in record or any(
                value is None
                for value in record.values()
            ):

                raise ValueError(
                    f"Invalid CSV row {row_number}: "
                    f"{path}"
                )

            records.append(record)

    return records


# ==========================================
# 4. VALIDATE PORTAL HEADER
# ==========================================

def validate_portal_header(row, path):

    expected = [
        normalize(column)
        for column in EXPORT_COLUMNS
    ]

    actual = [
        normalize(column)
        for column in row
    ]

    if len(actual) == 8:

        if actual[4] in {
            "CITY",
            "CITYTOWN",
            "CITYTOWNVILLAGE"
        }:
            actual[4] = "CITY"

        if actual[7] in {
            "SPECIALITY",
            "SPECIALTY",
            "SPECIALITIES",
            "SPECIALTIES",
            "SPECIALIZATION",
            "SPECIALIZATIONS"
        }:
            actual[7] = "SPECIALITIES"

    if actual != expected:

        raise ValueError(
            f"Unexpected portal header: {path}\n"
            f"Expected: {expected}\n"
            f"Actual: {actual}"
        )



def read_portal_csv(path):

    records = []

    header_found = False

    with path.open(
        encoding="utf-8-sig",
        newline=""
    ) as file:

        reader = csv.reader(
            file,
            delimiter="^"
        )

        for row_number, row in enumerate(
            reader,
            start=1
        ):

            if not row or not any(
                clean_text(value)
                for value in row
            ):

                continue

            # Remove trailing empty delimiter.

            if (
                len(row) == 9
                and not clean_text(row[-1])
            ):

                row = row[:-1]

            if normalize(row[0]) == "HOSPITALNAME":

                validate_portal_header(
                    row,
                    path
                )

                header_found = True

                continue

            if not header_found:

                raise ValueError(
                    f"Portal header missing before "
                    f"row {row_number}: {path}"
                )

            if len(row) != 8:

                raise ValueError(
                    f"Invalid portal CSV row "
                    f"{row_number}: "
                    f"{len(row)} columns found"
                )

            record = dict(
                zip(
                    EXPORT_COLUMNS,
                    map(clean_text, row)
                )
            )

            record["portal_row"] = row_number

            records.append(record)

    if not header_found:

        raise ValueError(
            f"Hospital header not found: {path}"
        )

    return records


# ==========================================
# 6. READ PORTAL EXCEL
# ==========================================

def read_portal_excel(path):

    workbook = load_workbook(
        path,
        read_only=True,
        data_only=True
    )

    sheet = workbook.active

    records = []

    header_found = False

    try:

        for row_number, row in enumerate(
            sheet.iter_rows(values_only=True),
            start=1
        ):

            row = list(row)

            if not row or not any(
                clean_text(value)
                for value in row
            ):

                continue

            # Ignore unused trailing Excel cells.

            while (
                len(row) > 8
                and not clean_text(row[-1])
            ):

                row.pop()

            if normalize(row[0]) == "HOSPITALNAME":

                validate_portal_header(
                    row,
                    path
                )

                header_found = True

                continue

            if not header_found:
                continue

            if len(row) != 8:

                raise ValueError(
                    f"Invalid Excel row "
                    f"{row_number}: {path}"
                )

            if not clean_text(row[0]):

                raise ValueError(
                    f"Missing hospital name at "
                    f"Excel row {row_number}: {path}"
                )

            record = dict(
                zip(
                    EXPORT_COLUMNS,
                    map(clean_text, row)
                )
            )

            record["portal_row"] = row_number

            records.append(record)

    finally:

        workbook.close()

    if not header_found:

        raise ValueError(
            f"Hospital header not found: {path}"
        )

    return records


def read_portal_data(path):

    if not path.is_file():

        raise FileNotFoundError(
            f"Portal export not found: {path}"
        )

    suffix = path.suffix.lower()

    if suffix == ".csv":

        return read_portal_csv(path)

    if suffix == ".xlsx":

        return read_portal_excel(path)

    raise ValueError(
        f"Unsupported portal file format: {path}"
    )


# ==========================================
# 7. DYNAMIC RAW FILE SELECTION
# ==========================================

def select_raw_file(folder):

    complete_path = (
        folder / "raw_hospitals.csv"
    )

    partial_path = (
        folder / "partial_raw_hospitals.csv"
    )

    if complete_path.is_file():

        return complete_path, "COMPLETE_FILE"

    if partial_path.is_file():

        return partial_path, "PARTIAL_FILE"

    return None, None


# ==========================================
# 8. DYNAMIC PORTAL EXPORT SELECTION
# ==========================================

def select_portal_export(district):

    exports = sorted(

        file

        for file in EXPORT_DIR.iterdir()

        if file.is_file()

        and file.stem.casefold()
        == district.casefold()

        and file.suffix.lower()
        in {".csv", ".xlsx"}
    )

    if len(exports) != 1:

        raise ValueError(
            f"Expected exactly one portal export "
            f"for {district}. "
            f"Found: {len(exports)}"
        )

    return exports[0]


# ==========================================
# 9. VALIDATE INPUT HOSPITAL IDS
# ==========================================

def validate_raw_hospital_ids(records):

    hospital_ids = []

    for record in records:

        hospital_id = record.get(
            "hospital_id",
            ""
        )

        if not re.fullmatch(
            r"EHS\d+",
            hospital_id
        ):

            raise ValueError(
                f"Invalid WJHS hospital ID: "
                f"{hospital_id}"
            )

        hospital_ids.append(hospital_id)

    if len(hospital_ids) != len(
        set(hospital_ids)
    ):

        raise ValueError(
            "Duplicate hospital IDs in raw data"
        )

    return set(hospital_ids)


# ==========================================
# 10. VALIDATE SOURCE DISTRICTS
# ==========================================

def get_source_district(records, source_name):

    districts = {

        normalize(record.get("district"))

        for record in records
    }

    if (
        len(districts) != 1
        or "" in districts
    ):

        raise ValueError(
            f"Mixed or missing district values "
            f"in {source_name}: "
            f"{sorted(districts)}"
        )

    return next(iter(districts))


def register_district(
    reference,
    value,
    district
):

    key = normalize(value)

    if not key:

        raise ValueError(
            f"Invalid district reference: {value}"
        )

    existing = reference.get(key)

    if existing and existing != district:

        raise ValueError(
            f"Conflicting district reference: "
            f"{value}"
        )

    reference[key] = district


# ==========================================
# 11. DYNAMIC DISTRICT DISCOVERY
# ==========================================

def discover_districts():

    if not RAW_DIR.is_dir():

        raise FileNotFoundError(
            f"Raw directory missing: {RAW_DIR}"
        )

    if not EXPORT_DIR.is_dir():

        raise FileNotFoundError(
            f"Portal export directory missing: "
            f"{EXPORT_DIR}"
        )

    configurations = {}

    reference = {}

    global_hospital_ids = set()

    folders = sorted(

        folder

        for folder in RAW_DIR.iterdir()

        if folder.is_dir()
    )

    for folder in folders:

        district = folder.name

        raw_path, snapshot_status = (
            select_raw_file(folder)
        )

        if raw_path is None:
            continue

        export_path = select_portal_export(
            district
        )

        raw_records = read_raw_data(
            raw_path
        )

        portal_records = read_portal_data(
            export_path
        )

        if not raw_records:

            raise ValueError(
                f"Empty raw hospital data: "
                f"{district}"
            )

        if not portal_records:

            raise ValueError(
                f"Empty portal hospital data: "
                f"{district}"
            )

        # Validate source district names.

        raw_district = get_source_district(
            raw_records,
            raw_path
        )

        portal_district = get_source_district(
            portal_records,
            export_path
        )

        # Learn district aliases from the paired
        # folder and source files.

        register_district(
            reference,
            district,
            district
        )

        register_district(
            reference,
            raw_district,
            district
        )

        register_district(
            reference,
            portal_district,
            district
        )

        # Validate hospital IDs.

        hospital_ids = validate_raw_hospital_ids(
            raw_records
        )

        repeated_ids = (
            global_hospital_ids & hospital_ids
        )

        if repeated_ids:

            raise ValueError(
                f"Hospital IDs repeated across "
                f"districts: "
                f"{sorted(repeated_ids)}"
            )

        global_hospital_ids.update(
            hospital_ids
        )

        configurations[district] = {

            "raw_path": raw_path,

            "export_path": export_path,

            "snapshot_status": snapshot_status,

            "raw_records": raw_records,

            "portal_records": portal_records
        }

        print("\nDistrict:", district)

        print("Raw file:", raw_path.name)

        print("Portal export:", export_path.name)

        print("Snapshot status:", snapshot_status)

        print("Raw hospitals:", len(raw_records))

        print("Portal hospitals:", len(portal_records))

        if snapshot_status == "PARTIAL_FILE":

            print(
                "WARNING: Partial raw snapshot selected."
            )

        elif (
            folder / "partial_raw_hospitals.csv"
        ).is_file():

            print(
                "Complete snapshot selected. "
                "Partial snapshot not used."
            )

    if not configurations:

        raise ValueError(
            "No valid district inputs discovered"
        )

    # Detect portal exports without raw data.

    discovered_names = {

        district.casefold()

        for district in configurations
    }

    unused_exports = [

        file.name

        for file in EXPORT_DIR.iterdir()

        if file.is_file()

        and file.suffix.lower()
        in {".csv", ".xlsx"}

        and not file.name.startswith("~$")

        and file.stem.casefold()
        not in discovered_names
    ]

    if unused_exports:

        raise ValueError(
            "Portal exports without matching raw "
            f"district folders: {unused_exports}"
        )

    DISTRICT_REFERENCE.clear()

    DISTRICT_REFERENCE.update(reference)

    return configurations


# ==========================================
# 12. VALIDATE DISTRICT INPUTS
# ==========================================

def validate_district_inputs(
    district,
    raw_records,
    portal_records
):

    if not raw_records:

        raise ValueError(
            f"No raw hospitals: {district}"
        )

    if not portal_records:

        raise ValueError(
            f"No portal hospitals: {district}"
        )

    validate_raw_hospital_ids(
        raw_records
    )

    for record in raw_records + portal_records:

        if not normalize(
            record.get("hospital_name")
        ):

            raise ValueError(
                f"Missing or invalid hospital name "
                f"in {district}"
            )

        if normalize_district(
            record.get("district")
        ) != district:

            raise ValueError(
                f"Unexpected district in "
                f"{district}: "
                f"{record.get('district')}"
            )

    portal_rows = [

        record["portal_row"]

        for record in portal_records
    ]

    if len(portal_rows) != len(
        set(portal_rows)
    ):

        raise ValueError(
            f"Duplicate portal row numbers: "
            f"{district}"
        )


# ==========================================
# 13. HOSPITAL MATCHING KEY
# ==========================================

def hospital_key(record):

    return (

        normalize(
            record.get("hospital_name")
        ),

        normalize_district(
            record.get("district")
        )
    )


# ==========================================
# 14. ADDRESS COMPARISON
# ==========================================

def address_score(raw, portal):

    left = normalize(
        raw.get("house_no")
    )

    right = normalize(
        portal.get("address")
    )

    if not left or not right:

        return 0

    if left == right:

        return 2

    if (
        len(left) >= 5
        and any(
            character.isdigit()
            for character in left
        )
    ):

        if left in right:

            return 1

    return 0


def address_matches(raw, portal):

    return address_score(
        raw,
        portal
    ) > 0


# ==========================================
# 15. GOVERNMENT HOSPITAL CITY CANDIDATE
# ==========================================

def extract_candidate_city(name):

    name = clean_text(name).upper()

    name = name.replace(".", "")

    pattern = (

        r"^(CHC|PHC|UPHC|AH|GGH|"

        r"AREA HOSPITAL|"

        r"GOVERNMENT GENERAL HOSPITAL)"

        r"[\s,\-]+(.+)$"
    )

    match = re.match(
        pattern,
        name
    )

    if not match:

        return ""

    city = match.group(2).strip(" ,-")

    return city.title()


# ==========================================
# 16. BUILD MATCHED HOSPITAL RECORD
# ==========================================

def build_matched_record(
    raw,
    portal,
    method
):

    record = dict(raw)

    record["portal_hospital_name"] = (
        portal["hospital_name"]
    )

    record["portal_city"] = (
        portal["city"]
    )

    record["portal_address"] = (
        portal["address"]
    )

    record["portal_contact_number"] = (
        portal["contact_number"]
    )

    record["portal_row"] = (
        portal["portal_row"]
    )

    record["matching_method"] = method

    record["candidate_city"] = (
        extract_candidate_city(
            raw["hospital_name"]
        )
    )

    flags = []

    if not portal["city"]:

        flags.append(
            "MISSING_CITY"
        )

    if not portal["address"]:

        flags.append(
            "MISSING_ADDRESS"
        )

    record["contact_flags"] = (

        "MISSING_CONTACT"

        if not portal["contact_number"]

        else ""
    )

    if not address_matches(
        raw,
        portal
    ):

        flags.append(
            "ADDRESS_NOT_CONFIRMED"
        )

    if normalize(
        raw.get("hospital_type")
    ) != normalize(
        portal.get("hospital_type")
    ):

        flags.append(
            "HOSPITAL_TYPE_CONFLICT"
        )

    # Government hospital town review.

    if (

        record["candidate_city"]

        and normalize(
            raw.get("hospital_type")
        ) == "GOVERNMENT"
    ):

        if normalize_city(
            record["candidate_city"]
        ) != normalize_city(
            portal["city"]
        ):

            flags.append(
                "GOVERNMENT_TOWN_REVIEW"
            )

    # Municipality and portal city comparison.

    municipality = clean_text(
        raw.get("municipality")
    )

    if municipality:

        if normalize_city(
            municipality
        ) != normalize_city(
            portal["city"]
        ):

            flags.append(
                "CITY_CONFLICT"
            )

    # Universal district-city review.
    #
    # A city matching another district name
    # is only a review candidate.
    #
    # Never automatically change the district.

    city_district = DISTRICT_REFERENCE.get(
        normalize_city(portal["city"])
    )

    original_district = normalize_district(
        raw["district"]
    )

    if (

        city_district

        and city_district != original_district
    ):

        flags.append(
            "DISTRICT_CITY_REVIEW"
        )

    record["location_flags"] = (
        "|".join(dict.fromkeys(flags))
    )

    record["location_status"] = (
        "UNVERIFIED"
    )

    return record


# ==========================================
# 17. MATCH HOSPITAL DATASETS
# ==========================================

def match_hospitals(
    raw_records,
    portal_records
):

    raw_groups = defaultdict(list)

    portal_groups = defaultdict(list)

    for raw in raw_records:

        raw_groups[
            hospital_key(raw)
        ].append(raw)

    for portal in portal_records:

        portal_groups[
            hospital_key(portal)
        ].append(portal)

    matched = []

    unmatched = []

    used_portal_rows = set()

    for key, raw_group in raw_groups.items():

        remaining_raw = list(
            raw_group
        )

        remaining_portal = list(
            portal_groups.get(key, [])
        )

        original_candidates = list(
            remaining_portal
        )

        def accept(raw, portal, method):

            portal_row = portal[
                "portal_row"
            ]

            if portal_row in used_portal_rows:

                raise ValueError(
                    "Portal record matched twice"
                )

            matched.append(

                build_matched_record(
                    raw,
                    portal,
                    method
                )
            )

            used_portal_rows.add(
                portal_row
            )

            remaining_raw.remove(raw)

            remaining_portal.remove(portal)

        # Unique name and district match.

        if (

            len(remaining_raw)

            == len(remaining_portal)

            == 1
        ):

            accept(

                remaining_raw[0],

                remaining_portal[0],

                "UNIQUE_NAME_DISTRICT"
            )

        # Resolve repeated names using addresses.
        #
        # Require a unique best match
        # in both directions.

        while remaining_raw and remaining_portal:

            pairs = []

            for raw in remaining_raw:

                scores = [

                    address_score(raw, portal)

                    for portal in remaining_portal
                ]

                best = max(scores)

                if (

                    best == 0

                    or scores.count(best) != 1
                ):

                    continue

                portal = remaining_portal[
                    scores.index(best)
                ]

                reverse_scores = [

                    address_score(record, portal)

                    for record in remaining_raw
                ]

                if (

                    max(reverse_scores) == best

                    and reverse_scores.count(best)
                    == 1
                ):

                    pairs.append(
                        (raw, portal, best)
                    )

            if not pairs:

                break

            strongest = max(

                score

                for _, _, score in pairs
            )

            for raw, portal, score in pairs:

                if score != strongest:

                    continue

                method = (

                    "NAME_DISTRICT_EXACT_ADDRESS"

                    if score == 2

                    else

                    "NAME_DISTRICT_PARTIAL_ADDRESS"
                )

                accept(
                    raw,
                    portal,
                    method
                )

        # Preserve all unmatched raw records.

        for raw in remaining_raw:

            record = dict(raw)

            record["candidate_count"] = (
                len(remaining_portal)
            )

            record["candidate_portal_rows"] = (

                "|".join(

                    str(portal["portal_row"])

                    for portal in remaining_portal
                )
            )

            record["matching_status"] = (

                "AMBIGUOUS_MATCH"

                if original_candidates

                else "NO_NAME_MATCH"
            )

            unmatched.append(record)

    # Preserve all unmatched portal records.

    unmatched_portal = [

        portal

        for portal in portal_records

        if portal["portal_row"]
        not in used_portal_rows
    ]

    return (
        matched,
        unmatched,
        unmatched_portal
    )


# ==========================================
# 18. NORMALIZE CONTACT NUMBERS
# ==========================================

def normalize_contact(value):

    if value is None:

        return set()

    value = str(value).strip()

    if value.upper() in MISSING_VALUES:

        return set()

    contacts = set()

    for part in re.split(
        r"[,;/|\r\n]+",
        value
    ):

        part = re.sub(
            r"\.0$",
            "",
            part.strip()
        )

        if not part:

            continue

        if not re.fullmatch(
            r"[\d\s+().-]+",
            part
        ):

            continue

        number = re.sub(
            r"\D",
            "",
            part
        )

        if (

            len(number) == 14

            and number.startswith("0091")
        ):

            number = number[4:]

        elif (

            len(number) == 12

            and number.startswith("91")
        ):

            number = number[2:]

        elif (

            len(number) == 11

            and number.startswith("0")

            and number[1] in "6789"
        ):

            number = number[1:]

        if not number:

            continue

        # Ignore obvious placeholder numbers.

        if len(set(number)) == 1:

            continue

        if number == "1234567890":

            continue

        # Indian mobile number format.

        if (

            len(number) == 10

            and number[0] in "6789"
        ):

            contacts.add(number)

        # Possible landline format.

        elif (

            len(number) == 11

            and number.startswith("0")

            and number[1] != "0"
        ):

            contacts.add(number)

    return contacts


# ==========================================
# 19. NORMALIZE ESTABLISHMENT YEAR
# ==========================================

def normalize_year(value):

    value = clean_text(value)

    value = re.sub(
        r"\.0$",
        "",
        value
    )

    if re.fullmatch(
        r"\d{4}",
        value
    ):

        return value

    return ""


# ==========================================
# 20. NORMALIZE DUPLICATE ADDRESS
# ==========================================

def normalize_duplicate_address(value):

    value = clean_text(value).upper()

    value = re.sub(

        r"^\s*(?:D\.?\s*NO\.?|"

        r"DOOR\s*NO\.?|"

        r"HOUSE\s*NO\.?|"

        r"H\.?\s*NO\.?)\s*[:#.-]*\s*",

        "",

        value
    )

    return normalize(value)


# ==========================================
# 21. DUPLICATE ADDRESS COMPARISON
# ==========================================

def duplicate_address_score(
    first,
    second
):

    first_address = (
        normalize_duplicate_address(
            first.get("portal_address")
        )
    )

    second_address = (
        normalize_duplicate_address(
            second.get("portal_address")
        )
    )

    first_house = (
        normalize_duplicate_address(
            first.get("house_no")
        )
    )

    second_house = (
        normalize_duplicate_address(
            second.get("house_no")
        )
    )

    if first_address and second_address:

        if first_address == second_address:

            # City-only addresses are not
            # strong duplicate evidence.

            if (

                len(first_address) >= 5

                and any(

                    character.isdigit()

                    for character in first_address
                )
            ):

                return 2

            return 0

        shorter, longer = sorted(

            [
                first_address,
                second_address
            ],

            key=len
        )

        if (

            len(shorter) >= 5

            and any(

                character.isdigit()

                for character in shorter
            )

            and shorter in longer
        ):

            return 1

    if (

        first_house

        and second_house

        and first_house == second_house

        and len(first_house) >= 5

        and any(

            character.isdigit()

            for character in first_house
        )
    ):

        return 1

    return 0


# ==========================================
# 22. COMPARE DUPLICATE HOSPITAL PAIR
# ==========================================

def compare_duplicate_pair(
    first,
    second
):

    first_contacts = normalize_contact(
        first.get("portal_contact_number")
    )

    second_contacts = normalize_contact(
        second.get("portal_contact_number")
    )

    same_contact = bool(

        first_contacts & second_contacts
    )

    different_contact = bool(

        first_contacts

        and second_contacts

        and not same_contact
    )

    address_similarity = (
        duplicate_address_score(
            first,
            second
        )
    )

    first_year = normalize_year(
        first.get("established_year")
    )

    second_year = normalize_year(
        second.get("established_year")
    )

    same_year = bool(

        first_year

        and second_year

        and first_year == second_year
    )

    different_year = bool(

        first_year

        and second_year

        and first_year != second_year
    )

    first_city = normalize_city(
        first.get("portal_city")
    )

    second_city = normalize_city(
        second.get("portal_city")
    )

    different_city = bool(

        first_city

        and second_city

        and first_city != second_city
    )

    flags = {
        "REPEATED_HOSPITAL_NAME"
    }

    if same_contact:

        flags.add(
            "SAME_CONTACT_NUMBER"
        )

    if different_contact:

        flags.add(
            "DIFFERENT_CONTACT_NUMBER"
        )

    if not first_contacts or not second_contacts:

        flags.add(
            "CONTACT_COMPARISON_INCOMPLETE"
        )

    if address_similarity == 2:

        flags.add(
            "SAME_NORMALIZED_ADDRESS"
        )

    elif address_similarity == 1:

        flags.add(
            "SIMILAR_ADDRESS"
        )

    else:

        flags.add(
            "ADDRESS_MATCH_NOT_CONFIRMED"
        )

    if same_year:

        flags.add(
            "SAME_ESTABLISHED_YEAR"
        )

    if different_year:

        flags.add(
            "DIFFERENT_ESTABLISHED_YEAR"
        )

    if not first_year or not second_year:

        flags.add(
            "ESTABLISHED_YEAR_COMPARISON_INCOMPLETE"
        )

    if different_city:

        flags.add(
            "DIFFERENT_PORTAL_CITY"
        )

    # Strong duplicate candidate.

    if (

        same_contact

        and address_similarity > 0

        and not different_year

        and not different_city
    ):

        status = (
            "STRONG_DUPLICATE_CANDIDATE"
        )

    # Possible duplicate candidate.

    elif (

        same_contact

        or address_similarity > 0
    ):

        status = (
            "POSSIBLE_DUPLICATE"
        )

    # Repeated hospital name only.

    else:

        status = (
            "REPEATED_NAME_REVIEW"
        )

    return status, flags


# ==========================================
# 23. DETECT DUPLICATE HOSPITALS
# ==========================================

def detect_duplicate_hospitals(records):

    groups = defaultdict(list)

    candidates = defaultdict(set)

    review_flags = defaultdict(set)

    for record in records:

        record["duplicate_status"] = (
            "NO_DUPLICATE_DETECTED"
        )

        record["duplicate_candidate_ids"] = ""

        record["duplicate_review_flags"] = ""

        name_key = normalize(
            record.get("hospital_name")
        )

        if name_key:

            groups[name_key].append(
                record
            )

    for group in groups.values():

        if len(group) < 2:

            continue

        for index, first in enumerate(group):

            for second in group[index + 1:]:

                first_id = first["hospital_id"]

                second_id = second["hospital_id"]

                if first_id == second_id:

                    continue

                status, flags = (
                    compare_duplicate_pair(
                        first,
                        second
                    )
                )

                candidates[first_id].add(
                    second_id
                )

                candidates[second_id].add(
                    first_id
                )

                review_flags[first_id].update(
                    flags
                )

                review_flags[second_id].update(
                    flags
                )

                for record in (first, second):

                    current_status = record[
                        "duplicate_status"
                    ]

                    if (

                        DUPLICATE_STATUS_PRIORITY[
                            status
                        ]

                        >

                        DUPLICATE_STATUS_PRIORITY[
                            current_status
                        ]
                    ):

                        record[
                            "duplicate_status"
                        ] = status

    for record in records:

        hospital_id = record[
            "hospital_id"
        ]

        record["duplicate_candidate_ids"] = (

            "|".join(

                sorted(
                    candidates[hospital_id]
                )
            )
        )

        record["duplicate_review_flags"] = (

            "|".join(

                sorted(
                    review_flags[hospital_id]
                )
            )
        )

    return records


# ==========================================
# 24. VALIDATE DUPLICATE RELATIONSHIPS
# ==========================================

def validate_duplicate_relationships(matched):

    lookup = {

        record["hospital_id"]: record

        for record in matched
    }

    for record in matched:

        hospital_id = record[
            "hospital_id"
        ]

        status = record[
            "duplicate_status"
        ]

        candidate_ids = {

            candidate

            for candidate in record[
                "duplicate_candidate_ids"
            ].split("|")

            if candidate
        }

        if status not in DUPLICATE_STATUS_PRIORITY:

            raise ValueError(
                f"Invalid duplicate status: "
                f"{hospital_id}"
            )

        if hospital_id in candidate_ids:

            raise ValueError(
                f"Duplicate self-reference: "
                f"{hospital_id}"
            )

        if not candidate_ids.issubset(
            lookup.keys()
        ):

            raise ValueError(
                f"Invalid duplicate candidate: "
                f"{hospital_id}"
            )

        if (

            status == "NO_DUPLICATE_DETECTED"

            and candidate_ids
        ):

            raise ValueError(
                f"Unexpected duplicate candidates: "
                f"{hospital_id}"
            )

        if (

            status != "NO_DUPLICATE_DETECTED"

            and not candidate_ids
        ):

            raise ValueError(
                f"Missing duplicate candidates: "
                f"{hospital_id}"
            )

        for candidate_id in candidate_ids:

            candidate = lookup[
                candidate_id
            ]

            reverse_candidates = {

                item

                for item in candidate[
                    "duplicate_candidate_ids"
                ].split("|")

                if item
            }

            if hospital_id not in reverse_candidates:

                raise ValueError(
                    "Duplicate relationship is "
                    "not bidirectional"
                )

    return True


# ==========================================
# 25. VALIDATE MATCHING RESULTS
# ==========================================

def validate_matching_results(

    raw_records,

    portal_records,

    matched,

    unmatched,

    unmatched_portal
):

    # Raw record conservation.

    if (

        len(matched) + len(unmatched)

        != len(raw_records)
    ):

        raise ValueError(
            "Raw hospital record accounting failed"
        )

    # Portal record conservation.

    if (

        len(matched) + len(unmatched_portal)

        != len(portal_records)
    ):

        raise ValueError(
            "Portal record accounting failed"
        )

    raw_ids = {

        record["hospital_id"]

        for record in raw_records
    }

    matched_ids = [

        record["hospital_id"]

        for record in matched
    ]

    unmatched_ids = [

        record["hospital_id"]

        for record in unmatched
    ]

    if len(matched_ids) != len(
        set(matched_ids)
    ):

        raise ValueError(
            "Duplicate matched hospital IDs"
        )

    if len(unmatched_ids) != len(
        set(unmatched_ids)
    ):

        raise ValueError(
            "Duplicate unmatched hospital IDs"
        )

    if set(matched_ids) & set(unmatched_ids):

        raise ValueError(
            "Hospital exists in both matched "
            "and unmatched datasets"
        )

    if set(matched_ids + unmatched_ids) != raw_ids:

        raise ValueError(
            "Original hospital IDs not preserved"
        )

    # Verify original raw fields.

    raw_lookup = {

        record["hospital_id"]: record

        for record in raw_records
    }

    for record in matched + unmatched:

        original = raw_lookup[
            record["hospital_id"]
        ]

        for column, value in original.items():

            if record.get(column) != value:

                raise ValueError(
                    f"Original raw field modified: "
                    f"{record['hospital_id']} "
                    f"{column}"
                )

    # Validate portal row relationships.

    matched_portal_rows = [

        record["portal_row"]

        for record in matched
    ]

    unmatched_portal_rows = [

        record["portal_row"]

        for record in unmatched_portal
    ]

    if len(matched_portal_rows) != len(
        set(matched_portal_rows)
    ):

        raise ValueError(
            "Portal record matched multiple times"
        )

    if len(unmatched_portal_rows) != len(
        set(unmatched_portal_rows)
    ):

        raise ValueError(
            "Duplicate unmatched portal records"
        )

    if set(matched_portal_rows) & set(
        unmatched_portal_rows
    ):

        raise ValueError(
            "Portal record exists in both outputs"
        )

    original_portal_rows = {

        record["portal_row"]

        for record in portal_records
    }

    final_portal_rows = set(

        matched_portal_rows

        + unmatched_portal_rows
    )

    if final_portal_rows != original_portal_rows:

        raise ValueError(
            "Original portal rows not preserved"
        )

    validate_duplicate_relationships(
        matched
    )

    return True


# ==========================================
# 26. SAVE CSV FILES
# ==========================================

def save_csv(
    path,
    records,
    fieldnames
):

    path.parent.mkdir(
        parents=True,
        exist_ok=True
    )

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

            fieldnames=fieldnames,

            extrasaction="raise"
        )

        writer.writeheader()

        writer.writerows(records)

    temporary_path.replace(path)


# ==========================================
# 27. SAVE JSON REPORT
# ==========================================

def save_json(path, report):

    path.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    temporary_path = path.with_name(
        path.name + ".tmp"
    )

    with temporary_path.open(

        "w",

        encoding="utf-8"
    ) as file:

        json.dump(

            report,

            file,

            indent=4,

            ensure_ascii=False
        )

    temporary_path.replace(path)


# ==========================================
# 28. GENERATE MATCHING REPORT
# ==========================================

def generate_matching_report(

    district,

    config,

    raw_records,

    portal_records,

    matched,

    unmatched,

    unmatched_portal,

    location_review,

    duplicate_review
):

    duplicate_status_counts = Counter(

        record["duplicate_status"]

        for record in matched
    )

    duplicate_pairs = set()

    for record in duplicate_review:

        hospital_id = record[
            "hospital_id"
        ]

        candidate_ids = [

            candidate

            for candidate in record[
                "duplicate_candidate_ids"
            ].split("|")

            if candidate
        ]

        for candidate_id in candidate_ids:

            pair = tuple(

                sorted([

                    hospital_id,

                    candidate_id
                ])
            )

            duplicate_pairs.add(pair)

    location_flag_counts = Counter()

    for record in matched:

        for flag in record[
            "location_flags"
        ].split("|"):

            if flag:

                location_flag_counts[
                    flag
                ] += 1

    report = {

        "matching_version":
            MATCHING_VERSION,

        "district":
            district,

        "raw_input_file":
            str(config["raw_path"]),

        "portal_export_file":
            str(config["export_path"]),

        "snapshot_status":
            config["snapshot_status"],

        "raw_hospitals":
            len(raw_records),

        "portal_hospitals":
            len(portal_records),

        "matched_hospitals":
            len(matched),

        "unmatched_raw_hospitals":
            len(unmatched),

        "unmatched_portal_hospitals":
            len(unmatched_portal),

        "location_review_required":
            len(location_review),

        "missing_contact_records":
            sum(

                bool(record["contact_flags"])

                for record in matched
            ),

        "matching_percentage":
            round(

                len(matched)

                / len(raw_records)

                * 100,

                2
            ),

        "matching_methods":
            dict(

                Counter(

                    record["matching_method"]

                    for record in matched
                )
            ),

        "duplicate_review_records":
            len(duplicate_review),

        "duplicate_candidate_pairs":
            len(duplicate_pairs),

        "strong_duplicate_candidate_records":
            duplicate_status_counts[
                "STRONG_DUPLICATE_CANDIDATE"
            ],

        "possible_duplicate_records":
            duplicate_status_counts[
                "POSSIBLE_DUPLICATE"
            ],

        "repeated_name_review_records":
            duplicate_status_counts[
                "REPEATED_NAME_REVIEW"
            ],

        "no_duplicate_detected_records":
            duplicate_status_counts[
                "NO_DUPLICATE_DETECTED"
            ],

        "duplicate_status_counts":
            dict(duplicate_status_counts),

        "location_flag_counts":
            dict(location_flag_counts),

        "duplicate_candidate_details": [

            {

                "hospital_id":
                    record["hospital_id"],

                "hospital_name":
                    record["hospital_name"],

                "duplicate_status":
                    record["duplicate_status"],

                "candidate_ids":
                    record[
                        "duplicate_candidate_ids"
                    ].split("|"),

                "review_flags":
                    record[
                        "duplicate_review_flags"
                    ].split("|")
            }

            for record in duplicate_review
        ],

        "unmatched_raw_hospital_ids": [

            record["hospital_id"]

            for record in unmatched
        ],

        "automatically_merged_hospitals":
            0,

        "deleted_hospital_records":
            0,

        "validation_status":
            "PASSED"
    }

    return report


# ==========================================
# 29. PROCESS ONE DISTRICT
# ==========================================

def process_district(district, config):

    print("\n" + "=" * 65)

    print(
        f"PROCESSING: {district.upper()}"
    )

    print("=" * 65)

    raw_records = config[
        "raw_records"
    ]

    portal_records = config[
        "portal_records"
    ]

    validate_district_inputs(

        district,

        raw_records,

        portal_records
    )

    # Match hospitals.

    matched, unmatched, unmatched_portal = (

        match_hospitals(

            raw_records,

            portal_records
        )
    )

    # Detect possible duplicates.

    matched = detect_duplicate_hospitals(
        matched
    )

    # Collect location review records.

    location_review = [

        record

        for record in matched

        if record["location_flags"]
    ]

    # Collect duplicate review records.

    duplicate_review = [

        record

        for record in matched

        if record["duplicate_status"]

        != "NO_DUPLICATE_DETECTED"
    ]

    # Validate all relationships.

    validate_matching_results(

        raw_records,

        portal_records,

        matched,

        unmatched,

        unmatched_portal
    )

    raw_columns = list(
        raw_records[0].keys()
    )

    overlapping_columns = (

        set(raw_columns)

        & set(MATCHED_EXTRA_COLUMNS)
    )

    if overlapping_columns:

        raise ValueError(
            f"Raw and matched column conflict: "
            f"{sorted(overlapping_columns)}"
        )

    matched_columns = (

        raw_columns

        + MATCHED_EXTRA_COLUMNS
    )

    report = generate_matching_report(

        district,

        config,

        raw_records,

        portal_records,

        matched,

        unmatched,

        unmatched_portal,

        location_review,

        duplicate_review
    )

    return {

        "district":
            district,

        "raw_records":
            raw_records,

        "portal_records":
            portal_records,

        "matched":
            matched,

        "unmatched":
            unmatched,

        "unmatched_portal":
            unmatched_portal,

        "location_review":
            location_review,

        "duplicate_review":
            duplicate_review,

        "raw_columns":
            raw_columns,

        "matched_columns":
            matched_columns,

        "report":
            report
    }


# ==========================================
# 30. VALIDATE GLOBAL RESULTS
# ==========================================

def validate_global_results(batches):

    original_ids = set()

    matched_ids = set()

    unmatched_ids = set()

    total_raw = 0

    total_portal = 0

    total_matched = 0

    total_unmatched_raw = 0

    total_unmatched_portal = 0

    for district, batch in batches.items():

        district_raw_ids = {

            record["hospital_id"]

            for record in batch["raw_records"]
        }

        district_matched_ids = {

            record["hospital_id"]

            for record in batch["matched"]
        }

        district_unmatched_ids = {

            record["hospital_id"]

            for record in batch["unmatched"]
        }

        if original_ids & district_raw_ids:

            raise ValueError(
                "Raw hospital IDs repeated "
                "across districts"
            )

        if matched_ids & district_matched_ids:

            raise ValueError(
                "Matched hospital IDs repeated "
                "across districts"
            )

        if unmatched_ids & district_unmatched_ids:

            raise ValueError(
                "Unmatched hospital IDs repeated "
                "across districts"
            )

        original_ids.update(
            district_raw_ids
        )

        matched_ids.update(
            district_matched_ids
        )

        unmatched_ids.update(
            district_unmatched_ids
        )

        total_raw += len(
            batch["raw_records"]
        )

        total_portal += len(
            batch["portal_records"]
        )

        total_matched += len(
            batch["matched"]
        )

        total_unmatched_raw += len(
            batch["unmatched"]
        )

        total_unmatched_portal += len(
            batch["unmatched_portal"]
        )

    if matched_ids & unmatched_ids:

        raise ValueError(
            "Hospital accepted in one district "
            "and unmatched in another"
        )

    if matched_ids | unmatched_ids != original_ids:

        raise ValueError(
            "Global hospital ID preservation failed"
        )

    if total_matched + total_unmatched_raw != total_raw:

        raise ValueError(
            "Global raw hospital accounting failed"
        )

    if total_matched + total_unmatched_portal != total_portal:

        raise ValueError(
            "Global portal accounting failed"
        )

    return True


# ==========================================
# 31. GENERATE GLOBAL SUMMARY
# ==========================================

def generate_global_summary(batches):

    fields = [

        "raw_hospitals",

        "portal_hospitals",

        "matched_hospitals",

        "unmatched_raw_hospitals",

        "unmatched_portal_hospitals",

        "location_review_required",

        "missing_contact_records",

        "duplicate_review_records",

        "duplicate_candidate_pairs",

        "strong_duplicate_candidate_records",

        "possible_duplicate_records",

        "repeated_name_review_records",

        "no_duplicate_detected_records",

        "automatically_merged_hospitals",

        "deleted_hospital_records"
    ]

    summary = {

        "matching_version":
            MATCHING_VERSION,

        "districts_processed":
            len(batches)
    }

    for field in fields:

        summary[field] = sum(

            batch["report"][field]

            for batch in batches.values()
        )

    duplicate_status_total = (

        summary[
            "strong_duplicate_candidate_records"
        ]

        + summary[
            "possible_duplicate_records"
        ]

        + summary[
            "repeated_name_review_records"
        ]
    )

    if duplicate_status_total != summary[
        "duplicate_review_records"
    ]:

        raise ValueError(
            "Duplicate status accounting failed"
        )

    if (

        summary["duplicate_review_records"]

        + summary["no_duplicate_detected_records"]

        != summary["matched_hospitals"]
    ):

        raise ValueError(
            "Duplicate review accounting failed"
        )

    if summary["automatically_merged_hospitals"]:

        raise ValueError(
            "Unexpected hospital merge"
        )

    if summary["deleted_hospital_records"]:

        raise ValueError(
            "Unexpected hospital deletion"
        )

    summary["matching_percentage"] = round(

        summary["matched_hospitals"]

        / summary["raw_hospitals"]

        * 100,

        2
    )

    summary["district_hospital_counts"] = {

        district: len(batch["matched"])

        for district, batch in batches.items()
    }

    summary["partial_snapshot_districts"] = [

        district

        for district, batch in batches.items()

        if batch["report"]["snapshot_status"]

        == "PARTIAL_FILE"
    ]

    summary["district_reference"] = dict(

        sorted(
            DISTRICT_REFERENCE.items()
        )
    )

    summary["validation_status"] = "PASSED"

    return summary


# ==========================================
# 32. SAVE DISTRICT OUTPUTS
# ==========================================

def save_district_outputs(batch):

    district = batch[
        "district"
    ]

    output_dir = (
        MATCHED_DIR / district
    )

    output_dir.mkdir(

        parents=True,

        exist_ok=True
    )

    save_csv(

        output_dir / "matched_hospitals.csv",

        batch["matched"],

        batch["matched_columns"]
    )

    save_csv(

        output_dir / "unmatched_hospitals.csv",

        batch["unmatched"],

        batch["raw_columns"] + [

            "candidate_count",

            "candidate_portal_rows",

            "matching_status"
        ]
    )

    save_csv(

        output_dir / "unmatched_portal_hospitals.csv",

        batch["unmatched_portal"],

        EXPORT_COLUMNS + [
            "portal_row"
        ]
    )

    save_csv(

        output_dir / "location_review.csv",

        batch["location_review"],

        batch["matched_columns"]
    )

    save_json(

        output_dir / "matching_report.json",

        batch["report"]
    )


# ==========================================
# 33. DISPLAY DISTRICT REPORT
# ==========================================

def display_district_report(batch):

    district = batch[
        "district"
    ]

    report = batch[
        "report"
    ]

    print("\n" + "=" * 65)

    print(
        f"{district.upper()} MATCHING REPORT"
    )

    print("=" * 65)

    for key, value in report.items():

        if key == "duplicate_candidate_details":

            continue

        print(
            f"{key}: {value}"
        )

    print("\nUnmatched raw hospitals:")

    if batch["unmatched"]:

        for record in batch["unmatched"]:

            print(

                record["hospital_id"],

                "-",

                record["hospital_name"],

                "-",

                record["matching_status"]
            )

    else:

        print("None")

    print("\nUnmatched portal hospital names:")

    if batch["unmatched_portal"]:

        for record in batch["unmatched_portal"]:

            print(

                "-",

                record["hospital_name"]
            )

    else:

        print("None")

    print("\nDuplicate hospital review:")

    if batch["duplicate_review"]:

        for record in batch["duplicate_review"]:

            print(

                "\nHospital ID:",

                record["hospital_id"]
            )

            print(

                "Hospital Name:",

                record["hospital_name"]
            )

            print(

                "Duplicate Status:",

                record["duplicate_status"]
            )

            print(

                "Candidate IDs:",

                record["duplicate_candidate_ids"]
            )

            print(

                "Review Flags:",

                record["duplicate_review_flags"]
            )

    else:

        print(
            "No duplicate candidates detected."
        )

    print("\nValidation: PASSED")

    print(

        "Output folder:",

        MATCHED_DIR / district
    )


# ==========================================
# 34. MAIN EXECUTION
# ==========================================

def main():

    print("=" * 65)

    print(
        "CUROPLUS HOSPITAL MATCHING VERSION 4"
    )

    print("=" * 65)

    print("Raw directory:", RAW_DIR)

    print("Portal exports:", EXPORT_DIR)

    print("Output directory:", MATCHED_DIR)

    print("Dynamic district discovery: ENABLED")

    print("Dynamic hospital counts: ENABLED")

    print("Dynamic raw file selection: ENABLED")

    print("Dynamic portal export selection: ENABLED")

    print("Hardcoded hospital IDs: DISABLED")

    print("Duplicate detection: ENABLED")

    print("Automatic hospital merging: DISABLED")

    print("Automatic hospital deletion: DISABLED")

    # Discover and load all district inputs.

    print("\nDiscovering district inputs...")

    configurations = discover_districts()

    print(

        "\nDistricts discovered:",

        len(configurations)
    )

    print(

        "District reference:",

        DISTRICT_REFERENCE
    )

    batches = {}

    # Process all districts before writing outputs.

    for district, config in configurations.items():

        batches[district] = process_district(

            district,

            config
        )

    # Validate all district relationships.

    validate_global_results(
        batches
    )

    # Generate and validate global statistics.

    summary = generate_global_summary(
        batches
    )

    print("\nAll district matching validations: PASSED")

    print("Global hospital ID validation: PASSED")

    print("Portal record preservation: PASSED")

    print("Duplicate relationship validation: PASSED")

    # Protect existing output districts from
    # silently becoming stale.

    if MATCHED_DIR.is_dir():

        stale_districts = [

            folder.name

            for folder in MATCHED_DIR.iterdir()

            if folder.is_dir()

            and (
                folder / "matched_hospitals.csv"
            ).is_file()

            and folder.name not in batches
        ]

        if stale_districts:

            raise ValueError(
                "Existing output districts missing "
                "from current input: "
                f"{stale_districts}. "
                "Review the input folders."
            )

    # Save existing output files.

    for district, batch in batches.items():

        save_district_outputs(
            batch
        )

        display_district_report(
            batch
        )

    # Display overall summary.

    print("\n" + "=" * 65)

    print(
        "CUROPLUS HOSPITAL MATCHING V4 SUMMARY"
    )

    print("=" * 65)

    print(

        json.dumps(

            summary,

            indent=4,

            ensure_ascii=False
        )
    )

    print("\nRaw hospital accounting: PASSED")

    print("Portal hospital accounting: PASSED")

    print("Hospital ID preservation: PASSED")

    print("Duplicate status accounting: PASSED")

    print("Duplicate relationship validation: PASSED")

    if summary["partial_snapshot_districts"]:

        print(
            "\nWARNING: Partial snapshots were used."
        )

        print(

            "Affected districts:",

            summary["partial_snapshot_districts"]
        )

        print(
            "Do not interpret missing records "
            "as confirmed hospital removals."
        )

    print("\nHospital matching V4 completed successfully.")

    print("Original raw files remain unchanged.")

    print("No hospitals were automatically merged.")

    print("No hospital IDs were deleted.")

    print("Existing output folders updated.")

    print("Output directory:", MATCHED_DIR)


if __name__ == "__main__":

    main()
