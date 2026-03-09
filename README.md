# FinDataPipeline

A modular data pipeline that fetches, processes, and saves the inputs needed for Mean-Variance Optimisation (MVO) and covariance estimation research.

---

## What it does

1. **Downloads ETF holdings** — fetches the current constituent list of an iShares ETF (default: OEF) from the iShares website and saves it as a dated JSON file.
2. **Fetches price data** — pulls daily OHLCV history for all constituents from Stooq, and for benchmark tickers (OEF, SPY) from Yahoo Finance (longer history for ETFs).
3. **Fetches Fama-French factors** — downloads the 5-factor daily/monthly CSV from Ken French's website.
4. **Computes returns** — resamples daily prices to the configured frequency (monthly by default), calculates percentage returns, aligns everything to a common index, and saves all outputs.
5. **Fetches dividend history** — scrapes per-ticker dividend history from stockanalysis.com (5-year public data, or full history with a Premium subscription + cookies).

A `use_sample` mode runs the full pipeline on a small synthetic universe (AAPL, MSFT, GOOG + SPY) for offline testing.

---

## Project structure

```
FinDataPipeline/
├── config.yaml                  # Single source of truth for all pipeline settings
├── .env                         # Local secrets (not committed) — see below
├── requirements.txt
├── data/
│   ├── raw/                     # Downloaded source files (holdings CSV, FF factors)
│   ├── processed/               # Pipeline outputs (price data, returns, JSON ticker lists)
│   └── sample/                  # Synthetic test fixtures (committed)
├── scripts/
│   ├── price_data_fetcher.py    # Steps 1–3: holdings → tickers JSON + Steps 4–5: price data
│   ├── fama_french_fetcher.py   # Fama-French 5-factor download
│   ├── prepare_MVO_data.py      # Returns computation and output alignment
│   ├── dividend_fetcher.py      # Dividend history from stockanalysis.com
│   └── _gen_sample_data.py      # Generates synthetic data/sample/ fixtures
└── src/
    ├── fetching_utils.py        # All fetch/parse utility functions
    └── returns.py               # Returns calculation
```

---

## Setup

```bash
pip install -r requirements.txt
```

Copy `.env.example` to `.env` (or create it) and fill in your paths:

```
SA_COOKIES_FILE=/absolute/path/to/sa_cookies.json
```

> **Dividend history note:** stockanalysis.com exposes the last 5 years of dividend data publicly. To fetch full history you need a [Premium subscription](https://stockanalysis.com/pro/), then export your browser session cookies to a JSON file (e.g. via the Cookie-Editor extension) and set `SA_COOKIES_FILE` in `.env`.

---

## Configuration

All pipeline settings live in `config.yaml`:

```yaml
universe: "OEF"           # iShares ETF to use as the stock universe
benchmark: "SPY"          # Benchmark ticker (fetched from Yahoo Finance)
instrument_scope: "Equity" # Filter applied to ETF holdings
frequency: "monthly"      # Return frequency: monthly | daily | weekly
use_sample: false         # Set true to run on synthetic sample data
```

---

## Running the pipeline

Run scripts in this order:

```bash
# 1. Fetch holdings + price data
python scripts/price_data_fetcher.py

# 2. Fetch Fama-French factors
python scripts/fama_french_fetcher.py

# 3. Compute returns and save all outputs
python scripts/prepare_MVO_data.py

# 4. (Optional) Fetch dividend history
python scripts/dividend_fetcher.py
```

To test offline with synthetic data, set `use_sample: true` in `config.yaml`, generate the fixtures once, then run the pipeline:

```bash
python scripts/_gen_sample_data.py
python scripts/prepare_MVO_data.py
```

---

## Outputs

All outputs land in `data/processed/returns_data/<UNIVERSE>/<FREQUENCY>/`:

| File | Description |
|---|---|
| `returns_df.csv` | Monthly returns for all constituents |
| `OEF_returns.csv` | Universe ETF returns |
| `SPY_returns.csv` | Benchmark returns |
| `price_data_df.csv` | Daily close prices (business days only) |
| `ticker_start_dates.json` | Effective start date per ticker — used at backtest time to classify tickers as complete or recent |
| `fama_french_monthly_factors.csv` | FF 5 factors aligned to the returns index |
