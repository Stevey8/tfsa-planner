# tfsa-planner

A Streamlit app for planning a Canadian **TFSA** (Tax-Free Savings Account).

**Try it: [tfsa-planner.streamlit.app](https://tfsa-planner.streamlit.app), no install needed.**

**Why:** Most Canadians don't know how much TFSA room they've built up, or what waiting a few years
really costs. Pick a profile and a ticker, then click Run.

Profile and mode are in the sidebar (on a phone, tap **»** at the top left). The ticker defaults to
SPY (the **?** next to it lists the bundled tickers), and the end date (year and month) defaults to
the last complete month. The app remembers the last ticker, end date and late start you entered as
you switch modes. Each profile's details (birth year, the year it turns 18, first eligible year,
investing start) show under the profile picker. The layout works on phones and laptops.

**For illustration only. Not financial advice.**

> **Everything is in Canadian dollars (CAD).** Contribution room, contributions, balances and
> results are all CAD. The Baseline modes use only a ticker's percentage return (adjusted for splits
> and dividends), so CAD contributions grow at that ticker's return.

The calculations are deterministic (fixed formulas, no randomness). There is no database and no login.
**This version assumes no withdrawals.**

## Modes

- **Baseline:** "What if I had put my full TFSA room into one ticker every year, starting the year I
  became eligible?" Each year's room is invested on the first trading day of January, using adjusted
  prices (splits and dividends included).
- **Baseline (late start):** "I became eligible in year X but started investing in year Y (and month M)."
  The first contribution is all unused room from X through Y, invested on the first trading day of
  month M. Every later year adds that year's room in January. A mid-year first year is flagged as a
  partial year (e.g. "From Jul, 6 of 12 months").
- **Baseline comparison:** two Baseline models (A and B) side by side, each with its own ticker,
  start year/month and end year/month, so you can compare tickers as well as start and end dates.
  Both use the sidebar's first eligible year. By default, Model A invests on time (January of that
  year) and Model B uses the profile's late start, so the gap in final balance is the cost of time
  out of the market.
- **TFSA room by year:** a reference table of the official CRA annual limits since 2009, with the
  running total (C$116,500 by 2027). It notes that later years aren't announced yet and are
  estimated at the latest limit; the note moves forward a year whenever a new limit is added.
- **Custom history (beta):** the free-form tab. From your actual contribution history (catch-up or
  manual first amount, room or manual yearly amounts, per-year overrides) and today's balance, solves
  for the single annual return you effectively earned. Use it for irregular histories that the
  Baseline models don't cover. Per-year overrides are entered as JSON, e.g.
  `{"2021": 3000, "2022": 0, "2024": 10000}`: C$3,000 in 2021, nothing in 2022, C$10,000 in 2024.
- **Future projection (beta):** projects your balance forward from an assumed annual return and
  future contributions. It also solves for the return needed to reach a target balance.

Beta modes work, but their inputs and results may still change.

### Coming next

Three features are in development and can't be used yet: **Probabilistic projection** (a range of
likely outcomes instead of a single fixed-return path), **Portfolio** (more than one ticker in the
same TFSA) and **Withdrawals** (taking money out, and the room it gives back the next year). They
appear at the bottom of the **Mode** dropdown marked **(WIP)**, greyed out and not selectable, and
will become beta modes once they work.

## Assumptions

- **Eligibility:** your first eligible year is the later of the year you turned 18 and the year you
  became a Canadian resident, and no earlier than 2009 (when the TFSA launched). The app's default
  assumes you were a resident by 18, so change the year if you arrived later.
- **Contribution room:** the official CRA annual limits for 2009-2027 are built into the app
  (`tfsa_planner/core.py`). That's C$116,500 cumulative as of 2027.
- **Future room (2028 onward):** held flat at **C$7,500/year**, the latest confirmed limit
  (`FUTURE_ROOM_ASSUMPTION`). The real limit is indexed to inflation, rounded to the nearest $500,
  and announced by CRA each November. Indexation has never lowered it, so 7,500 works as a
  conservative floor. Add each new limit to the table when CRA announces it.
- **Timing:** each year's room goes in as one lump sum on the first trading day of January (a late
  start's catch-up goes in on the first trading day of its start month).
- **End month:** the final year is valued at the end of the chosen end month. An end before December
  makes it a partial year (e.g. "to Jun 2024", 6 of 12 months); its return covers only that part and
  is not annualized. Bundled data has one price per month, so a month-end value uses the first
  trading day of the next month.
- **Current year:** when price data stops before Dec 31 (bundled files stop at the last complete
  month), the final year is marked **year-to-date** (e.g. 11 of 12 months through Nov 30).
  An end past the latest price (e.g. Dec 2026 before December's prices are in) stops at the latest
  price, with a note saying so. End years can't go past the current year.
- **Ticker currency:** Baseline applies a ticker's percentage return to CAD contributions. Prices
  for US tickers (SPY, QQQ, NVDA) are shown in USD and labelled as such; exchange-rate changes are
  not modelled.
- **No withdrawals:** the app doesn't model withdrawals, or the contribution room that withdrawals give back.
- **Not modelled:** fees, taxes on foreign dividends (e.g. US withholding tax) and over-contribution penalties.

## Price data

A few common tickers ship with the repo in `data/prices/`, so they work offline and don't depend
on Yahoo Finance. Each file keeps only the prices the app uses: the adjusted close on the first
trading day of each month and the last trading day of each year.

| Ticker | What |
|---|---|
| SPY | S&P 500 ETF |
| QQQ | Nasdaq-100 ETF |
| NVDA | NVIDIA |
| XIU.TO | iShares S&P/TSX 60 ETF |
| RY.TO | Royal Bank of Canada |

The snapshots stop at the end of the **last complete month** (currently 2026-11-30). They're
refreshed monthly: a month's data is added only after that month ends, so December 2026 arrives
in January 2027.

Any other ticker, or a year range the snapshots don't cover, is fetched live through `yfinance`.
Each run takes its whole price series from one source, never a mix of bundled and live data.
Yahoo recalculates adjusted closes back through history whenever a dividend is paid, so mixing the
two would show a jump where they meet.
Yahoo Finance sometimes rate-limits or blocks requests, especially from cloud servers.
`data/prices/manifest.json` records the cutoff and when the snapshots were last updated. To refresh them, run:

```bash
python scripts/update_prices.py
```

## Profiles and privacy

The repo is set up so that no personal data is ever committed:

- `data/profiles/*.json` are **fictional demo profiles**. They're committed and safe to share.
- `data/person.json` is **your real profile**. It's **gitignored** and stays on your machine. To
  create it, run `cp data/person.example.json data/person.json` and edit the copy.
- If `data/person.json` exists, it appears first in the sidebar as "(local only)". Fresh clones,
  CI and public deployments only see the demo profiles.
- A test fails if `data/person.json` is ever removed from `.gitignore`.

Profiles only set defaults: birth year, first eligible year and, optionally, when you started
investing:

```json
{ "name": "My TFSA profile", "birth_year": 1995, "late_start": { "year": 2017, "month": 5 } }
```

`late_start` sets the starting value for the late-start mode and for Model B in Baseline comparison.
Without it, the profile starts in January of its first eligible year. During a session, the late
start you enter is shared by both, and switching profiles resets it to that profile's default.
Balances you type into the app aren't saved.

## License

The code is under the [MIT License](LICENSE). The bundled price data in `data/prices/` comes from
Yahoo Finance, is included for illustration only, and isn't covered by the MIT license.

## Run locally

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

The tests cover the room rules, contribution schedules, solvers, the bundled price data and its
month-end cutoff, end months, profile privacy, and a headless run of every available app mode
(Streamlit `AppTest`), including a check that the WIP modes can't be opened. The tests never call
Yahoo Finance. GitHub Actions runs them on every push and pull request (`.github/workflows/ci.yml`).

## Project layout

```
app.py                      Streamlit entry point: page layout, sidebar, mode dispatch
ui/                         Streamlit interface: one module per mode group, plus shared
                            inputs (remembered across modes), results, sidebar, formatting
tfsa_planner/core.py        TFSA room rules, schedules, simulations, solvers (no Streamlit)
tfsa_planner/market_data.py Bundled CSV snapshots + live yfinance fallback
tfsa_planner/profiles.py    Personal (local) and demo profiles
data/prices/                Price snapshots + manifest.json
data/profiles/              Demo profiles
scripts/update_prices.py    Refresh price snapshots
tests/                      pytest suite
```

Dependencies are pinned in `requirements.txt`.
