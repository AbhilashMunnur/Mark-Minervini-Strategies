from minervini.dcf import (
    equity_dcf,
    fcf_cagr,
    format_multiple,
    is_financial,
    normalized_fcf,
    sustainable_growth,
    value_multiple,
)


def test_growth_is_capped_and_does_not_use_a_quarter_as_a_five_year_rate():
    assert sustainable_growth(earnings_growth=0.64, sales_growth=0.35) == 0.15
    assert abs(sustainable_growth(earnings_growth=0.10, sales_growth=0.20) - 0.15) < 1e-9
    assert sustainable_growth(earnings_growth=None, sales_growth=None) == 0.08
    assert sustainable_growth(earnings_growth=-0.20, sales_growth=-0.10) == 0.0


def test_normalized_fcf_averages_recent_years_and_rejects_a_negative_base():
    assert normalized_fcf([30.0, 20.0, 10.0, 5.0]) == 20.0
    assert normalized_fcf([-5.0, -4.0, 1.0]) is None
    assert abs(fcf_cagr([121.0, 110.0, 100.0]) - 0.10) < 1e-9
    # A fourth, much older year must not pull the CAGR off the 3-year base.
    assert abs(fcf_cagr([121.0, 110.0, 100.0, 10.0]) - 0.10) < 1e-9


def test_fcfe_value_adds_cash_and_ignores_debt():
    base = value_multiple(fcf0=100.0, shares=10.0, price=50.0, cash=0.0, growth=0.08)
    with_cash = value_multiple(fcf0=100.0, shares=10.0, price=50.0, cash=200.0, growth=0.08)
    assert with_cash.intrinsic_value > base.intrinsic_value
    # Debt is intentionally absent from the FCFE bridge.
    assert "debt" not in value_multiple.__code__.co_varnames


def test_present_value_matches_explicit_discounting():
    fcf0 = 100.0
    growth = 0.0
    discount = 0.12
    terminal_g = 0.045
    cash = fcf0
    expected = 0.0
    for year in range(1, 11):
        rate = growth if year <= 5 else growth * (1 - (year - 5) / 5) + terminal_g * ((year - 5) / 5)
        cash *= 1.0 + rate
        expected += cash / (1.0 + discount) ** year
    terminal = cash * (1.0 + terminal_g) / (discount - terminal_g)
    expected += terminal / (1.0 + discount) ** 10
    got = equity_dcf(fcf0, growth)
    assert got is not None and abs(got - expected) < 1e-6


def test_multiple_is_intrinsic_over_price():
    rich = value_multiple(fcf0=100.0, shares=10.0, price=20.0, growth=0.08)
    poor = value_multiple(fcf0=100.0, shares=10.0, price=500.0, growth=0.08)
    assert rich.multiple is not None and rich.multiple > 1.0
    assert poor.multiple is not None and poor.multiple < 1.0
    assert abs(rich.multiple - rich.intrinsic_value / 20.0) < 1e-9


def test_financials_are_flagged_and_labels_keep_the_multiple_style():
    assert is_financial("Bank")
    assert is_financial("Finance")
    assert is_financial("Unknown", "Banks - Regional")
    assert not is_financial("IT", "Information Technology Services")
    assert format_multiple(2.14) == "2.1x"
    assert format_multiple(0.72) == "0.7x"
    assert format_multiple(0.03) == "0.03x"
