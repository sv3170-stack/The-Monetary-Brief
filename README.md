# The Monetary Brief

*Global Monetary Policy & FX Research*

The Monetary Brief is a Streamlit terminal for tracking central bank policy divergence, headline inflation, G10 foreign exchange, and macroeconomic factors. The research terminal covers the Federal Reserve, European Central Bank, Bank of England, Bank of Japan, and Reserve Bank of Australia, plus EUR/USD, GBP/USD, USD/JPY, and AUD/USD.

The research asks how nominal and inflation-adjusted policy gaps vary across central banks, how those gaps relate to FX returns across historical windows, and whether added macro factors improve a fixed model on unseen months.

## Technology stack

- **Python 3.13 and Streamlit** for the application and interactive research controls.
- **pandas and NumPy** for validated time series, calendar alignment, and transformations.
- **statsmodels and SciPy** for regression and heteroskedasticity- and autocorrelation-consistent inference.
- **Plotly** for time-series charts, fitted lines, and differential heatmaps.
- **Requests and pytest** for public feed retrieval and automated verification.

## Run locally

Use Python 3.13. From the repository root on macOS or Linux:

```sh
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m streamlit run app.py --server.address 127.0.0.1
```

On Windows, activate the environment with `.venv\Scripts\Activate.ps1`. Open [http://127.0.0.1:8501](http://127.0.0.1:8501). The first load fetches data over HTTPS. Every configured feed is public and keyless.

```sh
python -m src.data      # Force a feed refresh and print validated coverage
python -m pytest -q    # Run data-processing tests
```

## Deploy to Streamlit Community Cloud

1. Sign in to [Streamlit Community Cloud](https://share.streamlit.io/) and connect the GitHub account that can deploy the repository.
2. Select **Create app**, then **Yup, I have an app**. Select this repository under `sv3170-stack`, enter `main` as the branch, and use `app.py` as the main file path.
3. Open **Advanced settings**, select **Python 3.13**, leave **Secrets** blank, and click **Save**.
4. Click **Deploy**. Open the assigned `streamlit.app` URL after the build, and verify access in a signed-out browser and the source statuses in Methodology.

Community Cloud installs the pinned `requirements.txt` and the app fetches its public data over HTTPS. The last-good cache is local to the running instance and can disappear on restart. [Streamlit deployment guide](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy)

For an existing deployment, change its public subdomain in **Settings → General** and verify the new URL before updating shared links. A GitHub repository rename changes the app’s deployment coordinates. Keep the existing repository name for uninterrupted hosting. If both names must change, schedule a cutover and follow Streamlit’s delete, rename, and redeploy sequence. [App settings](https://docs.streamlit.io/deploy/streamlit-community-cloud/manage-your-app/app-settings) · [Changing GitHub coordinates](https://docs.streamlit.io/deploy/streamlit-community-cloud/manage-your-app/rename-your-app)

## Key features

The ivory, forest green, copper and slate interface uses a serif masthead, horizontal navigation, and a shared research chart theme.

- **Market Overview** opens with a data-driven Global Macro Brief, a dated policy-rate strip, historical policy rates, recent moves, indicative real-rate comparisons, and a compact FX table.
- **Central Banks** shows dated policy and inflation observations, 3-, 6-, and 12-month changes, bank profiles, a 5×5 policy differential matrix, and historical policy, cumulative change, and inflation charts.
- **FX Research** filters by currency pair and calendar-month range. The findings, model comparison, historical windows, and market history tabs organize the research. CSV exports use the `the-monetary-brief-` filename prefix and include monthly features and observation dates, HAC estimates and model scores, holdout predictions, and historical window statistics.
- **Methodology** documents the research formulas, interpretation limits, and source inventory with first and latest observations, feed links, and UTC validation times.

## Architecture

- `app.py` provides the four Streamlit pages and interactive controls. `assets/terminal.css` and `.streamlit/config.toml` define the editorial design.
- `src/data.py` validates public feeds and manages the local last-good cache. `src/analytics.py` handles rate conventions, snapshots, and policy changes.
- `src/research.py` aligns monthly fixings and policy rates, computes correlations, and supplies OLS and HAC inference. `src/macro.py` constructs dated factors, compares forecast specifications, and summarizes historical windows.
- `src/charts.py` defines the common Plotly theme. `tests/` exercises data validation, chronology, gaps, computations, and regressions without live feed requests.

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

## Market factors

| FRED series | Publisher and source convention | Research use |
| --- | --- | --- |
| [VIXCLS](https://fred.stlouisfed.org/series/VIXCLS) | Cboe Volatility Index, daily close in index points. It measures expected near-term US equity volatility from options. | The level serves as a global risk proxy. Its coverage is specific to US equity options. |
| [DGS10](https://fred.stlouisfed.org/series/DGS10) | Federal Reserve H.15 US Treasury ten-year constant-maturity yield, daily percent per year on an investment basis. | Take the monthly change in basis points. The constant-maturity series measures a yield and does not measure a bond total return. |
| [DCOILWTICO](https://fred.stlouisfed.org/series/DCOILWTICO) | US Energy Information Administration WTI spot at Cushing, daily USD per barrel. | Use the monthly log return `100 × ln(price[t] / price[t−1])` only if both prices are positive. The daily feed retains nonpositive quotes. WTI is a single US oil benchmark. |

## Statistical methodology

| Measure | Calculation and interpretation |
| --- | --- |
| Policy differential | `100 × (base rate − quote rate)` in basis points. Heatmap rows are base currencies and columns are quote currencies. All five rates must share an observation date. |
| Indicative real policy rate | `nominal policy rate − latest YoY headline inflation`. The app displays both dates and the inflation frequency. The measure uses backward-looking inflation and carries no inference about expected real yields. |
| Policy direction | Each horizon compares the latest rate with the last value on or within seven days before its 3-, 6-, or 12-month calendar anchor. A positive, negative, or zero 3-month change indicates tightening, easing, or unchanged. Cumulative change is the net difference from each bank’s first valid rate. |
| FX fixing | H.10 quotations are in units of the quote currency per one unit of the base currency. The last fixing within seven days of month-end represents each completed calendar month. The two policy inputs must share a date in that month, strictly earlier than the fixing and within seven days. |
| FX log return and spread change | `100 × ln(FX[t] / FX[t−1])` and `spread[t] − spread[t−1]`. A positive return means the base currency appreciates. Both computations use consecutive calendar months and require their input values. |
| Pearson and rolling correlations | Paired monthly spread changes and FX log returns. Rolling 12- and 36-month windows require every paired month and variation in both series. The strongest and weakest findings rank absolute correlations, with signed coefficients and sample sizes shown separately. |
| Contemporaneous OLS | `FX return[t] = intercept + slope × spread change[t] + error[t]`. Regressions use complete aligned observations. The output reports HAC standard errors, two-sided p-values, 95% intervals, R², adjusted R², and sample sizes. Slope units are percentage points of return per basis point. |
| Prior-month nominal model | OLS uses an intercept and the prior-month policy spread. |
| Prior-month macro model | OLS adds the inflation differential (bp), VIX level, US 10-year yield change (bp), and oil log return (%) to the nominal model. The indicative real spread is nominal minus inflation and is reserved for descriptive comparisons. |
| Inflation availability | At each FX fixing, take the latest eligible observed price reference period for each economy. Eligibility starts 45 days after month-end or 60 days after quarter-end, strictly before the fixing. Periods expire after 100 days for monthly and 160 days for quarterly releases. These fixed buffers approximate publication lags, and the base and quote reference periods can differ. |
| Market availability | Market observations must fall in the same month and within 14 calendar days before the fixing. The cutoff is two weekdays before fixing for VIX and Treasury yields and five for WTI. These weekday buffers ignore holidays. Oil returns and yield changes require consecutive sampled months. Every model predictor is then lagged by one calendar month. |
| Matched holdout | All displayed models for a pair use the same complete-case sample, with the earliest 80% for training and the final 20% for testing. Minimum sizes are 24 and six months. Compare OOS R², MAE, and RMSE against predicting the historical training mean. OOS R² = 1 − model SSE / benchmark SSE on the same holdout. Negative OOS R² means greater squared error. |
| Robust inference | OLS estimates use Newey–West HAC standard errors with Bartlett weights, a three calendar-month lag, finite-sample correction, and Student-t inference. Missing months contribute no covariance scores and retain their calendar distance. P-values and 95% intervals are unadjusted for multiple comparisons. |
| Historical research windows | European sovereign debt crisis (2010–2012), COVID-19 disruption (2020), global policy tightening (2022–2023), and recent policy (2024 onward). The calendar windows intersect the selected range. Report summed observed FX log returns, observed monthly standard deviation × √12, mean dated policy spread, and paired correlations. |

The specifications are fixed before comparing results. A factor with no eligible observations in a pair’s full history is disclosed and excluded. If matched macro coverage or training variation is insufficient, the nominal model and training mean can still run on their own shared sample. No gaps are interpolated. In particular, the BoJ policy-gap rows do not enter spread-based models. Data before the selected range can supply the first return or lag.

Month-end CPI publication proxies and preliminary releases are imperfect. The historical downloads can include revisions and lack point-in-time vintages and precise release timestamps. Monthly and quarterly inflation inputs update at different rates. Small or changing samples and repeated comparisons limit inference. Models are exploratory, and the results support neither causal conclusions nor trading recommendations.

## Findings from the December 8, 2026 verification

The latest complete month was November 2026. Each row compares the same holdout months within that pair. RMSE is in percentage points of monthly FX log return. Results are recalculated by the app when inputs or dates change.

| Pair | Train / test months | Mean RMSE | Nominal RMSE | Macro RMSE | Nominal OOS R² | Macro OOS R² |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| EUR/USD | 160 / 40 | 1.9957 | 1.9882 | 2.0763 | +0.0075 | −0.0823 |
| GBP/USD | 160 / 40 | 2.0164 | 2.0173 | 2.1487 | −0.0009 | −0.1355 |
| USD/JPY | 127 / 32 | 2.7772 | 2.7775 | 2.7908 | −0.0002 | −0.0098 |
| AUD/USD | 157 / 40 | 2.7920 | 2.8124 | 2.7894 | −0.0147 | +0.0019 |

- The macro model reduced holdout RMSE against the nominal model and the historical mean for AUD/USD only. Its adjusted training R² was 0.0896 for AUD/USD, 0.0403 for EUR/USD, 0.0404 for GBP/USD, and −0.0140 for USD/JPY.
- The strongest full-range lagged pairwise correlations by magnitude were the inflation differential for EUR/USD (+0.199), VIX for GBP/USD (+0.151) and AUD/USD (+0.285), and WTI return for USD/JPY (+0.072). The associations were weak to modest and the samples differ.
- The contemporaneous EUR/USD spread-change correlation was +0.295 in 2010–2012 and −0.320 from 2024 through November 2026. The AUD/USD COVID-19 window had r = −0.512 with 12 paired months, illustrating the importance of sample size and window choice.

## Validation and freshness

- The pipeline validates series identifiers or CSV columns, date uniqueness, source units where encoded, finite values, and positive FX quotes and CPI index levels. It preserves missing observations and opens gaps for absent reference periods. Each source is refreshed independently and a failed download leaves the last validated file intact.
- The app caches data for one hour. **Refresh source data** forces a new fetch. A failed refresh shows a feed issue and the last validated download with its original UTC timestamp, if available. The observation date and retrieval timestamp are distinct.
- Observations are flagged stale after 10 days for daily feeds, 50 days after month-end for monthly feeds, or 75 days after quarter-end for quarterly feeds. These are calendar-day thresholds. The app labels a series unavailable when it has no validated observations.
- Coverage begins in January 2010 where the source supplies data. Source revisions, holidays, missing releases, and policy regime changes affect coverage. The disk cache is a last-good download and does not preserve previous revisions. Latest data in the charts and tables may change when upstream sources revise their records.
- The local virtual environment, cached source files, `.env` variants, and `.streamlit/secrets.toml` are Git-ignored.
