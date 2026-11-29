"""Bad-bar checks, short-history flag and the data snapshot."""
import numpy as np
import pandas as pd

from patternscan import data as D


def test_bad_bars_are_dropped_and_reported():
    df = D.synthetic(50)
    df.iloc[5, df.columns.get_loc("high")] = df.iloc[5]["low"] - 1     # high < low
    df.iloc[9, df.columns.get_loc("close")] = 0                          # non-positive price
    df.iloc[12, df.columns.get_loc("open")] = np.nan                     # missing value
    df.iloc[20, df.columns.get_loc("volume")] = 0                        # zero volume: kept, reported
    out, rep = D.clean(df, "X", check_calendar=False)
    assert len(rep.dropped_bad_bars) == 3 and len(out) == 47
    assert rep.zero_volume_days == [df.index[20].strftime("%Y-%m-%d")]
    assert rep.short_history


def test_missing_trading_days_are_found():
    df = D.synthetic(300, start="2019-01-02")
    sessions = D.nyse_sessions(df.index[0], df.index[-1])
    df = df.loc[df.index.isin(sessions)].drop(index=sessions[100])
    _, rep = D.clean(df, "X")
    assert sessions[100].strftime("%Y-%m-%d") in rep.missing_days


def test_snapshot_roundtrip_is_exact(tmp_path, monkeypatch):
    monkeypatch.setattr(D, "SNAPSHOT", tmp_path)
    df = D.synthetic(200).map(lambda x: float(f"{x:.8g}"))
    D.save_snapshot({"X": df})
    h1 = D.snapshot_hash()
    back = pd.read_csv(tmp_path / "X.csv.gz", index_col="date", parse_dates=True)
    assert (back.to_numpy() == df.to_numpy()).all()
    D.save_snapshot({"X": df})
    assert D.snapshot_hash() == h1
