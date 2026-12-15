POC SCANNER - NSE (free, no subscription)

INSTALL (once)
  1. Unzip this folder.
  2. Open Terminal, then:   cd ~/Downloads/poc_scanner     (adjust to where you unzipped it)
  3. Run:                   bash install.sh
  4. Close Terminal, open a new one.

USE
  stock                      scan all NSE stocks + NIFTY + BANK NIFTY, open dashboard
  stock --universe nifty50   faster test run (50 stocks)
  stock --watch 3            rescan every 3 minutes; the browser page refreshes itself
  stock --tf 3,5             only 3 and 5 minute charts
  stock --age 1 --wait 2     stricter: fresher triggers, shorter wait for the break

NOTES
  - A full scan of ~2000 stocks takes a few minutes. Try "stock --universe nifty50" first.
  - Data is from Yahoo Finance (free, unofficial, may be delayed). Outside market hours it
    shows the last session and the dashboard says so.
  - 2 and 3 minute candles are built from 1-minute data (Yahoo keeps ~7 days of it).
  - Signals only. No orders are placed. Not financial advice; paper-test first.
