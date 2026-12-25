import time
import requests

from bs4 import BeautifulSoup

from .config import (
    HEADERS,
    REQUEST_DELAY,
    TIMEOUT,
    MAX_RETRIES,
    RETRY_DELAY,
    STOP_STATUS_CODES
)


class ScrapingClient:

    def __init__(self):

        self.session = requests.Session()

        self.session.headers.update(HEADERS)

        self.blocked = False

    def fetch(self, url, method="GET",
              params=None, data=None):

        if self.blocked:
            raise RuntimeError(
                "Requests stopped due to access restriction."
            )

        for attempt in range(1, MAX_RETRIES + 1):

            try:

                time.sleep(REQUEST_DELAY)

                response = self.session.request(
                    method=method,
                    url=url,
                    params=params,
                    data=data,
                    timeout=TIMEOUT
                )

                if response.status_code in STOP_STATUS_CODES:

                    self.blocked = True

                    print(
                        "Access restricted:",
                        response.status_code
                    )

                    response.raise_for_status()

                response.raise_for_status()

                return BeautifulSoup(
                    response.text,
                    "html.parser"
                )

            except requests.exceptions.RequestException as error:

                if self.blocked:
                    raise

                if isinstance(
                    error, requests.exceptions.HTTPError
                ):
                    status = error.response.status_code

                    if status not in {500, 502, 503, 504}:
                        raise

                print(
                    f"Attempt {attempt}/{MAX_RETRIES} failed:",
                    error
                )

                if attempt == MAX_RETRIES:
                    raise

                time.sleep(RETRY_DELAY)

    def close(self):

        self.session.close()


# ==========================================
# CLIENT TEST
# ==========================================

if __name__ == "__main__":

    from .config import SEARCH_URL

    client = ScrapingClient()

    try:

        print("Connecting to WJHS portal...")

        soup = client.fetch(
            SEARCH_URL,
            params={
                "actionFlag": "searchPage"
            }
        )

        records = soup.find(
            "input",
            {"name": "records"}
        )

        if records and records.get("value"):

            print("Connection: SUCCESS")

            print(
                "Total Hospital Records:",
                records["value"]
            )

            print("HTML Parsing: SUCCESS")

            print("Client Test: SUCCESS")

        else:

            print("Expected hospital data not found.")

            print("Client Test: FAILED")

    except Exception as error:

        print("Client Test: FAILED")

        print("Error:", error)

    finally:

        client.close()

        print("Session closed.")