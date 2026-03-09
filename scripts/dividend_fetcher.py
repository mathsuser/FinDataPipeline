"""
dividend_fetcher.py

Fetches dividend history for a list of tickers from stockanalysis.com.

How it works:
- Each dividend page (e.g. stockanalysis.com/stocks/aapl/dividend/) embeds
  the full dividend history as JavaScript data inside the HTML.
- We fetch the raw HTML with requests, extract the data block using regex,
  convert it to valid JSON, and parse it into a DataFrame.
- No API key or login is required — the data is publicly visible.

Anti-blocking measures used:
- Random sleep between requests (mimics human browsing pace)
- Realistic browser User-Agent header (avoids bot fingerprint)
- Single requests.Session reused across all tickers (fewer TCP handshakes)
- One ticker at a time — no parallel bursts

Author: Fatima Ezzahra Jabiri
Date created: 2026-03-08
"""

import os
import sys
import json
import time
import random
import glob
from datetime import date

import requests
import yaml
from dotenv import load_dotenv



# ---------------------------------------------------------------------------
# Path setup — same pattern as other scripts in this project
# ---------------------------------------------------------------------------
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.abspath(os.path.join(SCRIPT_DIR, ".."))
DATA_REPO = os.path.abspath(os.path.join(SCRIPT_DIR, "..", "data"))

load_dotenv(os.path.join(PROJECT_ROOT, ".env"))

sys.path.append(PROJECT_ROOT)
from src.fetching_utils import get_tickers_from_json, load_cookies_into_session, fetch_dividend_history

# Load config
with open(os.path.join(PROJECT_ROOT, "config.yaml")) as f:
    cfg = yaml.safe_load(f)

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
USE_SAMPLE      = cfg["use_sample"]
TICKER_UNIVERSE = cfg["universe"]
DATE_TODAY = date.today()

# Where to save the output CSVs
# Structure: data/processed/dividend_data/OEF/2026-03-08/AAPL.csv
SAVE_DIR = os.path.join(
    DATA_REPO, "processed", "dividend_data", TICKER_UNIVERSE, str(DATE_TODAY)
)

# Dynamically find the most recent tickers JSON in data/processed/
_json_files = glob.glob(os.path.join(DATA_REPO, "processed", "*.json"))
if not _json_files:
    raise FileNotFoundError(f"No tickers JSON found in {os.path.join(DATA_REPO, 'processed')}")
TICKERS_JSON = max(_json_files, key=os.path.getmtime)

# Sample repos
SAMPLE_DATA_REPO     = os.path.join(DATA_REPO, "sample")
SAMPLE_TICKERS_JSON  = os.path.join(SAMPLE_DATA_REPO, "sample_tickers.json")
SAMPLE_DIVIDEND_DIR  = os.path.join(SAMPLE_DATA_REPO, "dividend_data")

# Path to your exported cookies JSON file — loaded from .env, never hardcoded
# Add this line to FinDataPipeline/.env:  SA_COOKIES_FILE=/path/to/sa_cookies.json
COOKIES_FILE = os.getenv("SA_COOKIES_FILE")

# Polite delay range between requests (in seconds).
MIN_SLEEP = 2
MAX_SLEEP = 5


# ---------------------------------------------------------------------------
# Main pipeline
# ---------------------------------------------------------------------------

def main():

    if USE_SAMPLE:
        print("Running dividend fetcher with sample tickers (no cookies — 5-year public data)...\n")

        with open(SAMPLE_TICKERS_JSON, "r") as f:
            data = json.load(f)
        ticker_list = data["tickers"]
        print(f"Sample tickers: {ticker_list}")

        os.makedirs(SAMPLE_DIVIDEND_DIR, exist_ok=True)
        print(f"Saving sample dividend CSVs to: {SAMPLE_DIVIDEND_DIR}\n")

        session = requests.Session()
        # No cookies — intentionally uses only publicly visible 5-year history

        failed = []

        for i, ticker in enumerate(ticker_list, start=1):
            print(f"[{i}/{len(ticker_list)}] Fetching {ticker}...", end=" ")
            df = fetch_dividend_history(ticker, session)
            if df.empty:
                print("skipped (no data)")
                failed.append(ticker)
            else:
                save_path = os.path.join(SAMPLE_DIVIDEND_DIR, f"{ticker}.csv")
                df.to_csv(save_path, index=False)
                print(f"saved ({len(df)} rows)")
            sleep_time = random.uniform(MIN_SLEEP, MAX_SLEEP)
            time.sleep(sleep_time)

        print(f"\nSample done. {len(ticker_list) - len(failed)}/{len(ticker_list)} tickers saved.")
        if failed:
            print(f"No dividend data found for: {failed}")
        return

    else:
        # Load tickers from the OEF holdings JSON
        ticker_list = get_tickers_from_json(TICKERS_JSON)
        print(f"Loaded {len(ticker_list)} tickers from {TICKERS_JSON}")

        # Create output directory
        os.makedirs(SAVE_DIR, exist_ok=True)
        print(f"Saving dividend CSVs to: {SAVE_DIR}\n")

        # A requests.Session reuses the underlying TCP connection across requests.
        # This is faster and looks more like a real browser than opening a new
        # connection for every single ticker.
        session = requests.Session()

        # Inject the auth cookies so the server recognises us as a logged-in user
        load_cookies_into_session(session, COOKIES_FILE)

        failed = []

        for i, ticker in enumerate(ticker_list, start=1):
            print(f"[{i}/{len(ticker_list)}] Fetching {ticker}...", end=" ")

            df = fetch_dividend_history(ticker, session)

            if df.empty:
                print("skipped (no data)")
                failed.append(ticker)
            else:
                save_path = os.path.join(SAVE_DIR, f"{ticker}.csv")
                df.to_csv(save_path, index=False)
                print(f"saved ({len(df)} rows)")

            # Polite random delay between requests.
            # time.sleep() pauses execution for the given number of seconds.
            # random.uniform() picks a random float between MIN_SLEEP and MAX_SLEEP.
            sleep_time = random.uniform(MIN_SLEEP, MAX_SLEEP)
            time.sleep(sleep_time)

        # Summary
        print(f"\nDone. {len(ticker_list) - len(failed)}/{len(ticker_list)} tickers saved.")
        if failed:
            failed_path = os.path.join(SAVE_DIR, "failed_tickers.txt")
            with open(failed_path, "w") as f:
                f.write("\n".join(failed))
            print(f"Failed tickers saved to: {failed_path}")


if __name__ == "__main__":
    main()
