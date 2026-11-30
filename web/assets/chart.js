/* Chart page: candles, volume, averages, pattern markers, two cones and day-by-day replay.
 * Honesty rules: no single forecast line, no buy/sell arrows. Markers are plain circles. */
(function () {
  "use strict";
  var LWC = window.LightweightCharts, M = window.ConeMath;
  var $ = function (id) { return document.getElementById(id); };
  var css = function (name) { return getComputedStyle(document.documentElement).getPropertyValue(name).trim(); };

  var S = {
    index: null, d: null, ticker: null, patterns: {},
    replay: false, k: 0, revealed: false, evSel: 0,
    show: { ema8: true, sma20: true, sma50: true, vol: true, pat: true, markers: true },
    ind: null, firstDraw: true, markerText: null,
  };
  var cache = {};

  // ---------------------------------------------------------------- cone layer (series primitive)
  function ConeLayer() { this.shapes = []; this._req = null; var self = this;
    this._view = { zOrder: function () { return "bottom"; },
                   renderer: function () { return { draw: function (t) { self._draw(t); } }; } }; }
  ConeLayer.prototype.attached = function (p) { this.chart = p.chart; this.series = p.series; this._req = p.requestUpdate; };
  ConeLayer.prototype.detached = function () { this._req = null; };
  ConeLayer.prototype.updateAllViews = function () {};
  ConeLayer.prototype.paneViews = function () { return [this._view]; };
  ConeLayer.prototype.set = function (shapes) { this.shapes = shapes; if (this._req) this._req(); };
  ConeLayer.prototype.autoscaleInfo = function (a, b) {
    var lo = Infinity, hi = -Infinity;
    this.shapes.forEach(function (s) { s.pts.forEach(function (p) {
      if (p.x >= a && p.x <= b) { lo = Math.min(lo, p.lo); hi = Math.max(hi, p.hi); } }); });
    return isFinite(lo) ? { priceRange: { minValue: lo, maxValue: hi } } : null;
  };
  ConeLayer.prototype._draw = function (target) {
    var ts = this.chart.timeScale(), series = this.series, shapes = this.shapes;
    target.useBitmapCoordinateSpace(function (sc) {
      var ctx = sc.context, hr = sc.horizontalPixelRatio, vr = sc.verticalPixelRatio;
      shapes.forEach(function (s) {
        var top = [], bot = [];
        s.pts.forEach(function (p) {
          var x = ts.logicalToCoordinate(p.x), y1 = series.priceToCoordinate(p.hi), y2 = series.priceToCoordinate(p.lo);
          if (x === null || y1 === null || y2 === null) return;
          top.push([x * hr, y1 * vr]); bot.push([x * hr, y2 * vr]);
        });
        if (top.length < 2) return;
        ctx.beginPath();
        if (s.edgeOnly) {           // a faint dotted edge (median of past outcomes), never a solid line
          ctx.setLineDash([2 * hr, 3 * hr]); ctx.lineWidth = 1 * hr; ctx.strokeStyle = s.color;
          top.forEach(function (p, i) { if (i) ctx.lineTo(p[0], p[1]); else ctx.moveTo(p[0], p[1]); });
          ctx.stroke(); ctx.setLineDash([]); return;
        }
        top.forEach(function (p, i) { if (i) ctx.lineTo(p[0], p[1]); else ctx.moveTo(p[0], p[1]); });
        for (var i = bot.length - 1; i >= 0; i--) ctx.lineTo(bot[i][0], bot[i][1]);
        ctx.closePath(); ctx.fillStyle = s.color; ctx.fill();
      });
    });
  };

  // ---------------------------------------------------------------- chart setup
  var chart, candles, volume, lines = {}, markersApi, cones = new ConeLayer();
  function makeChart() {
    var el = $("chart");
    chart = LWC.createChart(el, {
      autoSize: true,
      layout: { background: { type: "solid", color: css("--bg") }, textColor: css("--muted"), attributionLogo: true,
                fontFamily: "system-ui, -apple-system, Segoe UI, Roboto, sans-serif" },
      grid: { vertLines: { color: "rgba(128,128,128,0.08)" }, horzLines: { color: "rgba(128,128,128,0.08)" } },
      rightPriceScale: { borderColor: css("--border") },
      timeScale: { borderColor: css("--border"), rightOffset: 4 },
      crosshair: { mode: 0 },
      localization: { priceFormatter: function (p) { return p >= 1000 ? p.toFixed(0) : p.toFixed(2); } },
    });
    candles = chart.addSeries(LWC.CandlestickSeries, {
      upColor: css("--up"), downColor: css("--down"), wickUpColor: css("--up"), wickDownColor: css("--down"),
      borderVisible: false, priceLineVisible: false });
    volume = chart.addSeries(LWC.HistogramSeries, { priceScaleId: "vol", priceFormat: { type: "volume" },
      lastValueVisible: false, priceLineVisible: false, color: "rgba(128,128,128,0.35)" });
    chart.priceScale("vol").applyOptions({ scaleMargins: { top: 0.82, bottom: 0 } });
    [["ema8", "--ema8"], ["sma20", "--sma20"], ["sma50", "--sma50"]].forEach(function (x) {
      lines[x[0]] = chart.addSeries(LWC.LineSeries, { color: css(x[1]), lineWidth: 2, priceLineVisible: false,
        lastValueVisible: false, crosshairMarkerVisible: false });
    });
    candles.attachPrimitive(cones);
    markersApi = LWC.createSeriesMarkers(candles, []);
    chart.subscribeCrosshairMove(onHover);
    chart.subscribeClick(onClick);
    chart.timeScale().subscribeVisibleLogicalRangeChange(function () { updateMarkers(false); });
  }

  // ---------------------------------------------------------------- data
  function load(url) {
    if (cache[url]) return Promise.resolve(cache[url]);
    return fetch(url).then(function (r) { if (!r.ok) throw new Error(url + " " + r.status); return r.json(); })
      .then(function (j) { cache[url] = j; return j; });
  }
  function slotDate(j) {            // date for logical index j (real bar, or a future trading day)
    var d = S.d; if (j < d.t.length) return d.t[j];
    return d.future[j - d.t.length] || null;
  }
  function eventsAt(j) { return S.d.evByI[j] || []; }

  function prepare(d) {
    d.evByI = {}; d.evIdx = [];
    d.events.forEach(function (e) { (d.evByI[e.i] = d.evByI[e.i] || []).push(e); });
    d.evIdx = Object.keys(d.evByI).map(Number).sort(function (a, b) { return a - b; });
    d.iByDate = {}; d.t.forEach(function (t, i) { d.iByDate[t] = i; });
    d.ind = { ema8: M.ema(d.c, 8), sma20: M.sma(d.c, 20), sma50: M.sma(d.c, 50) };
    return d;
  }

  function selectTicker(t, keepDate) {
    S.ticker = t; $("ticker").value = t;
    return load("data/" + t + ".json").then(function (d) {
      S.d = d.evByI ? d : prepare(d);
      var n = S.d.t.length;
      if (keepDate && S.replay) S.k = indexOnOrBefore(keepDate); else S.k = n - 1;
      S.revealed = false; S.evSel = 0; S.firstDraw = true;
      render();
    });
  }
  function indexOnOrBefore(date) {
    var t = S.d.t, lo = 0, hi = t.length - 1, ans = 20;
    while (lo <= hi) { var m = (lo + hi) >> 1; if (t[m] <= date) { ans = m; lo = m + 1; } else hi = m - 1; }
    return Math.max(ans, 20);
  }

  // ---------------------------------------------------------------- render
  function render() {
    var d = S.d, n = d.t.length, k = S.k;
    var end = S.revealed ? Math.min(k + 20, n - 1) : k;      // last real bar shown
    var fadeUp = "rgba(38,166,154,0.45)", fadeDown = "rgba(239,83,80,0.45)";
    var cd = [], vd = [];
    for (var i = 0; i <= end; i++) {
      var bar = { time: d.t[i], open: d.o[i], high: d.h[i], low: d.l[i], close: d.c[i] };
      var up = d.c[i] >= d.o[i];
      if (i > k) { var col = up ? fadeUp : fadeDown; bar.color = col; bar.wickColor = col; }
      cd.push(bar);
      vd.push({ time: d.t[i], value: d.v[i] || 0, color: i > k ? "rgba(128,128,128,0.18)" : (up ? "rgba(38,166,154,0.35)" : "rgba(239,83,80,0.35)") });
    }
    // empty slots for the 20 trading days after the start date, so the cone has room
    for (var h = end - k + 1; h <= 20; h++) { var dt = slotDate(k + h); if (dt) cd.push({ time: dt }); }
    candles.setData(cd);
    volume.setData(vd);
    ["ema8", "sma20", "sma50"].forEach(function (key) {
      var arr = d.ind[key], out = [];
      if (S.show[key]) for (var i = 0; i <= end; i++) if (arr[i] !== null) out.push({ time: d.t[i], value: arr[i] });
      lines[key].setData(out);
    });
    S.end = end;
    updateMarkers(true);
    drawCones();
    if (S.firstDraw) {
      var bars = Math.max(35, Math.min(110, Math.round(($("chart").clientWidth || 600) / 7) - 23));
      chart.timeScale().setVisibleLogicalRange({ from: k - bars, to: k + 23 }); S.firstDraw = false;
    }
    else {
      var r = chart.timeScale().getVisibleLogicalRange();
      if (r) { var w = Math.max(40, r.to - r.from); chart.timeScale().setVisibleLogicalRange({ from: k + 23 - w, to: k + 23 }); }
    }
    updatePanels();
    updateHeader();
  }

  function updateMarkers(force) {
    if (!S.d) return;
    var r = chart.timeScale().getVisibleLogicalRange();
    var px = $("chart").clientWidth || 600;
    var withText = r ? px / Math.max(1, r.to - r.from) >= 11 : false;   // labels only when bars are wide enough
    if (!force && withText === S.markerText) return;
    S.markerText = withText;
    var out = [], d = S.d;
    if (S.show.markers) d.events.forEach(function (e, idx) {
      if (e.i > S.end) return;
      var p = S.patterns[e.p] || {}, pass = !!p.passed;
      out.push({ time: d.t[e.i], position: e.d > 0 ? "belowBar" : "aboveBar", shape: "circle", size: 0.8,
                 color: pass ? css("--pass") : css("--fail"), id: "ev" + idx,
                 text: withText ? "#" + p.number + (pass ? " passed" : " failed test") : "" });
    });
    markersApi.setMarkers(out);
  }

  function drawCones() {
    var d = S.d, k = S.k, shapes = [], vc = null, pc = null;
    S.vc = null; S.pc = null; S.pcEvent = null;
    var sigma = d.sigma[k], close = d.c[k];
    if (sigma !== null && sigma > 0) {
      vc = M.volCone(close, sigma, 20); S.vc = vc;
      if (S.show.vol) {
        var p95 = [{ x: k, lo: close, hi: close }], p68 = [{ x: k, lo: close, hi: close }];
        vc.forEach(function (c) { p95.push({ x: k + c.h, lo: c.lo95, hi: c.hi95 }); p68.push({ x: k + c.h, lo: c.lo68, hi: c.hi68 }); });
        shapes.push({ pts: p95, color: "rgba(" + css("--cone") + ",0.13)" });
        shapes.push({ pts: p68, color: "rgba(" + css("--cone") + ",0.22)" });
      }
    }
    var evs = eventsAt(k).filter(function (e) { return e.cone; });
    if (evs.length) {
      var e = evs[Math.min(S.evSel, evs.length - 1)];
      pc = M.patternCone(close, e.cone.q); S.pc = pc; S.pcEvent = e;
      if (S.show.pat) {
        var c = "rgba(" + css("--pcone") + ",";
        var start = { x: k, lo: close, hi: close };
        var band = function (a, b) { return [start].concat(pc.map(function (r) { return { x: k + r.h, lo: r[a], hi: r[b] }; })); };
        shapes.push({ pts: band("p10", "p90"), color: c + "0.16)" });
        shapes.push({ pts: band("p25", "p75"), color: c + "0.26)" });
        shapes.push({ pts: [start].concat(pc.map(function (r) { return { x: k + r.h, lo: r.p50, hi: r.p50 }; })),
                      color: c + "0.7)", edgeOnly: true });
      }
    }
    cones.set(shapes);
  }

  // ---------------------------------------------------------------- panels
  function pct(x, dgt) { return x === null || x === undefined ? "n/a" : (x * 100).toFixed(dgt === undefined ? 0 : dgt) + "%"; }
  function money(x) { return x >= 1000 ? x.toFixed(0) : x.toFixed(2); }
  function esc(s) { return String(s).replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; }); }

  function updateHeader() {
    var d = S.d, k = S.k;
    $("asof").textContent = (S.replay ? "Replay as of the close of " : "Latest close: ") + d.t[k] +
      (S.replay && !S.revealed ? " (later prices hidden)" : "");
    $("date").value = d.t[k];
    $("reveal").disabled = k >= d.t.length - 1;
    $("reveal").textContent = S.revealed ? "Hide again" : "Reveal";
    $("prevDay").disabled = k <= 20; $("nextDay").disabled = k >= d.t.length - 1;
    var h = "#" + S.ticker + (S.replay ? "@" + d.t[k] : "");
    if (location.hash !== h) history.replaceState(null, "", h);
  }

  function updatePanels() {
    var d = S.d, k = S.k, out = [];
    out.push("<h3>Ranges from the close of " + d.t[k] + " (" + money(d.c[k]) + ")</h3>");
    if (S.vc) {
      var v5 = S.vc[4], v20 = S.vc[19];
      out.push("<div><span class='sw box' style='background:rgba(var(--cone),.4)'></span> <b>Volatility cone</b>: " +
        "20-day volatility " + pct(d.sigma[k] * Math.sqrt(252), 0) + " a year. In 5 trading days, 68% range " +
        money(v5.lo68) + "–" + money(v5.hi68) + ", 95% range " + money(v5.lo95) + "–" + money(v5.hi95) +
        ". In 20 days, 68% " + money(v20.lo68) + "–" + money(v20.hi68) + ".</div>");
    } else out.push("<div class='muted'>Not enough history for a volatility cone (needs 20 days).</div>");
    var all = eventsAt(k);
    if (all.length) {
      var opts = all.map(function (e, i) { var p = S.patterns[e.p];
        return "<option value='" + i + "'" + (i === S.evSel ? " selected" : "") + ">" + esc(p.name) + "</option>"; }).join("");
      if (S.pcEvent) {
        var e = S.pcEvent, r10 = S.pc[9];
        out.push("<div style='margin-top:6px'><span class='sw box' style='background:rgba(var(--pcone),.4)'></span> <b>Pattern cone</b>" +
          (all.length > 1 ? " <select id='evSel' aria-label='Pattern'>" + opts + "</select>" : ": " + esc(S.patterns[e.p].name)) +
          (e.d > 0 ? " (bullish)" : " (bearish)") +
          ". Based on <b>" + e.cone.n + " earlier cases</b> (" + (e.cone.src === "ticker" ? "this ticker" : "all tickers pooled, fewer than 30 on " + esc(S.ticker)) +
          "). After 10 days, half of them ended between " + money(r10.p25) + " and " + money(r10.p75) +
          ", and 80% between " + money(r10.p10) + " and " + money(r10.p90) + ".</div>");
      } else {
        out.push("<div style='margin-top:6px' class='muted'>A pattern fired today but fewer than 30 earlier cases had a known outcome, even pooled across tickers, so no pattern cone is drawn.</div>");
      }
    } else out.push("<div class='muted' style='margin-top:6px'>No pattern fired on this day, so there is no pattern cone." +
      (S.replay ? " Use <b>Pattern ▶</b> to jump to one." : "") + "</div>");
    out.push("<div class='small muted' style='margin-top:6px'>Both cones use only prices up to this close. They are ranges, not forecasts. <a href='calibration.html'>How often are they right?</a></div>");
    $("conePanel").innerHTML = out.join("");
    var sel = $("evSel"); if (sel) sel.onchange = function () { S.evSel = +sel.value; drawCones(); updatePanels(); };
    revealPanel();
  }

  function revealPanel() {
    var el = $("revealPanel"), d = S.d, k = S.k;
    if (!S.replay || !S.revealed) { el.hidden = true; return; }
    var rows = [];
    [5, 10, 20].forEach(function (h) {
      var j = k + h; if (j >= d.t.length) { rows.push("<tr><td>+" + h + " days</td><td colspan=3 class='muted'>not happened yet</td></tr>"); return; }
      var c = d.c[j], ch = c / d.c[k] - 1;
      var vol = S.vc ? M.landed(S.vc, h, c) : "n/a";
      var pat = "";
      if (S.pc && h <= 10) {
        var r = S.pc[h - 1];
        pat = c < r.p10 ? "below 10th pct" : c < r.p25 ? "10th–25th" : c < r.p50 ? "25th–50th" : c <= r.p75 ? "50th–75th" : c <= r.p90 ? "75th–90th" : "above 90th pct";
      }
      rows.push("<tr><td>+" + h + "d <span class='muted small'>" + d.t[j] + "</span></td><td>" + money(c) + " (" + (ch >= 0 ? "+" : "") + (ch * 100).toFixed(1) +
        "%)</td><td class='" + (vol === "outside 95%" ? "bad" : "") + "'>" + vol + "</td><td>" + (pat || "–") + "</td></tr>");
    });
    el.innerHTML = "<h3>What actually happened</h3><div class='tablewrap'><table><tr><th>When</th><th>Close</th><th>Vol. cone</th><th>Pattern cone</th></tr>" +
      rows.join("") + "</table></div><div class='small muted'>One outcome says little. The <a href='calibration.html'>calibration page</a> checks every day in history.</div>";
    el.hidden = false;
  }

  function eventInfo(j) {
    var el = $("eventPanel"), evs = eventsAt(j);
    if (!evs.length || j > S.end) { el.hidden = true; return; }
    var html = ["<h3>Pattern(s) on " + S.d.t[j] + "</h3>"];
    evs.forEach(function (e) {
      var p = S.patterns[e.p], tr = p.periods.training || {}, ho = p.periods.holdout || {};
      var ttr = (tr.per_ticker || {})[S.ticker], tho = (ho.per_ticker || {})[S.ticker];
      html.push("<div style='margin:6px 0'><b>#" + p.number + " " + esc(p.name) + "</b> · " + (e.d > 0 ? "bullish" : "bearish") +
        " · " + (p.passed ? "<span class='tag pass'>passed the test</span>" : "<span class='tag fail'>failed test</span>") +
        "<div class='small'>Trade-rule win rate, all 17 tickers: 2010-2020 <b>" + pct(tr.win) + "</b> of " + (tr.n || 0) +
        " · 2021-today <b>" + pct(ho.win) + "</b> of " + (ho.n || 0) + "." +
        (ttr || tho ? " On " + esc(S.ticker) + ": " + (ttr ? pct(ttr.win) + " of " + ttr.n : "–") + " / " + (tho ? pct(tho.win) + " of " + tho.n : "–") + "." : "") +
        (p.passed ? "" : " It did not beat random entry days after costs in both periods, so treat it as noise.") +
        "</div></div>");
    });
    html.push("<div class='small muted'>Win rate = share of trades that made money after costs with the research's stop/target/10-day rule. Small samples (under ~30) are noise.</div>");
    if (j !== S.k || !S.replay) html.push("<button id='replayHere' style='margin-top:6px'>Replay from this day</button>");
    el.innerHTML = html.join(""); el.hidden = false;
    var b = $("replayHere"); if (b) b.onclick = function () { enterReplay(j); };
  }

  // ---------------------------------------------------------------- interaction
  function onHover(param) {
    var lg = $("legend"), d = S.d;
    if (!d) return;
    var j = param && param.logical !== undefined ? Math.round(param.logical) : S.end;
    var h = j - S.k;
    if (h >= 1 && h <= 20 && j > S.end && S.vc) {
      var c = S.vc[h - 1], s = "<b>" + (slotDate(j) || "") + "</b> · day +" + h + " · 68% " + money(c.lo68) + "–" + money(c.hi68) +
        " · 95% " + money(c.lo95) + "–" + money(c.hi95);
      if (S.pc && h <= 10) { var r = S.pc[h - 1]; s += " · pattern 10–90th " + money(r.p10) + "–" + money(r.p90); }
      lg.innerHTML = s; return;
    }
    if (j < 0 || j > S.end) j = S.end;
    lg.innerHTML = "<b>" + esc(S.ticker) + "</b> " + d.t[j] + " · O " + money(d.o[j]) + " H " + money(d.h[j]) + " L " + money(d.l[j]) +
      " C " + money(d.c[j]) + (eventsAt(j).length ? " · <b>" + eventsAt(j).length + " pattern(s): tap</b>" : "");
  }
  function onClick(param) {
    if (!param || param.logical === undefined) return;
    var j = Math.round(param.logical);
    if (eventsAt(j).length && j <= S.end) eventInfo(j); else $("eventPanel").hidden = true;
  }
  function enterReplay(j) {
    S.replay = true; $("replayBar").hidden = false; $("replayBtn").hidden = true;
    S.k = Math.max(20, Math.min(j, S.d.t.length - 1)); S.revealed = false; S.evSel = 0;
    $("eventPanel").hidden = true; render();
    $("chart").scrollIntoView({ block: "nearest" });
  }
  function exitReplay() {
    S.replay = false; $("replayBar").hidden = true; $("replayBtn").hidden = false;
    S.k = S.d.t.length - 1; S.revealed = false; S.firstDraw = true; render();
  }
  function step(n) { var k = Math.max(20, Math.min(S.d.t.length - 1, S.k + n)); if (k !== S.k) { S.k = k; S.revealed = false; S.evSel = 0; render(); } }
  function jumpEvent(dir) {
    var ix = S.d.evIdx, k = S.k, t = null;
    if (dir > 0) { for (var i = 0; i < ix.length; i++) if (ix[i] > k) { t = ix[i]; break; } }
    else { for (var i2 = ix.length - 1; i2 >= 0; i2--) if (ix[i2] < k && ix[i2] >= 20) { t = ix[i2]; break; } }
    if (t !== null) { S.k = t; S.revealed = false; S.evSel = 0; render(); }
  }

  function wire() {
    $("ticker").onchange = function () { selectTicker(this.value, S.replay ? S.d.t[S.k] : null); };
    $("replayBtn").onclick = function () { enterReplay(S.d.t.length - 61); };
    $("exitReplay").onclick = exitReplay;
    $("prevDay").onclick = function () { step(-1); };
    $("nextDay").onclick = function () { step(1); };
    $("prevEv").onclick = function () { jumpEvent(-1); };
    $("nextEv").onclick = function () { jumpEvent(1); };
    $("reveal").onclick = function () { S.revealed = !S.revealed; render(); };
    $("date").onchange = function () { if (this.value) { S.k = indexOnOrBefore(this.value); S.revealed = false; S.evSel = 0; render(); } };
    Array.prototype.forEach.call(document.querySelectorAll("#toggles input"), function (cb) {
      cb.onchange = function () { S.show[cb.dataset.t] = cb.checked; render(); };
    });
    $("methodBtn").onclick = function () { $("method").hidden = false; };
    $("methodClose").onclick = function () { $("method").hidden = true; };
    document.addEventListener("keydown", function (ev) {
      if (ev.target.tagName === "INPUT" || ev.target.tagName === "SELECT") return;
      if (ev.key === "Escape") $("method").hidden = true;
      if (!S.replay) return;
      if (ev.key === "ArrowLeft") { step(-1); ev.preventDefault(); }
      else if (ev.key === "ArrowRight") { step(1); ev.preventDefault(); }
      else if (ev.key === "r" || ev.key === "R") $("reveal").click();
      else if (ev.key === "n" || ev.key === "N") jumpEvent(1);
      else if (ev.key === "p" || ev.key === "P") jumpEvent(-1);
    });
  }

  function start() {
    makeChart(); wire();
    load("data/index.json").then(function (ix) {
      S.index = ix;
      ix.patterns.forEach(function (p) { S.patterns[p.key] = p; });
      $("ticker").innerHTML = ix.tickers.map(function (t) { return "<option>" + esc(t.ticker) + "</option>"; }).join("");
      $("build").textContent = "Data through " + ix.data_through + ", built " + ix.generated_utc.slice(0, 16).replace("T", " ") + " UTC.";
      var m = /^#([A-Z.\-]+)(?:@(\d{4}-\d\d-\d\d))?/.exec(decodeURIComponent(location.hash || ""));
      var t = m && ix.tickers.some(function (x) { return x.ticker === m[1]; }) ? m[1] : ix.tickers[0].ticker;
      return selectTicker(t).then(function () { if (m && m[2]) enterReplay(indexOnOrBefore(m[2])); });
    }).catch(function (e) {
      $("conePanel").innerHTML = "<b>Could not load data.</b> " + esc(e.message) +
        "<div class='small muted'>Run <code>python -m patternscan.web_export --from-snapshot</code> and serve the web folder.</div>";
    });
  }
  window.__chartState = S;
  start();
})();
