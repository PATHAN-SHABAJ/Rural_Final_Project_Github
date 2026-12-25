from pathlib import Path

# ==========================================
# 1. PROJECT PATHS
# ==========================================

BASE_DIR = Path(__file__).resolve().parents[2]

DATA_DIR = BASE_DIR / "data"

RAW_DATA_DIR = DATA_DIR / "raw"

CLEANED_DATA_DIR = DATA_DIR / "cleaned"


# ==========================================
# 2. GOVERNMENT PORTAL URLS
# ==========================================

SEARCH_URL = (
    "https://wjhs.ap.gov.in/hospitalSearch.do"
)

DETAIL_URL = (
    "https://wjhs.ap.gov.in/Journalist/"
    "findHospAction.do"
)


# ==========================================
# 3. STATE CONFIGURATION
# ==========================================

STATE_ID = "S17"

STATE_NAME = "ANDHRA PRADESH"


# ==========================================
# 4. DISTRICT CONFIGURATION
# ==========================================

DISTRICTS = {
    "kurnool": {
        "id": "23",
        "portal_name": "KURNOOL",
        "display_name": "Kurnool"
    },

    "nandyal": {
        "id": "D64",
        "portal_name": "NANDHYALA",
        "display_name": "Nandyal"
    },

    "anantapur": {
        "id": "22",
        "portal_name": "ANANTHAPURAMU",
        "display_name": "Anantapur"
    }
}


# ==========================================
# 5. REQUEST SETTINGS
# ==========================================

REQUEST_DELAY = 2

TIMEOUT = 60

MAX_RETRIES = 3

RETRY_DELAY = 5

RECORDS_PER_PAGE = 10

HEADERS = {
    "User-Agent": "Mozilla/5.0"
}

STOP_STATUS_CODES = {403, 429}

DATA_SOURCE = "WJHS"


# ==========================================
# 6. HOSPITAL DATA COLUMNS
# ==========================================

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


# ==========================================
# 7. DOCTOR DATA COLUMNS
# ==========================================

DOCTOR_COLUMNS = [
    "hospital_id",
    "doctor_name",
    "specialization",
    "data_source",
    "collected_at"
]


# ==========================================
# 8. FAILED RECORD COLUMNS
# ==========================================

FAILED_COLUMNS = [
    "hospital_id",
    "stage",
    "error"
]


# ==========================================
# 9. MISSING VALUES
# ==========================================

MISSING_VALUES = {
    "",
    "--NA--",
    "NA",
    "N/A",
    "NONE",
    "NULL",
    "NOT AVAILABLE",
    "-"
}

INVALID_DOCTOR_NAMES = MISSING_VALUES | {
    "DR",
    "DR."
}


# ==========================================
# 10. CREATE DATA DIRECTORIES
# ==========================================

def create_data_directories():

    for district in DISTRICTS:

        raw_path = RAW_DATA_DIR / district

        raw_path.mkdir(
            parents=True,
            exist_ok=True
        )


# ==========================================
# 11. CONFIGURATION TEST
# ==========================================

if __name__ == "__main__":

    create_data_directories()

    print("=" * 50)
    print("CUROPLUS CONFIGURATION")
    print("=" * 50)

    print("Project Directory:", BASE_DIR)

    print("State:", STATE_NAME)

    print("Total Districts:", len(DISTRICTS))

    print("\nConfigured Districts:")

    for district, details in DISTRICTS.items():

        print(
            details["display_name"],
            "| ID:",
            details["id"]
        )

    print("\nRaw Data Directory:", RAW_DATA_DIR)

    print("Cleaned Data Directory:", CLEANED_DATA_DIR)

    print("\nData folders created successfully.")

    print("Configuration: SUCCESS")

    print("=" * 50)

DISTRICTS['kadapa'] = {'id': '21', 'portal_name': 'YSR KADAPA', 'display_name': 'Kadapa'}
