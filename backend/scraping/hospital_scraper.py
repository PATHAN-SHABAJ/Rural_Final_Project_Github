from datetime import datetime

from .config import (
    DETAIL_URL,
    DISTRICTS,
    HOSPITAL_COLUMNS,
    DATA_SOURCE
)

from .client import ScrapingClient


class HospitalScraper:

    def __init__(self, client):

        self.client = client

        self.fields = {
            "Hospital Name:": "hospital_name",
            "House No:": "house_no",
            "Street:": "street",
            "City/Town/Village:": "locality",
            "Mandal/Municipality:": "municipality",
            "District:": "district",
            "Hospital Type:": "hospital_type",
            "Year of Establishment:": "established_year"
        }

    # ==========================================
    # 1. FETCH HOSPITAL DETAILS PAGE
    # ==========================================

    def fetch_hospital_page(self, hospital_id):

        return self.client.fetch(
            DETAIL_URL,
            params={
                "actionFlag": "getHospInfo",
                "hospId": hospital_id
            }
        )

    # ==========================================
    # 2. EXTRACT HOSPITAL DETAILS
    # ==========================================

    def extract_hospital(self, hospital_id, district):

        if district not in DISTRICTS:

            raise ValueError(
                f"District not configured: {district}"
            )

        soup = self.fetch_hospital_page(hospital_id)

        hospital = {
            column: None
            for column in HOSPITAL_COLUMNS
        }

        hospital["hospital_id"] = hospital_id

        for row in soup.find_all("tr"):

            cells = row.find_all(
                ["td", "th"],
                recursive=False
            )

            if not cells:
                continue

            # Ignore nested tables

            if any(
                cell.find("table")
                for cell in cells
            ):
                continue

            values = [
                cell.get_text(
                    separator=" ",
                    strip=True
                )
                for cell in cells
            ]

            text = " ".join(values)

            for label, column in self.fields.items():

                if text.startswith(label):

                    value = text[len(label):].strip()

                    hospital[column] = value or None

        # ======================================
        # 3. VALIDATE REQUIRED FIELDS
        # ======================================

        if not hospital["hospital_name"]:

            raise ValueError(
                f"Hospital name not found: {hospital_id}"
            )

        if not hospital["district"]:

            raise ValueError(
                f"District not found: {hospital_id}"
            )

        expected_district = DISTRICTS[district]["portal_name"]

        actual_district = hospital["district"].strip().upper()

        if actual_district != expected_district.upper():

            raise ValueError(
                f"District mismatch for {hospital_id}. "
                f"Expected: {expected_district}, "
                f"Found: {actual_district}"
            )

        # ======================================
        # 4. ADD SOURCE INFORMATION
        # ======================================

        hospital["data_source"] = DATA_SOURCE

        hospital["collected_at"] = (
            datetime.now().astimezone().isoformat()
        )

        return hospital


# ==========================================
# 5. HOSPITAL SCRAPER TEST
# ==========================================

if __name__ == "__main__":

    import csv

    from .config import RAW_DATA_DIR

    client = ScrapingClient()

    scraper = HospitalScraper(client)

    try:

        print("=" * 60)
        print("HOSPITAL SCRAPER TEST")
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

                print(
                    f"\nHospital IDs not found: {district}"
                )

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

                print(
                    f"No hospital IDs available: {district}"
                )

                continue

            # Test one hospital from each district

            hospital_id = hospital_ids[0]

            print("\n" + "=" * 60)
            print("District:", district)
            print("Hospital ID:", hospital_id)
            print("=" * 60)

            try:

                hospital = scraper.extract_hospital(
                    hospital_id,
                    district
                )

                for key, value in hospital.items():

                    print(f"{key}: {value}")

                print("\nHospital Extraction: SUCCESS")

            except Exception as error:

                print("Hospital Extraction: FAILED")
                print("Error:", error)

                if client.blocked:

                    print("Stopping all requests.")

                    break

    finally:

        client.close()

        print("\nSession closed.")