import re

from backend.scraping.client import ScrapingClient
from backend.scraping.config import SEARCH_URL, STATE_ID

client = ScrapingClient()

try:

    initial_soup = client.fetch(
        SEARCH_URL,
        params={"actionFlag": "searchPage"}
    )

    records = initial_soup.find(
        "input", {"name": "records"}
    )

    payload = {
        "state": STATE_ID,
        "district": "23",
        "disMainId": "%",
        "records": records["value"]
    }

    soup = client.fetch(
        SEARCH_URL,
        method="POST",
        params={"actionFlag": "searchPage"},
        data=payload
    )

    payload["records"] = soup.find(
        "input", {"name": "records"}
    )["value"]

    page_soup = client.fetch(
        SEARCH_URL,
        method="POST",
        params={
            "actionFlag": "paging",
            "pageNo": 5
        },
        data=payload
    )

    hospital_ids = []

    print("\nKURNOOL - PAGE 5")
    print("=" * 60)

    for link in page_soup.find_all("a", href=True):

        href = link["href"]

        if "OpenHospInfo" in href:

            print("Hospital Name:", link.get_text(strip=True))
            print("Link:", href)

            match = re.search(
                r"OpenHospInfo\('([^']+)'",
                href
            )

            if match:
                hospital_ids.append(match.group(1))
                print("Hospital ID:", match.group(1))
            else:
                print("Hospital ID: EXTRACTION FAILED")

            print("-" * 60)

    print("\nTotal Extracted IDs:", len(hospital_ids))
    print("Unique IDs:", len(set(hospital_ids)))

    print("\nDuplicate IDs:")

    duplicates = {
        hospital_id
        for hospital_id in hospital_ids
        if hospital_ids.count(hospital_id) > 1
    }

    print(duplicates)

    print("\nPAGE 5 TABLE ROWS:")

    for row in page_soup.find_all("tr"):

        if row.find("table"):
            continue

        print(row.get_text(" | ", strip=True))
        

finally:

    client.close()
    print("\nDETAILED ROW INSPECTION")
    print("=" * 60)

    for row in page_soup.find_all("tr"):

        if row.find("table"):
            continue

        cells = row.find_all("td", recursive=False)

        if not cells:
            continue

        print("\nRow HTML:")
        print(row.prettify())
        print("-" * 60)