// XP-Gliding Flight Computer: numbers to text, in the pilot's units. The snapshot is SI and degrees
// true (nav/snapshot.py); only this file knows units. Metric: m/s, m, km/h, km. Aviation: knots,
// feet, knots, nautical miles. The wind is in knots with both, as on the HUD and in X-Plane's weather settings.
// Classic script, Chromium 117. License: GPL-3.0-or-later.
"use strict";

var xpg = window.xpg || {};
window.xpg = xpg;

xpg.format = (function () {
  var KT_PER_MS = 1 / 0.514444;
  var FT_PER_M = 1 / 0.3048;
  var KMH_PER_MS = 3.6;
  var NONE = "--";

  var UNITS = {
    metric: {climb: "m/s", height: "m", speed: "km/h", distance: "km", perClimb: 1, perHeight: 1, heightStep: 1,
             perSpeed: KMH_PER_MS, perDistance: 0.001},
    aviation: {climb: "kt", height: "ft", speed: "kt", distance: "nm", perClimb: KT_PER_MS, perHeight: FT_PER_M,
               heightStep: 10, perSpeed: KT_PER_MS, perDistance: 1 / 1852}
  };

  function units(name) {
    return UNITS[name] || UNITS.metric;
  }

  function known(v) {
    return typeof v === "number" && isFinite(v);
  }

  function signed(v, decimals) {
    var text = v.toFixed(decimals);
    if (text === (0).toFixed(decimals) || text === "-" + (0).toFixed(decimals)) return (0).toFixed(decimals);
    return (v > 0 ? "+" : "") + text;
  }

  function climb(ms, u) {
    return known(ms) ? signed(ms * u.perClimb, 1) : NONE;
  }

  function height(m, u, withSign) {
    if (!known(m)) return NONE;
    var v = Math.round(m * u.perHeight / u.heightStep) * u.heightStep;
    return withSign ? signed(v, 0) : v.toFixed(0);
  }

  // Never below zero: X-Plane's indicated airspeed goes negative with the wind from behind on the
  // ground, which no airspeed indicator shows.
  function speed(ms, u) {
    return known(ms) ? (Math.max(0, ms) * u.perSpeed).toFixed(0) : NONE;
  }

  // Tenths below 100 (23.4 km), whole above (231 km).
  function distance(m, u) {
    if (!known(m)) return NONE;
    var v = Math.max(0, m) * u.perDistance;
    return v < 99.95 ? v.toFixed(1) : v.toFixed(0);
  }

  function degrees(deg) {
    if (!known(deg)) return NONE;
    var d = Math.round(deg) % 360;
    if (d === 0) d = 360;
    return ("00" + d).slice(-3) + "°";
  }

  function wind(fromDeg, ms) {
    if (!known(ms)) return NONE;
    if (!known(fromDeg)) return "calm";
    return degrees(fromDeg) + " " + (ms * KT_PER_MS).toFixed(0);
  }

  // The simulator's local time of day, from seconds since midnight: "14:05".
  function clock(s) {
    if (!known(s)) return "--:--";
    var m = Math.floor(s / 60) % 1440;
    if (m < 0) m += 1440;
    return ("0" + Math.floor(m / 60)).slice(-2) + ":" + ("0" + m % 60).slice(-2);
  }

  // A zone's height limits (metres above sea level, null without): "≤1520", "≥460", "460–1520",
  // with the height's unit; "" with none.
  function limits(maxM, minM, u) {
    var hi = known(maxM), lo = known(minM);
    if (!hi && !lo) return "";
    var text = hi && lo ? height(minM, u) + "–" + height(maxM, u) : hi ? "≤" + height(maxM, u) : "≥" + height(minM, u);
    return text + " " + u.height;
  }

  // A value shown in steps of `step`, moved to another step only once the value is three quarters
  // of a step from the one shown. A value that wanders across the edge between two steps would
  // otherwise flip what is shown back and forth, and every flip the page paints costs X-Plane a
  // long frame. `shown` is the step shown, or null for none yet.
  function stepped(value, shown, step) {
    if (typeof shown === "number" && Math.abs(value - shown) < 0.75 * step) return shown;
    return Math.round(value / step) * step;
  }

  // The same for an angle in degrees, 0 to 360.
  function steppedAngle(deg, shown, step) {
    if (typeof shown === "number" && Math.abs(((deg - shown) % 360 + 540) % 360 - 180) < 0.75 * step) return shown;
    return ((Math.round(deg / step) * step) % 360 + 360) % 360;
  }

  return {units: units, known: known, climb: climb, height: height, speed: speed, distance: distance,
          degrees: degrees, wind: wind, clock: clock, limits: limits, stepped: stepped, steppedAngle: steppedAngle};
})();
