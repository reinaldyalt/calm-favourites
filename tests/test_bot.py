import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "python"))
import bind
import main as bot


def test_nonce_shape():
    nonce = bind.nonce_for("predicted-predictions-week-01", "acct", "agt_x")
    assert nonce.startswith("mf1:") and len(nonce) == 44


def test_symbol_mapping():
    assert bot.symbol_for("will-it-rain", "YES") == "WILL_IT_RAIN_YES.POLYMARKET"
    assert bot.symbol_for("x" * 80, "NO") == ""


def test_parse_prices():
    assert bot.parse_prices({"outcomePrices": '["0.9", "0.1"]'}) == (0.9, 0.1)
    assert bot.parse_prices({"outcomePrices": []}) is None


def test_book_is_small():
    assert bot.POSITION_FRAC * bot.MAX_POSITIONS <= 0.16
