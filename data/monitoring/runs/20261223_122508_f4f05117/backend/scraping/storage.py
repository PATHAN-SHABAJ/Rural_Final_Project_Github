import csv
import json
import os

from pathlib import Path

from .config import (
    DISTRICTS,
    RAW_DATA_DIR,
    HOSPITAL_COLUMNS,
    DOCTOR_COLUMNS,
    FAILED_COLUMNS
)


class DataStorage:

    def __init__(self, district):

        if district not in DISTRICTS:
            raise ValueError(
                f"District not configured: {district}"
            )

        self.district = district

        self.output_dir = RAW_DATA_DIR / district

        self.output_dir.mkdir(
            parents=True,
            exist_ok=True
        )

    # ==========================================
    # 1. REMOVE EXACT DUPLICATES
    # ==========================================

    def remove_duplicates(self, records, keys):

        unique_records = []
        seen = set()

        for record in records:

            key = tuple(
                record.get(column)
                for column in keys
            )

            if key not in seen:

                seen.add(key)
                unique_records.append(record)

        return unique_records

    # ==========================================
    # 2. COMMON CSV WRITER
    # ==========================================

    def save_csv(self, records, columns, filename):

        output_file = self.output_dir / filename

        temp_file = output_file.with_suffix(".tmp")

        with open(
            temp_file,
            "w",
            newline="",
            encoding="utf-8-sig"
        ) as file:

            writer = csv.DictWriter(
                file,
                fieldnames=columns
            )

            writer.writeheader()

            writer.writerows(records)

        # Replace only after successful writing

        os.replace(temp_file, output_file)

        print(
            f"Saved: {output_file.name}"
            f" | Records: {len(records)}"
        )

        return output_file

    # ==========================================
    # 3. SAVE HOSPITAL DATA
    # ==========================================

    def save_hospitals(self, hospitals, complete=False):

        hospitals = self.remove_duplicates(
            hospitals,
            ["hospital_id"]
        )

        filename = (
            "raw_hospitals.csv"
            if complete
            else "partial_raw_hospitals.csv"
        )

        return self.save_csv(
            hospitals,
            HOSPITAL_COLUMNS,
            filename
        )

    # ==========================================
    # 4. SAVE DOCTOR DATA
    # ==========================================

    def save_doctors(self, doctors, complete=False):

        doctors = self.remove_duplicates(
            doctors,
            [
                "hospital_id",
                "doctor_name",
                "specialization"
            ]
        )

        filename = (
            "raw_doctors.csv"
            if complete
            else "partial_raw_doctors.csv"
        )

        return self.save_csv(
            doctors,
            DOCTOR_COLUMNS,
            filename
        )

    # ==========================================
    # 5. SAVE FAILED RECORDS
    # ==========================================

    def save_failures(self, failures):

        return self.save_csv(
            failures,
            FAILED_COLUMNS,
            "failed_records.csv"
        )

    # ==========================================
    # 6. SAVE COLLECTION REPORT
    # ==========================================

    def save_report(self, report):

        output_file = (
            self.output_dir /
            "scraping_report.json"
        )

        temp_file = output_file.with_suffix(".tmp")

        with open(
            temp_file,
            "w",
            encoding="utf-8"
        ) as file:

            json.dump(
                report,
                file,
                indent=4,
                ensure_ascii=False
            )

        os.replace(temp_file, output_file)

        print("Saved:", output_file.name)

        return output_file

    # ==========================================
    # 7. SAVE ALL DATA
    # ==========================================

    def save_all(
        self,
        hospitals,
        doctors,
        failures,
        report
    ):

        print("\nSaving data:", self.district)

        complete = (
            report.get("status") == "SUCCESS"
            and not failures
            and bool(hospitals)
        )

        self.save_hospitals(
            hospitals,
            complete=complete
        )

        self.save_doctors(
            doctors,
            complete=complete
        )

        self.save_failures(failures)

        self.save_report(report)

        print("Data storage: SUCCESS")


# ==========================================
# 8. STORAGE TEST
# ==========================================

if __name__ == "__main__":

    from tempfile import TemporaryDirectory
    from datetime import datetime

    print("=" * 60)
    print("DATA STORAGE TEST")
    print("=" * 60)

    with TemporaryDirectory() as temp_dir:

        storage = DataStorage("nandyal")

        # Use temporary folder for testing
        # Do not modify actual raw data

        storage.output_dir = Path(temp_dir)

        collected_at = (
            datetime.now().astimezone().isoformat()
        )

        hospitals = [
            {
                "hospital_id": "TEST001",
                "hospital_name": "TEST HOSPITAL",
                "house_no": "10-20",
                "street": "TEST STREET",
                "locality": None,
                "municipality": "NANDYAL",
                "district": "NANDHYALA",
                "hospital_type": "Corporate",
                "established_year": "2020",
                "data_source": "TEST",
                "collected_at": collected_at
            }
        ]

        doctors = [
            {
                "hospital_id": "TEST001",
                "doctor_name": "DR TEST",
                "specialization": "GENERAL MEDICINE",
                "data_source": "TEST",
                "collected_at": collected_at
            },
            {
                "hospital_id": "TEST001",
                "doctor_name": "DR TEST",
                "specialization": "CRITICAL CARE",
                "data_source": "TEST",
                "collected_at": collected_at
            }
        ]

        # Add exact duplicate for testing

        doctors.append(doctors[0].copy())

        failures = []

        report = {
            "district": "nandyal",
            "status": "SUCCESS",
            "collected_at": collected_at
        }

        storage.save_all(
            hospitals,
            doctors,
            failures,
            report
        )

        # Verify generated files

        expected_files = [
            "raw_hospitals.csv",
            "raw_doctors.csv",
            "failed_records.csv",
            "scraping_report.json"
        ]

        for filename in expected_files:

            assert (
                storage.output_dir / filename
            ).exists(), f"Missing file: {filename}"

        # Verify duplicate removal

        with open(
            storage.output_dir / "raw_doctors.csv",
            encoding="utf-8-sig"
        ) as file:

            saved_doctors = list(
                csv.DictReader(file)
            )

        assert len(saved_doctors) == 2

        print("\nDuplicate Removal: SUCCESS")

        # Verify partial update protection

        report["status"] = "PARTIAL"

        storage.save_all(
            hospitals,
            doctors[:1],
            failures,
            report
        )

        with open(
            storage.output_dir / "raw_doctors.csv",
            encoding="utf-8-sig"
        ) as file:

            assert len(list(csv.DictReader(file))) == 2

        assert (
            storage.output_dir /
            "partial_raw_doctors.csv"
        ).exists()

        print("Partial Update Protection: SUCCESS")

        print("File Verification: SUCCESS")

        print("Storage Test: SUCCESS")

    print("\nTemporary test files removed.")