import csv
import os

from .config import (
    HOSPITAL_COLUMNS,
    DOCTOR_COLUMNS,
    MISSING_VALUES,
    RAW_DATA_DIR,
    DISTRICTS
)


class QualityReport:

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
    # 1. CHECK MISSING VALUES
    # ==========================================

    def is_missing(self, value):

        if value is None:
            return True

        return (
            str(value).strip().upper()
            in MISSING_VALUES
        )

    # ==========================================
    # 2. ANALYZE DATA QUALITY
    # ==========================================

    def analyze(self, records, columns, dataset):

        report = []

        total_records = len(records)

        for column in columns:

            missing_count = sum(
                1 for record in records
                if self.is_missing(
                    record.get(column)
                )
            )

            available_count = (
                total_records - missing_count
            )

            completeness = (
                round(
                    available_count /
                    total_records * 100, 2
                )
                if total_records > 0
                else None
            )

            report.append({
                "district": self.district,
                "dataset": dataset,
                "column": column,
                "total_records": total_records,
                "available_values": available_count,
                "missing_values": missing_count,
                "completeness_percentage": completeness
            })

        return report

    # ==========================================
    # 3. DISPLAY QUALITY REPORT
    # ==========================================

    def display_report(self, report):

        print("\n" + "=" * 85)
        print("DATA QUALITY REPORT:", self.district.upper())
        print("=" * 85)

        print(
            f"{'Dataset':<12}"
            f"{'Column':<23}"
            f"{'Total':<10}"
            f"{'Available':<12}"
            f"{'Missing':<10}"
            f"{'Quality':<10}"
        )

        print("-" * 85)

        for row in report:

            percentage = row["completeness_percentage"]

            quality = (
                f"{percentage:.2f}%"
                if percentage is not None
                else "N/A"
            )

            print(
                f"{row['dataset']:<12}"
                f"{row['column']:<23}"
                f"{row['total_records']:<10}"
                f"{row['available_values']:<12}"
                f"{row['missing_values']:<10}"
                f"{quality:<10}"
            )

        print("=" * 85)

    # ==========================================
    # 4. SAVE QUALITY REPORT
    # ==========================================

    def save_report(self, report, complete=False):

        filename = (
            "data_quality_report.csv"
            if complete
            else "partial_data_quality_report.csv"
        )

        output_file = self.output_dir / filename

        temp_file = output_file.with_suffix(".tmp")

        columns = [
            "district",
            "dataset",
            "column",
            "total_records",
            "available_values",
            "missing_values",
            "completeness_percentage"
        ]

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

            writer.writerows(report)

        os.replace(temp_file, output_file)

        print("\nQuality Report Saved:", output_file)

        return output_file

    # ==========================================
    # 5. GENERATE COMPLETE QUALITY REPORT
    # ==========================================

    def generate(self, hospitals, doctors, complete=False):

        hospital_report = self.analyze(
            hospitals,
            HOSPITAL_COLUMNS,
            "hospitals"
        )

        doctor_report = self.analyze(
            doctors,
            DOCTOR_COLUMNS,
            "doctors"
        )

        combined_report = (
            hospital_report + doctor_report
        )

        self.display_report(combined_report)

        self.save_report(
            combined_report,
            complete=complete
        )

        return combined_report


# ==========================================
# 6. QUALITY REPORT TEST
# ==========================================

if __name__ == "__main__":

    from tempfile import TemporaryDirectory
    from pathlib import Path
    from datetime import datetime

    print("=" * 60)
    print("QUALITY REPORT TEST")
    print("=" * 60)

    collected_at = (
        datetime.now().astimezone().isoformat()
    )

    hospitals = [
        {
            "hospital_id": "TEST001",
            "hospital_name": "TEST HOSPITAL A",
            "house_no": "10-20",
            "street": "MAIN ROAD",
            "locality": "--NA--",
            "municipality": "NANDYAL",
            "district": "NANDHYALA",
            "hospital_type": "Corporate",
            "established_year": "2020",
            "data_source": "TEST",
            "collected_at": collected_at
        },
        {
            "hospital_id": "TEST002",
            "hospital_name": "TEST HOSPITAL B",
            "house_no": "20-30",
            "street": "--NA--",
            "locality": None,
            "municipality": "--NA--",
            "district": "NANDHYALA",
            "hospital_type": "Government",
            "established_year": None,
            "data_source": "TEST",
            "collected_at": collected_at
        }
    ]

    doctors = [
        {
            "hospital_id": "TEST001",
            "doctor_name": "DR TEST A",
            "specialization": "CARDIOLOGY",
            "data_source": "TEST",
            "collected_at": collected_at
        },
        {
            "hospital_id": "TEST002",
            "doctor_name": None,
            "specialization": "GENERAL MEDICINE",
            "data_source": "TEST",
            "collected_at": collected_at
        }
    ]

    with TemporaryDirectory() as temp_dir:

        quality = QualityReport("nandyal")

        quality.output_dir = Path(temp_dir)

        report = quality.generate(
            hospitals,
            doctors,
            complete=True
        )

        # Verify expected completeness

        street = next(
            row for row in report
            if row["dataset"] == "hospitals"
            and row["column"] == "street"
        )

        locality = next(
            row for row in report
            if row["dataset"] == "hospitals"
            and row["column"] == "locality"
        )

        doctor_name = next(
            row for row in report
            if row["dataset"] == "doctors"
            and row["column"] == "doctor_name"
        )

        assert street["completeness_percentage"] == 50.0

        assert locality["completeness_percentage"] == 0.0

        assert doctor_name["completeness_percentage"] == 50.0

        assert (
            quality.output_dir /
            "data_quality_report.csv"
        ).exists()

        print("\nMissing Value Detection: SUCCESS")
        print("Completeness Calculation: SUCCESS")
        print("Report File Creation: SUCCESS")
        print("Quality Report Test: SUCCESS")

    print("\nTemporary test files removed.")