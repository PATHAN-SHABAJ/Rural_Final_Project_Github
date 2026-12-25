
import csv
import json
import re
import sys
import time
import subprocess

from pathlib import Path
from datetime import datetime
from collections import Counter
from typing import Mapping, NotRequired, TypedDict


# =========================================================
# 1. CONFIGURATION
# =========================================================

PIPELINE_VERSION = "V3"

BASE_DIR = Path(__file__).resolve().parents[2]

DATA_DIR = BASE_DIR / "data"
RAW_DIR = DATA_DIR / "raw"
EXPORT_DIR = DATA_DIR / "portal_exports"
MATCHED_DIR = DATA_DIR / "matched_v2"
LOCATION_DIR = DATA_DIR / "location_cleaned_v2"

CLEANED_DIR = DATA_DIR / "cleaned"

HOSPITAL_DIR = CLEANED_DIR / "hospital"
DOCTOR_DIR = CLEANED_DIR / "doctor"
SPECIALIZATION_DIR = CLEANED_DIR / "specialization"

MANUAL_FILE = (
    DATA_DIR / "manual" / "hospital_location_updates.csv"
)

REPORT_FILE = CLEANED_DIR / "preprocessing_report.json"

MODULE_PREFIX = "backend.preprocessing."

MODULE_VERSIONS = {
    "hospital_matching": "V4",
    "location_cleaning": "V3",
    "hospital_cleaning": "V3",
    "doctor_cleaning": "V4",
    "specialization_cleaning": "V3"
}

class PipelineStep(TypedDict):
    name: str
    module: str
    output: Path
    district_files: list[str]
    report: str
    version_key: str
    root_files: list[str]


class DistrictConfig(TypedDict):
    hospital_file: Path
    doctor_file: Path
    portal_file: Path
    snapshot_status: str
    raw_hospital_ids: NotRequired[set[str]]
    raw_hospital_count: NotRequired[int]
    raw_doctor_count: NotRequired[int]


class PipelineReport(TypedDict):
    project: str
    pipeline: str
    pipeline_version: str
    status: str
    started_at: str
    module_versions: dict[str, str]
    dynamic_district_discovery: bool
    dynamic_record_counts: bool
    dynamic_excluded_hospital_ids: bool
    total_steps: int
    completed_steps: int
    districts_processed: list[str]
    district_inputs: dict[str, dict[str, str | int]]
    steps: list[Mapping[str, object]]
    final_validation: Mapping[str, object] | None
    total_districts: NotRequired[int]
    error: NotRequired[str]
    finished_at: NotRequired[str]
    total_execution_seconds: NotRequired[float]
    total_execution_minutes: NotRequired[float]


PIPELINE_STEPS: list[PipelineStep] = [
    {
        "name": "Hospital Matching",
        "module": "hospital_matching",
        "output": MATCHED_DIR,
        "district_files": [
            "matched_hospitals.csv",
            "unmatched_hospitals.csv",
            "unmatched_portal_hospitals.csv",
            "location_review.csv",
            "matching_report.json"
        ],
        "report": "matching_report.json",
        "version_key": "matching_version",
        "root_files": []
    },
    {
        "name": "Location Cleaning",
        "module": "location_cleaning",
        "output": LOCATION_DIR,
        "district_files": [
            "location_cleaned_hospitals.csv",
            "location_report.json"
        ],
        "report": "location_report.json",
        "version_key": "location_cleaning_version",
        "root_files": [
            "location_summary.json"
        ]
    },
    {
        "name": "Hospital Cleaning",
        "module": "hospital_cleaning",
        "output": HOSPITAL_DIR,
        "district_files": [
            "cleaned_hospitals.csv",
            "hospital_cleaning_report.json"
        ],
        "report": "hospital_cleaning_report.json",
        "version_key": "hospital_cleaning_version",
        "root_files": [
            "hospital_cleaning_summary.json"
        ]
    },
    {
        "name": "Doctor Cleaning",
        "module": "doctor_cleaning",
        "output": DOCTOR_DIR,
        "district_files": [
            "cleaned_doctors.csv",
            "missing_doctor_names.csv",
            "doctor_cleaning_report.json"
        ],
        "report": "doctor_cleaning_report.json",
        "version_key": "cleaning_version",
        "root_files": [
            "doctor_cleaning_summary.json"
        ]
    },
    {
        "name": "Specialization Cleaning",
        "module": "specialization_cleaning",
        "output": SPECIALIZATION_DIR,
        "district_files": [
            "hospital_specializations.csv",
            "doctor_specializations.csv",
            "specialization_cleaning_report.json"
        ],
        "report": "specialization_cleaning_report.json",
        "version_key": "cleaning_version",
        "root_files": [
            "specializations.csv",
            "specialization_summary.json"
        ]
    }
]

MULTIPLE_SPECIALIZATION_FLAG = (
    "MULTIPLE_SPECIALIZATIONS_REVIEW"
)

HIGH_SPECIALIZATION_FLAG = (
    "HIGH_SPECIALIZATION_COUNT_REVIEW"
)

MULTIPLE_SPECIALIZATION_THRESHOLD = 5
HIGH_SPECIALIZATION_THRESHOLD = 10


# =========================================================
# 2. GENERAL FUNCTIONS
# =========================================================

def current_time():
    return datetime.now().astimezone().isoformat()


def elapsed_seconds(start_time):
    return round(time.perf_counter() - start_time, 2)


def print_heading(title):
    print("\n" + "=" * 65)
    print(title)
    print("=" * 65)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def clean_text(value):
    return " ".join(str(value or "").split())


def doctor_name_key(value):
    return clean_text(value).casefold()


def parse_flags(value):
    return {
        item.strip()
        for item in str(value or "").split("|")
        if item.strip()
    }


def validate_count(actual, expected, label):
    require(
        actual == expected,
        f"{label}: Actual={actual}, Expected={expected}"
    )


def validate_set(actual, expected, label):
    if actual != expected:
        missing = expected - actual
        unexpected = actual - expected

        raise ValueError(
            f"{label}: "
            f"Missing={len(missing)}, "
            f"Unexpected={len(unexpected)}. "
            f"Missing examples={sorted(missing)[:5]}, "
            f"Unexpected examples={sorted(unexpected)[:5]}"
        )


# =========================================================
# 3. FILE FUNCTIONS
# =========================================================

def read_csv(path, required_columns=None):

    if not path.is_file():
        raise FileNotFoundError(
            f"Missing CSV file: {path}"
        )

    required_columns = set(required_columns or [])

    with path.open(
        encoding="utf-8-sig",
        newline=""
    ) as file:

        reader = csv.DictReader(file)

        headers = reader.fieldnames or []

        require(
            bool(headers),
            f"Missing CSV header: {path}"
        )

        require(
            len(headers) == len(set(headers)),
            f"Duplicate CSV columns: {path}"
        )

        missing_columns = (
            required_columns - set(headers)
        )

        require(
            not missing_columns,
            f"Missing columns in {path}: "
            f"{sorted(missing_columns)}"
        )

        records = []

        for row_number, row in enumerate(
            reader,
            start=2
        ):

            require(
                None not in row
                and all(
                    value is not None
                    for value in row.values()
                ),
                f"Invalid CSV row: {path}, "
                f"row {row_number}"
            )

            records.append(row)

    return records


def read_json(path):

    if not path.is_file():
        raise FileNotFoundError(
            f"Missing JSON file: {path}"
        )

    with path.open(
        encoding="utf-8-sig"
    ) as file:

        result = json.load(file)

    require(
        isinstance(result, dict),
        f"Invalid JSON report: {path}"
    )

    return result


def save_report(report):

    REPORT_FILE.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    temporary_file = REPORT_FILE.with_suffix(".tmp")

    temporary_file.write_text(
        json.dumps(
            report,
            indent=4,
            ensure_ascii=False
        ),
        encoding="utf-8"
    )

    temporary_file.replace(REPORT_FILE)


def file_signature(path):

    if not path.is_file():
        return None

    stat = path.stat()

    return (
        stat.st_mtime_ns,
        stat.st_size
    )


def require_input_file(path):

    if not path.is_file():
        raise FileNotFoundError(
            f"Required input missing: {path}"
        )

    require(
        path.stat().st_size > 0,
        f"Empty input file: {path}"
    )


# =========================================================
# 4. DYNAMIC DISTRICT DISCOVERY
# =========================================================

def discover_districts():

    print_heading("DISCOVERING DISTRICT INPUTS")

    require(
        RAW_DIR.is_dir(),
        f"Raw directory missing: {RAW_DIR}"
    )

    require(
        EXPORT_DIR.is_dir(),
        f"Portal export directory missing: {EXPORT_DIR}"
    )

    configurations: dict[str, DistrictConfig] = {}

    for folder in sorted(RAW_DIR.iterdir()):

        if not folder.is_dir():
            continue

        complete_hospitals = (
            folder / "raw_hospitals.csv"
        )

        partial_hospitals = (
            folder / "partial_raw_hospitals.csv"
        )

        if not (
            complete_hospitals.is_file()
            or partial_hospitals.is_file()
        ):
            continue

        district = folder.name

        if complete_hospitals.is_file():

            hospital_file = complete_hospitals

            doctor_file = (
                folder / "raw_doctors.csv"
            )

            snapshot_status = "COMPLETE_FILE"

        else:

            hospital_file = partial_hospitals

            doctor_file = (
                folder / "partial_raw_doctors.csv"
            )

            snapshot_status = "PARTIAL_FILE"

        portal_candidates = [
            path
            for path in EXPORT_DIR.iterdir()
            if path.is_file()
            and path.stem.casefold()
            == district.casefold()
            and path.suffix.lower()
            in {".csv", ".xlsx"}
        ]

        require(
            len(portal_candidates) == 1,
            f"{district}: Expected exactly one "
            f"portal export. Found "
            f"{len(portal_candidates)}"
        )

        portal_file = portal_candidates[0]

        for path in [
            hospital_file,
            doctor_file,
            portal_file
        ]:
            require_input_file(path)

        configurations[district] = {
            "hospital_file": hospital_file,
            "doctor_file": doctor_file,
            "portal_file": portal_file,
            "snapshot_status": snapshot_status
        }

        print(f"\nDistrict: {district}")
        print("Hospital file:", hospital_file.name)
        print("Doctor file:", doctor_file.name)
        print("Portal file:", portal_file.name)
        print("Snapshot:", snapshot_status)

        if (
            complete_hospitals.is_file()
            and partial_hospitals.is_file()
        ):
            print(
                "WARNING: Complete and partial "
                "files coexist. Complete file selected."
            )

        if snapshot_status == "PARTIAL_FILE":
            print(
                "WARNING: Partial source data selected."
            )

    require(
        bool(configurations),
        "No valid district inputs discovered."
    )

    require_input_file(MANUAL_FILE)

    district_keys = [
        district.casefold()
        for district in configurations
    ]

    require(
        len(district_keys) == len(set(district_keys)),
        "Duplicate district folder names."
    )

    print("\nDistricts discovered:", len(configurations))
    print("Districts:", list(configurations))
    print("Manual location file: FOUND")

    return configurations


# =========================================================
# 5. VALIDATE RAW INPUTS
# =========================================================

def get_hospital_ids(rows, context):

    hospital_ids = set()

    for row in rows:

        hospital_id = row["hospital_id"].strip()

        require(
            bool(re.fullmatch(r"EHS\d+", hospital_id)),
            f"{context}: Invalid hospital ID "
            f"{hospital_id}"
        )

        require(
            hospital_id not in hospital_ids,
            f"{context}: Duplicate hospital ID "
            f"{hospital_id}"
        )

        hospital_ids.add(hospital_id)

    return hospital_ids


def validate_raw_inputs(configurations):

    print_heading("VALIDATING RAW INPUTS")

    all_hospital_ids = set()

    for district, config in configurations.items():

        hospital_rows = read_csv(
            config["hospital_file"],
            {
                "hospital_id",
                "hospital_name",
                "district"
            }
        )

        doctor_rows = read_csv(
            config["doctor_file"],
            {
                "hospital_id",
                "doctor_name",
                "specialization"
            }
        )

        hospital_ids = get_hospital_ids(
            hospital_rows,
            district
        )

        require(
            bool(hospital_ids),
            f"{district}: No raw hospitals."
        )

        require(
            not (all_hospital_ids & hospital_ids),
            f"{district}: Hospital IDs overlap "
            "with another district."
        )

        for row in hospital_rows:

            require(
                bool(clean_text(row["hospital_name"])),
                f"{district}: Empty hospital name."
            )

        invalid_doctor_ids = {
            row["hospital_id"].strip()
            for row in doctor_rows
            if row["hospital_id"].strip()
            not in hospital_ids
        }

        require(
            not invalid_doctor_ids,
            f"{district}: Invalid raw doctor hospital IDs: "
            f"{sorted(invalid_doctor_ids)}"
        )

        all_hospital_ids.update(hospital_ids)

        config["raw_hospital_ids"] = hospital_ids
        config["raw_hospital_count"] = len(hospital_rows)
        config["raw_doctor_count"] = len(doctor_rows)

        print(
            f"[PASSED] {district.upper()}: "
            f"{len(hospital_rows)} hospitals, "
            f"{len(doctor_rows)} doctor-source rows"
        )


# =========================================================
# 6. VALIDATE PYTHON MODULES
# =========================================================

def validate_modules():

    print_heading("CHECKING PYTHON MODULES")

    for step in PIPELINE_STEPS:

        module_path = (
            BASE_DIR
            / "backend"
            / "preprocessing"
            / (step["module"] + ".py")
        )

        require_input_file(module_path)

        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "py_compile",
                str(module_path)
            ],
            cwd=str(BASE_DIR),
            capture_output=True,
            text=True
        )

        if result.returncode != 0:

            raise RuntimeError(
                f"Syntax error: {module_path}\n"
                f"{result.stderr}"
            )

        print("[PASSED]", step["module"] + ".py")


# =========================================================
# 7. CHECK STALE DISTRICT OUTPUTS
# =========================================================

def validate_output_districts(districts):

    expected = set(districts)

    for step in PIPELINE_STEPS:

        folder = step["output"]

        if not folder.is_dir():
            continue

        existing = {
            path.name
            for path in folder.iterdir()
            if path.is_dir()
            and any(
                (path / filename).is_file()
                for filename in step["district_files"]
            )
        }

        stale = existing - expected

        require(
            not stale,
            f"Stale district outputs in {folder}: "
            f"{sorted(stale)}. "
            "Review these folders before continuing."
        )


# =========================================================
# 8. EXPECTED OUTPUT FILES
# =========================================================

def expected_output_files(step, districts):

    files = []

    for district in districts:

        for filename in step["district_files"]:

            files.append(
                step["output"] / district / filename
            )

    for filename in step["root_files"]:

        files.append(
            step["output"] / filename
        )

    return files


# =========================================================
# 9. VALIDATE MODULE REPORT
# =========================================================

def validate_module_report(report, step, context):

    expected_version = MODULE_VERSIONS[step["module"]]

    actual_version = report.get(step["version_key"])

    if actual_version is None:
        actual_version = report.get("cleaning_version")

    validation_status = report.get("validation_status")

    if actual_version is not None:
        require(
            actual_version == expected_version,
            f"{context}: Expected version {expected_version}, found {actual_version}"
        )

    if validation_status is not None:
        require(
            validation_status == "PASSED",
            f"{context}: Validation did not pass."
        )

    strict_validation = (
        context.endswith(".json")
        or step["module"] == "hospital_matching"
    )

    if strict_validation:
        require(
            actual_version == expected_version,
            f"{context}: Missing or incorrect module version."
        )

        require(
            validation_status == "PASSED",
            f"{context}: Missing or unsuccessful validation status."
        )


# =========================================================
# 10. EXECUTE INDIVIDUAL MODULE
# =========================================================

def run_module(step, step_number, districts):

    version = MODULE_VERSIONS[step["module"]]

    print_heading(
        f"STEP {step_number}: "
        f"{step['name'].upper()} {version}"
    )

    start_time = time.perf_counter()

    expected_files = expected_output_files(
        step,
        districts
    )

    previous_signatures = {
        path: file_signature(path)
        for path in expected_files
    }

    result = {
        "step": step_number,
        "name": step["name"],
        "module": MODULE_PREFIX + step["module"],
        "version": version,
        "started_at": current_time(),
        "status": "RUNNING"
    }

    try:

        process = subprocess.run(
            [
                sys.executable,
                "-m",
                MODULE_PREFIX + step["module"]
            ],
            cwd=str(BASE_DIR),
            check=False
        )

        result["return_code"] = process.returncode

        if process.returncode != 0:

            raise RuntimeError(
                f"{step['name']} failed with "
                f"exit code {process.returncode}"
            )

        for path in expected_files:

            signature = file_signature(path)

            if signature is None:
                raise ValueError(
                    f"Expected output missing: {path}"
                )

            require(
                signature[1] > 0,
                f"Empty output file: {path}"
            )

            require(
                signature != previous_signatures[path],
                f"Output was not refreshed: {path}"
            )

        for district in districts:

            report_path = (
                step["output"]
                / district
                / step["report"]
            )

            module_report = read_json(report_path)

            validate_module_report(
                module_report,
                step,
                f"{step['name']} / {district}"
            )

        for filename in step["root_files"]:

            if filename.endswith(".json"):

                summary = read_json(
                    step["output"] / filename
                )

                validate_module_report(
                    summary,
                    step,
                    filename
                )

                if "districts_processed" in summary:

                    processed = summary["districts_processed"]

                    if isinstance(processed, int):

                        validate_count(
                            processed,
                            len(districts),
                            f"{filename}: District count"
                        )

                    elif isinstance(processed, list):

                        validate_set(
                            set(processed),
                            set(districts),
                            f"{filename}: Districts"
                        )

                    else:

                        raise ValueError(
                            f"{filename}: Invalid district metadata."
                        )

        validate_output_districts(districts)

        result["status"] = "SUCCESS"

        result["validated_output_files"] = len(
            expected_files
        )

        result["output_directory"] = str(
            step["output"].relative_to(BASE_DIR)
        )

    except KeyboardInterrupt:

        result["status"] = "INTERRUPTED"
        result["error"] = "Execution stopped by user."

    except Exception as error:

        result["status"] = "FAILED"
        result["error"] = str(error)

    result["finished_at"] = current_time()

    result["execution_seconds"] = elapsed_seconds(
        start_time
    )

    print(
        f"\n{step['name']}: "
        f"{result['status']}"
    )

    print(
        "Execution time:",
        result["execution_seconds"],
        "seconds"
    )

    return result


# =========================================================
# 11. VALIDATE HOSPITAL ID CONSERVATION
# =========================================================

def validate_hospital_flow(district, config):

    matched_rows = read_csv(
        MATCHED_DIR
        / district
        / "matched_hospitals.csv",
        {
            "hospital_id",
            "duplicate_status",
            "duplicate_candidate_ids",
            "duplicate_review_flags"
        }
    )

    unmatched_rows = read_csv(
        MATCHED_DIR
        / district
        / "unmatched_hospitals.csv",
        {"hospital_id"}
    )

    location_rows = read_csv(
        LOCATION_DIR
        / district
        / "location_cleaned_hospitals.csv",
        {"hospital_id"}
    )

    hospital_rows = read_csv(
        HOSPITAL_DIR
        / district
        / "cleaned_hospitals.csv",
        {
            "hospital_id",
            "hospital_name",
            "district",
            "city",
            "full_address",
            "duplicate_status",
            "duplicate_candidate_ids",
            "duplicate_review_flags"
        }
    )

    raw_ids = config["raw_hospital_ids"]

    matched_ids = get_hospital_ids(
        matched_rows,
        f"{district}: Matched"
    )

    unmatched_ids = get_hospital_ids(
        unmatched_rows,
        f"{district}: Unmatched"
    )

    location_ids = get_hospital_ids(
        location_rows,
        f"{district}: Location"
    )

    cleaned_ids = get_hospital_ids(
        hospital_rows,
        f"{district}: Cleaned"
    )

    require(
        bool(matched_ids),
        f"{district}: No matched hospitals."
    )

    require(
        not (matched_ids & unmatched_ids),
        f"{district}: Matched and unmatched IDs overlap."
    )

    validate_set(
        matched_ids | unmatched_ids,
        raw_ids,
        f"{district}: Raw hospital conservation"
    )

    validate_set(
        location_ids,
        matched_ids,
        f"{district}: Location hospital IDs"
    )

    validate_set(
        cleaned_ids,
        matched_ids,
        f"{district}: Cleaned hospital IDs"
    )

    matched_lookup = {
        row["hospital_id"]: row
        for row in matched_rows
    }

    location_lookup = {
        row["hospital_id"]: row
        for row in location_rows
    }

    duplicate_fields = [
        "duplicate_status",
        "duplicate_candidate_ids",
        "duplicate_review_flags"
    ]

    for row in hospital_rows:

        hospital_id = row["hospital_id"]

        require(
            bool(clean_text(row["hospital_name"])),
            f"Missing hospital name: {hospital_id}"
        )

        require(
            row["district"].strip().casefold()
            == district.casefold(),
            f"District mismatch: {hospital_id}"
        )

        for field in duplicate_fields:

            require(
                row[field]
                == matched_lookup[hospital_id][field],
                f"Duplicate information changed: "
                f"{hospital_id}, {field}"
            )

            require(
                row[field]
                == location_lookup[hospital_id][field],
                f"Location duplicate information changed: "
                f"{hospital_id}, {field}"
            )

        candidates = parse_flags(
            row["duplicate_candidate_ids"]
        )

        require(
            hospital_id not in candidates,
            f"Self duplicate reference: {hospital_id}"
        )

        require(
            candidates <= cleaned_ids,
            f"Invalid duplicate candidate: {hospital_id}"
        )

        for candidate_id in candidates:

            reciprocal = parse_flags(
                matched_lookup[candidate_id][
                    "duplicate_candidate_ids"
                ]
            )

            require(
                hospital_id in reciprocal,
                f"Non-reciprocal duplicate reference: "
                f"{hospital_id}, {candidate_id}"
            )

    return hospital_rows, cleaned_ids, unmatched_ids


# =========================================================
# 12. SPLIT GROUPED SPECIALIZATIONS
# =========================================================

def split_specializations(value):

    items = [
        item.strip()
        for item in str(value or "").split(",")
    ]

    require(
        all(items),
        f"Empty specialization item: {value}"
    )

    keys = [
        item.casefold()
        for item in items
    ]

    require(
        len(keys) == len(set(keys)),
        f"Repeated specialization: {value}"
    )

    return items


# =========================================================
# 13. LOAD SPECIALIZATION MASTER
# =========================================================

def load_specialization_master():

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

    master = {}

    for row in rows:

        specialization_id = row[
            "specialization_id"
        ].strip()

        require(
            bool(specialization_id),
            "Empty specialization ID."
        )

        require(
            specialization_id not in master,
            f"Duplicate specialization ID: "
            f"{specialization_id}"
        )

        require(
            bool(clean_text(row["specialization_name"])),
            f"Missing specialization name: "
            f"{specialization_id}"
        )

        master[specialization_id] = row

    require(
        bool(master),
        "Specialization master is empty."
    )

    return master


# =========================================================
# 14. VALIDATE SPECIALIZATION MAPPING
# =========================================================

def get_specialization_id(value, master):

    from backend.preprocessing.specialization_cleaning import (
        clean_specialization
    )

    mapped = clean_specialization(value)

    specialization_id = mapped["specialization_id"]

    require(
        specialization_id in master,
        f"Specialization missing from master: "
        f"{specialization_id}"
    )

    master_row = master[specialization_id]

    for field in [
        "specialization_name",
        "category_type"
    ]:

        require(
            mapped[field] == master_row[field],
            f"Specialization mapping mismatch: "
            f"{specialization_id}, {field}"
        )

    return specialization_id


def validate_master_relationship(row, master):

    specialization_id = row["specialization_id"]

    require(
        specialization_id in master,
        f"Unknown specialization ID: "
        f"{specialization_id}"
    )

    master_row = master[specialization_id]

    for field in [
        "specialization_name",
        "category_type"
    ]:

        require(
            row[field] == master_row[field],
            f"Specialization master mismatch: "
            f"{specialization_id}, {field}"
        )


# =========================================================
# 15. VALIDATE DOCTOR QUALITY FLAGS
# =========================================================

def validate_specialization_count_flags(
    doctor_pair,
    specialization_count,
    flags
):

    expected_multiple = (
        MULTIPLE_SPECIALIZATION_THRESHOLD
        <= specialization_count
        < HIGH_SPECIALIZATION_THRESHOLD
    )

    expected_high = (
        specialization_count
        >= HIGH_SPECIALIZATION_THRESHOLD
    )

    require(
        (
            MULTIPLE_SPECIALIZATION_FLAG in flags
        ) == expected_multiple,
        f"Incorrect multiple-specialization flag: "
        f"{doctor_pair}"
    )

    require(
        (
            HIGH_SPECIALIZATION_FLAG in flags
        ) == expected_high,
        f"Incorrect high-specialization flag: "
        f"{doctor_pair}"
    )


# =========================================================
# 16. VALIDATE DISTRICT DATA
# =========================================================

def validate_district(district, config, master):

    hospital_rows, hospital_ids, excluded_ids = (
        validate_hospital_flow(
            district,
            config
        )
    )

    doctor_columns = {
        "hospital_id",
        "doctor_name",
        "specialization",
        "doctor_quality_flags"
    }

    doctor_rows = read_csv(
        DOCTOR_DIR
        / district
        / "cleaned_doctors.csv",
        doctor_columns
    )

    missing_rows = read_csv(
        DOCTOR_DIR
        / district
        / "missing_doctor_names.csv",
        doctor_columns
    )

    hospital_spec_rows = read_csv(
        SPECIALIZATION_DIR
        / district
        / "hospital_specializations.csv",
        {
            "hospital_id",
            "specialization_id",
            "specialization_name",
            "category_type",
            "doctor_name_count",
            "doctor_details_available",
            "missing_doctor_name_records"
        }
    )

    doctor_spec_rows = read_csv(
        SPECIALIZATION_DIR
        / district
        / "doctor_specializations.csv",
        {
            "hospital_id",
            "doctor_name",
            "specialization_id",
            "specialization_name",
            "category_type",
            "doctor_quality_flags"
        }
    )

    doctor_report = read_json(
        DOCTOR_DIR
        / district
        / "doctor_cleaning_report.json"
    )

    spec_report = read_json(
        SPECIALIZATION_DIR
        / district
        / "specialization_cleaning_report.json"
    )

    expected_doctor_keys = set()
    expected_hospital_keys = set()

    expected_missing_counts = Counter()

    grouped_doctor_pairs = set()

    expected_doctor_flags = {}

    grouped_flag_counts = Counter()

    specialization_distribution = Counter()

    expanded_count = 0

    grouped_doctors_with_flags = 0

    multiple_review_count = 0
    high_review_count = 0

    # -----------------------------------------------------
    # Validate grouped doctor records
    # -----------------------------------------------------

    for row in doctor_rows:

        hospital_id = row["hospital_id"].strip()

        name_key = doctor_name_key(
            row["doctor_name"]
        )

        require(
            hospital_id in hospital_ids,
            f"Invalid doctor hospital ID: {hospital_id}"
        )

        require(
            bool(name_key),
            "Empty doctor name in grouped doctor file."
        )

        doctor_pair = (
            hospital_id,
            name_key
        )

        require(
            doctor_pair not in grouped_doctor_pairs,
            f"Duplicate grouped doctor: {doctor_pair}"
        )

        grouped_doctor_pairs.add(doctor_pair)

        specializations = split_specializations(
            row["specialization"]
        )

        specialization_count = len(specializations)

        expanded_count += specialization_count

        specialization_distribution[
            specialization_count
        ] += 1

        flags = parse_flags(
            row["doctor_quality_flags"]
        )

        validate_specialization_count_flags(
            doctor_pair,
            specialization_count,
            flags
        )

        if flags:
            grouped_doctors_with_flags += 1

        grouped_flag_counts.update(flags)

        if MULTIPLE_SPECIALIZATION_FLAG in flags:
            multiple_review_count += 1

        if HIGH_SPECIALIZATION_FLAG in flags:
            high_review_count += 1

        for specialization in specializations:

            specialization_id = get_specialization_id(
                specialization,
                master
            )

            doctor_key = (
                hospital_id,
                name_key,
                specialization_id
            )

            hospital_key = (
                hospital_id,
                specialization_id
            )

            expected_doctor_keys.add(doctor_key)

            expected_hospital_keys.add(hospital_key)

            expected_doctor_flags[doctor_key] = flags

    # -----------------------------------------------------
    # Validate missing doctor-name records
    # -----------------------------------------------------

    for row in missing_rows:

        hospital_id = row["hospital_id"].strip()

        require(
            hospital_id in hospital_ids,
            f"Invalid missing-name hospital: "
            f"{hospital_id}"
        )

        require(
            not doctor_name_key(row["doctor_name"]),
            "Unexpected name in missing-name file."
        )

        specialization = row["specialization"].strip()

        require(
            bool(specialization),
            "Empty specialization in missing-name file."
        )

        specialization_id = get_specialization_id(
            specialization,
            master
        )

        hospital_key = (
            hospital_id,
            specialization_id
        )

        expected_hospital_keys.add(hospital_key)

        expected_missing_counts[hospital_key] += 1

    # -----------------------------------------------------
    # Validate hospital-specialization relationships
    # -----------------------------------------------------

    actual_hospital_keys = set()

    hospital_spec_lookup = {}

    for row in hospital_spec_rows:

        validate_master_relationship(
            row,
            master
        )

        hospital_id = row["hospital_id"]

        specialization_id = row["specialization_id"]

        key = (
            hospital_id,
            specialization_id
        )

        require(
            hospital_id in hospital_ids,
            f"Invalid hospital relationship: {key}"
        )

        require(
            key not in actual_hospital_keys,
            f"Duplicate hospital relationship: {key}"
        )

        actual_hospital_keys.add(key)

        hospital_spec_lookup[key] = row

    validate_set(
        actual_hospital_keys,
        expected_hospital_keys,
        f"{district}: Hospital-specialization relationships"
    )

    # -----------------------------------------------------
    # Validate doctor-specialization relationships
    # -----------------------------------------------------

    actual_doctor_keys = set()

    final_doctor_pairs = set()

    doctor_counts = Counter()

    for row in doctor_spec_rows:

        validate_master_relationship(
            row,
            master
        )

        hospital_id = row["hospital_id"]

        name_key = doctor_name_key(
            row["doctor_name"]
        )

        specialization_id = row["specialization_id"]

        doctor_pair = (
            hospital_id,
            name_key
        )

        doctor_key = (
            hospital_id,
            name_key,
            specialization_id
        )

        hospital_key = (
            hospital_id,
            specialization_id
        )

        require(
            doctor_pair in grouped_doctor_pairs,
            f"Unknown doctor pair: {doctor_pair}"
        )

        require(
            hospital_key in actual_hospital_keys,
            f"Missing hospital relationship: "
            f"{hospital_key}"
        )

        require(
            doctor_key not in actual_doctor_keys,
            f"Duplicate doctor relationship: "
            f"{doctor_key}"
        )

        require(
            doctor_key in expected_doctor_keys,
            f"Unexpected doctor relationship: "
            f"{doctor_key}"
        )

        actual_flags = parse_flags(
            row["doctor_quality_flags"]
        )

        validate_set(
            actual_flags,
            expected_doctor_flags[doctor_key],
            f"Doctor quality flags: {doctor_key}"
        )

        actual_doctor_keys.add(doctor_key)

        final_doctor_pairs.add(doctor_pair)

        doctor_counts[hospital_key] += 1

    validate_set(
        actual_doctor_keys,
        expected_doctor_keys,
        f"{district}: Doctor-specialization relationships"
    )

    validate_set(
        final_doctor_pairs,
        grouped_doctor_pairs,
        f"{district}: Grouped doctor records"
    )

    # -----------------------------------------------------
    # Validate hospital specialization doctor counts
    # -----------------------------------------------------

    for key, row in hospital_spec_lookup.items():

        actual_count = doctor_counts[key]

        reported_count = int(
            row["doctor_name_count"]
        )

        validate_count(
            reported_count,
            actual_count,
            f"Doctor count: {key}"
        )

        expected_availability = (
            "YES" if actual_count > 0 else "NO"
        )

        require(
            row["doctor_details_available"]
            == expected_availability,
            f"Doctor details availability mismatch: {key}"
        )

        validate_count(
            int(row["missing_doctor_name_records"]),
            expected_missing_counts[key],
            f"Missing doctor-name count: {key}"
        )

    preserved_missing_records = sum(
        int(row["missing_doctor_name_records"])
        for row in hospital_spec_rows
    )

    validate_count(
        preserved_missing_records,
        len(missing_rows),
        f"{district}: Missing-name conservation"
    )

    merged_associations = spec_report[
        "duplicate_doctor_associations_merged"
    ]

    require(
        isinstance(merged_associations, int)
        and merged_associations >= 0,
        f"{district}: Invalid merged association count."
    )

    validate_count(
        len(actual_doctor_keys) + merged_associations,
        expanded_count,
        f"{district}: Association conservation"
    )

    # -----------------------------------------------------
    # Validate doctor and specialization reports
    # -----------------------------------------------------

    repeated_rows_combined = (
        expanded_count - len(doctor_rows)
    )

    total_review_count = (
        multiple_review_count + high_review_count
    )

    doctor_comparisons = {
        "total_hospitals": len(hospital_ids),
        "grouped_doctor_records": len(doctor_rows),
        "cleaned_doctor_associations": expanded_count,
        "unique_hospital_doctor_name_pairs": len(
            grouped_doctor_pairs
        ),
        "repeated_doctor_rows_combined": (
            repeated_rows_combined
        ),
        "missing_doctor_name_records": len(missing_rows),
        "specialization_relationships_preserved": (
            expanded_count
        ),
        "duplicate_grouped_doctor_records": 0,
        "specialization_relationships_lost": 0,
        "invalid_hospital_relationships": 0,
        "multiple_specialization_review_records": (
            multiple_review_count
        ),
        "high_specialization_count_review_records": (
            high_review_count
        ),
        "total_specialization_count_review_records": (
            total_review_count
        )
    }

    spec_comparisons = {
        "total_hospitals": len(hospital_ids),
        "input_grouped_doctor_records": len(doctor_rows),
        "expanded_doctor_specialization_records": (
            expanded_count
        ),
        "missing_doctor_name_records_preserved": (
            preserved_missing_records
        ),
        "unique_hospital_specialization_relationships": (
            len(actual_hospital_keys)
        ),
        "doctor_specialization_relationships": (
            len(actual_doctor_keys)
        ),
        "specialization_relationships_lost": 0,
        "invalid_hospital_relationships": 0,
        "grouped_doctors_with_quality_flags": (
            grouped_doctors_with_flags
        ),
        "multiple_specialization_review_records": (
            multiple_review_count
        ),
        "high_specialization_count_review_records": (
            high_review_count
        ),
        "total_specialization_count_review_records": (
            total_review_count
        )
    }

    for key, expected in doctor_comparisons.items():

        validate_count(
            doctor_report[key],
            expected,
            f"{district}: Doctor report / {key}"
        )

    for key, expected in spec_comparisons.items():

        validate_count(
            spec_report[key],
            expected,
            f"{district}: Specialization report / {key}"
        )

    require(
        spec_report.get("doctor_quality_flags_preserved")
        is True,
        f"{district}: Doctor flag preservation failed."
    )

    require(
        spec_report.get("doctor_cleaning_version")
        == MODULE_VERSIONS["doctor_cleaning"],
        f"{district}: Incompatible doctor input version."
    )

    distribution = {
        str(key): value
        for key, value in sorted(
            specialization_distribution.items()
        )
    }

    validate_count(
        doctor_report["specialization_count_distribution"],
        distribution,
        f"{district}: Doctor specialization distribution"
    )

    validate_count(
        spec_report["specialization_count_distribution"],
        distribution,
        f"{district}: Final specialization distribution"
    )

    # -----------------------------------------------------
    # Hospital coverage
    # -----------------------------------------------------

    hospitals_with_specializations = {
        key[0]
        for key in actual_hospital_keys
    }

    hospitals_with_doctors = {
        key[0]
        for key in actual_doctor_keys
    }

    used_specialization_ids = {
        key[1]
        for key in actual_hospital_keys
    }

    # -----------------------------------------------------
    # District summary
    # -----------------------------------------------------

    summary = {
        "district": district,
        "status": "SUCCESS",
        "snapshot_status": config["snapshot_status"],
        "raw_hospitals": config["raw_hospital_count"],
        "raw_doctor_records": config["raw_doctor_count"],
        "excluded_hospitals": len(excluded_ids),
        "excluded_hospital_ids": sorted(excluded_ids),
        "total_hospitals": len(hospital_ids),
        "grouped_doctor_records": len(doctor_rows),
        "cleaned_doctor_associations": expanded_count,
        "unique_hospital_doctor_name_pairs": len(
            grouped_doctor_pairs
        ),
        "repeated_doctor_rows_combined": (
            repeated_rows_combined
        ),
        "duplicate_grouped_doctor_records": 0,
        "duplicate_doctor_associations_merged": (
            merged_associations
        ),
        "missing_doctor_name_records": len(missing_rows),
        "specialization_categories": len(
            used_specialization_ids
        ),
        "hospital_specialization_relationships": len(
            actual_hospital_keys
        ),
        "doctor_specialization_relationships": len(
            actual_doctor_keys
        ),
        "specialization_relationships_lost": 0,
        "hospital_specializations_with_doctor_names": sum(
            count > 0
            for count in (
                doctor_counts[key]
                for key in actual_hospital_keys
            )
        ),
        "hospital_specializations_without_doctor_names": sum(
            doctor_counts[key] == 0
            for key in actual_hospital_keys
        ),
        "hospitals_with_specializations": len(
            hospitals_with_specializations
        ),
        "hospitals_without_specializations": len(
            hospital_ids - hospitals_with_specializations
        ),
        "hospitals_without_specialization_ids": sorted(
            hospital_ids - hospitals_with_specializations
        ),
        "hospitals_with_doctor_names": len(
            hospitals_with_doctors
        ),
        "hospitals_without_doctor_names": len(
            hospital_ids - hospitals_with_doctors
        ),
        "hospitals_without_doctor_name_ids": sorted(
            hospital_ids - hospitals_with_doctors
        ),
        "grouped_doctors_with_quality_flags": (
            grouped_doctors_with_flags
        ),
        "multiple_specialization_review_records": (
            multiple_review_count
        ),
        "high_specialization_count_review_records": (
            high_review_count
        ),
        "total_specialization_count_review_records": (
            total_review_count
        ),
        "maximum_specializations_per_doctor_record": max(
            specialization_distribution,
            default=0
        ),
        "specialization_count_distribution": distribution,
        "grouped_doctor_quality_flags": dict(
            grouped_flag_counts
        ),
        "doctor_quality_flags_preserved": True,
        "invalid_relationships": 0,
        "validation_status": "PASSED"
    }

    return (
        summary,
        hospital_ids,
        used_specialization_ids,
        hospital_rows
    )


# =========================================================
# 17. HOSPITAL QUALITY SUMMARY
# =========================================================

def summarize_hospital_quality(hospital_rows):

    quality = Counter()

    duplicate_status_counts = Counter()

    hospital_quality_flags = Counter()

    location_review_flags = Counter()

    for row in hospital_rows:

        required_columns = {
            "contact_number",
            "established_year",
            "city",
            "full_address",
            "location_status",
            "proposed_district",
            "duplicate_status",
            "hospital_quality_flags",
            "review_flags"
        }

        require(
            required_columns <= set(row),
            "Missing hospital quality columns."
        )

        if not row["contact_number"].strip():
            quality["missing_hospital_contact_numbers"] += 1

        if not row["established_year"].strip():
            quality["missing_established_years"] += 1

        if not row["city"].strip():
            quality["missing_cities"] += 1

        if not row["full_address"].strip():
            quality["missing_addresses"] += 1

        if row["location_status"] == "VERIFIED":
            quality["verified_hospital_locations"] += 1

        if (bool(parse_flags(row["review_flags"])) or bool(row["proposed_district"].strip())):
            quality["location_review_required"] += 1

        if row["proposed_district"].strip():
            quality["pending_district_corrections"] += 1

        duplicate_status = row["duplicate_status"]

        duplicate_status_counts[duplicate_status] += 1

        if duplicate_status != "NO_DUPLICATE_DETECTED":
            quality["duplicate_review_records"] += 1

        hospital_flags = parse_flags(
            row["hospital_quality_flags"]
        )

        location_flags = parse_flags(
            row["review_flags"]
        )

        hospital_quality_flags.update(hospital_flags)

        location_review_flags.update(location_flags)

        if hospital_flags:
            quality["hospital_quality_review_records"] += 1

        if (
            hospital_flags
            or location_flags
            or duplicate_status != "NO_DUPLICATE_DETECTED"
            or (bool(parse_flags(row["review_flags"])) or bool(row["proposed_district"].strip()))
            or row["proposed_district"].strip()
        ):
            quality["total_unique_hospital_review_records"] += 1

    fields = [
        "missing_hospital_contact_numbers",
        "missing_established_years",
        "missing_cities",
        "missing_addresses",
        "verified_hospital_locations",
        "location_review_required",
        "pending_district_corrections",
        "duplicate_review_records",
        "hospital_quality_review_records",
        "total_unique_hospital_review_records"
    ]

    result: dict[str, int | dict[str, int] | list[str] | None] = {
        field: quality[field]
        for field in fields
    }

    result["duplicate_status_counts"] = dict(
        duplicate_status_counts
    )

    result["hospital_quality_flags"] = dict(
        hospital_quality_flags
    )

    result["location_review_flags"] = dict(
        location_review_flags
    )

    return result


# =========================================================
# 18. VALIDATE FINAL DATA
# =========================================================

def validate_final_data(configurations):

    print_heading("FINAL DATA VALIDATION")

    master = load_specialization_master()

    district_summaries = {}

    all_hospital_ids = set()

    used_specialization_ids = set()

    all_hospital_rows = []

    all_excluded_ids = set()

    overall_distribution = Counter()

    overall_doctor_flags = Counter()

    for district, config in configurations.items():

        (
            summary,
            hospital_ids,
            specialization_ids,
            hospital_rows
        ) = validate_district(
            district,
            config,
            master
        )

        require(
            not (all_hospital_ids & hospital_ids),
            f"Duplicate hospital IDs across districts: "
            f"{district}"
        )

        all_hospital_ids.update(hospital_ids)

        used_specialization_ids.update(
            specialization_ids
        )

        all_excluded_ids.update(
            summary["excluded_hospital_ids"]
        )

        all_hospital_rows.extend(hospital_rows)

        overall_distribution.update(
            summary["specialization_count_distribution"]
        )

        overall_doctor_flags.update(
            summary["grouped_doctor_quality_flags"]
        )

        district_summaries[district] = summary

        print(f"[PASSED] {district.upper()}")

    validate_set(
        used_specialization_ids,
        set(master),
        "Global specialization master IDs"
    )

    require(
        not (all_hospital_ids & all_excluded_ids),
        "Excluded hospital present in final data."
    )

    # -----------------------------------------------------
    # Calculate overall totals dynamically
    # -----------------------------------------------------

    total_fields = [
        "raw_hospitals",
        "raw_doctor_records",
        "excluded_hospitals",
        "total_hospitals",
        "grouped_doctor_records",
        "cleaned_doctor_associations",
        "unique_hospital_doctor_name_pairs",
        "repeated_doctor_rows_combined",
        "duplicate_grouped_doctor_records",
        "duplicate_doctor_associations_merged",
        "missing_doctor_name_records",
        "hospital_specialization_relationships",
        "doctor_specialization_relationships",
        "specialization_relationships_lost",
        "hospital_specializations_with_doctor_names",
        "hospital_specializations_without_doctor_names",
        "hospitals_with_specializations",
        "hospitals_without_specializations",
        "hospitals_with_doctor_names",
        "hospitals_without_doctor_names",
        "grouped_doctors_with_quality_flags",
        "multiple_specialization_review_records",
        "high_specialization_count_review_records",
        "total_specialization_count_review_records",
        "invalid_relationships"
    ]

    totals = {
        field: sum(
            summary[field]
            for summary in district_summaries.values()
        )
        for field in total_fields
    }

    totals["total_districts"] = len(configurations)

    totals["specialization_categories"] = len(master)

    totals["unknown_specialization_categories"] = sum(
        row["mapping_status"] == "PENDING_REVIEW"
        for row in master.values()
    )

    totals["category_type_counts"] = dict(
        Counter(
            row["category_type"]
            for row in master.values()
        )
    )

    totals["excluded_hospital_ids"] = sorted(
        all_excluded_ids
    )

    totals["specialization_count_distribution"] = dict(
        sorted(
            overall_distribution.items(),
            key=lambda item: int(item[0])
        )
    )

    totals["grouped_doctor_quality_flags"] = dict(
        overall_doctor_flags
    )

    totals["maximum_specializations_per_doctor_record"] = max(
        (
            summary[
                "maximum_specializations_per_doctor_record"
            ]
            for summary in district_summaries.values()
        ),
        default=0
    )

    totals["row_reduction_percentage"] = (
        round(
            totals["repeated_doctor_rows_combined"]
            / totals["cleaned_doctor_associations"]
            * 100,
            2
        )
        if totals["cleaned_doctor_associations"]
        else 0
    )

    totals["hospital_doctor_coverage_percentage"] = (
        round(
            totals["hospitals_with_doctor_names"]
            / totals["total_hospitals"]
            * 100,
            2
        )
        if totals["total_hospitals"]
        else 0
    )

    validate_count(
        totals["total_hospitals"]
        + totals["excluded_hospitals"],
        totals["raw_hospitals"],
        "Overall hospital conservation"
    )

    # -----------------------------------------------------
    # Load overall reports
    # -----------------------------------------------------

    doctor_summary = read_json(
        DOCTOR_DIR / "doctor_cleaning_summary.json"
    )

    specialization_summary = read_json(
        SPECIALIZATION_DIR / "specialization_summary.json"
    )

    hospital_summary = read_json(
        HOSPITAL_DIR / "hospital_cleaning_summary.json"
    )

    location_summary = read_json(
        LOCATION_DIR / "location_summary.json"
    )

    doctor_fields = [
        "total_hospitals",
        "grouped_doctor_records",
        "cleaned_doctor_associations",
        "unique_hospital_doctor_name_pairs",
        "repeated_doctor_rows_combined",
        "missing_doctor_name_records",
        "multiple_specialization_review_records",
        "high_specialization_count_review_records",
        "total_specialization_count_review_records",
        "specialization_relationships_lost"
    ]

    for field in doctor_fields:

        validate_count(
            doctor_summary[field],
            totals[field],
            f"Overall doctor report: {field}"
        )

    spec_field_mapping = {
        "total_hospitals": "total_hospitals",
        "input_grouped_doctor_records": (
            "grouped_doctor_records"
        ),
        "expanded_doctor_specialization_records": (
            "cleaned_doctor_associations"
        ),
        "missing_doctor_name_records_preserved": (
            "missing_doctor_name_records"
        ),
        "cleaned_specialization_categories": (
            "specialization_categories"
        ),
        "unknown_specialization_categories": (
            "unknown_specialization_categories"
        ),
        "unique_hospital_specialization_relationships": (
            "hospital_specialization_relationships"
        ),
        "doctor_specialization_relationships": (
            "doctor_specialization_relationships"
        ),
        "duplicate_doctor_associations_merged": (
            "duplicate_doctor_associations_merged"
        ),
        "specialization_relationships_lost": (
            "specialization_relationships_lost"
        ),
        "grouped_doctors_with_quality_flags": (
            "grouped_doctors_with_quality_flags"
        ),
        "multiple_specialization_review_records": (
            "multiple_specialization_review_records"
        ),
        "high_specialization_count_review_records": (
            "high_specialization_count_review_records"
        ),
        "total_specialization_count_review_records": (
            "total_specialization_count_review_records"
        )
    }

    for report_field, total_field in (
        spec_field_mapping.items()
    ):

        validate_count(
            specialization_summary[report_field],
            totals[total_field],
            f"Overall specialization report: {report_field}"
        )

    validate_count(
        doctor_summary["specialization_count_distribution"],
        totals["specialization_count_distribution"],
        "Overall doctor specialization distribution"
    )

    validate_count(
        specialization_summary[
            "specialization_count_distribution"
        ],
        totals["specialization_count_distribution"],
        "Overall final specialization distribution"
    )

    require(
        specialization_summary.get(
            "doctor_quality_flags_preserved"
        ) is True,
        "Overall doctor quality flag preservation failed."
    )

    # -----------------------------------------------------
    # Remaining data quality issues
    # -----------------------------------------------------

    quality_issues = summarize_hospital_quality(
        all_hospital_rows
    )

    quality_fields = [
        "missing_doctor_name_records",
        "hospital_specializations_without_doctor_names",
        "hospitals_without_doctor_names",
        "unknown_specialization_categories",
        "grouped_doctors_with_quality_flags",
        "multiple_specialization_review_records",
        "high_specialization_count_review_records",
        "total_specialization_count_review_records",
        "maximum_specializations_per_doctor_record"
    ]

    for field in quality_fields:

        quality_issues[field] = totals[field]

    quality_issues["doctor_name_review_records"] = (
        doctor_summary.get("doctor_name_review_records")
    )

    quality_issues["grouped_doctor_quality_flags"] = dict(
        overall_doctor_flags
    )

    partial_districts = [
        district
        for district, config in configurations.items()
        if config["snapshot_status"] == "PARTIAL_FILE"
    ]

    quality_issues["partial_source_districts"] = (
        partial_districts
    )

    # -----------------------------------------------------
    # Final validation report
    # -----------------------------------------------------

    return {
        "status": "SUCCESS",
        "validation_status": "PASSED",
        "module_versions": MODULE_VERSIONS.copy(),
        "doctor_cleaning_version": (
            MODULE_VERSIONS["doctor_cleaning"]
        ),
        "specialization_cleaning_version": (
            MODULE_VERSIONS["specialization_cleaning"]
        ),
        "district_results": district_summaries,
        "overall_totals": totals,
        "remaining_data_quality_issues": quality_issues,
        "hospital_cleaning_summary": hospital_summary,
        "location_cleaning_summary": location_summary,
        "doctor_cleaning_summary": doctor_summary,
        "specialization_cleaning_summary": (
            specialization_summary
        ),
        "doctor_quality_flags_preserved": True,
        "validation_scope": (
            "Structural and relationship validation"
        ),
        "source_snapshot_freshness_verified": False,
        "independent_medical_verification": (
            "NOT_PERFORMED"
        )
    }


# =========================================================
# 19. PRINT FINAL SUMMARY
# =========================================================

def print_final_summary(validation):

    totals = validation["overall_totals"]

    print_heading("CUROPLUS FINAL DATASET SUMMARY")

    print(
        json.dumps(
            totals,
            indent=4,
            ensure_ascii=False
        )
    )

    print_heading("REMAINING DATA QUALITY ISSUES")

    print(
        json.dumps(
            validation["remaining_data_quality_issues"],
            indent=4,
            ensure_ascii=False
        )
    )

    print_heading("FINAL CLEANED DATA COUNTS")

    labels = {
        "total_districts": "Total districts",
        "raw_hospitals": "Raw hospitals",
        "excluded_hospitals": "Excluded hospitals",
        "total_hospitals": "Cleaned hospitals",
        "grouped_doctor_records": "Grouped doctor records",
        "specialization_categories": (
            "Specialization categories"
        ),
        "hospital_specialization_relationships": (
            "Hospital-specialization relationships"
        ),
        "doctor_specialization_relationships": (
            "Doctor-specialization relationships"
        ),
        "missing_doctor_name_records": (
            "Missing doctor-name records"
        ),
        "grouped_doctors_with_quality_flags": (
            "Grouped doctor records requiring review"
        ),
        "multiple_specialization_review_records": (
            "Multiple-specialization review records"
        ),
        "high_specialization_count_review_records": (
            "High-specialization review records"
        ),
        "total_specialization_count_review_records": (
            "Total specialization-count review records"
        ),
        "duplicate_grouped_doctor_records": (
            "Duplicate grouped doctor records"
        ),
        "specialization_relationships_lost": (
            "Specialization relationships lost"
        ),
        "invalid_relationships": "Invalid relationships"
    }

    for field, label in labels.items():

        print(f"{label}: {totals[field]}")

    print(
        "Doctor row reduction:",
        str(totals["row_reduction_percentage"]) + "%"
    )

    print(
        "Hospitals with named doctor records:",
        str(
            totals["hospital_doctor_coverage_percentage"]
        ) + "%"
    )

    print("\nHospital ID conservation: PASSED")
    print("Hospital relationships: PASSED")
    print("Doctor relationships: PASSED")
    print("Specialization master IDs: PASSED")
    print("Missing doctor-name preservation: PASSED")
    print("Doctor quality flag preservation: PASSED")
    print("Specialization count review flags: PASSED")
    print("Global relationship validation: PASSED")


# =========================================================
# 20. MAIN PREPROCESSING PIPELINE
# =========================================================

def main():

    pipeline_start = time.perf_counter()

    report: PipelineReport = {
        "project": "CUROPLUS",
        "pipeline": "Data Preprocessing",
        "pipeline_version": PIPELINE_VERSION,
        "status": "RUNNING",
        "started_at": current_time(),
        "module_versions": MODULE_VERSIONS.copy(),
        "dynamic_district_discovery": True,
        "dynamic_record_counts": True,
        "dynamic_excluded_hospital_ids": True,
        "total_steps": len(PIPELINE_STEPS),
        "completed_steps": 0,
        "districts_processed": [],
        "district_inputs": {},
        "steps": [],
        "final_validation": None
    }

    print_heading(
        "CUROPLUS MAIN PREPROCESSING PIPELINE V3"
    )

    print("Project directory:", BASE_DIR)
    print("Data directory:", DATA_DIR)

    print("Dynamic district discovery: ENABLED")
    print("Dynamic record counts: ENABLED")
    print("Dynamic excluded hospital IDs: ENABLED")
    print("Hardcoded hospital IDs: DISABLED")
    print("Hardcoded doctor names: DISABLED")

    print("\nModule versions:")

    for module, version in MODULE_VERSIONS.items():

        print(f"  {module}.py: {version}")

    exit_code = 0

    try:

        save_report(report)

        # -------------------------------------------------
        # Discover all districts
        # -------------------------------------------------

        configurations = discover_districts()

        districts = sorted(configurations)

        report["districts_processed"] = districts

        report["total_districts"] = len(districts)

        validate_raw_inputs(configurations)

        validate_output_districts(districts)

        for district, config in configurations.items():

            report["district_inputs"][district] = {
                "hospital_file": str(
                    config["hospital_file"].relative_to(
                        BASE_DIR
                    )
                ),
                "doctor_file": str(
                    config["doctor_file"].relative_to(
                        BASE_DIR
                    )
                ),
                "portal_file": str(
                    config["portal_file"].relative_to(
                        BASE_DIR
                    )
                ),
                "snapshot_status": (
                    config["snapshot_status"]
                ),
                "raw_hospital_count": (
                    config["raw_hospital_count"]
                ),
                "raw_doctor_count": (
                    config["raw_doctor_count"]
                )
            }

        save_report(report)

        # -------------------------------------------------
        # Record original input signatures
        # -------------------------------------------------

        input_files = {MANUAL_FILE}

        for config in configurations.values():

            input_files.update([
                config["hospital_file"],
                config["doctor_file"],
                config["portal_file"]
            ])

        original_signatures = {
            path: file_signature(path)
            for path in input_files
        }

        # -------------------------------------------------
        # Validate module syntax
        # -------------------------------------------------

        validate_modules()

        # -------------------------------------------------
        # Execute preprocessing modules
        # -------------------------------------------------

        for step_number, step in enumerate(
            PIPELINE_STEPS,
            start=1
        ):

            result = run_module(
                step,
                step_number,
                districts
            )

            report["steps"].append(result)

            if result["status"] == "INTERRUPTED":

                save_report(report)

                raise KeyboardInterrupt

            if result["status"] != "SUCCESS":

                save_report(report)

                raise RuntimeError(
                    f"Pipeline stopped at "
                    f"{step['name']}: "
                    f"{result.get('error', '')}"
                )

            report["completed_steps"] += 1

            save_report(report)

        # -------------------------------------------------
        # Final validation
        # -------------------------------------------------

        validation = validate_final_data(
            configurations
        )

        # --------cd D:\RURAL_PROJECT_FINAL-----------------------------------------
        # Check original inputs remain unchanged
        # -------------------------------------------------

        for path, original_signature in (
            original_signatures.items()
        ):

            require(
                file_signature(path) == original_signature,
                f"Source input changed during pipeline: "
                f"{path}"
            )

        validation["source_input_signatures_unchanged"] = True

        report["final_validation"] = validation

        report["status"] = "SUCCESS"

        print_final_summary(validation)

    except KeyboardInterrupt:

        report["status"] = "INTERRUPTED"

        report["error"] = (
            "Pipeline stopped by user."
        )

        exit_code = 130

    except Exception as error:

        report["status"] = "FAILED"

        report["error"] = str(error)

        exit_code = 1

    finally:

        report["finished_at"] = current_time()

        report["total_execution_seconds"] = (
            elapsed_seconds(pipeline_start)
        )

        report["total_execution_minutes"] = round(
            report["total_execution_seconds"] / 60,
            2
        )

        try:

            save_report(report)

        except Exception as error:

            report["status"] = "FAILED"

            report["error"] = (
                f"Unable to save final report: {error}"
            )

            print(report["error"])

            exit_code = 1

        print_heading(
            "PREPROCESSING EXECUTION RESULT"
        )

        print("Pipeline version:", PIPELINE_VERSION)

        print("Status:", report["status"])

        print(
            "Completed steps:",
            report["completed_steps"],
            "/",
            report["total_steps"]
        )

        print(
            "Total execution time:",
            report["total_execution_seconds"],
            "seconds"
        )

        if report["status"] == "SUCCESS":

            print(
                "\nAll preprocessing modules "
                "completed successfully."
            )

            print("Final structural validation: PASSED")

            print("Hospital ID conservation: PASSED")

            print("Doctor quality flags: PRESERVED")

            print("Specialization relationships: PRESERVED")

            print("Selected source inputs: UNCHANGED")

            print(
                "\nWARNING: Structural validation does "
                "not confirm medical accuracy or "
                "current doctor availability."
            )

        else:

            print(
                "\nError:",
                report.get("error", "")
            )

            print(
                "Do not import partially processed "
                "data into the database."
            )

        print("\nReport file:", REPORT_FILE)

    return exit_code


# =========================================================
# 21. ENTRY POINT
# =========================================================

if __name__ == "__main__":

    sys.exit(main())
