"""
_gen_sample_data.py

Generates synthetic price data and a sample tickers JSON for a small universe
(AAPL, MSFT, GOOG + SPY as benchmark) to enable offline testing of the pipeline
without fetching real market data.

Run once to populate data/sample/ before running prepare_MVO_data.py with use_sample: true.

Author: Fatima Ezzahra Jabiri
Date created: 2026-03-03
"""

import pandas as pd
import numpy as np
import json
import os

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
SAMPLE_DIR = os.path.abspath(os.path.join(SCRIPT_DIR, "..", "data", "sample"))
os.makedirs(SAMPLE_DIR, exist_ok=True)
dates = pd.bdate_range("2020-01-01", "2024-12-31")

def make_price_series(start_price, annual_ret, annual_vol, seed):
    np.random.seed(seed)
    daily_ret = annual_ret / 252
    daily_vol = annual_vol / np.sqrt(252)
    shocks = np.random.normal(daily_ret, daily_vol, len(dates))
    return start_price * np.cumprod(1 + shocks)

def save_csv(ticker, start, ret, vol, seed):
    close  = make_price_series(start, ret, vol, seed)
    open_  = close * np.random.uniform(0.99, 1.01, len(dates))
    high   = np.maximum(close, open_) * np.random.uniform(1.00, 1.02, len(dates))
    low    = np.minimum(close, open_) * np.random.uniform(0.98, 1.00, len(dates))
    volume = np.random.randint(5_000_000, 30_000_000, len(dates))
    df = pd.DataFrame({
        "Date":   dates,
        "Open":   open_.round(2),
        "High":   high.round(2),
        "Low":    low.round(2),
        "Close":  close.round(2),
        "Volume": volume,
    }).set_index("Date")
    out = os.path.join(SAMPLE_DIR, f"{ticker}.csv")
    df.to_csv(out)
    print(f"{ticker}: {len(df)} rows saved to {out}")

# Constituents
stocks = {
    "AAPL": (150, 0.18, 0.28, 42),
    "MSFT": (160, 0.20, 0.25, 43),
    "GOOG": (1400, 0.15, 0.27, 44),
}
for ticker, (start, ret, vol, seed) in stocks.items():
    save_csv(ticker, start, ret, vol, seed)

# Benchmark — separate from constituents (mirrors OEF in the real workflow)
save_csv("SPY", 320, 0.14, 0.18, seed=99)

# Update sample_tickers.json
tickers_json = {
    "asof": "2024-12-31",
    "benchmark": "SPY",
    "tickers": ["AAPL", "MSFT", "GOOG"]
}
with open(os.path.join(SAMPLE_DIR, "sample_tickers.json"), "w") as f:
    json.dump(tickers_json, f, indent=2)
print("sample_tickers.json updated.")

# Fama-French 5-factor sample data (monthly)
monthly_dates = pd.date_range("2020-01-01", "2024-12-31", freq="MS")
np.random.seed(7)
ff_df = pd.DataFrame({
    "Mkt-RF": np.random.normal(0.008, 0.04, len(monthly_dates)),
    "SMB":    np.random.normal(0.002, 0.02, len(monthly_dates)),
    "HML":    np.random.normal(0.002, 0.02, len(monthly_dates)),
    "RMW":    np.random.normal(0.002, 0.015, len(monthly_dates)),
    "CMA":    np.random.normal(0.001, 0.015, len(monthly_dates)),
    "RF":     np.random.uniform(0.0001, 0.0005, len(monthly_dates)),
}, index=monthly_dates)
ff_df.index.name = "Date"
ff_monthly_path = os.path.join(SAMPLE_DIR, "fama_french_5f_monthly_sample.csv")
ff_df.round(6).to_csv(ff_monthly_path)
print(f"fama_french_5f_monthly_sample.csv: {len(ff_df)} rows saved to {ff_monthly_path}")
