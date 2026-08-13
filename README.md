# Finance Tracker

A local PySide6 application for forecasting UK employment income, ESPP and RSU
vests alongside recurring and one-off spending. All data is stored in a small
SQLite database on your computer.

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB)
![UI](https://img.shields.io/badge/UI-PySide6-41CD52)

## Run from source

Clone the repository, create a virtual environment and run the application
directly from the checkout:

```bash
git clone https://github.com/MrShedman/finance_tracker.git
cd finance_tracker

python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e .
python run.py
```

The editable install keeps the Python package linked to this checkout and
installs the dependencies declared in `pyproject.toml`. It does not create a
macOS application or copy the source elsewhere. After the initial setup, start
the application with `source .venv/bin/activate` followed by `python run.py`, or
run `.venv/bin/python run.py` directly.

If macOS reports that it cannot find the `cocoa` platform plugin, clear the
filesystem `hidden` flag inherited by some `.venv` installations, then retry:

```bash
chflags -R nohidden .venv
.venv/bin/python run.py
```

The launcher also repairs that flag on PySide6 runtime files when it can do so.

The database is stored as `finance_tracker.db` in this source folder. Its exact
path is printed in the terminal and shown at the bottom of the window.

## How the forecast works

- Add a monthly pay plan containing annual salary, extra pay for that month,
  monthly BIK, pension percentage and ESPP percentage. Choose the relevant
  household member; each person's plan carries forward independently.
- Pay is forecast on each person's selected pay day, with Income Tax and NI
  estimated separately. Each person can use a PAYE tax code such as `1257L`,
  `K11`, `0T`, `BR`, `D0`, `D1` or `NT`. Published Income Tax, NI and loan
  thresholds are selected from each payment's tax year; later dates use the
  most recent complete payroll rules available. Pension is assumed to be salary
  sacrifice against base salary. ESPP is assumed to be an after-tax deduction
  against base salary. BIK affects Income Tax but is not paid as cash and is not
  charged employee Class 1 NI.
- Enter a Yahoo Finance ticker and fetch its latest available price plus 1, 3
  or 5 years of adjusted daily history. Stock prices quoted outside GBP are
  converted using current and historical Yahoo FX data; London prices reported
  in pence are converted to pounds. The calculated annual volatility therefore
  includes both stock and exchange-rate movement relevant to a GBP household.
  A compact chart shows the GBP price history and its CAGR. You can copy that
  historical appreciation into the forward assumption explicitly; fetching
  never replaces it silently. The downloaded history is cached in the local
  database. Manual GBP price, as-of date, appreciation and volatility inputs
  remain available offline.
- Add an ESPP offering start and purchase date. The purchase price is 85% of the
  lower projected price on those dates. January and July purchases infer the
  usual August and February offering starts.
- Add RSU vests with only the employee, vest date and share count. Their future
  price is projected automatically and their net value is estimated after
  marginal Income Tax and employee NI.
- Recurring expenses use a next-due date and a frequency in months (1 for
  monthly, 12 for yearly). One-off expenses occur on their due date. Use the
  checkbox beside either kind of payment to include or exclude it instantly
  without deleting its details.
- Add current and savings accounts to establish the opening cash balance. The
  forecast then reports closing cash and the first projected cash shortfall.
- The chart plots cash after every forecast event. Hover over a point for its
  breakdown, or use the table beside it for pay, equity, spending, net change
  and closing cash in each calendar month. The first displayed month includes
  events from today onward; later rows run from the 1st to the final day.
- Select one undergraduate student-loan plan per person, plus an optional
  postgraduate loan. The published monthly threshold and 9% or 6% deduction
  are applied to NI-able pay, including bonuses and taxable equity vests.
- Save the current inputs as named scenario snapshots. Selecting a snapshot
  changes the forecast without overwriting the editable working data below it;
  editing live data returns the forecast to `Working data` automatically.
- Run the Monte Carlo forecast to model thousands of coherent company-stock
  paths. It recalculates ESPP lookback purchases, RSU values and their estimated
  tax for every path, then shows 10–90% and 25–75% ranges around the median.
  The run button fills with live progress while the calculation remains in a
  background thread. Salary and spending remain fixed so the range represents
  stock uncertainty.

The single-view interface includes section jump links, a compact forecast
summary that remains visible while scrolling, explicit create/update states,
empty-table guidance and saved/unsaved feedback. A completed Monte Carlo run
can be switched between baseline and simulation views without rerunning it.
Market downloads show progress and distinguish newly updated, cached and manual
price data.

The tax estimator stores published 2025/26 and 2026/27 Personal Allowance,
non-savings Income Tax bands, employee Class 1 category A NI thresholds and
student-loan thresholds. England/Wales/Northern Ireland and Scottish bands are
supported. Numeric allowance codes, K codes and common fixed-rate codes are
modelled, including the 50% K-code payslip cap. It is still a planning estimate
rather than a full cumulative PAYE implementation: week-1/month-1
reconciliation, outstanding loan balances and stop notices, pension annual
allowances, capital gains, employer withholding mechanics and scheme-specific
rules are not modelled.

Official assumptions:

- [Income Tax rates and allowances](https://www.gov.uk/income-tax-rates)
- [PAYE tax code meanings](https://www.gov.uk/tax-codes/what-your-tax-code-means)
- [2026/27 employer rates and NI thresholds](https://www.gov.uk/guidance/rates-and-thresholds-for-employers-2026-to-2027)
- [Student and postgraduate loan deductions](https://www.gov.uk/guidance/special-rules-for-student-loans)

## Tests

Install the development dependencies once, then run the suite:

```bash
python -m pip install -e ".[dev]"
python -m pytest
```

GitHub Actions runs the same tests on Python 3.11, 3.12, 3.13 and 3.14 for
every pull request and every push to `main`.

## Source layout

The calculation and persistence modules live at the package root. The PySide6
code is grouped separately so forecast logic can be tested without constructing
the interface:

```text
src/finance_tracker/
├── database.py              # Stable persistence facade and CRUD operations
├── database_schema.py       # Schema creation and legacy migrations
├── forecast.py              # Public forecast types and utility API
├── forecast_builder.py      # Stateful pay, ESPP, RSU and expense event builder
├── tax.py                   # UK payroll calculations and tax-year rules
├── monte_carlo.py           # Stock-path simulation
├── market_data.py           # Yahoo price/history retrieval and GBP conversion
└── ui/
    ├── main_window.py       # Page composition and application coordination
    ├── forecast_view.py     # Summaries, cash chart and monthly table
    ├── editor_dismissal.py  # Click-away behavior for row editors
    ├── simulation_controller.py
    ├── widgets.py           # Shared Qt controls and formatting helpers
    ├── charts/
    └── panels/
        ├── household.py
        ├── income.py
        ├── expenses.py
        └── equity/          # Stock assumptions, ESPP and RSU sections
```

`MainWindow` coordinates these components, while `Database` remains the single
entry point for storage. New UI work should normally live in its relevant panel
or view rather than expanding the main window.

## License

Finance Tracker is available under the [MIT License](LICENSE).
