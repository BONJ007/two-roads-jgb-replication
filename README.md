# Replication package

**"Two Roads to a Thirty-Year High: Supply News, Policy Expectations, and Japan's 2026 Bond Selloff"**
Hidetoshi Itoh (hidetoshi.itoh@gmail.com)

Package version 1.5, 29 December 2026. It matches the submitted version of the paper (29 December 2026). Version 1.5 changes only this README and adds `CITATION.cff`; the code and every number are the same as in version 1.4, which removed the titles from the figures.

## What the package does

One command reproduces every table, figure and number in the text from four public data sources. It then compares each number with the value printed in the paper and writes the comparison to `check_report.txt`. If any number differs, the script exits with status 1.

The code uses the Python standard library only. You do not need third-party packages, Excel or statistical software. It was run with Python 3.14.6 on macOS 12 and takes under a second.

## Files

| File | Purpose |
|---|---|
| `replicate.py` | Loads the data, runs every estimate, writes the tables and the check report |
| `figures.py` | Draws Figures 1–4 as SVG files (called by `replicate.py`) |
| `xlsread.py` | Reads the two Excel 97–2003 (`.xls`) data files, so no spreadsheet program is needed |
| `README.md` | This file |
| `LICENSE` | MIT License |
| `CITATION.cff` | Citation metadata, read by GitHub and Zenodo |

## Data

All data are public. Put the five files below in one folder and keep their names.

| File | Content | Source |
|---|---|---|
| `jgbcm_all.csv` | Daily constant-maturity JGB yields, all maturities, from September 1974. Dates are Japanese era dates (e.g. R8.7.9 = 9 July 2026); the encoding is cp932 | Ministry of Finance, Japan: https://www.mof.go.jp/jgbs/reference/interest_rate/data/jgbcm_all.csv |
| `jgb_historical_data.xls` | Results of every JGB auction, one sheet per maturity | Ministry of Finance, Japan: https://www.mof.go.jp/jgbs/reference/appendix/jgb_historical_data.xls |
| `daily-treasury-par-yield-curve-rates_2025.csv`, `daily-treasury-par-yield-curve-rates_2026.csv` | U.S. Treasury par yield curve rates, one file per year. Rename the downloads to these names if necessary | U.S. Department of the Treasury: https://home.treasury.gov/resource-center/data-chart-center/interest-rates/TextView?type=daily_treasury_yield_curve |
| `RBRTEd.xls` | Europe Brent spot price, daily (sheet "Data 1") | U.S. Energy Information Administration: https://www.eia.gov/dnav/pet/hist/RBRTEd.htm |

The files used for the paper were downloaded on 15 December (MOF yields), 18 December (Treasury and EIA) and 19 December 2026 (MOF auctions). The providers add new days to these files. Every sample in the code ends on a fixed date, so a later download should give the same results unless a provider revises past values. The SHA-256 checksums of the files used for the paper are:

```text
d327abd86fe879f48775a7be025c1dc76e66c4968380e734932f6a2b59079ee4  jgbcm_all.csv
cbd1c767a96cde11f7633cd23cc738b76a697fbd244bd9dd7d555d9446ee2aac  jgb_historical_data.xls
cf2fa3da7f160384b63d2ead698532b1d76cd9f789ce4911e2304db85b14e6d5  daily-treasury-par-yield-curve-rates_2025.csv
7910299e8b2dbbdb2b76e7d205ce6f496d45d3f61745c587088f62caa69771e8  daily-treasury-par-yield-curve-rates_2026.csv
33adad6a96acf2c4a1f4d53c77de3e74010709cfbae173a3aaee035fc0444cef  RBRTEd.xls
```

## How to run

```sh
python3 replicate.py path/to/data path/to/output
```

The script prints the number of checks and mismatches. With the files above it reports 432 checks and 0 mismatches.

## Output

| File | Paper |
|---|---|
| `table3_baseline_regressions.csv` | Table 3 |
| `table4_event_days.csv` | Table 4 |
| `table5_news_types.csv` | Table 5 and Appendix A (every trading day of June and July 2026 with its type) |
| `table6_windows.csv` | Table 6 |
| `table7_auction_panel.csv` | Table 7 |
| `auction_panel.csv` | The 77 auctions behind Table 7 and Figure 3, with the out-of-sample prediction for June–October 2026 |
| `table8_second_leg_2y.csv` | Table 8 (the ten largest residuals; the paper prints five) |
| `table9_baseline_news.csv` | Table 9 (fiscal and issuance news in the baseline period) |
| `robustness_two_day_windows.csv` | Section 7, two-day windows |
| `figures/fig1_yields.svg` … `fig4_june_end.svg` | Figures 1–4. The PNG files in the manuscript and the PDF files submitted with it were rendered from these SVG files in a headless browser |
| `all_numbers.csv` | Every number the script computes, by name |
| `check_report.txt` | Each number next to the value printed in the paper |

## Definitions that matter for exact replication

1. **Timing.** A Tokyo trading day *t* runs from the previous Tokyo close to the close on *t*. The U.S. yield change entered for day *t* runs from the last U.S. session dated before the previous Tokyo day to the last U.S. session dated before *t*; the Brent change uses the EIA spot prices in the same way. Both are therefore known by the Tokyo close. A day is dropped if the 2-, 10- or 30-year JGB yield is missing on that day or the previous Tokyo day.
2. **Units.** Yield changes are in basis points; the Brent change is 100 times the log change.
3. **Baseline.** 1 January 2025 to 29 May 2026 (339 Tokyo days). The first Tokyo day used is 6 January 2025.
4. **Windows.** A window "from *a* to *b*" sums the days after the close on *a* up to and including the close on *b*.
5. **Auction surprises.** The bid-to-cover ratio and the tail (average minus lowest accepted price, in yen) are rounded as in the MOF table (three decimals and 0.01 yen). A surprise is the value minus the mean of the previous six auctions of the same maturity. The working panel used for the paper rounded the surprises to three decimals and *z* to two decimals before standardising within maturity and estimating Table 7. The script applies the same rounding, so Table 7 is reproduced to the last digit. Without the rounding, no coefficient or R² in Table 7 moves by more than 0.001 and no t-statistic by more than 0.01. The prior-loss test in Section 6.5 uses the unrounded values.
6. **Table 8.** The 2-year residual is taken from a regression of the 2-year change on the U.S. and Brent changes over the baseline and excludes the regression constant.
7. **Brent, 12 June to 9 July.** The paper compares the spot prices on the two calendar dates ($88.64 and $74.46, a fall of 16.0%). Under the timing rule above, the regressors for the Tokyo window from 12 June to 9 July cover the prices of 11 June and 8 July instead; their sum is a log change of −19.4%, which `check_report.txt` lists for information. Likewise, the fall of 4.8% between 12 and 15 June cited in Section 6.7 compares the spot prices on those two dates; it enters the regressors only for 16 June.
8. **Table 9 and the baseline standard deviation.** Table 9 uses the residuals of Table 3. The standard deviations "without the four news days" re-estimate Table 3 without 20 May 2025, 27 May 2025, 20 January 2026 and 21 January 2026 (335 days).

## Use of AI tools

The code was written with the assistance of Claude (Opus 5 and Opus 5.5; Anthropic) in December 2026, as declared in the paper. `check_report.txt` compares every number the code computes with the value printed in the paper.

## License

The code is released under the MIT License (see `LICENSE`). The data are not included in the package; they remain subject to their providers' terms of use.

## Citation

If you use the code, please cite the paper:

Itoh, H. (2026). Two Roads to a Thirty-Year High: Supply News, Policy Expectations, and Japan's 2026 Bond Selloff. Working paper.

Each release of this repository is archived on Zenodo, which assigns it a DOI. The DOI of the version used in the paper is given in the paper's Data and Code Availability statement.
