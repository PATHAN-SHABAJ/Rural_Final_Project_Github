import argparse
import csv
import json

from pathlib import Path
from collections import defaultdict

from backend.scraping.config import (
    MISSING_VALUES,
    INVALID_DOCTOR_NAMES,
    HOSPITAL_COLUMNS
)


BASE_DIR = Path(__file__).resolve().parents[2]

RAW_DIR = BASE_DIR / "data" / "raw"

RUNS_DIR = BASE_DIR / "data" / "monitoring" / "runs"


COMPARE_FIELDS = [
    field for field in HOSPITAL_COLUMNS
    if field not in {
        "hospital_id",
        "collected_at",
        "data_source"
    }
]


def normalize(value):

    value = " ".join(str(value or "").split())

    if value.upper() in MISSING_VALUES:
        return ""

    return value.casefold()


def read_csv(path):

    with path.open(
        encoding="utf-8-sig",
        newline=""
    ) as file:

        return list(csv.DictReader(file))


def load_snapshot(folder):

    for prefix in ("", "partial_"):

        hospital_file = folder / (
            prefix + "raw_hospitals.csv"
        )

        doctor_file = folder / (
            prefix + "raw_doctors.csv"
        )

        if hospital_file.exists() and doctor_file.exists():

            hospitals = read_csv(hospital_file)
            doctors = read_csv(doctor_file)

            hospital_map = {}

            for row in hospitals:

                hospital_id = row["hospital_id"].strip()

                if not hospital_id or hospital_id in hospital_map:
                    raise ValueError(
                        "Invalid or duplicate hospital ID"
                    )

                hospital_map[hospital_id] = row

            doctor_map = defaultdict(set)

            specialization_map = defaultdict(set)

            missing_names = defaultdict(set)

            for row in doctors:

                hospital_id = row["hospital_id"].strip()

                if hospital_id not in hospital_map:
                    raise ValueError(
                        "Invalid doctor-hospital relationship"
                    )

                name = normalize(row["doctor_name"])

                specialization = normalize(
                    row["specialization"]
                )

                if specialization:

                    specialization_map[hospital_id].add(
                        specialization
                    )

                if (
                    not name
                    or name.upper() in INVALID_DOCTOR_NAMES
                ):

                    missing_names[hospital_id].add(
                        specialization
                    )

                    continue

                if specialization:

                    doctor_map[hospital_id].add(
                        (name, specialization)
                    )

            return {
                "hospitals": hospital_map,
                "doctors": doctor_map,
                "specializations": specialization_map,
                "missing_names": missing_names
            }

    raise FileNotFoundError(
        f"Snapshot files not found: {folder}"
    )


def detect_changes(run_id, baseline_root=RAW_DIR):

    if Path(run_id).name != run_id:
        raise ValueError("Invalid run ID")

    run_dir = RUNS_DIR / run_id

    manifest = json.loads(
        (run_dir / "monitoring_manifest.json")
        .read_text(encoding="utf-8")
    )

    changes = []

    unchanged = 0

    compared = 0

    def add_change(kind, hospital_id, details):

        changes.append({
            "change_type": kind,
            "hospital_id": hospital_id,
            "details": details
        })

    for report in manifest["reports"]:

        district = report["district"]

        if report["status"] == "FAILED":
            continue

        baseline_folder = baseline_root / district

        if not baseline_folder.exists():
            baseline_folder = RAW_DIR / district

        old = load_snapshot(baseline_folder)

        new_folder = (
            run_dir / "data" / "raw" / district
        )

        if manifest["test_mode"]:
            new_folder = new_folder / "test_run"

        new = load_snapshot(new_folder)

        complete = (
            not manifest["test_mode"]
            and report["status"] == "SUCCESS"
            and report["failed_records"] == 0
            and not report["access_blocked"]
        )

        for hospital_id, current in new["hospitals"].items():

            compared += 1

            before_count = len(changes)

            previous = old["hospitals"].get(hospital_id)

            if previous is None:

                add_change(
                    "HOSPITAL_NEWLY_OBSERVED",
                    hospital_id,
                    current
                )

            else:

                differences = {}

                for field in COMPARE_FIELDS:

                    previous_value = previous[field]
                    current_value = current[field]

                    if (
                        normalize(previous_value)
                        != normalize(current_value)
                    ):

                        differences[field] = {
                            "old": previous_value,
                            "new": current_value
                        }

                if differences:

                    add_change(
                        "HOSPITAL_DETAILS_CHANGED",
                        hospital_id,
                        differences
                    )

            old_doctors = old["doctors"][hospital_id]

            new_doctors = new["doctors"][hospital_id]

            old_names = {
                name for name, spec in old_doctors
            }

            for name, spec in sorted(
                new_doctors - old_doctors
            ):

                add_change(
                    (
                        "NEW_DOCTOR_OBSERVED"
                        if name not in old_names
                        else "DOCTOR_SPECIALIZATION_ADDED"
                    ),
                    hospital_id,
                    {
                        "doctor_name": name,
                        "specialization": spec
                    }
                )

            for spec in sorted(
                new["specializations"][hospital_id]
                - old["specializations"][hospital_id]
            ):

                add_change(
                    "SPECIALIZATION_NEWLY_OBSERVED",
                    hospital_id,
                    {"specialization": spec}
                )

            # Missing records require a complete collection.
            # Never automatically deactivate doctors.

            if complete:

                for name, spec in sorted(
                    old_doctors - new_doctors
                ):

                    if spec in new["missing_names"][hospital_id]:
                        continue

                    add_change(
                        "DOCTOR_ASSOCIATION_NOT_OBSERVED",
                        hospital_id,
                        {
                            "doctor_name": name,
                            "specialization": spec,
                            "requires_verification": True
                        }
                    )

            if len(changes) == before_count:
                unchanged += 1

        if complete:

            for hospital_id in sorted(
                old["hospitals"].keys()
                - new["hospitals"].keys()
            ):

                add_change(
                    "HOSPITAL_NOT_OBSERVED_IN_DISTRICT",
                    hospital_id,
                    {
                        "district": district,
                        "requires_verification": True
                    }
                )

    result = {
        "run_id": run_id,
        "test_mode": manifest["test_mode"],
        "hospitals_compared": compared,
        "unchanged_hospitals": unchanged,
        "total_changes": len(changes),
        "changes": changes,
        "database_updated": False
    }

    output = run_dir / "change_report.json"

    output.write_text(
        json.dumps(
            result,
            indent=4,
            ensure_ascii=False
        ),
        encoding="utf-8"
    )

    print("=" * 60)
    print("CUROPLUS CHANGE DETECTION")
    print("=" * 60)

    print("Hospitals compared:", compared)
    print("Unchanged hospitals:", unchanged)
    print("Total changes detected:", len(changes))

    for change in changes:

        print(
            change["change_type"],
            "| Hospital:",
            change["hospital_id"]
        )

        print(
            json.dumps(
                change["details"],
                ensure_ascii=False
            )
        )

    print("Report saved:", output)
    print("Database records: UNCHANGED")
    print("Automatic deletion: DISABLED")


if __name__ == "__main__":

    parser = argparse.ArgumentParser()

    parser.add_argument("--run-id", required=True)

    args = parser.parse_args()

    detect_changes(args.run_id)
