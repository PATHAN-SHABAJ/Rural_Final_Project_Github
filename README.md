# CUROPLUS (`RURAL_PROJECT_FINAL`)

Healthcare facility and doctor data collection, preprocessing, and service backend.

## Project Structure

- `backend/scraping/` — WJHS district, hospital, and doctor scraping pipeline
- `backend/preprocessing/` — Data cleaning and location standardization modules
- `backend/database/`, `api/`, `authentication/`, `hospital_registration/`, `scheduler/`, `ai_guidance/` — Planned backend modules
- `frontend/` — Frontend application
- `data/raw/` & `data/cleaned/` — Raw and cleaned datasets
- `tests/` — Automated tests
- `experiments/` — Prototype scripts (including the original `test.py`)

## Running the Scraper

From the repository root (`RURAL_PROJECT_FINAL`):

```bash
pip install -r backend/requirements.txt
python -m backend.scraping.main_scraper
```
