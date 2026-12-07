from minervini.fundamentals import _build
from minervini.nse_fundamentals import _yoy_from_quarters


def test_yoy_from_quarters_computes_growth_and_prior():
    quarters = [
        {"eps": 40.0, "revenue": 100.0},
        {"eps": 30.0, "revenue": 90.0},
        {"eps": 20.0, "revenue": 80.0},
        {"eps": 15.0, "revenue": 70.0},
        {"eps": 20.0, "revenue": 50.0},
        {"eps": 10.0, "revenue": 40.0},
    ]
    earnings, sales, prior = _yoy_from_quarters(quarters)
    assert earnings == 1.0  # 40 / 20 - 1
    assert sales == 1.0  # 100 / 50 - 1
    assert prior == 2.0  # 30 / 10 - 1


def test_leadership_tone_uses_both_legs():
    fund = _build(0.44, 0.32, 0.20, "NSE filings")
    assert fund.leadership is True
    assert "SEPA leadership" in fund.summary
    assert "quarterly earnings +44%" in fund.summary
    assert "source NSE filings" in fund.summary


def test_sales_only_is_not_full_leadership():
    fund = _build(None, 0.53, None, "NSE filings")
    assert fund.leadership is False
    assert "Sales look strong" in fund.summary
