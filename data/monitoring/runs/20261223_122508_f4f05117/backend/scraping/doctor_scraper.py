from datetime import datetime

from .config import (
    DETAIL_URL,
    DATA_SOURCE,
    INVALID_DOCTOR_NAMES,
    MISSING_VALUES
)

from .client import ScrapingClient


class DoctorScraper:

    def __init__(self, client):

        self.client = client

    # ==========================================
    # 1. FETCH DOCTOR DETAILS PAGE
    # ==========================================

    def fetch_doctor_page(self, hospital_id):

        return self.client.fetch(
            DETAIL_URL,
            params={
                "actionFlag": "getHospSplty",
                "hospId": hospital_id
            }
        )

    # ==========================================
    # 2. EXTRACT DOCTORS AND SPECIALIZATIONS
    # ==========================================

    def extract_doctors(self, hospital_id):

        soup = self.fetch_doctor_page(hospital_id)

        doctors = []

        header_found = False

        collected_at = (
            datetime.now().astimezone().isoformat()
        )

        for table in soup.find_all("table"):

            # Ignore parent tables

            if table.find("table"):
                continue

            for row in table.find_all("tr"):

                cells = row.find_all(
                    ["td", "th"],
                    recursive=False
                )

                if len(cells) != 2:
                    continue

                specialization = cells[0].get_text(
                    separator=" ",
                    strip=True
                )

                specialization = " ".join(
                    specialization.split()
                )

                # Identify specialization table

                if specialization == "Hospital Specialities:":

                    header_found = True

                    continue

                if not header_found:
                    continue

                if specialization.upper() in MISSING_VALUES:
                    continue

                # Extract multiple doctor names

                doctor_names = cells[1].get_text(
                    separator="|",
                    strip=True
                ).split("|")

                valid_names = []

                for name in doctor_names:

                    name = " ".join(name.split())

                    if name.upper() in INVALID_DOCTOR_NAMES:
                        continue

                    valid_names.append(name)

                # Preserve specialization even when
                # doctor names are unavailable

                if not valid_names:

                    doctors.append({
                        "hospital_id": hospital_id,
                        "doctor_name": None,
                        "specialization": specialization,
                        "data_source": DATA_SOURCE,
                        "collected_at": collected_at
                    })

                else:

                    for name in valid_names:

                        doctors.append({
                            "hospital_id": hospital_id,
                            "doctor_name": name,
                            "specialization": specialization,
                            "data_source": DATA_SOURCE,
                            "collected_at": collected_at
                        })

        # ======================================
        # 3. VALIDATE RESPONSE
        # ======================================

        if not header_found:

            raise ValueError(
                f"Specialization table not found: "
                f"{hospital_id}"
            )

        # ======================================
        # 4. REMOVE EXACT DUPLICATES
        # ======================================

        unique_doctors = []

        seen = set()

        for doctor in doctors:

            key = (
                doctor["hospital_id"],
                doctor["doctor_name"],
                doctor["specialization"]
            )

            if key not in seen:

                seen.add(key)

                unique_doctors.append(doctor)

        return unique_doctors


# ==========================================
# 5. DOCTOR SCRAPER TEST
# ==========================================

if __name__ == "__main__":

    import csv

    from .config import DISTRICTS, RAW_DATA_DIR

    client = ScrapingClient()

    scraper = DoctorScraper(client)

    summary = []

    try:

        print("=" * 60)
        print("DOCTOR SCRAPER TEST")
        print("=" * 60)

        for district in DISTRICTS:

            district_dir = RAW_DATA_DIR / district

            ids_file = district_dir / "hospital_ids.csv"

            if not ids_file.exists():

                ids_file = (
                    district_dir /
                    "partial_hospital_ids.csv"
                )

            if not ids_file.exists():

                print("Hospital IDs not found:", district)

                continue

            with open(
                ids_file,
                "r",
                encoding="utf-8-sig"
            ) as file:

                reader = csv.DictReader(file)

                hospital_ids = [
                    row["hospital_id"]
                    for row in reader
                ]

            if not hospital_ids:

                print("No hospital IDs:", district)

                continue

            # Test one hospital from each district

            hospital_id = hospital_ids[0]

            print("\n" + "=" * 60)
            print("District:", district)
            print("Hospital ID:", hospital_id)
            print("=" * 60)

            try:

                doctors = scraper.extract_doctors(
                    hospital_id
                )

                for index, doctor in enumerate(
                    doctors, start=1
                ):

                    print(f"\nRecord {index}")

                    print(
                        "Doctor:",
                        doctor["doctor_name"]
                        or "Not Available"
                    )

                    print(
                        "Specialization:",
                        doctor["specialization"]
                    )

                valid_doctors = [
                    doctor for doctor in doctors
                    if doctor["doctor_name"]
                ]

                unique_names = {
                    doctor["doctor_name"]
                    for doctor in valid_doctors
                }

                specializations = {
                    doctor["specialization"]
                    for doctor in doctors
                }

                missing_names = sum(
                    1 for doctor in doctors
                    if not doctor["doctor_name"]
                )

                print("\n" + "-" * 60)

                print("Total Records:", len(doctors))

                print(
                    "Doctor-Specialization Records:",
                    len(valid_doctors)
                )

                print(
                    "Unique Doctor Names:",
                    len(unique_names)
                )

                print(
                    "Total Specializations:",
                    len(specializations)
                )

                print(
                    "Specializations Without Doctor Names:",
                    missing_names
                )

                status = (
                    "SUCCESS" if doctors else "EMPTY"
                )

                print("Doctor Extraction:", status)

                summary.append({
                    "district": district,
                    "records": len(doctors),
                    "doctor_records": len(valid_doctors),
                    "status": status
                })

            except Exception as error:

                print("Doctor Extraction: FAILED")
                print("Error:", error)

                summary.append({
                    "district": district,
                    "records": 0,
                    "doctor_records": 0,
                    "status": "FAILED"
                })

                if client.blocked:

                    print("Stopping all requests.")

                    break

        # ======================================
        # 6. FINAL SUMMARY
        # ======================================

        print("\n" + "=" * 60)
        print("DOCTOR SCRAPER TEST SUMMARY")
        print("=" * 60)

        for result in summary:

            print(
                result["district"],
                "| Records:", result["records"],
                "| Doctor Records:",
                result["doctor_records"],
                "| Status:", result["status"]
            )

        print(
            "\nTotal Records:",
            sum(
                result["records"]
                for result in summary
            )
        )

        if (
            len(summary) == len(DISTRICTS)
            and all(
                result["status"] == "SUCCESS"
                for result in summary
            )
        ):

            print("Doctor Scraper Test: SUCCESS")

        else:

            print("Doctor Scraper Test: INCOMPLETE")

    finally:

        client.close()

        print("\nSession closed.")