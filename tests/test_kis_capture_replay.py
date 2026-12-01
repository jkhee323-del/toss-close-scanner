"""Regression for live capture and replay using simulated provider messages."""
import pandas as pd
import pytest

from src import kis_cvd_capture as capture
from src.kis_trades import CAPTURE_SOURCE, read_kis_capture


def message():
    rows = []
    for hour, volume, accumulated, side in [("090001", "10", "100", "1"), ("090002", "4", "104", "5")]:
        fields = ["0"] * 46
        for offset, value in zip(capture.FIELD_OFFSETS, ("005930", "20261127", hour, "70000", volume, accumulated, side)):
            fields[offset] = value
        rows.extend(fields)
    return "0|H0STCNT0|2|" + "^".join(rows)


class FakeSocket:
    def __init__(self):
        self.sent = False

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def send(self, data):
        pass

    def recv(self, **kwargs):
        if self.sent:
            raise TimeoutError()
        self.sent = True
        return message()


def test_capture_output_can_be_replayed(monkeypatch, tmp_path):
    monkeypatch.setattr(capture, "connect", lambda *a, **kw: FakeSocket())
    result = capture.capture("005930", 10, "test-only")
    assert result["accumulated_volume"].tolist() == [100, 104]
    assert result["cvd"].tolist() == [10, 6]
    path = tmp_path / "capture.csv"
    result.to_csv(path, index=False)
    replayed = read_kis_capture(path, "005930")
    assert replayed["accumulated_volume"].tolist() == [100, 104]
    assert replayed["cvd"].tolist() == [10, 6]


@pytest.mark.parametrize("totals", [[9, 13], [100, 100], [100, 105], [100, 99]])
def test_replay_rejects_gaps_duplicates_and_invalid_initial_volume(tmp_path, totals):
    path = tmp_path / "invalid.csv"
    pd.DataFrame({"timestamp": ["2026-11-27T09:00:01+09:00", "2026-11-27T09:00:02+09:00"],
                  "volume": [10, 4], "price": [70000, 70000], "aggressor_side": ["buy", "sell"],
                  "accumulated_volume": totals, "symbol": ["005930"] * 2, "source": [CAPTURE_SOURCE] * 2}).to_csv(path, index=False)
    with pytest.raises(ValueError, match="누락·중복·역순"):
        read_kis_capture(path, "005930")
