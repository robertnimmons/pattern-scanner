/* Calibration scorecard: reads data/calibration.json (built by patternscan.web_export). */
(function () {
  "use strict";
  var LWC = window.LightweightCharts;
  var $ = function (id) { return document.getElementById(id); };
  var css = function (n) { return getComputedStyle(document.documentElement).getPropertyValue(n).trim(); };
  var dark = matchMedia("(prefers-color-scheme: dark)").matches && document.documentElement.dataset.theme !== "light";
  var HCOL = dark ? { 5: "#338ced", 10: "#e76624", 20: "#00a888" } : { 5: "#257de0", 10: "#f47230", 20: "#00b894" };
  var pct = function (x, d) { return x === null || x === undefined ? "n/a" : (x * 100).toFixed(d === undefined ? 1 : d) + "%"; };
  var cls = function (x, target) { return x === null ? "" : Math.abs(x - target) <= 0.03 ? "good" : "bad"; };
  var C;

  function headline() {
    var o = C.overall.all, r = C.overall.recent, h = C.horizons;
    var rows = h.map(function (k) {
      return "<tr><td>" + k + " days</td><td class='" + cls(o[k].in68, .68) + "'>" + pct(o[k].in68) + "</td><td class='" + cls(o[k].in95, .95) + "'>" +
        pct(o[k].in95) + "</td><td class='" + cls(r[k].in68, .68) + "'>" + pct(r[k].in68) + "</td><td class='" + cls(r[k].in95, .95) + "'>" + pct(r[k].in95) +
        "</td><td>" + o[k].n.toLocaleString() + "</td></tr>";
    }).join("");
    var o10 = o["10"];
    var verdict68 = Math.abs(o10.in68 - .68) <= .03 ? "The 68% band is <b>about right</b>" : (o10.in68 < .68 ? "The 68% band is <b>too narrow</b>" : "The 68% band is <b>too wide</b>");
    var verdict95 = Math.abs(o10.in95 - .95) <= .02 ? "the 95% band is about right" : (o10.in95 < .95 ? "the 95% band is <b>too narrow</b>: price escaped it " + pct(1 - o10.in95, 0) + " of the time instead of 5%" : "the 95% band is too wide");
    $("headline").innerHTML = "<h3>All tickers, data through " + C.data_through + "</h3><p>" + verdict68 + " (10-day hit rate " + pct(o10.in68) +
      " vs 68% target), but " + verdict95 + ".</p><div class='tablewrap'><table><tr><th>Horizon</th><th>68% band<br>all history</th><th>95% band<br>all history</th>" +
      "<th>68% band<br>last 12 mo</th><th>95% band<br>last 12 mo</th><th>Windows</th></tr>" + rows + "</table></div>";
  }

  function lineChart(el, key, target) {
    var ch = LWC.createChart(el, { autoSize: true,
      layout: { background: { type: "solid", color: css("--bg") }, textColor: css("--muted"), attributionLogo: true },
      grid: { vertLines: { visible: false }, horzLines: { color: "rgba(128,128,128,0.12)" } },
      rightPriceScale: { borderColor: css("--border") }, timeScale: { borderColor: css("--border") },
      localization: { priceFormatter: function (p) { return (p * 100).toFixed(0) + "%"; } } });
    var any;
    C.horizons.forEach(function (h) {
      var s = C.series[h], data = s.t.map(function (t, i) { return { time: t, value: s[key][i] }; });
      var ser = ch.addSeries(LWC.LineSeries, { color: HCOL[h], lineWidth: 2, priceLineVisible: false, lastValueVisible: false,
        title: h + "d" });
      ser.setData(data); any = any || data;
    });
    var tgt = ch.addSeries(LWC.LineSeries, { color: css("--muted"), lineWidth: 1, lineStyle: 2, priceLineVisible: false,
      lastValueVisible: false, crosshairMarkerVisible: false });
    tgt.setData([{ time: any[0].time, value: target }, { time: any[any.length - 1].time, value: target }]);
    ch.timeScale().fitContent();
  }

  function tickerTable(span) {
    var h = C.horizons, head = "<tr><th>Ticker</th>" + h.map(function (k) { return "<th>" + k + "d 68%</th><th>" + k + "d 95%</th>"; }).join("") + "<th>Since</th></tr>";
    var rows = Object.keys(C.per_ticker).map(function (t) {
      var x = C.per_ticker[t], b = x[span];
      return "<tr><td>" + t + " <span class='muted small'>" + x.kind + "</span></td>" + h.map(function (k) {
        return "<td class='" + cls(b[k].in68, .68) + "'>" + pct(b[k].in68, 0) + "</td><td class='" + cls(b[k].in95, .95) + "'>" + pct(b[k].in95, 0) + "</td>";
      }).join("") + "<td class='muted'>" + x.first.slice(0, 4) + "</td></tr>";
    });
    var o = C.overall[span];
    rows.push("<tr><td><b>All</b></td>" + h.map(function (k) { return "<td><b>" + pct(o[k].in68, 0) + "</b></td><td><b>" + pct(o[k].in95, 0) + "</b></td>"; }).join("") + "<td></td></tr>");
    $("tickers").innerHTML = head + rows.join("");
  }

  function fail() {
    var f = C.fail, h10 = "10";
    var reg = f.by_regime, kind = f.by_kind, j = f.jumps[h10];
    var worst = f.worst_months_10d.map(function (w) { return "<tr><td>" + w.month + "</td><td>" + pct(w.in68, 0) + "</td><td>" + pct(w.in95, 0) + "</td></tr>"; }).join("");
    $("fail").innerHTML = "<h3>Where the cones fail</h3>" +
      "<p><b>1. After calm periods.</b> When the last 20 days were quiet (the calmest third of each ticker's history), the cone is drawn narrow, and " +
      "volatility tends to come back. Then the 10-day 68% band held only <b>" + pct(reg.calm[h10].in68) + "</b> and the 95% band <b>" + pct(reg.calm[h10].in95) +
      "</b>. After jumpy periods the opposite: " + pct(reg.jumpy[h10].in68) + " / " + pct(reg.jumpy[h10].in95) + " (too wide). Averaged together the two errors partly cancel, " +
      "which is why the overall 68% number looks fine.</p>" +
      "<p><b>2. Jumps: earnings gaps, news, crashes.</b> We have no earnings calendar, so we flag any window with a one-day move bigger than " + f.jump_sigmas +
      "x the cone's daily volatility. Only " + pct(j.windows_with_jump, 0) + " of 10-day windows had one, but they explain <b>" + pct(j.misses95_with_jump, 0) +
      "</b> of the 95% misses. Without a jump the 95% band held " + pct(j.in95_without_jump) + "; with one, " + pct(j.in95_with_jump) + ".</p>" +
      "<p><b>3. Single stocks more than ETFs.</b> 10-day 95% band: ETFs " + pct(kind.etf[h10].in95) + ", single stocks " + pct(kind.stock[h10].in95) +
      " (stocks have earnings gaps, the index ETFs mostly don't).</p>" +
      "<p><b>4. Both directions.</b> Of the 10-day 95% misses, " + pct(f.misses95_10d_down_share, 0) + " were price falling below the band and " +
      pct(1 - f.misses95_10d_down_share, 0) + " rising above it. Big rallies (often short squeezes or earnings beats) break the band about as often as crashes.</p>" +
      "<div class='small'><b>Worst months</b> for the 10-day bands (windows starting that month, all tickers):</div>" +
      "<div class='tablewrap'><table><tr><th>Month</th><th>68% held</th><th>95% held</th></tr>" + worst + "</table></div>" +
      "<p class='small muted'>The model assumes returns follow a bell curve with today's volatility. Real markets have fat tails and volatility that changes, " +
      "so the 95% band should be read as roughly a 90% band.</p>";
  }

  fetch("data/calibration.json").then(function (r) { if (!r.ok) throw new Error("calibration.json " + r.status); return r.json(); }).then(function (c) {
    C = c;
    headline();
    lineChart($("c68"), "in68", 0.68);
    lineChart($("c95"), "in95", 0.95);
    $("legend2").innerHTML = C.horizons.map(function (h) {
      return "<span class='chip'><span class='sw' style='background:" + HCOL[h] + "'></span>" + h + " trading days ahead</span>"; }).join("");
    tickerTable("all");
    Array.prototype.forEach.call(document.querySelectorAll("input[name=span]"), function (r) { r.onchange = function () { tickerTable(r.value); }; });
    fail();
    $("build").textContent = "Data through " + C.data_through + ".";
  }).catch(function (e) { $("headline").textContent = "Could not load calibration data: " + e.message; });
})();
