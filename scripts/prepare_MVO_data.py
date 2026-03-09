"""
prepare_MVO_data.py

Prepares full-history returns, price data, and Fama-French factors for MVO analysis.
Date range is not fixed — START_DATE and END_DATE are derived at runtime from the
earliest and most recent available price data, so outputs always reflect the full
history present in the price data repository.

Loads tickers and price data, computes returns, aligns all outputs to a common
index, and saves to the returns data repository.
Supports sample data mode for reproducible testing.

Author: Fatima Ezzahra Jabiri
Date created: 2026-03-03
"""

import os
import sys
import glob
import warnings
import json
import yaml

# Path setup
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.abspath(os.path.join(SCRIPT_DIR, ".."))
DATA_REPO = os.path.abspath(os.path.join(SCRIPT_DIR, "..", "data", "processed"))

sys.path.append(PROJECT_ROOT)
from src.fetching_utils import *
from src.returns import *

# Load config
with open(os.path.join(PROJECT_ROOT, "config.yaml")) as f:
    cfg = yaml.safe_load(f)

USE_SAMPLE       = cfg["use_sample"]
TICKER_UNIVERSE  = cfg["universe"]
TICKER_BENCHMARK = cfg["benchmark"]
PRICE_DATA_REPO = os.path.join(DATA_REPO, "price_data", TICKER_UNIVERSE)

FREQUENCY = cfg["frequency"]  # return frequency: monthly or daily

# Full history: no fixed START_DATE/END_DATE — date range is derived from the price data at runtime

# Returns repo: stores full history, date range is not encoded in the path
RETURNS_DATA_REPO = os.path.join(DATA_REPO, "returns_data", TICKER_UNIVERSE, FREQUENCY)
os.makedirs(RETURNS_DATA_REPO, exist_ok=True)

# Raw data repo for Fama-French factors
FF_RAW_DATA_REPO = os.path.abspath(os.path.join(SCRIPT_DIR, "..", "data", "raw"))

# Sample data repos
SAMPLE_DATA_REPO = os.path.abspath(os.path.join(SCRIPT_DIR, "..", "data", "sample"))
SAMPLE_TICKER_UNIVERSE = cfg["benchmark"]  # sample universe uses the benchmark ticker as its universe proxy
SAMPLE_RETURNS_DATA_REPO = os.path.join(SAMPLE_DATA_REPO, "returns_data", SAMPLE_TICKER_UNIVERSE, FREQUENCY)
os.makedirs(SAMPLE_RETURNS_DATA_REPO, exist_ok=True)


def main():

    if USE_SAMPLE == True:
        print("Running with sample data...\n")

        # Step 1: Load tickers from sample JSON
        sample_json = os.path.join(SAMPLE_DATA_REPO, "sample_tickers.json")
        with open(sample_json, "r") as f:
            data = json.load(f)
        tickers_list = data["tickers"]
        asof = data.get("asof", "sample")
        benchmark = data.get("benchmark", None)
        print(f"Sample tickers (as of {asof}): {tickers_list}")

        # Step 2: Price data is flat in SAMPLE_DATA_REPO (no date subdirectory)
        most_recent_dir = SAMPLE_DATA_REPO

        # Step 3: Derive date range from available sample price files
        sample_starts = []
        sample_ends = []
        for t in tickers_list:
            if f"{t}.csv" in set(os.listdir(most_recent_dir)):
                idx = pd.to_datetime(pd.read_csv(os.path.join(most_recent_dir, f"{t}.csv"), index_col="Date", usecols=["Date"]).index)
                sample_starts.append(idx.min())
                sample_ends.append(idx.max())
        sample_start = min(sample_starts)
        sample_end   = max(sample_ends)
        print(f"Sample analysis window derived from data: {sample_start.date()} to {sample_end.date()}")

        # Step 4: Check which tickers have a CSV in the sample folder
        available_files = set(os.listdir(most_recent_dir))
        excluded = {SAMPLE_TICKER_UNIVERSE}
        if benchmark:
            excluded.add(benchmark)
        tickers_with_data    = [t for t in tickers_list if f"{t}.csv" in available_files and t not in excluded]
        tickers_missing_data = [t for t in tickers_list if f"{t}.csv" not in available_files and t not in excluded]
        if tickers_missing_data:
            warnings.warn(f"Sample CSVs missing for: {tickers_missing_data}. They will be skipped.")
        tickers = tickers_with_data

        # Step 5: Build price_data_df
        ticker_start_dates = {}
        price_data_df   = {}
        global_index = pd.bdate_range(sample_start, sample_end)
        global_index.name = "Date"

        for t in tickers:
            file_path = os.path.join(most_recent_dir, f"{t}.csv")
            price_df  = pd.read_csv(file_path, index_col="Date")
            price_df.index = pd.to_datetime(price_df.index)
            effective_start_date = price_df.index.min()
            ticker_start_dates[t] = effective_start_date
            close_price = price_df["Close"]
            close_price.name = t
            close_price = close_price.reindex(global_index)
            price_data_df[t] = close_price
        price_data_df = pd.DataFrame(price_data_df, index=global_index)

        # Add benchmark start dates to unified dict
        for bm in excluded:
            bm_csv = os.path.join(most_recent_dir, f"{bm}.csv")
            if os.path.exists(bm_csv):
                bm_idx = pd.to_datetime(pd.read_csv(bm_csv, index_col="Date", usecols=["Date"]).index)
                ticker_start_dates[bm] = bm_idx.min()

        # Step 6: Validate price_data_df
        if isinstance(price_data_df, pd.DataFrame) and not price_data_df.empty:
            print("Sample price data DataFrame created successfully. Proceeding to the next step...")
        else:
            raise ValueError("Sample price_data_df is empty. Check data/sample/ folder.")

        # Step 6b: Load sample Fama-French factors
        ff_sample_path = os.path.join(SAMPLE_DATA_REPO, f"fama_french_5f_{FREQUENCY}_sample.csv")
        if not os.path.exists(ff_sample_path):
            raise FileNotFoundError(f"Sample FF file not found: {ff_sample_path}")
        fama_french_df = pd.read_csv(ff_sample_path, index_col="Date", parse_dates=True)
        ff_effective_end = fama_french_df.index.max()
        if ff_effective_end < sample_end:
            warnings.warn(f"Sample FF data ends at {ff_effective_end.date()}, earlier than sample_end {sample_end.date()}.")
        fama_french_trimmed  = fama_french_df.loc[sample_start:ff_effective_end]
        fama_french_out_path = os.path.join(SAMPLE_RETURNS_DATA_REPO, f"fama_french_{FREQUENCY}_factors.csv")

        # Step 7: Returns calculations

        # Exclude benchmark tickers from constituent returns_df
        tickers_no_benchmark = [t for t in price_data_df.columns if t not in excluded]
        returns_df = price_data_df[tickers_no_benchmark].apply(lambda col: calculate_returns(col.name, col, FREQUENCY))
        returns_df = returns_df.dropna(how="all")

        # Handle benchmarks separately — read directly from CSV
        benchmark_returns = {}
        for bm in excluded:
            bm_csv = os.path.join(most_recent_dir, f"{bm}.csv")
            if os.path.exists(bm_csv):
                bm_price_df = pd.read_csv(bm_csv, index_col="Date")
                bm_price_df.index = pd.to_datetime(bm_price_df.index)
                benchmark_returns[bm] = calculate_returns(bm, bm_price_df["Close"], FREQUENCY)
                print(f"Benchmark ({bm}) returns calculated separately.")
            else:
                print(f"Benchmark ({bm}) CSV not found in {most_recent_dir}. Skipping.")

        if isinstance(returns_df, pd.DataFrame) and not returns_df.empty:
            print("Sample returns DataFrame created successfully. Proceeding to the next step...")
        else:
            raise ValueError("Sample returns_df is empty.")

        # Define global monthly index
        global_returns_index = returns_df.index

        # Step 7b: Align Fama-French to global_returns_index
        fama_french_aligned = fama_french_trimmed.reindex(global_returns_index)
        missing_ff = fama_french_aligned.isnull().all(axis=1).sum()
        if missing_ff > 0:
            warnings.warn(f"{missing_ff} dates in sample returns_df have no FF data (NaN).")
        fama_french_aligned.to_csv(fama_french_out_path)
        print(f"Sample FF factors saved to {fama_french_out_path}")

        # Step 8: Save outputs

        # 1. Save returns DataFrame (constituents)
        returns_path = os.path.join(SAMPLE_RETURNS_DATA_REPO, "returns_df.csv")
        returns_df.to_csv(returns_path)
        print(f"Sample constituent returns saved to {returns_path}")

        # 2. Save benchmark returns, aligned to global_returns_index
        for bm, bm_returns in benchmark_returns.items():
            bm_returns = bm_returns.reindex(global_returns_index)
            bm_path = os.path.join(SAMPLE_RETURNS_DATA_REPO, f"{bm}_returns.csv")
            bm_returns.to_csv(bm_path, header=True)
            print(f"Sample {bm} returns saved to {bm_path}")

        # 3. Save price data DataFrame
        price_data_path = os.path.join(SAMPLE_RETURNS_DATA_REPO, "price_data_df.csv")
        price_data_df.to_csv(price_data_path)
        print(f"Sample price data DataFrame saved to {price_data_path}")

        # 4. Save unified ticker start dates
        ticker_start_dates_path = os.path.join(SAMPLE_RETURNS_DATA_REPO, "ticker_start_dates.json")
        with open(ticker_start_dates_path, "w") as f:
            json.dump({t: str(d.date()) for t, d in ticker_start_dates.items()}, f, indent=2)
        print(f"Sample ticker start dates saved to {ticker_start_dates_path}")

        print("\nSample workflow completed successfully.")

    else:           
    

        # Step 1: Retreive the most recent (not re download) list from json file, 
        print("Retreiving the tickers list using the most recent data: \n")

        
        json_files = glob.glob(os.path.join(DATA_REPO,"*.json"), recursive=True)

        if json_files == []: 
            raise ValueError(f"Check {DATA_REPO} for files containing tickers list.")
        
        
        most_recent = max(json_files, key=os.path.getmtime)
        
        
        with open(most_recent, "r") as f:
            data = json.load(f)
            tickers_list = data["tickers"]
            asof = data["asof"]

        print(f"The constituents of {TICKER_UNIVERSE} as of {asof} are given by: ") 
        print(tickers_list)   

        # Step 2: Extract the most recent repo for price_data

        subdirs = [os.path.join(PRICE_DATA_REPO, d) for d in os.listdir(PRICE_DATA_REPO) if os.path.isdir(os.path.join(PRICE_DATA_REPO, d))]

        dates = [pd.to_datetime(os.path.basename(d)) for d in subdirs]


        most_recent_idx = dates.index(max(dates))
        most_recent_dir = subdirs[most_recent_idx]

        # Step 3: Derive END_DATE from most recent available price data folder
        END_DATE = max(dates)
        print(f"Using END_DATE derived from most recent price data folder: {END_DATE.date()}")


        # Step 4:  Check if the price_data repo contains all tickers

        available_files = set(os.listdir(most_recent_dir))
        excluded = {TICKER_UNIVERSE, TICKER_BENCHMARK}
        tickers_with_data = [t for t in tickers_list if f"{t}.csv" in available_files and t not in excluded]
        tickers_missing_data = [t for t in tickers_list if f"{t}.csv" not in available_files and t not in excluded]

        if tickers_missing_data:
            warnings.warn(f"The following tickers {tickers_missing_data} do not have price data. They will be removed in the following steps (build price_df and calculate returns).")
        
        tickers = tickers_with_data
                
        # Step 5: Build the price data before calculating the returns. 

        # Derive START_DATE from the earliest available price data across all tickers
        all_starts = []
        for t in tickers:
            fp = os.path.join(most_recent_dir, f"{t}.csv")
            idx = pd.to_datetime(pd.read_csv(fp, index_col="Date", usecols=["Date"]).index)
            all_starts.append(idx.min())
        START_DATE = min(all_starts)
        print(f"Using START_DATE derived from earliest available price data: {START_DATE.date()}")

        ticker_start_dates = {}  # all tickers (stocks + benchmarks) → start date; used at backtest time to classify
        price_data_df = {}
        global_index = pd.bdate_range(START_DATE, END_DATE)
        global_index.name = "Date"


        for t in tickers:
            file_path = os.path.join(most_recent_dir, f"{t}.csv")
            price_df = pd.read_csv(file_path, index_col="Date")
            price_df.index = pd.to_datetime(price_df.index)
            effective_start_date = price_df.index.min()
            ticker_start_dates[t] = effective_start_date

            close_price = price_df["Close"]
            close_price.name = t
            close_price = close_price.reindex(global_index)
            price_data_df[t] = close_price
        price_data_df = pd.DataFrame(price_data_df, index=global_index)    

        # Add universe ETF and benchmark start dates to unified dict
        for bm in [TICKER_UNIVERSE, TICKER_BENCHMARK]:
            bm_csv = os.path.join(most_recent_dir, f"{bm}.csv")
            if os.path.exists(bm_csv):
                bm_idx = pd.to_datetime(pd.read_csv(bm_csv, index_col="Date", usecols=["Date"]).index)
                ticker_start_dates[bm] = bm_idx.min()

        # Step 6: Validate price_data_df
        if isinstance(price_data_df, pd.DataFrame) and not price_data_df.empty:
            print("Price data DataFrame created successfully. Proceeding to the next step...")
        else:
            raise ValueError("price_data_df is empty or not a DataFrame. Check your data before proceeding to returns calculation")

        # Step 6b: Load and trim Fama-French factors
        # Find the most recent existing Fama-French file in raw data repo
        ff_files = glob.glob(os.path.join(FF_RAW_DATA_REPO, f"fama_french_5f_{FREQUENCY}_*.csv"))

        if ff_files:
            most_recent_ff = max(ff_files, key=os.path.getmtime)
            # Extract date from filename: fama_french_5f_{freq}_{date}.csv
            ff_file_date = pd.to_datetime(os.path.basename(most_recent_ff).replace(f"fama_french_5f_{FREQUENCY}_", "").replace(".csv", ""))
            if ff_file_date >= END_DATE:
                print(f"Loading existing Fama-French {FREQUENCY} data from {most_recent_ff}")
                fama_french_df = pd.read_csv(most_recent_ff, index_col="Date", parse_dates=True)
            else:
                warnings.warn(f"Most recent Fama-French file ({ff_file_date.date()}) is older than END_DATE ({END_DATE.date()}). Re-downloading...")
                fama_french_df = fetch_and_parse_french(freq=FREQUENCY, save_dir=FF_RAW_DATA_REPO)
        else:
            print("No existing Fama-French file found. Downloading...")
            fama_french_df = fetch_and_parse_french(freq=FREQUENCY, save_dir=FF_RAW_DATA_REPO)

        # Check actual last date in FF data — it may lag END_DATE (FF data is published with delay)
        ff_effective_end = fama_french_df.index.max()
        if ff_effective_end < END_DATE:
            warnings.warn(f"Fama-French data is only available up to {ff_effective_end.date()}. Factors will be trimmed to {ff_effective_end.date()} instead of {END_DATE.date()}.")

        fama_french_trimmed = fama_french_df.loc[START_DATE:ff_effective_end]

        # Align FF factors to returns_df index (same monthly dates) after returns are computed
        # Store for alignment after Step 7
        fama_french_out_path = os.path.join(RETURNS_DATA_REPO, f"fama_french_{FREQUENCY}_factors.csv")

        # Step 7: Returns calculations

        # Exclude both universe ETF and market benchmark from constituent returns_df
        tickers_no_benchmark = [t for t in price_data_df.columns if t not in excluded]
        returns_df = price_data_df[tickers_no_benchmark].apply(lambda col: calculate_returns(col.name, col, FREQUENCY))
        returns_df = returns_df.dropna(how="all")

        # Handle OEF and SPY benchmarks separately — read directly from CSV (not in price_data_df)
        benchmark_returns = {}
        for bm in [TICKER_UNIVERSE, TICKER_BENCHMARK]:
            bm_csv = os.path.join(most_recent_dir, f"{bm}.csv")
            if os.path.exists(bm_csv):
                bm_price_df = pd.read_csv(bm_csv, index_col="Date")
                bm_price_df.index = pd.to_datetime(bm_price_df.index)
                benchmark_returns[bm] = calculate_returns(bm, bm_price_df["Close"], FREQUENCY)
                print(f"Benchmark ({bm}) returns calculated separately.")
            else:
                print(f"Benchmark ({bm}) CSV not found in {most_recent_dir}. Skipping.")

        if isinstance(returns_df, pd.DataFrame) and not returns_df.empty:
            print("returns data DataFrame created successfully. Proceeding to the next step...")
        else:
            raise ValueError("returns_df is empty or not a DataFrame.")

        # Define global monthly index — the reference index for all analysis outputs
        global_returns_index = returns_df.index

        # Step 7b: Align Fama-French factors to global_returns_index and save
        fama_french_aligned = fama_french_trimmed.reindex(global_returns_index)
        missing_ff_dates = fama_french_aligned.isnull().all(axis=1).sum()
        if missing_ff_dates > 0:
            warnings.warn(f"{missing_ff_dates} dates in returns_df have no Fama-French data and will be NaN.")
        fama_french_aligned.to_csv(fama_french_out_path)
        print(f"Fama-French factors (aligned to returns index) saved to {fama_french_out_path}")

        # Step 8: Save the outputs

        # 1. Save returns DataFrame (constituents)
        returns_path = os.path.join(RETURNS_DATA_REPO, "returns_df.csv")
        returns_df.to_csv(returns_path)
        print(f"Constituent returns DataFrame saved to {returns_path}")


        # 2. Save benchmark returns (OEF and SPY), aligned to global_returns_index
        for bm, bm_returns in benchmark_returns.items():
            bm_returns = bm_returns.reindex(global_returns_index)
            bm_path = os.path.join(RETURNS_DATA_REPO, f"{bm}_returns.csv")
            bm_returns.to_csv(bm_path, header=True)
            print(f"{bm} returns saved to {bm_path}")

        # 3. Save price data DataFrame (all tickers, including benchmark)
        price_data_path = os.path.join(RETURNS_DATA_REPO, "price_data_df.csv")
        price_data_df.to_csv(price_data_path)
        print(f"Price data DataFrame saved to {price_data_path}")

        # 4. Save unified ticker start dates (stocks + benchmark)
        ticker_start_dates_path = os.path.join(RETURNS_DATA_REPO, "ticker_start_dates.json")
        with open(ticker_start_dates_path, "w") as f:
            json.dump({t: str(d.date()) for t, d in ticker_start_dates.items()}, f, indent=2)
        print(f"Ticker start dates saved to {ticker_start_dates_path}")


       




    


if __name__ == "__main__":
    
    main()        