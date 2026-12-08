# MacroPulse

MacroPulse is a Streamlit terminal for tracking central bank policy divergence, headline inflation, and G10 foreign exchange. Milestone 1 covers the Federal Reserve, European Central Bank, Bank of England, Bank of Japan, and Reserve Bank of Australia, plus EUR/USD, GBP/USD, USD/JPY, and AUD/USD.

## Run locally

Use Python 3.13. From the repository root on macOS or Linux:

```sh
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

On Windows, activate the environment with `.venv\Scripts\Activate.ps1`. Open [http://127.0.0.1:8501](http://127.0.0.1:8501). The first load fetches data over HTTPS. Every configured feed is public and keyless.

```sh
python -m src.data      # Force a feed refresh and print validated coverage
python -m pytest -q    # Run data-processing tests
```

- **Market Overview** shows the latest validated observation for each exchange rate, policy rate, and inflation series.
- **Monetary Policy** charts the history of policy rates and headline inflation.
- **FX Analytics** charts each pair alongside the same-date policy rate spread in percentage points. The spread is base-currency rate minus quote-currency rate.
- **Methodology** lists source URLs, download endpoints, units, frequency, first and latest observation, and the last validated download time for each feed.

## Policy rates

Daily observations are reported in percent per year. Policy instruments and publication calendars differ across central banks.

| Central bank | Series and source | Definition |
| --- | --- | --- |
| Federal Reserve | [DFEDTARL](https://fred.stlouisfed.org/series/DFEDTARL), [DFEDTARU](https://fred.stlouisfed.org/series/DFEDTARU) · Board of Governors via FRED | Arithmetic midpoint of the lower and upper FOMC target limits on the same date. The [effective federal funds rate](https://fred.stlouisfed.org/series/DFF) is a separate market rate and is outside this dataset. |
| ECB | [ECBDFR](https://fred.stlouisfed.org/series/ECBDFR) · ECB via FRED | Deposit facility rate for overnight deposits with the Eurosystem. The main refinancing and marginal lending facilities have their own rates. |
| Bank of England | [WS_CBPOL D.GB](https://data.bis.org/topics/CBPOL/BIS%2CWS_CBPOL%2C1.0/D.GB) · BIS | Official Bank Rate. |
| Bank of Japan | [WS_CBPOL D.JP](https://data.bis.org/topics/CBPOL/BIS%2CWS_CBPOL%2C1.0/D.JP) · BIS | The BIS short-term policy measure follows the operating framework in force, including overnight call-rate guidance and the short-term rate under yield curve control. Dates from 4 April 2013 through 20 September 2016 are blank because BIS documents no adopted policy rate for that interval. [BIS compilation notes](https://www.bis.org/pages/statistics/cbpol-doc.pdf) |
| Reserve Bank of Australia | [WS_CBPOL D.AU](https://data.bis.org/topics/CBPOL/BIS%2CWS_CBPOL%2C1.0/D.AU) · BIS | Cash rate target. |

## Headline inflation

The dashboard displays year-over-year percent changes. Monthly and quarterly dates identify the reference period. The first day is used internally to index each period.

| Economy | Series and source | Frequency and definition |
| --- | --- | --- |
| United States | [CPIAUCNS](https://fred.stlouisfed.org/series/CPIAUCNS) · BLS via FRED | Monthly all-items CPI-U, unadjusted index (1982–84 = 100). Download begins January 2009 to calculate Year-over-Year inflation from January 2010. The October 2025 data gap leaves October 2026 YoY unavailable. [BLS October 2026 release](https://www.bls.gov/news.release/archives/cpi_11102026.htm) |
| Euro area | [HICP.M.U2.N.000000.4D0.ANR](https://data.ecb.europa.eu/data/datasets/HICP/HICP.M.U2.N.000000.4D0.ANR) · Eurostat via ECB | Monthly all-items HICP annual rate, changing euro area composition. Recent figures can be provisional. |
| United Kingdom | [D7G7 (MM23)](https://www.ons.gov.uk/economy/inflationandpriceindices/timeseries/d7g7/mm23) · ONS | Monthly all-items CPI annual rate. |
| Japan | [JPN.M.N.CPI.PA._T.N.GY](https://sdmx.oecd.org/public/rest/data/OECD.SDD.TPS,DSD_PRICES_COICOP2018@DF_PRICES_C2018_ALL,1.0/JPN.M.N.CPI.PA._T.N.GY?startPeriod=2010) · OECD COICOP 2018 | Monthly all-items national CPI annual growth, unadjusted. |
| Australia | [AUS.Q.N.CPI.PA._T.N.GY](https://sdmx.oecd.org/public/rest/data/OECD.SDD.TPS,DSD_PRICES_COICOP2018@DF_PRICES_C2018_ALL,1.0/AUS.Q.N.CPI.PA._T.N.GY?startPeriod=2010) · OECD COICOP 2018 | Quarterly all-items CPI annual growth, unadjusted. |

## FX rates

These Federal Reserve H.10 series via FRED contain daily noon New York buying rates. Dates are the source observation dates. Weekends and holidays may be absent or blank.

| Pair | FRED series | Quote unit |
| --- | --- | --- |
| EUR/USD | [DEXUSEU](https://fred.stlouisfed.org/series/DEXUSEU) | USD per EUR |
| GBP/USD | [DEXUSUK](https://fred.stlouisfed.org/series/DEXUSUK) | USD per GBP |
| USD/JPY | [DEXJPUS](https://fred.stlouisfed.org/series/DEXJPUS) | JPY per USD |
| AUD/USD | [DEXUSAL](https://fred.stlouisfed.org/series/DEXUSAL) | USD per AUD |

## Validation and freshness

- The pipeline validates series identifiers or CSV columns, date uniqueness, source units where encoded, finite values, and positive FX quotes and CPI index levels. It preserves missing observations and opens gaps for absent reference periods. Each source is refreshed independently and a failed download leaves the last validated file intact.
- The app caches data for one hour. **Refresh source data** forces a new fetch. A failed refresh shows a feed issue and the last validated download with its original UTC timestamp, if available. The observation date and retrieval timestamp are distinct.
- Observations are flagged stale after 10 days for daily feeds, 50 days after month-end for monthly feeds, or 75 days after quarter-end for quarterly feeds. These are calendar-day thresholds. The app labels a series unavailable when it has no validated observations.
- Coverage begins in January 2010 where the source supplies data. Source revisions, holidays, missing releases, and policy regime changes affect coverage. The disk cache is a last-good download and does not preserve previous revisions. Latest data in the charts and tables may change when upstream sources revise their records.
- The local virtual environment, cached source files, `.env` variants, and `.streamlit/secrets.toml` are Git-ignored.
