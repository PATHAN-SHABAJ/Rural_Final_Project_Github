import re
import math
import csv
import json

from datetime import datetime

from .config import (
    SEARCH_URL,
    STATE_ID,
    DISTRICTS,
    RECORDS_PER_PAGE,
    RAW_DATA_DIR
)

from .client import ScrapingClient


class DistrictScraper:

    def __init__(self, client):

        self.client = client

    # ==========================================
    # 1. EXTRACT HOSPITAL IDs
    # ==========================================

    def extract_hospital_ids(self, soup):

        hospital_ids = set()

        for link in soup.find_all("a", href=True):

            match = re.search(
                r"OpenHospInfo\('([^']+)'",
                link["href"]
            )

            if match:
                hospital_ids.add(match.group(1))

        return hospital_ids

    # ==========================================
    # 2. COLLECT DISTRICT HOSPITAL IDs
    # ==========================================

    def collect_hospital_ids(self, district):

        if district not in DISTRICTS:
            raise ValueError(
                f"District not configured: {district}"
            )

        district_info = DISTRICTS[district]

        print("\n" + "=" * 50)
        print("District:", district_info["display_name"])
        print("District ID:", district_info["id"])
        print("=" * 50)

        initial_soup = self.client.fetch(
            SEARCH_URL,
            params={"actionFlag": "searchPage"}
        )

        initial_records = initial_soup.find(
            "input", {"name": "records"}
        )

        if not initial_records:
            raise ValueError(
                "Initial record count not found."
            )

        payload = {
            "state": STATE_ID,
            "district": district_info["id"],
            "disMainId": "%",
            "records": initial_records["value"]
        }

        soup = self.client.fetch(
            SEARCH_URL,
            method="POST",
            params={"actionFlag": "searchPage"},
            data=payload
        )

        records = soup.find(
            "input", {"name": "records"}
        )

        if not records:
            raise ValueError(
                "District record count not found."
            )

        total_records = int(records["value"])

        if total_records <= 0:
            raise ValueError(
                "No hospital records found."
            )

        total_pages = math.ceil(
            total_records / RECORDS_PER_PAGE
        )

        payload["records"] = str(total_records)

        print("Total Hospitals:", total_records)
        print("Total Pages:", total_pages)

        all_hospital_ids = set()
        page_warnings = []

        # ======================================
        # 3. PAGINATION
        # ======================================

        for page in range(1, total_pages + 1):

            if page == 1:

                page_soup = soup

            else:

                page_soup = self.client.fetch(
                    SEARCH_URL,
                    method="POST",
                    params={
                        "actionFlag": "paging",
                        "pageNo": page
                    },
                    data=payload
                )

            page_ids = self.extract_hospital_ids(
                page_soup
            )

            expected_on_page = min(
                RECORDS_PER_PAGE,
                total_records -
                ((page - 1) * RECORDS_PER_PAGE)
            )

            if len(page_ids) != expected_on_page:

                warning = {
                    "page": page,
                    "expected": expected_on_page,
                    "collected": len(page_ids)
                }

                page_warnings.append(warning)

                print(
                    f"WARNING: Page {page} expected "
                    f"{expected_on_page} IDs, "
                    f"found {len(page_ids)}"
                )

            all_hospital_ids.update(page_ids)

            print(
                f"Page {page}/{total_pages}",
                f"| IDs Found: {len(page_ids)}",
                f"| Total Collected: "
                f"{len(all_hospital_ids)}"
            )

        # ======================================
        # 4. VALIDATION
        # ======================================

        hospital_ids = sorted(all_hospital_ids)

        collected_count = len(hospital_ids)

        missing_count = max(
            total_records - collected_count, 0
        )

        if collected_count == 0:

            status = "FAILED"

        elif (
            collected_count == total_records
            and not page_warnings
        ):

            status = "SUCCESS"

        else:

            status = "PARTIAL"

        report = {
            "district": district,
            "expected_records": total_records,
            "collected_records": collected_count,
            "missing_records": missing_count,
            "status": status,
            "page_warnings": page_warnings,
            "collected_at": (
                datetime.now().astimezone().isoformat()
            )
        }

        print("\nExpected Hospitals:", total_records)
        print("Collected Hospitals:", collected_count)
        print("Missing Hospitals:", missing_count)
        print("Collection Status:", status)

        return hospital_ids, report

    # ==========================================
    # 5. SAVE HOSPITAL IDs AND REPORT
    # ==========================================

    def save_results(self, district, hospital_ids, report):

        output_dir = RAW_DATA_DIR / district

        output_dir.mkdir(
            parents=True,
            exist_ok=True
        )

        report_file = (
            output_dir / "district_collection_report.json"
        )

        # Preserve an existing complete dataset
        # when a new collection is partial.

        if report["status"] == "SUCCESS":

            output_file = output_dir / "hospital_ids.csv"

        elif report["status"] == "PARTIAL":

            output_file = (
                output_dir / "partial_hospital_ids.csv"
            )

        else:

            output_file = None

        if output_file is not None:

            with open(
                output_file,
                "w",
                newline="",
                encoding="utf-8-sig"
            ) as file:

                writer = csv.writer(file)

                writer.writerow(["hospital_id"])

                for hospital_id in hospital_ids:

                    writer.writerow([hospital_id])

            print("IDs Saved:", output_file)

        with open(
            report_file,
            "w",
            encoding="utf-8"
        ) as file:

            json.dump(report, file, indent=4)

        print("Report Saved:", report_file)


# ==========================================
# 6. DISTRICT SCRAPER TEST
# ==========================================

if __name__ == "__main__":

    import argparse

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--district",
        choices=list(DISTRICTS.keys()),
        default=None
    )

    args = parser.parse_args()

    selected_districts = (
        [args.district]
        if args.district
        else list(DISTRICTS.keys())
    )

    client = ScrapingClient()

    scraper = DistrictScraper(client)

    summary = []

    try:

        for district in selected_districts:

            try:

                hospital_ids, report = (
                    scraper.collect_hospital_ids(district)
                )

                scraper.save_results(
                    district,
                    hospital_ids,
                    report
                )

                summary.append(report)

            except Exception as error:

                print("District Failed:", district)
                print("Error:", error)

                report = {
                    "district": district,
                    "expected_records": None,
                    "collected_records": 0,
                    "missing_records": None,
                    "status": "FAILED",
                    "error": str(error),
                    "collected_at": (
                        datetime.now().astimezone().isoformat()
                    )
                }

                summary.append(report)

                scraper.save_results(
                    district, [], report
                )

                if client.blocked:

                    print("Stopping all requests.")

                    break

        print("\n" + "=" * 50)
        print("DISTRICT COLLECTION SUMMARY")
        print("=" * 50)

        for report in summary:

            print(
                report["district"],
                "| Collected:",
                report["collected_records"],
                "| Status:",
                report["status"]
            )

        total = sum(
            report["collected_records"]
            for report in summary
        )

        print("\nTotal Hospital IDs:", total)

        if (
            len(summary) == len(selected_districts)
            and all(
                report["status"] == "SUCCESS"
                for report in summary
            )
        ):

            print("District Scraper Test: SUCCESS")

        else:

            print("District Scraper Test: INCOMPLETE")

    finally:

        client.close()

        print("Session closed.")