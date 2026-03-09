"""
price_data_fetcher.py

Pipeline script to fetch, process, and save ETF constituent and price data
for modular portfolio analysis.

- Downloads ETF holdings and extracts tickers
- Fetches historical price data for constituents from Stooq
- Fetches benchmark price data (OEF, SPY) from Yahoo Finance (longer history than Stooq for ETFs)
- Supports sample data mode for reproducible testing

Author: Fatima Ezzahra Jabiri
Date created: 2026-03-03
"""

import os
import sys
from datetime import date
import yaml

# Path setup
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.abspath(os.path.join(SCRIPT_DIR, ".."))
DATA_REPO = os.path.abspath(os.path.join(SCRIPT_DIR, "..", "data"))

sys.path.append(PROJECT_ROOT)
from src.fetching_utils import *

# Load config
with open(os.path.join(PROJECT_ROOT, "config.yaml")) as f:
    cfg = yaml.safe_load(f)

USE_SAMPLE       = cfg["use_sample"]
TICKER_UNIVERSE  = cfg["universe"]
INSTRUMENT_SCOPE = cfg["instrument_scope"]
BENCHMARK_TICKERS = [cfg["universe"], cfg["benchmark"]]  # fetched from Yahoo Finance (longer history than Stooq for ETFs)
# Constituents as of DATE_TODAY
DATE_TODAY = date.today()

def main():

    if USE_SAMPLE:
        print("Running pipeline with sample data...")
        # Sample paths (adjust as needed)
        sample_json = os.path.join(DATA_REPO, "sample", "sample_tickers.json")
        sample_price_dir = os.path.join(DATA_REPO, "sample", "price_data")

        # Load sample tickers
        ticker_list = get_tickers_from_json(sample_json)
        print(f"Sample tickers loaded: {ticker_list}")
        # Here you could load sample price data, e.g. pd.read_csv for each ticker
        print(f"Sample price data should be in {sample_price_dir}")


    else:
        print("Start fetching universe constituents:\n")
        # Step 1: Download constituents of the OEF tickers as of DATE_TODAY
        saved_file_path = download_ishares_holdings(ticker=TICKER_UNIVERSE, fetch_date=DATE_TODAY, save_dir=os.path.join(DATA_REPO, "raw"))
        print(saved_file_path)
        # Step 2: Process ishares holdings. asof refers to the date the constituents data of the index is valid for. 
        df_holdings, asof = process_ishares_holdings(saved_file_path, INSTRUMENT_SCOPE)
        # Step 3: Save ishares holdings in a json file. 
        json_file_path = save_ticker_list(df_holdings, TICKER_UNIVERSE, asof=asof, save_dir=os.path.join(DATA_REPO, "processed"))
        print(f"Fetching of constituents tickers ended. Check {str(DATA_REPO)} for the constituents. ")
        print("Start Fetching price data: \n")
        ticker_list = get_tickers_from_json(json_file_path)
        # Step 4: Fetch from stooq the price data for the constituent tickers
        # Exclude benchmark tickers — those are fetched from Yahoo Finance instead
        constituent_tickers = [t for t in ticker_list if t not in BENCHMARK_TICKERS]
        price_data_repo = os.path.join(DATA_REPO, "processed", "price_data", TICKER_UNIVERSE)
        fetch_from_stooq(constituent_tickers, price_data_repo, DATE_TODAY)
        # Step 5: Fetch benchmark price data from Yahoo Finance (full history; Stooq only covers ETFs from ~2005)
        # Benchmarks are saved to the same price_data repo as constituents for a single unified source
        fetch_from_yahoo(BENCHMARK_TICKERS, price_data_repo, DATE_TODAY)
        print(f"Fetching price data completed. Check {price_data_repo} for the price data.") 

    
if __name__ == "__main__":
    
    main()    