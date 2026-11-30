/* Cone maths shared by the chart pages. Mirrors src/patternscan/cones.py exactly;
 * tests/test_web.py runs this file under Node and compares it with the Python numbers.
 *
 * Volatility cone (zero-drift lognormal): band(h) = close_t * exp(+/- z * sigma_t * sqrt(h)),
 * z = 0.9945 for 68% and 1.9600 for 95%, sigma_t = stdev of the last 20 daily log returns.
 * No centre line is ever produced: the model says nothing about direction.
 */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.ConeMath = factory();
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";
  var Z68 = 0.994457883209753;
  var Z95 = 1.959963984540054;

  function band(price, sigma, h, z) {
    var w = z * sigma * Math.sqrt(h);
    return [price * Math.exp(-w), price * Math.exp(w)];
  }

  /** Volatility cone from close `price` with daily sigma, for h = 1..days. */
  function volCone(price, sigma, days) {
    var out = [];
    for (var h = 1; h <= days; h++) {
      var a = band(price, sigma, h, Z68), b = band(price, sigma, h, Z95);
      out.push({ h: h, lo68: a[0], hi68: a[1], lo95: b[0], hi95: b[1] });
    }
    return out;
  }

  /** Pattern cone: q[h-1] = [p10,p25,p50,p75,p90] returns -> prices from `price`. */
  function patternCone(price, q) {
    return q.map(function (row, k) {
      return { h: k + 1, p10: price * (1 + row[0]), p25: price * (1 + row[1]), p50: price * (1 + row[2]),
               p75: price * (1 + row[3]), p90: price * (1 + row[4]) };
    });
  }

  /** Simple and exponential moving averages; causal (value at i uses values <= i). */
  function sma(x, n) {
    var out = new Array(x.length).fill(null), s = 0;
    for (var i = 0; i < x.length; i++) {
      s += x[i];
      if (i >= n) s -= x[i - n];
      if (i >= n - 1) out[i] = s / n;
    }
    return out;
  }
  function ema(x, n) {
    var out = new Array(x.length).fill(null), k = 2 / (n + 1), e = null;
    for (var i = 0; i < x.length; i++) {
      e = e === null ? x[i] : x[i] * k + e * (1 - k);
      if (i >= n - 1) out[i] = e;
    }
    return out;
  }

  /** Where did the actual close land? "inside 68%", "inside 95%" or "outside 95%". */
  function landed(cone, h, close) {
    var c = cone[h - 1];
    if (!c || close == null) return null;
    if (close >= c.lo68 && close <= c.hi68) return "inside 68%";
    if (close >= c.lo95 && close <= c.hi95) return "inside 95% (outside 68%)";
    return "outside 95%";
  }

  return { Z68: Z68, Z95: Z95, band: band, volCone: volCone, patternCone: patternCone,
           sma: sma, ema: ema, landed: landed };
});
