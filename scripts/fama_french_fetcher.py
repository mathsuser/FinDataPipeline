"""
fama_french_fetcher.py

Fetches and saves Fama-French 5-factor data (monthly and daily)
directly from Kenneth French's data library.

Author: Fatima Ezzahra Jabiri
Date created: 2026-03-06
"""

import os
import sys


# Path setup
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.abspath(os.path.join(SCRIPT_DIR, ".."))
RAW_DATA_REPO = os.path.abspath(os.path.join(SCRIPT_DIR, "..", "data", "raw"))

sys.path.append(PROJECT_ROOT)
from src.fetching_utils import fetch_and_parse_french

def main():
    # Fetch and save monthly factors
    print("Fetching Fama-French monthly factors...")
    df_monthly = fetch_and_parse_french(freq="monthly", save_dir=RAW_DATA_REPO)
    print("Monthly factors saved.")

    # Fetch and save daily factors
    print("Fetching Fama-French daily factors...")
    df_daily = fetch_and_parse_french(freq="daily", save_dir=RAW_DATA_REPO)
    print("Daily factors saved.")

if __name__ == "__main__":
    main()