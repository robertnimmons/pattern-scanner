"""Cones for the charting site: hand-checked maths, no lookahead, JSON schema, honesty checks."""
import json
import math
import shutil
import subprocess

import numpy as np
import pandas as pd
import pytest

from patternscan import cones as C
from patternscan import scanner, web_export
from patternscan.data import ROOT, synthetic

WEB = ROOT / "web"


# ------------------------------------------------------------------ hand calculations
def _zigzag(n=21, step=0.01, start=100.0):
    """Closes whose log returns alternate +step, -step (20 returns for n=21)."""
    r = np.array([step if k % 2 == 0 else -step for k in range(n - 1)])
    return start * np.exp(np.r_[0.0, np.cumsum(r)])


def test_z_values_are_the_68_and_95_quantiles():
    from statistics import NormalDist
    nd = NormalDist()
    assert nd.cdf(C.Z68) - nd.cdf(-C.Z68) == pytest.approx(0.68, abs=1e-12)
    assert nd.cdf(C.Z95) - nd.cdf(-C.Z95) == pytest.approx(0.95, abs=1e-12)


def test_realized_vol_matches_hand_calculation():
    c = _zigzag()
    sig = C.realized_vol(c)
    # 20 returns of +/-0.01, mean 0: sample sd = sqrt(20 * 0.0001 / 19)
    assert sig[20] == pytest.approx(math.sqrt(20 * 0.0001 / 19), rel=1e-12)
    assert sig[20] == pytest.approx(0.010259783520851542, rel=1e-12)
    assert np.isnan(sig[:20]).all()  # not enough history before day 20


def test_band_matches_hand_calculation():
    # close 100, daily sigma 2%, 4 days ahead: width = z * 0.02 * sqrt(4) = z * 0.04
    lo68, hi68 = C.vol_band(100.0, 0.02, 4, C.Z68)
    lo95, hi95 = C.vol_band(100.0, 0.02, 4, C.Z95)
    assert hi68 == pytest.approx(100 * math.exp(0.994457883209753 * 0.04), rel=1e-12)
    # worked by hand: 0.99446 x 0.04 = 0.039778, 1.95996 x 0.04 = 0.078399
    assert hi68 == pytest.approx(104.0580, abs=1e-4)   # 100 x e^0.039778
    assert lo68 == pytest.approx(96.1002, abs=1e-4)    # 100 x e^-0.039778
    assert hi95 == pytest.approx(108.1554, abs=1e-4)   # 100 x e^0.078399
    assert lo95 == pytest.approx(92.4596, abs=1e-4)    # 100 x e^-0.078399
    # lognormal: bands are symmetric in log space, so lo * hi = close^2
    assert lo95 * hi95 == pytest.approx(100.0 ** 2)
    cone = C.vol_cone(100.0, 0.02, 20)
    assert cone["hi68"][3] == pytest.approx(hi68) and cone["lo95"][3] == pytest.approx(lo95)
    assert np.all(np.diff(cone["hi95"]) > 0) and np.all(np.diff(cone["lo95"]) < 0)  # widens


def test_calibration_frame_hand_row():
    c = _zigzag(40)
    df = pd.DataFrame({"close": c}, index=pd.bdate_range("2020-01-01", periods=len(c)))
    f = C.calibration_frame(df, horizons=(5,))
    row = f.iloc[0]               # first start day with a sigma is day 20
    assert row["date"] == df.index[20]
    sig = math.sqrt(20 * 0.0001 / 19)
    exp_z = math.log(c[25] / c[20]) / (sig * math.sqrt(5))
    assert row["z"] == pytest.approx(exp_z)
    assert bool(row["in68"]) == (abs(exp_z) <= C.Z68)


def test_calibration_hits_target_on_ideal_lognormal_data():
    """With constant volatility and normal returns the bands must hold ~68% / ~95%."""
    rng = np.random.default_rng(3)
    data = {}
    for k in range(4):
        r = rng.normal(0, 0.015, 5000)
        c = 100 * np.exp(np.cumsum(r))
        data[f"X{k}"] = pd.DataFrame({"close": c}, index=pd.bdate_range("2000-01-03", periods=len(c)))
    cal = C.calibration(data, {t: "stock" for t in data})
    for h in ("5", "10", "20"):
        # sigma is estimated from only 20 days, so the bands are a little noisy (slightly under target)
        assert 0.64 <= cal["overall"]["all"][h]["in68"] <= 0.70
        assert 0.92 <= cal["overall"]["all"][h]["in95"] <= 0.96


# ------------------------------------------------------------------ no lookahead
def _universe():
    return {f"T{k}": synthetic(900, seed=40 + k) for k in range(3)}


def _poison_after(data, date, seed=0):
    rng = np.random.default_rng(seed)
    out = {}
    for t, df in data.items():
        bad = df.copy()
        m = bad.index > date
        n = int(m.sum())
        bad.loc[m, ["open", "high", "low", "close"]] = (bad.loc[m, ["open", "high", "low", "close"]].to_numpy()
                                                       * rng.lognormal(0, 0.5, (n, 1)))
        bad.loc[m, "volume"] = rng.lognormal(20, 2, n)
        out[t] = bad
    return out


def _cones(data):
    ev = {t: C.pattern_events(df) for t, df in data.items()}
    return ev, C.pattern_cones(data, ev, min_n=5)   # small min_n so many cones exist on short fake data


@pytest.mark.parametrize("cut", [150, 400, 650])
def test_cones_ignore_everything_after_the_start_date(cut):
    data = _universe()
    date = data["T0"].index[cut]
    ev, pc = _cones(data)
    bad = _poison_after(data, date)
    ev2, pc2 = _cones(bad)
    checked = 0
    for t in data:
        # volatility cone inputs up to the start date are identical
        s1 = C.realized_vol(data[t]["close"])[: cut + 1]
        s2 = C.realized_vol(bad[t]["close"])[: cut + 1]
        assert np.allclose(s1, s2, equal_nan=True)
        # pattern cones for every signal on or before the start date are identical
        e1 = ev[t][ev[t]["i"] <= cut].reset_index(drop=True)
        e2 = ev2[t][ev2[t]["i"] <= cut].reset_index(drop=True)
        pd.testing.assert_frame_equal(e1, e2)
        for k in range(len(e1)):
            assert pc[t][k] == pc2[t][k]
            checked += pc[t][k] is not None
    assert checked > 0, "test data produced no cones to compare"


def test_pattern_cone_only_counts_outcomes_known_by_the_start_date():
    data = _universe()
    ev, pc = _cones(data)
    t = "T0"
    df, e = data[t], ev[t]
    known = C._known_by(df, e["i"].to_numpy(), C.PATTERN_DAYS)
    for k, row in enumerate(e.itertuples()):
        c = pc[t][k]
        if c is None or c["src"] != "ticker":
            continue
        same = (e["pattern"] == row.pattern) & (e["direction"] == row.direction)
        n_expected = int((same & (known <= df.index.values[row.i])).sum())
        assert c["n"] == n_expected
        assert row.i - C.PATTERN_DAYS >= 0


def test_too_few_cases_gives_no_cone():
    data = _universe()
    ev = {t: C.pattern_events(df) for t, df in data.items()}
    pc = C.pattern_cones(data, ev, min_n=10_000)
    assert all(c is None for v in pc.values() for c in v)


# ------------------------------------------------------------------ JSON export + schema
@pytest.fixture(scope="module")
def exported(tmp_path_factory):
    out = tmp_path_factory.mktemp("webdata")
    data = {f"FAKE{k}": synthetic(700, seed=k) for k in range(2)}
    web_export.export(data, {t: "stock" for t in data}, out, source="synthetic")
    return out


def _validate(path, schema_name):
    jsonschema = pytest.importorskip("jsonschema")
    schema = json.loads((WEB / "schema" / schema_name).read_text())
    jsonschema.validate(json.loads(path.read_text()), schema)


def test_exported_json_matches_schema(exported):
    _validate(exported / "index.json", "index.schema.json")
    _validate(exported / "calibration.json", "calibration.schema.json")
    for f in exported.glob("FAKE*.json"):
        _validate(f, "ticker.schema.json")


def test_schema_rejects_a_bad_file(exported):
    jsonschema = pytest.importorskip("jsonschema")
    d = json.loads((exported / "FAKE0.json").read_text())
    d["forecast"] = [1, 2, 3]               # unknown keys (e.g. a single forecast line) are refused
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(d, json.loads((WEB / "schema" / "ticker.schema.json").read_text()))


def test_export_arrays_line_up(exported):
    d = json.loads((exported / "FAKE0.json").read_text())
    n = len(d["t"])
    assert all(len(d[k]) == n for k in "ohlcv") and len(d["sigma"]) == n
    assert d["t"] == sorted(d["t"]) and all(e["i"] < n for e in d["events"])
    assert len(d["future"]) == C.CONE_DAYS and d["future"][0] > d["t"][-1]


def test_pattern_info_reads_results_without_changing_them():
    before = (ROOT / "results" / "results.json").read_bytes()
    info = web_export.pattern_info()
    assert len(info) == 15 and (ROOT / "results" / "results.json").read_bytes() == before
    passed = json.loads((ROOT / "config" / "pass_list.json").read_text())["passed"]
    assert sum(p["passed"] for p in info) == len(passed)


# ------------------------------------------------------------------ front end
@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_javascript_cone_math_matches_python():
    js = (WEB / "assets" / "cone-math.js").as_posix()
    closes = list(np.round(synthetic(80, seed=5)["close"].to_numpy(), 4))
    script = (f"const M=require({json.dumps(js)});const c={json.dumps(closes)};"
              "console.log(JSON.stringify({cone:M.volCone(123.45,0.0175,20),sma:M.sma(c,20),ema:M.ema(c,8),"
              "pc:M.patternCone(50,[[-0.1,-0.05,0,0.05,0.1]])}))")
    out = json.loads(subprocess.check_output(["node", "-e", script], text=True))
    py = C.vol_cone(123.45, 0.0175, 20)
    for k in ("lo68", "hi68", "lo95", "hi95"):
        assert np.allclose([r[k] for r in out["cone"]], py[k], rtol=1e-12)
    s = pd.Series(closes)
    assert np.allclose([x for x in out["sma"][19:]], s.rolling(20).mean()[19:], rtol=1e-10)
    assert np.allclose(out["ema"][7:], s.ewm(span=8, adjust=False).mean()[7:], rtol=1e-10)
    assert out["pc"][0]["p10"] == pytest.approx(45) and out["pc"][0]["p90"] == pytest.approx(55)


def test_pages_carry_the_disclaimer_and_attribution():
    for page in ("index.html", "calibration.html"):
        html = (WEB / page).read_text(encoding="utf-8")
        assert "Research tool. Ranges show uncertainty, not predictions. Not trade advice." in html
        assert "https://www.tradingview.com/" in html and "NOTICE" in html
    assert (WEB / "vendor" / "lightweight-charts-5.2.1" / "LICENSE").exists()
    assert (WEB / "vendor" / "lightweight-charts-5.2.1" / "NOTICE").exists()


def test_no_buy_sell_arrows_or_forecast_lines_in_the_chart_code():
    js = (WEB / "assets" / "chart.js").read_text(encoding="utf-8")
    assert "arrowUp" not in js and "arrowDown" not in js
    assert '"buy"' not in js.lower() and '"sell"' not in js.lower()


# ------------------------------------------------------------------ monthly Discord post
def test_monthly_post_includes_calibration(monkeypatch):
    sent = []
    monkeypatch.setattr(scanner.discord, "post", lambda text: sent.append(text) or "stub")
    data = {"SPY": synthetic(600, seed=1)}
    monkeypatch.setattr(scanner.D, "load_universe", lambda *a, **k: (data, {"SPY": "etf"}, []))
    monkeypatch.setattr(scanner, "read_log", lambda: pd.DataFrame(columns=scanner.LOG_COLS))
    msg = scanner.monthly()
    assert sent and "Volatility-cone calibration" in sent[0] and "68% band" in msg
    assert "Live signals: none logged" in msg


@pytest.mark.skipif(not (WEB / "data" / "index.json").exists(), reason="site data not built (run web_export)")
def test_built_site_data_matches_schema():
    """The real export (built in CI before every deploy) must match the schema too."""
    _validate(WEB / "data" / "index.json", "index.schema.json")
    _validate(WEB / "data" / "calibration.json", "calibration.schema.json")
    for t in json.loads((WEB / "data" / "index.json").read_text())["tickers"]:
        _validate(WEB / "data" / f"{t['ticker']}.json", "ticker.schema.json")


def test_unfinished_bar_is_dropped_during_the_trading_day():
    import datetime as dt
    df = synthetic(30, start="2026-10-19")           # last bar is 2026-11-27 (a Friday)
    last = df.index[-1]
    ny = dt.timezone(dt.timedelta(hours=-5))         # New York in winter
    during = dt.datetime(last.year, last.month, last.day, 12, 20, tzinfo=ny)
    after = dt.datetime(last.year, last.month, last.day, 16, 30, tzinfo=ny)
    assert web_export.drop_unfinished_bar({"X": df}, during)["X"].index[-1] < last
    assert web_export.drop_unfinished_bar({"X": df}, after)["X"].index[-1] == last
