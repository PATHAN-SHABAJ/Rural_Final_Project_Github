import csv
import json
import time
import argparse

from datetime import datetime

from .scraping.config import (
    DISTRICTS,
    RAW_DATA_DIR,
    create_data_directories
)

from .scraping.client import ScrapingClient
from .scraping.district_scraper import DistrictScraper
from .scraping.hospital_scraper import HospitalScraper
from .scraping.doctor_scraper import DoctorScraper
from .scraping.storage import DataStorage
from .scraping.quality_report import QualityReport


class MainScraper:

    def __init__(self):

        self.client = ScrapingClient()

        self.district_scraper = DistrictScraper(
            self.client
        )

        self.hospital_scraper = HospitalScraper(
            self.client
        )

        self.doctor_scraper = DoctorScraper(
            self.client
        )

    # ==========================================
    # 1. LOAD EXISTING HOSPITAL IDs
    # ==========================================

    def load_hospital_ids(self, district):

        district_dir = RAW_DATA_DIR / district

        complete_file = (
            district_dir / "hospital_ids.csv"
        )

        partial_file = (
            district_dir / "partial_hospital_ids.csv"
        )

        report_file = (
            district_dir /
            "district_collection_report.json"
        )

        report = {}

        if report_file.exists():

            with open(
                report_file,
                encoding="utf-8"
            ) as file:

                report = json.load(file)

        if report.get("status") == "FAILED":

            raise ValueError(
                "Latest district collection failed. "
                "Use --refresh-ids to collect again."
            )

        if report.get("status") == "PARTIAL":

            ids_file = partial_file
            status = "PARTIAL"

        elif complete_file.exists():

            ids_file = complete_file
            status = "SUCCESS"

        elif partial_file.exists():

            ids_file = partial_file
            status = "PARTIAL"

        else:

            raise FileNotFoundError(
                f"Hospital IDs not found: {district}"
            )

        with open(
            ids_file,
            encoding="utf-8-sig"
        ) as file:

            hospital_ids = sorted({
                row["hospital_id"].strip()
                for row in csv.DictReader(file)
                if row.get("hospital_id")
                and row["hospital_id"].strip()
            })

        if not hospital_ids:

            raise ValueError(
                "Hospital ID file is empty."
            )

        if (
            report.get("collected_records") is not None
            and report["collected_records"]
            != len(hospital_ids)
        ):

            raise ValueError(
                "Hospital ID file and report mismatch."
            )

        print("Using existing hospital IDs:", ids_file)

        return hospital_ids, status, report

    # ==========================================
    # 2. COLLECT OR REUSE HOSPITAL IDs
    # ==========================================

    def get_hospital_ids(
        self,
        district,
        refresh_ids=False
    ):

        if refresh_ids:

            hospital_ids, report = (
                self.district_scraper
                .collect_hospital_ids(district)
            )

            self.district_scraper.save_results(
                district,
                hospital_ids,
                report
            )

            return (
                hospital_ids,
                report["status"],
                report
            )

        return self.load_hospital_ids(district)

    # ==========================================
    # 3. PROCESS ONE DISTRICT
    # ==========================================

    def process_district(
        self,
        district,
        refresh_ids=False,
        limit=None
    ):

        start_time = time.time()

        print("\n" + "=" * 70)
        print("PROCESSING DISTRICT:", district.upper())
        print("=" * 70)

        hospital_ids, id_status, id_report = (
            self.get_hospital_ids(
                district,
                refresh_ids
            )
        )

        available_count = len(hospital_ids)

        if available_count == 0:

            raise ValueError(
                "No hospital IDs available."
            )

        if limit is not None:

            hospital_ids = hospital_ids[:limit]

        total_hospitals = len(hospital_ids)

        hospitals = []
        doctors = []
        failures = []

        completed_ids = set()
        hospitals_without_doctors = []

        print("Available Hospitals:", available_count)
        print("Hospitals to Process:", total_hospitals)
        print("ID Collection Status:", id_status)

        # ======================================
        # 4. COLLECT HOSPITAL AND DOCTOR DATA
        # ======================================

        for index, hospital_id in enumerate(
            hospital_ids,
            start=1
        ):

            print("\n" + "-" * 70)

            print(
                f"[{index}/{total_hospitals}] "
                f"Hospital ID: {hospital_id}"
            )

            # Hospital details

            try:

                hospital = (
                    self.hospital_scraper
                    .extract_hospital(
                        hospital_id,
                        district
                    )
                )

                hospitals.append(hospital)

                print(
                    "Hospital:",
                    hospital["hospital_name"]
                )

                print("Hospital Details: SUCCESS")

            except Exception as error:

                failures.append({
                    "hospital_id": hospital_id,
                    "stage": "hospital",
                    "error": str(error)
                })

                print("Hospital Details: FAILED")
                print("Error:", error)

                if self.client.blocked:
                    break

                continue

            # Doctor details

            try:

                hospital_doctors = (
                    self.doctor_scraper
                    .extract_doctors(hospital_id)
                )

                doctors.extend(hospital_doctors)

                valid_doctors = [
                    doctor
                    for doctor in hospital_doctors
                    if doctor["doctor_name"]
                ]

                if not valid_doctors:

                    hospitals_without_doctors.append(
                        hospital_id
                    )

                if not hospital_doctors:

                    failures.append({
                        "hospital_id": hospital_id,
                        "stage": "doctor",
                        "error": (
                            "No specialization records "
                            "returned; requires verification."
                        )
                    })

                    print("Doctor Details: EMPTY")

                    continue

                completed_ids.add(hospital_id)

                print(
                    "Doctor-Specialization Records:",
                    len(valid_doctors)
                )

                print(
                    "Total Specialization Records:",
                    len(hospital_doctors)
                )

                print("Doctor Details: SUCCESS")

            except Exception as error:

                failures.append({
                    "hospital_id": hospital_id,
                    "stage": "doctor",
                    "error": str(error)
                })

                print("Doctor Details: FAILED")
                print("Error:", error)

                if self.client.blocked:
                    break

        # ======================================
        # 5. REMOVE EXACT DUPLICATES
        # ======================================

        storage = DataStorage(district)

        hospitals = storage.remove_duplicates(
            hospitals,
            ["hospital_id"]
        )

        doctors = storage.remove_duplicates(
            doctors,
            [
                "hospital_id",
                "doctor_name",
                "specialization"
            ]
        )

        # ======================================
        # 6. CALCULATE COLLECTION STATUS
        # ======================================

        if not hospitals:

            status = "FAILED"

        elif (
            id_status == "SUCCESS"
            and len(completed_ids) == available_count
            and len(hospitals) == available_count
            and not failures
            and not self.client.blocked
            and limit is None
        ):

            status = "SUCCESS"

        else:

            status = "PARTIAL"

        # ======================================
        # 7. GENERATE SUMMARY
        # ======================================

        valid_doctor_records = [
            doctor
            for doctor in doctors
            if doctor["doctor_name"]
        ]

        unique_doctor_names = {
            (
                doctor["hospital_id"],
                doctor["doctor_name"]
            )
            for doctor in valid_doctor_records
        }

        unique_specializations = {
            doctor["specialization"]
            for doctor in doctors
        }

        elapsed_minutes = round(
            (time.time() - start_time) / 60,
            2
        )

        report = {
            "district": district,
            "status": status,
            "id_collection_status": id_status,
            "portal_expected_hospitals": (
                id_report.get("expected_records")
            ),
            "available_hospital_ids": available_count,
            "target_hospitals": total_hospitals,
            "hospital_records": len(hospitals),
            "completed_hospitals": len(completed_ids),
            "failed_records": len(failures),
            "doctor_specialization_records": (
                len(valid_doctor_records)
            ),
            "unique_hospital_doctor_name_pairs": (
                len(unique_doctor_names)
            ),
            "total_specialization_records": len(doctors),
            "unique_specializations": (
                len(unique_specializations)
            ),
            "hospitals_without_doctors": (
                hospitals_without_doctors
            ),
            "test_mode": limit is not None,
            "access_blocked": self.client.blocked,
            "execution_minutes": elapsed_minutes,
            "collected_at": (
                datetime.now().astimezone().isoformat()
            )
        }

        # ======================================
        # 8. SAVE DATA AND QUALITY REPORT
        # ======================================

        quality = QualityReport(district)

        if limit is not None:

            # Keep sample tests separate from real data.

            test_dir = (
                RAW_DATA_DIR /
                district /
                "test_run"
            )

            test_dir.mkdir(
                parents=True,
                exist_ok=True
            )

            storage.output_dir = test_dir
            quality.output_dir = test_dir

        storage.save_all(
            hospitals,
            doctors,
            failures,
            report
        )

        quality.generate(
            hospitals,
            doctors,
            complete=(status == "SUCCESS")
        )

        # ======================================
        # 9. DISPLAY DISTRICT SUMMARY
        # ======================================

        print("\n" + "=" * 70)
        print("DISTRICT SUMMARY:", district.upper())
        print("=" * 70)

        print("Available Hospitals:", available_count)
        print("Target Hospitals:", total_hospitals)
        print("Hospital Records:", len(hospitals))
        print("Completed Hospitals:", len(completed_ids))
        print("Failed Records:", len(failures))

        print(
            "Doctor-Specialization Records:",
            len(valid_doctor_records)
        )

        print(
            "Distinct Hospital-Doctor Name Pairs:",
            len(unique_doctor_names)
        )

        print(
            "Unique Specializations:",
            len(unique_specializations)
        )

        print("Execution Time:", elapsed_minutes, "minutes")
        print("Collection Status:", status)

        return report

    # ==========================================
    # 10. PROCESS CONFIGURED DISTRICTS
    # ==========================================

    def run(
        self,
        districts,
        refresh_ids=False,
        limit=None
    ):

        create_data_directories()

        summary = []

        start_time = time.time()

        try:

            for district in districts:

                if self.client.blocked:

                    print("Access restricted. Stopping.")
                    break

                try:

                    report = self.process_district(
                        district,
                        refresh_ids,
                        limit
                    )

                    summary.append(report)

                except Exception as error:

                    print("District Failed:", district)
                    print("Error:", error)

                    summary.append({
                        "district": district,
                        "status": "FAILED",
                        "hospital_records": 0,
                        "doctor_specialization_records": 0,
                        "error": str(error)
                    })

            print("\n" + "=" * 70)
            print("CUROPLUS FINAL SCRAPING SUMMARY")
            print("=" * 70)

            for report in summary:

                print(
                    report["district"],
                    "| Hospitals:",
                    report["hospital_records"],
                    "| Doctor Records:",
                    report["doctor_specialization_records"],
                    "| Status:",
                    report["status"]
                )

            print(
                "\nTotal Hospital Records:",
                sum(
                    report["hospital_records"]
                    for report in summary
                )
            )

            print(
                "Total Doctor-Specialization Records:",
                sum(
                    report["doctor_specialization_records"]
                    for report in summary
                )
            )

            print(
                "Total Execution Time:",
                round(
                    (time.time() - start_time) / 60,
                    2
                ),
                "minutes"
            )

            if limit is not None:

                print("Mode: SAMPLE TEST")

            else:

                print("Mode: FULL COLLECTION")

        finally:

            self.client.close()

            print("\nSession closed.")

        return summary


# ==========================================
# 11. COMMAND LINE EXECUTION
# ==========================================

if __name__ == "__main__":

    parser = argparse.ArgumentParser(
        description="CUROPLUS Data Collection"
    )

    parser.add_argument(
        "--district",
        choices=list(DISTRICTS.keys()),
        default=None
    )

    parser.add_argument(
        "--refresh-ids",
        action="store_true"
    )

    parser.add_argument(
        "--limit",
        type=int,
        default=None
    )

    args = parser.parse_args()

    if args.limit is not None and args.limit <= 0:

        parser.error("--limit must be greater than zero.")

    selected_districts = (
        [args.district]
        if args.district
        else list(DISTRICTS.keys())
    )

    scraper = MainScraper()

    scraper.run(
        districts=selected_districts,
        refresh_ids=args.refresh_ids,
        limit=args.limit
    )