"""Currency conversion to CAD (PARKED: not wired into the app yet).

Kept on this branch for when portfolio planning, or any feature that values non-CAD
amounts, needs conversion. On main, Baseline uses only price returns, so conversion
had no effect and was removed.

Plan: step 1 uses STATIC rates (one approximate long-run average per pair, below);
step 2 uses FLOATING historical rates (e.g. Bank of Canada Valet API or yfinance
USDCAD=X) applied on each buy date and valuation date.

Note: a single fixed rate used both when buying and when valuing cancels out, so it
only matters once amounts are held or reported in a non-CAD currency, or once rates float.
"""

from __future__ import annotations

BASE_CURRENCY = "CAD"

# 1 unit of currency = X CAD. Approximate averages, not live quotes.
STATIC_FX_TO_CAD: dict[str, float] = {
    "CAD": 1.0,
    "USD": 1.35,
    "EUR": 1.50,
    "GBP": 1.75,
    "GBp": 0.0175,  # London-listed prices are often quoted in pence
    "CHF": 1.55,
    "JPY": 0.0095,
    "AUD": 0.92,
    "HKD": 0.175,
}

# Yahoo Finance ticker suffix -> trading currency.
TICKER_SUFFIX_CURRENCY: dict[str, str] = {
    ".TO": "CAD",
    ".V": "CAD",
    ".NE": "CAD",
    ".CN": "CAD",
    ".L": "GBp",
    ".PA": "EUR",
    ".DE": "EUR",
    ".AS": "EUR",
    ".MI": "EUR",
    ".SW": "CHF",
    ".T": "JPY",
    ".AX": "AUD",
    ".HK": "HKD",
}


def currency_from_suffix(ticker: str) -> str | None:
    upper = ticker.upper()
    for suffix, currency in TICKER_SUFFIX_CURRENCY.items():
        if upper.endswith(suffix.upper()):
            return currency
    return None


def to_cad_rate(currency: str) -> float:
    if currency in STATIC_FX_TO_CAD:
        return STATIC_FX_TO_CAD[currency]
    if currency.upper() in STATIC_FX_TO_CAD:
        return STATIC_FX_TO_CAD[currency.upper()]
    supported = ", ".join(sorted(STATIC_FX_TO_CAD))
    raise ValueError(f"No static exchange rate for {currency}. Supported currencies: {supported}.")


def to_cad(amount: float, currency: str) -> float:
    return amount * to_cad_rate(currency)
