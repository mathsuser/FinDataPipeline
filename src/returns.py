

"""
returns.py

Utility functions for computing asset returns from price data.

Functions
---------
calculate_returns   — computes periodic returns (monthly, weekly, or daily) from a
                      daily Close price Series or DataFrame for a single ticker.
                      Monthly and weekly returns use end-of-period resampling (ME, W-FRI).
"""

from typing import Union
import pandas as pd


def calculate_returns(ticker_name: str, price_data:Union[pd.Series, pd.DataFrame], frequency: str = "monthly")-> pd.Series:

    """
    function to calculate relative returns for a given ticker price data and a given frequency.
    For periodic non daily returns (monthly or weekly), month end convention is adopted. 

    Inputs: 
    price_data is the per ticker daily prices and must be of the form: 
    Date,Open,High,Low,Close,Volume
    2023-01-01,130,132,129,131,1000000
    2023-01-02,131,133,130,132,1100000  
    Or a pd.Series with "Close" column

    Outputs:


    """

    # Step 1: Data check - Raise ValueError and stop if price_data is not of the standard form or ticker

    # if 'Date' not in index, set as index, make sure 'Date' has the datetime format 
    if isinstance(price_data, pd.Series):
        df = price_data.to_frame(name="Close")
    else: 
        df = price_data.copy()  

    if 'Date' in df.columns: 
        df["Date"] = pd.to_datetime(df["Date"])
        df.set_index("Date", inplace=True)
    else: 
        if df.index.name == 'Date':
            df.index = pd.to_datetime(df.index)
        else: 
            raise ValueError(" 'Date' is neither in columns or in index. Check price_data.")

    # Check if 'Close' is in df.colums   

    if 'Close' not in df.columns:
        raise ValueError("'Close' is not in price_data columns. Check that price_data has the standard form.") 
         
    
    # Step 2: Resample Close Price data if frequency is not daily

    if frequency == "monthly":
        price = df["Close"].resample("ME").last()
    elif frequency == "daily":
        price = df["Close"]
    elif frequency == "weekly": 
        price = df["Close"].resample("W-FRI").last()
    else: 
        raise ValueError("Unsupported frequency. Choose: 'monthly', 'weekly' or 'daily'.")    

    # Step 3: Calculate relative returns

    returns = price.pct_change(fill_method=None).rename(ticker_name)
    returns = returns.dropna()
    #returns = returns.to_frame()
    return returns
    