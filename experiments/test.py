import requests
from bs4 import BeautifulSoup
import pandas as pd
import re
import time
import math
from datetime import datetime
from pathlib import Path

# ==========================================
# 1. CONFIGURATION
# ==========================================

SEARCH_URL = (
    "https://wjhs.ap.gov.in/hospitalSearch.do"
)

DETAIL_URL = (
    "https://wjhs.ap.gov.in/Journalist/"
    "findHospAction.do"
)

STATE_ID = "S17"
DISTRICT_ID = "D64"
DISTRICT_NAME = "NANDHYALA"

REQUEST_DELAY = 2
TIMEOUT = 60

OUTPUT_DIR = Path("Nandhyala_Data")
OUTPUT_DIR.mkdir(exist_ok=True)

session = requests.Session()

session.headers.update({
    "User-Agent": "Mozilla/5.0"
})

HOSPITAL_COLUMNS = [
    "hospital_id",
    "hospital_name",
    "house_no",
    "street",
    "locality",
    "municipality",
    "district",
    "hospital_type",
    "established_year",
    "data_source",
    "collected_at"
]

DOCTOR_COLUMNS = [
    "hospital_id",
    "doctor_name",
    "specialization",
    "data_source",
    "collected_at"
]

FAILED_COLUMNS = [
    "hospital_id",
    "stage",
    "error"
]


# ==========================================
# 2. SEND REQUEST
# ==========================================

def fetch(url, method="GET", params=None, data=None):

    time.sleep(REQUEST_DELAY)

    response = session.request(
        method=method,
        url=url,
        params=params,
        data=data,
        timeout=TIMEOUT
    )

    response.raise_for_status()

    return BeautifulSoup(
        response.text,
        "html.parser"
    )


# ==========================================
# 3. COLLECT ALL HOSPITAL IDS
# ==========================================

def collect_hospital_ids():

    print("\nCollecting hospital IDs...")

    # Initialize session
    fetch(
        SEARCH_URL,
        params={"actionFlag": "searchPage"}
    )

    payload = {
        "state": STATE_ID,
        "district": DISTRICT_ID,
        "disMainId": "%",
        "records": "2042"
    }

    soup = fetch(
        SEARCH_URL,
        method="POST",
        params={"actionFlag": "searchPage"},
        data=payload
    )

    records = soup.find(
        "input",
        {"name": "records"}
    )

    if not records:
        raise ValueError("Record count not found")

    total_records = int(records["value"])

    total_pages = math.ceil(
        total_records / 10
    )

    print("District:", DISTRICT_NAME)
    print("Total Hospital Records:", total_records)
    print("Total Pages:", total_pages)

    # Prevent accidental statewide extraction
    if total_records > 100:
        raise ValueError(
            "Unexpected hospital count. "
            "Check district filter."
        )

    if total_records == 0:
        raise ValueError("No hospital records found")

    payload["records"] = str(total_records)

    all_ids = set()

    for page in range(1, total_pages + 1):

        if page == 1:

            page_soup = soup

        else:

            page_soup = fetch(
                SEARCH_URL,
                method="POST",
                params={
                    "actionFlag": "paging",
                    "pageNo": page
                },
                data=payload
            )

        page_ids = set()

        for link in page_soup.find_all(
            "a", href=True
        ):

            match = re.search(
                r"OpenHospInfo\('([^']+)'",
                link["href"]
            )

            if match:
                page_ids.add(match.group(1))

        new_ids = page_ids - all_ids

        all_ids.update(page_ids)

        print(
            f"Page {page}/{total_pages} | "
            f"Found: {len(page_ids)} | "
            f"New: {len(new_ids)}"
        )

    if len(all_ids) != total_records:

        raise ValueError(
            f"Expected {total_records} IDs, "
            f"but collected {len(all_ids)}"
        )

    hospital_ids = sorted(all_ids)

    pd.DataFrame({
        "hospital_id": hospital_ids
    }).to_csv(
        OUTPUT_DIR / "hospital_ids.csv",
        index=False,
        encoding="utf-8-sig"
    )

    print(
        "\nTotal Unique Hospital IDs:",
        len(hospital_ids)
    )

    return hospital_ids


# ==========================================
# 4. FETCH HOSPITAL DETAIL PAGE
# ==========================================

def get_hospital_page(action, hospital_id):

    return fetch(
        DETAIL_URL,
        params={
            "actionFlag": action,
            "hospId": hospital_id
        }
    )


# ==========================================
# 5. EXTRACT HOSPITAL DETAILS
# ==========================================

def extract_hospital(hospital_id):

    soup = get_hospital_page(
        "getHospInfo",
        hospital_id
    )

    hospital = {
        "hospital_id": hospital_id
    }

    fields = {
        "Hospital Name:": "hospital_name",
        "House No:": "house_no",
        "Street:": "street",
        "City/Town/Village:": "locality",
        "Mandal/Municipality:": "municipality",
        "District:": "district",
        "Hospital Type:": "hospital_type",
        "Year of Establishment:": "established_year"
    }

    for column in fields.values():

        hospital[column] = None

    for row in soup.find_all("tr"):

        cells = row.find_all(
            ["td", "th"],
            recursive=False
        )

        if not cells:
            continue

        # Skip nested tables
        if any(cell.find("table") for cell in cells):
            continue

        values = [
            cell.get_text(
                separator=" ",
                strip=True
            )
            for cell in cells
        ]

        text = " ".join(values)

        for label, column in fields.items():

            if text.startswith(label):

                value = text[len(label):].strip()

                hospital[column] = value or None

    if not hospital["hospital_name"]:

        raise ValueError(
            "Hospital name not found"
        )

    # Validate district
    district = hospital["district"]

    if not district or district.upper() != DISTRICT_NAME:

        raise ValueError(
            f"Unexpected district: {district}"
        )

    hospital["data_source"] = "WJHS"

    hospital["collected_at"] = (
        datetime.now().astimezone().isoformat()
    )

    return hospital


# ==========================================
# 6. EXTRACT DOCTORS AND SPECIALIZATIONS
# ==========================================

def extract_doctors(hospital_id):

    soup = get_hospital_page(
        "getHospSplty",
        hospital_id
    )

    doctors = []

    header_found = False

    collected_at = (
        datetime.now().astimezone().isoformat()
    )

    invalid_names = {
        "",
        "NOT AVAILABLE",
        "DR",
        "DR.",
        "NA",
        "N/A",
        "--NA--",
        "NONE",
        "NULL",
        "-"
    }

    for table in soup.find_all("table"):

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
                strip=True
            )

            if specialization == "Hospital Specialities:":

                header_found = True

                continue

            if not header_found:
                continue

            specialization = " ".join(
                specialization.split()
            )

            if not specialization:
                continue

            names = cells[1].get_text(
                separator="|",
                strip=True
            ).split("|")

            for name in names:

                name = " ".join(name.split())

                if name.upper() in invalid_names:
                    continue

                doctors.append({
                    "hospital_id": hospital_id,
                    "doctor_name": name,
                    "specialization": specialization,
                    "data_source": "WJHS",
                    "collected_at": collected_at
                })

    if not header_found:

        raise ValueError(
            "Specialities table not found"
        )

    return doctors


# ==========================================
# 7. SAVE CSV FILES
# ==========================================

def save_data(hospitals, doctors, failures):

    hospital_df = pd.DataFrame(
        hospitals,
        columns=HOSPITAL_COLUMNS
    )

    doctor_df = pd.DataFrame(
        doctors,
        columns=DOCTOR_COLUMNS
    )

    failed_df = pd.DataFrame(
        failures,
        columns=FAILED_COLUMNS
    )

    hospital_df = hospital_df.drop_duplicates(
        subset=["hospital_id"]
    )

    doctor_df = doctor_df.drop_duplicates(
        subset=[
            "hospital_id",
            "doctor_name",
            "specialization"
        ]
    )

    hospital_df.to_csv(
        OUTPUT_DIR / "raw_hospitals.csv",
        index=False,
        encoding="utf-8-sig"
    )

    doctor_df.to_csv(
        OUTPUT_DIR / "raw_doctors.csv",
        index=False,
        encoding="utf-8-sig"
    )

    failed_df.to_csv(
        OUTPUT_DIR / "failed_records.csv",
        index=False,
        encoding="utf-8-sig"
    )

    return hospital_df, doctor_df, failed_df


# ==========================================
# 8. DATA QUALITY REPORT
# ==========================================

def generate_quality_report(hospital_df):

    quality_report = []

    missing_values = {
        "",
        "--NA--",
        "NA",
        "N/A",
        "NONE",
        "NULL",
        "NOT AVAILABLE",
        "-"
    }

    for column in HOSPITAL_COLUMNS:

        normalized = (
            hospital_df[column]
            .fillna("")
            .astype(str)
            .str.strip()
            .str.upper()
        )

        missing = normalized.isin(
            missing_values
        ).sum()

        total = len(hospital_df)

        available = total - missing

        percentage = (
            available / total * 100
            if total > 0 else 0
        )

        quality_report.append({
            "column": column,
            "total_records": total,
            "available_values": available,
            "missing_values": missing,
            "completeness_percentage": round(
                percentage, 2
            )
        })

    quality_df = pd.DataFrame(
        quality_report
    )

    quality_df.to_csv(
        OUTPUT_DIR / "data_quality_report.csv",
        index=False,
        encoding="utf-8-sig"
    )

    return quality_df


# ==========================================
# 9. MAIN EXTRACTION
# ==========================================

def main():

    start_time = time.time()

    print("=" * 65)
    print("CUROPLUS - NANDHYALA DATA COLLECTION")
    print("=" * 65)

    hospital_ids = collect_hospital_ids()

    all_hospitals = []
    all_doctors = []
    failed_records = []

    complete_hospitals = set()
    hospitals_without_doctors = []

    total = len(hospital_ids)

    for index, hospital_id in enumerate(
        hospital_ids,
        start=1
    ):

        print("\n" + "=" * 65)

        print(f"Processing {index}/{total}")

        print("Hospital ID:", hospital_id)

        # ----------------------------------
        # Hospital extraction
        # ----------------------------------

        try:

            hospital = extract_hospital(
                hospital_id
            )

            all_hospitals.append(hospital)

            print(
                "Hospital:",
                hospital["hospital_name"]
            )

            print(
                "Hospital Type:",
                hospital["hospital_type"]
            )

            print(
                "Municipality:",
                hospital["municipality"]
            )

        except requests.HTTPError as error:

            failed_records.append({
                "hospital_id": hospital_id,
                "stage": "hospital_extraction",
                "error": str(error)
            })

            save_data(
                all_hospitals,
                all_doctors,
                failed_records
            )

            if error.response.status_code in [403, 429]:
                print("Access restricted. Stopping.")
                break

            print("Hospital Extraction: FAILED")
            continue

        except Exception as error:

            failed_records.append({
                "hospital_id": hospital_id,
                "stage": "hospital_extraction",
                "error": str(error)
            })

            print("Hospital Extraction: FAILED")
            print("Error:", error)

            save_data(
                all_hospitals,
                all_doctors,
                failed_records
            )

            continue

        # ----------------------------------
        # Doctor extraction
        # ----------------------------------

        try:

            doctors = extract_doctors(
                hospital_id
            )

            all_doctors.extend(doctors)

            complete_hospitals.add(hospital_id)

            print(
                "Doctor-Speciality Records:",
                len(doctors)
            )

            if not doctors:

                hospitals_without_doctors.append({
                    "hospital_id": hospital_id,
                    "hospital_name": hospital[
                        "hospital_name"
                    ]
                })

                print("Warning: No valid doctors listed")

            print("Status: SUCCESS")

        except requests.HTTPError as error:

            failed_records.append({
                "hospital_id": hospital_id,
                "stage": "doctor_extraction",
                "error": str(error)
            })

            save_data(
                all_hospitals,
                all_doctors,
                failed_records
            )

            if error.response.status_code in [403, 429]:
                print("Access restricted. Stopping.")
                break

            print("Status: PARTIAL SUCCESS")

        except Exception as error:

            failed_records.append({
                "hospital_id": hospital_id,
                "stage": "doctor_extraction",
                "error": str(error)
            })

            print("Status: PARTIAL SUCCESS")
            print("Error:", error)

        # Save progress after every hospital
        save_data(
            all_hospitals,
            all_doctors,
            failed_records
        )

    # ======================================
    # 10. FINAL DATA STORAGE
    # ======================================

    hospital_df, doctor_df, failed_df = save_data(
        all_hospitals,
        all_doctors,
        failed_records
    )

    quality_df = generate_quality_report(
        hospital_df
    )

    pd.DataFrame(
        hospitals_without_doctors,
        columns=[
            "hospital_id",
            "hospital_name"
        ]
    ).to_csv(
        OUTPUT_DIR / "hospitals_without_doctors.csv",
        index=False,
        encoding="utf-8-sig"
    )

    distinct_doctor_pairs = len(
        doctor_df.drop_duplicates(
            subset=[
                "hospital_id",
                "doctor_name"
            ]
        )
    )

    unique_specializations = (
        doctor_df["specialization"].nunique()
    )

    success_rate = (
        len(complete_hospitals) / total
    ) * 100

    elapsed_time = time.time() - start_time

    # ======================================
    # 11. FINAL SUMMARY
    # ======================================

    print("\n" + "=" * 65)
    print("FINAL EXTRACTION SUMMARY")
    print("=" * 65)

    print("District:", DISTRICT_NAME)

    print("Total Hospital IDs:", total)

    print(
        "Hospital Details Collected:",
        len(hospital_df)
    )

    print(
        "Complete Extractions:",
        len(complete_hospitals)
    )

    print(
        "Incomplete Extractions:",
        total - len(complete_hospitals)
    )

    print(
        "Failed Extraction Records:",
        len(failed_df)
    )

    print(
        "Hospitals Without Valid Doctors:",
        len(hospitals_without_doctors)
    )

    print(
        "Doctor-Speciality Records:",
        len(doctor_df)
    )

    print(
        "Distinct Hospital-Doctor Name Pairs:",
        distinct_doctor_pairs
    )

    print(
        "Unique Specializations:",
        unique_specializations
    )

    print(
        f"Extraction Success Rate: "
        f"{success_rate:.2f}%"
    )

    print(
        f"Execution Time: "
        f"{elapsed_time / 60:.2f} minutes"
    )

    print("\n--- DATA QUALITY REPORT ---\n")

    print(
        quality_df.to_string(index=False)
    )

    print("\nOutput Folder:", OUTPUT_DIR.resolve())

    print("=" * 65)


# ==========================================
# 12. START PROGRAM
# ==========================================

if __name__ == "__main__":

    try:
        main()

    except Exception as error:
        print("Extraction stopped:", error)

    finally:
        session.close()