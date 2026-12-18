from src.search import GLOBAL_SCAN_UNIVERSE
from src.theme_discovery import BASKETS


def test_all_us_theme_members_are_configured_for_refresh():
    scan = [ticker for ticker, _, country in GLOBAL_SCAN_UNIVERSE if country == "미국"]
    assert len(scan) == len(set(scan))
    expected = {symbol for members in BASKETS["US"].values() for symbol in members}
    assert expected.issubset(set(scan))
