"""
fetching_utils.py

Utility functions for fetching and processing financial data.

Modules
-------
iShares holdings
    get_ishares_product_id      — scrapes the iShares product list to resolve a ticker to its numeric product id
    download_ishares_holdings   — downloads the holdings CSV for an iShares ETF
    process_ishares_holdings    — parses the holdings CSV into a DataFrame with optional instrument-scope filtering
    save_ticker_list            — saves the deduplicated ticker list to a JSON file

Tickers
    get_tickers_from_json       — loads a ticker list from a JSON file

Price data — constituents (Stooq)
    _stooq_ticker_mapper        — maps standard tickers to Stooq conventions (US stocks only)
    STOOQ_TICKER_CORRECTIONS    — manual correction dict for tickers that differ between iShares and Stooq
    fetch_from_stooq            — fetches daily OHLCV price history for a list of tickers from Stooq

Price data — benchmarks (Yahoo Finance)
    fetch_from_yahoo            — fetches daily adjusted OHLCV price history from Yahoo Finance;
                                  used for benchmark tickers (OEF, SPY) where Yahoo provides longer history

Fama-French factors
    fetch_and_parse_french      — downloads and parses the Fama-French 5-factor ZIP from Ken French's website

Dividends (stockanalysis.com)
    STOCKANALYSIS_HEADERS       — browser-like request headers to avoid bot detection
    load_cookies_into_session   — injects exported browser cookies into a requests.Session for authenticated access
    fetch_dividend_history      — scrapes the dividend history for a single ticker from stockanalysis.com
"""

import requests
import pandas as pd
from datetime import datetime, date
from typing import Optional, Union, Tuple, List, Dict
import json
from pathlib import Path
import re
import warnings
import time
import zipfile
import io
import os
import yfinance as yf


def get_ishares_product_id(ticker: str) -> Optional[str]:
    """Fetch the iShares product id for a ticker by scraping the product list page.

    Returns product id as string or None if not found.
    """
    try:
        url = "https://www.ishares.com/us/products/etf-product-list"
        resp = requests.get(url, timeout=30)
        if resp.status_code != 200:
            print(f" Could not fetch iShares product list (status {resp.status_code})")
            return None
        html = resp.text
        matches = re.findall(r'/products/(\d+)/[^"\s]+">([A-Z]{2,6})<', html)
        prod_map = {m[1].upper(): m[0] for m in matches}
        return prod_map.get(ticker.upper())
    except Exception as e:
        print(f" Error fetching iShares product id for {ticker}: {e}")
        return None

def download_ishares_holdings(
    ticker: str,
    product_id: Optional[str] = None, 
    fetch_date: Optional[datetime] = None,
    save_dir: Union[str, Path] = "./data/raw",
) -> Optional[str]:
    """Download iShares holdings CSV for a given ticker.

    Parameters:
    - ticker: ETF ticker (e.g., 'IVV').
    - product_id: optional numeric product id; if None the function will try to
      discover it by scraping the iShares product list.
    - date, save_dir: used for folder placement; 

    Returns the saved file path or None on failure.
    """
    save_path = Path(save_dir).expanduser().resolve()
    save_path.mkdir(parents=True, exist_ok=True)

    ticker = str(ticker).upper()

    # determine product id if not provided
    if product_id is None:
        product_id = get_ishares_product_id(ticker)
        if not product_id:
            print(f"Could not find iShares product id for ticker {ticker}")
            return None
    else:
        product_id = str(product_id)

    if fetch_date is not None:
        date_str = fetch_date.strftime('%Y-%m-%d')
        file_name = f"{ticker}_holdings_{date_str}.csv"
    else: 
        file_name = f"{ticker}_holdings.csv"
    
    file_path = save_path.joinpath(file_name)

    # construct final URL (uses observed pattern); timestamps/slug may change
    url = f"https://www.ishares.com/us/products/{product_id}/anyslug/1467271812596.ajax?fileType=csv&fileName={ticker}_holdings&dataType=fund"
    try:
        resp = requests.get(url, timeout=30)
        if resp.status_code == 200:
            file_path.write_bytes(resp.content)
            return str(file_path)
        else:
            print(f"Failed to download iShares holdings for {ticker}. Status: {resp.status_code}")
            return None
    except Exception as e:
        print(f"Error downloading iShares holdings for {ticker}: {e}")
        return None

def process_ishares_holdings(
        file_path: str, 
        instrument_scope: Optional[str] = None, 
        ) -> Optional[Tuple[pd.DataFrame, datetime]]:
    """
    Read the iShares holdings CSV into a DataFrame (minimal parser).

    Handles  Simple holdings (like OEF) - single table with individual securities. For simple holdings, applies instrument_scope filtering if specified.
    
    Args:
        file_path: Path to the iShares holdings CSV file
        instrument_scope: Optional scope filter ('Equity', 'Fixed Income', 'ETF', etc.)
    """
    try:
        df = pd.read_csv(file_path, skiprows=9)
        processed_df = _process_simple_holdings(df, instrument_scope)

        # Extract the asof date for fund holdings. 

        with open(file_path) as f:
            for line in f:
                if "Fund Holdings as of" in line:
                    # Extract the date part here
                    asof_str = line.split(',')[1].strip().strip('""')
                    asof_str = f"{asof_str}, {str(datetime.now().year)}"
                    asof_date = datetime.strptime(asof_str, '%b %d, %Y')
                    break
  
        return processed_df, asof_date
            
    except Exception as e:
        print(f"Error processing iShares holdings {file_path}: {e}")
        return None

def _process_simple_holdings(df: pd.DataFrame, instrument_scope: Optional[str] = None) -> pd.DataFrame:
    """Process simple holdings with optional instrument scope filtering.
    
    Args:
        df: Holdings DataFrame
        instrument_scope: Optional scope filter ('Equity', 'Fixed Income', 'ETF', etc.)
    """
    # Apply instrument scope filtering if specified
    if instrument_scope:
        if instrument_scope == "Equity":
            df = df[df['Asset Class'] == 'Equity']
        elif instrument_scope == "Fixed Income":
            # Include various fixed income asset classes
            fixed_income_classes = ['Fixed Income', 'Treasury', 'Government Related']
            df = df[df['Asset Class'].isin(fixed_income_classes)]
        elif instrument_scope == "ETF":
            # For ETF scope, don't filter by asset class (fund-of-funds)
            pass
        elif instrument_scope == "CrossAsset":
            # Include multiple asset classes for diversified funds
            allowed_classes = ['Equity', 'Fixed Income', 'Treasury', 'Government Related']
            df = df[df['Asset Class'].isin(allowed_classes)]
        else:
            print(f"Unknown instrument_scope '{instrument_scope}', no filtering applied")
    

    return df.reset_index(drop=True)


def save_ticker_list(
    df: pd.DataFrame,
    etf_ticker: str,
    universe_id: str = "",  # for naming the json file - Default will be etf ticker
    asof: Optional[datetime] = None,
    save_dir: str = "./data/processed",
    benchmark: Optional[str] = None,
    provider: str = "ishares",
) -> Optional[str]:
    """
    Save the list of tickers from a holdings DataFrame to a JSON file in the universes repository.

    The JSON structure will include simple metadata and the deduplicated
    ticker list. Example:
    {
      "asof": "2025-09-30",
      "provider": "ishares",
      "benchmark": "OEF",
      "tickers": ["AAPL", "MSFT", ...]
    }

    Parameters:
    - df (pd.DataFrame): Holdings DataFrame with a 'Ticker' column.
    - etf_ticker (str): ETF ticker (e.g., "OEF").
    - date (datetime, optional): Date used in filename (defaults to today).
    - save_dir (str): Directory to save the processed ticker list.
    - benchmark (str, optional): Explicit benchmark ticker to include.
    - universe_id (str, optional): Label for the universe; used in naming the JSON file. Defaults to the ETF ticker.

    Returns:
    - file_path (str): Path to saved JSON file, or None if failed.
    """
    date_str = (asof or datetime.today()).strftime('%Y-%m-%d')
    # Save processed outputs in the given directory
    if universe_id == "":
        universe_id = etf_ticker.upper()

    save_path = Path(save_dir).expanduser().resolve()
    # ensure directory exists
    try:
        save_path.mkdir(parents=True, exist_ok=True)
    except Exception:
        # fallback: try to coerce to string path and create
        Path(str(save_dir)).mkdir(parents=True, exist_ok=True)

    file_name = f"{universe_id}_{date_str}.json"
    file_path = save_path.joinpath(file_name)

    try:
        # detect ticker-like column flexibly (case-insensitive)
        col_candidates = [c for c in df.columns if 'ticker' in str(c).lower() or 'symbol' in str(c).lower()]
        if col_candidates:
            ticker_col = col_candidates[0]
        else:
            # fallback: choose first object/string column
            obj_cols = df.select_dtypes(include=['object']).columns.tolist()
            if obj_cols:
                ticker_col = obj_cols[0]
            else:
                # as last resort use the first column
                ticker_col = df.columns.tolist()[0]

        # normalize tickers to upper-case strings and dedupe while preserving order
        raw_tickers = df[ticker_col].dropna().astype(str).tolist()
        seen = set()
        tickers = []
        for t in raw_tickers:
            tu = t.strip().upper()
            if tu and tu not in seen:
                seen.add(tu)
                tickers.append(tu)

        # default benchmark is the ETF itself unless an explicit benchmark is provided
        bench_val = str(benchmark).strip().upper() if benchmark else etf_ticker.upper()
        if bench_val and bench_val not in seen:
            tickers.append(bench_val)
            seen.add(bench_val)

        payload = {
            "asof": date_str,
            "benchmark": bench_val,
            "provider": provider,
            "tickers": tickers,
        }

        # ensure parent exists and write JSON
        file_path.parent.mkdir(parents=True, exist_ok=True)
        with file_path.open('w') as f:
            json.dump(payload, f, indent=2, sort_keys=False)

        print (f"Tickers list saved successfully in {str(file_path)}")
        return str(file_path)

    except Exception as e:
        print(f"Could not save ticker list for {etf_ticker}: {e}")
        return None


# Fetch price data from yahoo finance: 


def get_tickers_from_json(json_file: str) -> List[str]:
        """
        Extract tickers JSON file of the form: Simple list: {"tickers": ["SPY", "IWM", ...]}
        """
        print(f"Loading tickers from JSON file: {json_file}")
        
        with open(json_file, 'r') as f:
            data = json.load(f)
        
        
        try: 
            if "tickers" in data and isinstance(data["tickers"], list):
                print(f"Found simple ticker list format")
                return data["tickers"]
            
        except Exception as e:
            raise ValueError(f"{json_file} does not contain tickers Key. Make sure your file has the form {{'tickers': ['SPY', 'IWM', ...]}}.")    
        

def _stooq_ticker_mapper(ticker_list: List[str]) -> Dict[str, str]:
    """
    mapping between the standard assets tickers and those used by stooq data provider. 
    The mapping only works for US assets. For non-US assets, check stooq provider for conventions. 

    Known corrections handle tickers that iShares normalizes differently from Stooq conventions
    (e.g. iShares strips the dot: BRKB → Stooq expects BRK-B.US).
    """
    warnings.warn("The mapping is valid for US stocks only. Check stooq website for specific conventions to non-US stocks.")
    return {ticker: STOOQ_TICKER_CORRECTIONS.get(ticker, ticker) + ".US" for ticker in ticker_list}


# iShares → Stooq ticker corrections (iShares normalizes some tickers differently from Stooq conventions)
# Add new entries here whenever a new mismatch is discovered via failed_tickers.txt
STOOQ_TICKER_CORRECTIONS: Dict[str, str] = {
    "BRKB": "BRK-B",
    "BRKA": "BRK-A",
}

def fetch_from_stooq(tickers: List[str], 
                     save_dir: Union[Path, str] = "./data/raw/price_data", 
                     date: Optional[datetime] = None) -> Optional[str]:
    date_str = (date or datetime.today()).strftime('%Y-%m-%d')
    save_dir = save_dir+'/'+date_str
    save_path = Path(save_dir).expanduser().resolve()
    save_path.mkdir(parents=True, exist_ok=True)
    failed_tickers = []
    failed_tickers_path = save_path.joinpath(f"failed_tickers_{date_str}.txt")

    # Convert tickers to stooq tickers: 
    stooq_tickers = _stooq_ticker_mapper(tickers)
    
    try:
        for standard, stooq in stooq_tickers.items():
            url = f'https://stooq.com/q/d/l/?s={stooq}&i=d'
            response = requests.get(url)
            content = response.content.decode('utf-8')
            if response.status_code == 200 and len(content.strip().splitlines()) > 1:
                file_name = f"{standard}.csv"
                file_path = save_path.joinpath(file_name)
                with open(file_path, 'wb') as f:
                    f.write(response.content)
                print(f'Saved {file_path}')
                time.sleep(1)
            else:
                failed_tickers.append(stooq)
                print(f'Failed to download {stooq}')
        if failed_tickers is not None:
            with failed_tickers_path.open('w') as f:
                for t in failed_tickers:
                    f.write(t + '\n')
        return f"Failed tickers: {failed_tickers}. If empty, then all tickers have been successfully downloaded."
    except Exception as e:
        print("Could not fetch prices data from stooq.")


def fetch_from_yahoo(
    tickers: List[str],
    save_dir: Union[Path, str] = "./data/processed/price_data_from_yahoo",
    date: Optional[datetime] = None,
    start_date: Optional[str] = "1995-01-01",
) -> Optional[str]:
    """
    Fetch daily adjusted OHLCV data from Yahoo Finance and save one CSV per ticker.

    Intended for benchmark tickers (e.g. OEF, SPY) where Yahoo Finance provides
    longer history than Stooq. Uses auto_adjust=True so Close is dividend-adjusted,
    consistent with the total-return series produced by fetch_from_stooq for constituents.

    Parameters
    ----------
    tickers : list of str
        Standard ticker symbols (e.g. ["OEF", "SPY"]).
    save_dir : str or Path
        Root directory under which <date>/ subfolder is created.
    date : datetime, optional
        Reference date used to name the output subfolder (YYYY-MM-DD).
        Defaults to today.
    start_date : str, optional
        Start date for the price history in 'YYYY-MM-DD' format.
        If None, fetches the full available history.

    Returns
    -------
    str
        Summary message listing any failed tickers.
    """
    date_str = (date or datetime.today()).strftime("%Y-%m-%d")
    save_path = Path(save_dir) / date_str
    save_path.mkdir(parents=True, exist_ok=True)

    failed_tickers = []
    failed_tickers_path = save_path / f"failed_tickers_{date_str}.txt"

    for ticker in tickers:
        try:
            df = yf.download(ticker, start=start_date, auto_adjust=True, progress=False)

            if df.empty:
                failed_tickers.append(ticker)
                print(f"Failed to download {ticker}: empty response.")
                continue

            # Flatten MultiIndex columns that yfinance may produce
            if isinstance(df.columns, pd.MultiIndex):
                df.columns = df.columns.get_level_values(0)

            # Keep OHLCV only (Close is already adjusted when auto_adjust=True)
            df = df[["Open", "High", "Low", "Close", "Volume"]]
            df.index.name = "Date"

            file_path = save_path / f"{ticker}.csv"
            df.to_csv(file_path)
            print(f"Saved {file_path}")
            time.sleep(1)

        except Exception as e:
            failed_tickers.append(ticker)
            print(f"Failed to download {ticker}: {e}")

    if failed_tickers:
        with failed_tickers_path.open("w") as f:
            for t in failed_tickers:
                f.write(t + "\n")

    return f"Failed tickers: {failed_tickers}. If empty, all tickers downloaded successfully."


# Fetch Fama French factors:


# === File paths (flat structure for now) ===



# === Utility function ===
def fetch_and_parse_french(freq: str = "monthly", save_dir: Union[str, Path] = "./data/raw", fetch_date: Optional[datetime] = None) -> Optional[pd.DataFrame]:
    """
    Download and parse Fama-French ZIP directly. Saves to save_dir

    Parameters
    ----------
    freq : str
        'monthly' or 'daily'

    Optionally returns Fama-French data in pd.DataFrame format
    """
    # Resolve Path
    if fetch_date is not None:
        date_str = fetch_date.strftime('%Y-%m-%d')
        
    else: 
        date_str = date.today().strftime('%Y-%m-%d')

    save_path = Path(save_dir).expanduser().resolve()
    save_path.mkdir(parents=True, exist_ok=True)

    file_name = f"fama_french_5f_{freq}_{date_str}.csv"
    file_path = save_path.joinpath(file_name) 


    print(f"Downloading {freq} data...")

    if freq == 'monthly':
        url = "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/F-F_Research_Data_5_Factors_2x3_CSV.zip"
    elif freq == 'daily':
        url = "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/F-F_Research_Data_5_Factors_2x3_daily_CSV.zip"
    else:
        raise ValueError("Frequency must be 'monthly' or 'daily'")

    response = requests.get(url)
    with zipfile.ZipFile(io.BytesIO(response.content)) as z:
        filename = z.namelist()[0]
        with z.open(filename) as f:
            raw = f.read().decode("utf-8")

    # Extract relevant section
    lines = raw.splitlines()
    header_line = None
    for i, line in enumerate(lines):
        if "Mkt-RF" in line or "Mkt-RF" in line:
            header_line = i
            break

    # Read the data section into pandas
    df = pd.read_csv(
        io.StringIO("\n".join(lines[header_line:])),
        sep=",",
    )

    # Clean column names
    df.columns = [col.strip().replace(" ", "_") for col in df.columns]

    # Drop possible non-numeric rows safely
    first_col = df.iloc[:, 0].astype(str)
    df = df[first_col.str.match(r"^\d{6,8}$")]

    # Parse dates
    if freq == "monthly":
        df['Date'] = pd.to_datetime(df.iloc[:, 0], format="%Y%m") + pd.offsets.MonthEnd(0)
    else:
        df['Date'] = pd.to_datetime(df.iloc[:, 0], format="%Y%m%d")

    df = df.drop(columns=df.columns[0])
    df = df.set_index('Date')

    # Convert percentages to decimals
    df = df.apply(pd.to_numeric, errors="coerce") / 100

    if isinstance(df, pd.DataFrame) and not df.empty:
        print(f"fama french data fetched successfully. Data saved in {file_path}")
    else:
        raise ValueError("fama french data  could not be fetched.")

    df.to_csv(file_path)

    return df


# ---------------------------------------------------------------------------
# stockanalysis.com dividend fetching
# ---------------------------------------------------------------------------

# Browser-like headers sent with every request to avoid bot detection.
STOCKANALYSIS_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/122.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}


def load_cookies_into_session(session: requests.Session, cookies_file: Optional[str]) -> None:
    """
    Read cookies from a JSON file and inject them into a requests.Session.

    The JSON file should be a list of objects with at least "name" and "value":
      [{"name": "sb-auth-auth-token.0", "value": "..."}, ...]

    If cookies_file is None or empty, emits a warning and returns — the session
    will still work but only the publicly visible 5-year history will be available.
    """
    if not cookies_file:
        warnings.warn(
            "SA_COOKIES_FILE not set — proceeding without authentication.\n"
            "Only the last 5 years of dividend data will be available (stockanalysis.com public limit).\n"
            "To get full history, export cookies and set SA_COOKIES_FILE in FinDataPipeline/.env"
        )
        return
    if not os.path.exists(cookies_file):
        raise FileNotFoundError(
            f"Cookies file not found: {cookies_file}\n"
            "Export your cookies from DevTools → Application → Cookies "
            "and save them to that path."
        )
    with open(cookies_file, "r") as f:
        cookies = json.load(f)
    for cookie in cookies:
        session.cookies.set(cookie["name"], cookie["value"])
    print(f"Loaded {len(cookies)} cookies from {cookies_file}")


def fetch_dividend_history(ticker: str, session: requests.Session) -> pd.DataFrame:
    """
    Fetch the dividend history for a single ticker from stockanalysis.com.

    Parameters
    ----------
    ticker  : stock ticker symbol, e.g. "AAPL"
    session : a requests.Session object (reused across calls for efficiency)

    Returns
    -------
    pd.DataFrame with columns: ticker, ex_div_date, amount, declared_date,
    record_date, pay_date.  Returns an empty DataFrame on error or no data.
    """
    url = f"https://stockanalysis.com/stocks/{ticker.lower()}/dividend/"
    try:
        response = session.get(url, headers=STOCKANALYSIS_HEADERS, timeout=15)
    except requests.exceptions.RequestException as e:
        print(f"  [ERROR] Network error for {ticker}: {e}")
        return pd.DataFrame()

    if response.status_code != 200:
        print(f"  [ERROR] {ticker}: HTTP {response.status_code}")
        return pd.DataFrame()

    html = response.text

    match = re.search(r'history:\[({.*?})\]', html, re.DOTALL)
    if not match:
        print(f"  [WARN] {ticker}: no dividend history found in page")
        return pd.DataFrame()

    raw_array = "[" + match.group(1) + "]"
    valid_json_str = re.sub(r'(\b\w+\b)(?=\s*:)', r'"\1"', raw_array)
    valid_json_str = re.sub(r':\s*n/a', ':"n/a"', valid_json_str)

    try:
        records = json.loads(valid_json_str)
    except json.JSONDecodeError as e:
        print(f"  [ERROR] {ticker}: could not parse JSON — {e}")
        return pd.DataFrame()

    if not records:
        print(f"  [WARN] {ticker}: empty dividend history")
        return pd.DataFrame()

    df = pd.DataFrame(records)
    df = df.rename(columns={
        "dt":     "ex_div_date",
        "amt":    "amount",
        "dec":    "declared_date",
        "record": "record_date",
        "pay":    "pay_date",
    })
    df["amount"] = df["amount"].str.replace("$", "", regex=False).astype(float)
    for col in ["ex_div_date", "record_date", "pay_date"]:
        if col in df.columns:
            df[col] = pd.to_datetime(df[col], errors="coerce")
    df.insert(0, "ticker", ticker.upper())
    return df