import pytest

from tfsa_planner.fx import BASE_CURRENCY, STATIC_FX_TO_CAD, currency_from_suffix, to_cad, to_cad_rate


def test_base_currency_is_cad():
    assert BASE_CURRENCY == "CAD"
    assert to_cad_rate("CAD") == 1.0


def test_static_rates_are_positive():
    assert all(rate > 0 for rate in STATIC_FX_TO_CAD.values())


def test_usd_rate_is_plausible():
    assert 1.0 < to_cad_rate("USD") < 2.0


def test_to_cad():
    assert to_cad(100, "USD") == pytest.approx(100 * STATIC_FX_TO_CAD["USD"])


def test_unknown_currency_raises():
    with pytest.raises(ValueError):
        to_cad_rate("XYZ")


@pytest.mark.parametrize(
    ("ticker", "currency"),
    [("XIU.TO", "CAD"), ("ry.to", "CAD"), ("ABC.V", "CAD"), ("VOD.L", "GBp"), ("SPY", None)],
)
def test_currency_from_suffix(ticker, currency):
    assert currency_from_suffix(ticker) == currency
