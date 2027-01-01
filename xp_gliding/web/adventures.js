// Soaring Adventures (adventures.html): draws what adapter/adventure_window.py says, and sends the
// clicks back. It asks four times a second (xplane.xpg_adventures) and touches the page only when the answer
// is another one, since each repaint costs X-Plane some milliseconds. The cards and the card come apart,
// asked for when their numbers change.
//
// Targets Chromium 117, X-Plane 12.4.4's browser (CEF): classic scripts, no fetch() of local files.
// An adventure's words may come from a file of anyone's: they go in as text, never as HTML.
// License: GPL-3.0-or-later.
"use strict";

(function () {
  var POLL_MS = 250;
  var CLICK_MS = 1500;  // a click's own words stay this long if nothing else is said
  var SVG = "http://www.w3.org/2000/svg";
  var GROUND = "#8a7350", TASK = "#e01a80", LINE = "#ff4fa8", CLOUD = "#f6f8fa", SOFT = "#c3d2e6", TAKEN = "#1c8a4b";

  var GAP = 6, LEAST_W = 200, LEAST_H = 150, SHAPE = 1.6;  // the cover's posters, px; their pictures are 16:9

  var cards = [], card = null, state = null, tab = "featured";
  var cardsRev = null, cardRev = null, importRev = null;
  var last = "", asking = false, clicked = 0;

  function $(id) { return document.getElementById(id); }

  function bridge() {
    return typeof window.xplane === "object" && window.xplane !== null ? window.xplane : null;
  }

  function send(request) {
    var x = bridge();
    if (x) x.xpg_do(request);
  }

  function el(name, text, className) {
    var e = document.createElement(name);
    if (text) e.textContent = text;
    if (className) e.className = className;
    return e;
  }

  function fill(parent, children) {
    parent.replaceChildren.apply(parent, children);
  }

  function hide(e, yes) { e.classList.toggle("hidden", yes); }

  // --- drawing ----------------------------------------------------------------

  function shape(parent, name, attrs, text) {
    var e = document.createElementNS(SVG, name);
    for (var key in attrs) e.setAttribute(key, attrs[key]);
    if (text !== undefined) e.textContent = text;
    parent.appendChild(e);
    return e;
  }

  function path(points, close) {
    return "M" + points.map(function (p) { return p[0].toFixed(1) + " " + p[1].toFixed(1); }).join(" L") + (close ? " Z" : "");
  }

  function clamp(v, low, high) { return Math.min(high, Math.max(low, v)); }

  // Words beside a place, on the side away from the middle of the drawing's things.
  function beside(svg, words, at, middle, gap, className) {
    var dx = at[0] - middle[0], dy = at[1] - middle[1], anchor = "middle", x = at[0], y = at[1];
    if (Math.abs(dx) > 0.6 * Math.abs(dy)) {
      anchor = dx > 0 ? "start" : "end";
      x += dx > 0 ? gap : -gap;
      y += 6;
    } else {
      y += dy > 0 ? gap + 14 : -gap;
    }
    var text = shape(svg, "text", {x: x.toFixed(1), y: y.toFixed(1), "text-anchor": anchor, "class": className || ""}, words);
    var box = text.getBBox(), w = svg.clientWidth;  // kept on the map
    function out() { return box.x < 8 ? 8 - box.x : box.x + box.width > w - 8 ? w - 8 - box.x - box.width : 0; }
    if (out() && anchor !== "middle") {  // no room at that side: under it, or over it
      text.setAttribute("text-anchor", "middle");
      text.setAttribute("x", x = at[0]);
      text.setAttribute("y", at[1] + (dy < 0 ? -gap : gap + 14));
      box = text.getBBox();
    }
    if (out()) text.setAttribute("x", (x + out()).toFixed(1));
  }

  function drawMap(map, done) {
    var svg = $("map-svg"), w = svg.clientWidth, h = svg.clientHeight;
    svg.replaceChildren();
    if (!map || !w || !h) return;
    // What has to be seen: the task, or the start and the bands.
    var things = [];
    map.points.forEach(function (p) { things.push(p.at); });
    map.bands.forEach(function (b) { b.forEach(function (p) { things.push(p); }); });
    if (map.start) things.push(map.start.at);
    if (!things.length) things.push([0.5, 0.5]);
    var xs = things.map(function (p) { return p[0]; }), ys = things.map(function (p) { return p[1]; });
    var cx = (Math.min.apply(null, xs) + Math.max.apply(null, xs)) / 2, cy = (Math.min.apply(null, ys) + Math.max.apply(null, ys)) / 2;
    // The picture covers the frame; a map with none is only fitted in it.
    var W = map.picture ? Math.max(w, h * map.ratio) : Math.min(w, h * map.ratio), H = W / map.ratio;
    var left = map.picture ? clamp(w / 2 - cx * W, w - W, 0) : (w - W) / 2;
    var top = map.picture ? clamp(h / 2 - cy * H, h - H, 0) : (h - H) / 2;
    function at(p) { return [left + p[0] * W, top + p[1] * H]; }
    if (map.picture) shape(svg, "image", {href: map.picture, x: left, y: top, width: W, height: H, preserveAspectRatio: "none"});
    var middle = at([cx, cy]);

    map.bands.forEach(function (band, i) {
      var line = band.map(at);
      shape(svg, "path", {d: path(line), fill: "none", stroke: "#fff", "stroke-opacity": 0.75, "stroke-width": 20, "stroke-linecap": "round", "stroke-linejoin": "round"});
      shape(svg, "path", {d: path(line), fill: "none", stroke: TASK, "stroke-width": 3, "stroke-dasharray": "9 7"});
      // At its north end; at the south one where a point of the task is near that.
      var north = line.reduce(function (a, b) { return b[1] < a[1] ? b : a; });
      var south = line.reduce(function (a, b) { return b[1] > a[1] ? b : a; });
      var taken = map.points.some(function (p) { var c = at(p.at); return Math.hypot(c[0] - north[0], c[1] - north[1]) < 0.16 * W; });
      var end = taken ? south : north;
      beside(svg, ["First band", "Second band", "Third band"][i] || "Band", end, [end[0], end[1] + (taken ? -100 : 100)], 18);
    });

    var points = map.points.map(function (p) { return at(p.at); });
    if (points.length > 1) {
      shape(svg, "path", {d: path(points), fill: "none", stroke: "#fff", "stroke-width": 9, "stroke-linejoin": "round"});
      shape(svg, "path", {d: path(points), fill: "none", stroke: TASK, "stroke-width": 4.5, "stroke-linejoin": "round"});
    }
    var named = {};
    map.points.forEach(function (p, i) {
      var c = points[i], taken = i < done, paint = {fill: taken ? "rgba(28,138,75,.6)" : "rgba(255,255,255,.5)", stroke: taken ? TAKEN : TASK, "stroke-width": 4};
      if (p.r) shape(svg, "circle", Object.assign({cx: c[0], cy: c[1], r: Math.max(6, p.r * W)}, paint));
      if (p.line) shape(svg, "path", {d: path(p.line.map(at)), stroke: taken ? TAKEN : TASK, "stroke-width": 8});
      (p.rings || []).forEach(function (ring) { shape(svg, "path", Object.assign({d: path(ring.map(at), true)}, paint)); });
      if (taken) shape(svg, "path", {d: "M" + (c[0] - 8) + " " + c[1] + " l6 6 l11 -13", fill: "none", stroke: "#fff", "stroke-width": 4.5, "stroke-linecap": "round", "stroke-linejoin": "round"});
    });
    // A name that would go over or under its point, just where the start is: to the right of the point instead.
    function clearOfStart(c) {
      if (!map.start) return middle;
      var s = at(map.start.at), dx = s[0] - c[0], dy = s[1] - c[1], up = c[1] - middle[1];
      var there = Math.hypot(dx, dy) < 60 && Math.abs(dx) < Math.abs(dy) && dy * up > 0 && Math.abs(c[0] - middle[0]) <= 0.6 * Math.abs(up);
      return there ? [c[0] - 100, c[1]] : middle;
    }
    map.points.forEach(function (p, i) {
      if (named[p.name]) return;
      named[p.name] = true;
      beside(svg, p.name, points[i], clearOfStart(points[i]), Math.max(20, (p.r || 0) * W + 8));
    });
    map.legs.forEach(function (words, i) {
      var a = points[i], b = points[i + 1];
      if (Math.hypot(b[0] - a[0], b[1] - a[1]) > 90) beside(svg, words, [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2], middle, 14, "small");
    });

    if (map.start) {
      var s = at(map.start.at), ahead = at(map.start.ahead), angle = Math.atan2(ahead[1] - s[1], ahead[0] - s[0]) * 180 / Math.PI + 90;
      shape(svg, "path", {d: "M0 -17 L10 11 L0 5 L-10 11 Z", transform: "translate(" + s[0] + " " + s[1] + ") rotate(" + angle + ")", fill: LINE, stroke: "#fff", "stroke-width": 3, "stroke-linejoin": "round"});
      beside(svg, "You start here", s, points.length ? ahead : [s[0] + 100, s[1]], 20);  // behind it: ahead is the line, with its own name
    }
    map.names.forEach(function (n) {
      var c = at(n.at);
      shape(svg, "circle", {cx: c[0], cy: c[1], r: 5, fill: "#10264d", stroke: "#fff", "stroke-width": 2});
      beside(svg, n.text, c, [c[0] - 100, c[1]], 11);
    });

    var km = [1, 2, 5, 10, 20, 50, 100].filter(function (k) { return k / map.km * W < w / 4; }).pop();
    if (km) {
      var long = km / map.km * W;
      shape(svg, "path", {d: "M18 " + (h - 20) + " h" + long.toFixed(1), stroke: "#10264d", "stroke-width": 5});
      shape(svg, "text", {x: 18, y: h - 29, "class": "small"}, km + " km");
    }
  }

  function drawWind(map) {
    var box = $("wind");
    hide(box, !map || !map.wind);
    if (!map || !map.wind) return;
    var svg = document.createElementNS(SVG, "svg");
    svg.setAttribute("width", 26);
    svg.setAttribute("height", 26);
    svg.setAttribute("viewBox", "-13 -13 26 26");
    shape(svg, "path", {transform: "rotate(" + map.wind.toward + ")", d: "M0 -11 L7 1 H2.5 V11 H-2.5 V1 H-7 Z", fill: CLOUD});
    fill(box, [svg, el("span", map.wind.text)]);
  }

  // The wind in the other corner when it would cover a name.
  function placeWind() {
    var box = $("wind");
    box.className = "";
    var b = box.getBoundingClientRect();
    var covers = Array.prototype.some.call($("map-svg").querySelectorAll("text"), function (text) {
      var t = text.getBoundingClientRect();
      return t.right > b.left && t.left < b.right && t.bottom > b.top && t.top < b.bottom;
    });
    if (covers) box.className = "left";
  }

  function drawProfile(p, leftM) {
    var svg = $("profile"), w = svg.clientWidth, h = svg.clientHeight;
    svg.replaceChildren();
    if (!p || !w) return;
    var from = p.ground[0][0], end = p.ground[p.ground.length - 1][0];
    function x(km) { return 14 + (w - 28) * (km - from) / (end - from); }
    function y(m) { return h - 28 - (h - 46) * (m - p.low_m) / (p.high_m - p.low_m); }
    function xy(point) { return [x(point[0]), y(point[1])]; }
    function words(text, km, m, side, up, strong) {
      var anchor = side === "left" ? "end" : side === "right" ? "start" : "middle";
      var dx = up === null || up === undefined ? (side === "left" ? -12 : side === "right" ? 12 : 0) : 0;
      var dy = up === true ? -9 : up === false ? 22 : 5;
      shape(svg, "text", {x: x(km) + dx, y: y(m) + dy, "text-anchor": anchor, "class": strong ? "strong" : ""}, text);
    }
    p.lines.forEach(function (line) {
      if (line.kind === "base") shape(svg, "path", {d: path(line.points.map(xy)), fill: "none", stroke: SOFT, "stroke-width": 2, "stroke-dasharray": "3 7"});
    });
    var ground = p.ground.map(xy);
    shape(svg, "path", {d: path([[0, h], [0, ground[0][1]]].concat(ground, [[w, ground[ground.length - 1][1]], [w, h]]), true), fill: GROUND});
    if (p.wave) {
      shape(svg, "path", {d: path([[x(from), y(p.wave.m)], [x(end), y(p.wave.m)]]), stroke: SOFT, "stroke-width": 1.5, "stroke-dasharray": "3 7"});
      shape(svg, "path", {d: path(p.wave.points.map(function (q) { return xy([q[0], p.wave.m + q[1]]); })), fill: "none", stroke: LINE, "stroke-width": 4, "stroke-linejoin": "round"});
    }
    if (p.lens) shape(svg, "ellipse", {cx: x(p.lens.km), cy: y(p.lens.m), rx: x(p.lens.km + p.lens.half_km) - x(p.lens.km), ry: 7, fill: CLOUD});
    p.lines.forEach(function (line) {
      if (line.kind !== "way") return;
      var way = line.points.map(xy);
      shape(svg, "path", {d: path(way), fill: "none", stroke: LINE, "stroke-width": 4, "stroke-linejoin": "round"});
      [way[0], way[way.length - 1]].forEach(function (q) { shape(svg, "circle", {cx: q[0], cy: q[1], r: 6, fill: LINE}); });
    });
    if (p.dot) shape(svg, "circle", {cx: x(p.dot.km), cy: y(p.dot.m), r: 6, fill: CLOUD});
    p.labels.forEach(function (l) { words(l.text, l.km, l.m, l.side, l.up, l.strong); });
    if (leftM !== null && p.asked_km !== undefined) {
      var m = clamp(leftM, p.low_m, p.high_m);
      shape(svg, "circle", {cx: x(p.asked_km), cy: y(m), r: 7, fill: "#8ff0a4", stroke: "#0a1a36", "stroke-width": 2});
      var line = p.lines.filter(function (l) { return l.kind === "way"; })[0];
      words("You: " + leftM + " m", p.asked_km, m, "right", line && m < line.points[0][1] ? false : null, true);  // clear of the line
    }
    p.names.forEach(function (n) {
      var at = x(n.km), anchor = at < 60 ? "start" : at > w - 60 ? "end" : "middle";
      shape(svg, "text", {x: at, y: h - 9, "text-anchor": anchor}, n.text);
    });
  }

  function draw() {
    if (!state || state.mode !== "card" && state.mode !== "draft" || !card || !card.name) return;
    var done = state.result ? state.result.points : 0;
    drawMap(card.map, done);
    placeWind();
    drawProfile(card.map && card.map.profile, state.result ? state.result.left_m : null);
  }

  // --- the three pages ------------------------------------------------------------

  function button(label, action, main) {
    var b = el("button", label, main ? "main" : "");
    b.type = "button";
    b.addEventListener("click", function () {
      if (action === "fly" || action === "import_fly") waiting("Loading the flight. X-Plane stops for a while: seconds, or some minutes with much scenery.");
      send({cmd: action});
    });
    return b;
  }

  // At once on the click: X-Plane is about to stand still.
  function waiting(words) {
    clicked = Date.now();
    fill($("said"), [el("p", words, "wait")]);
    fill($("strip-said"), [el("p", words, "wait")]);
    document.querySelectorAll("#buttons button, #strip-buttons button").forEach(function (b) { b.disabled = true; });
  }

  // The cover's tabs. Featured and My Adventures are the same cards, told apart here; importing is Python's.
  function setTab(name) {
    tab = name;
    var importing = name === "import";
    document.querySelectorAll("#tabs button").forEach(function (b) { b.setAttribute("aria-pressed", b.getAttribute("data-tab") === name); });
    hide($("posters"), importing);
    hide($("import"), !importing);
    if (!importing) drawCards();
  }

  function setCards(list) {
    cards = list;
    if (tab !== "import") drawCards();
  }

  function drawCards() {
    var box = $("posters"), mine = tab === "mine";
    var shown = cards.map(function (c, n) { return [c, n]; }).filter(function (p) { return !!p[0].own === mine; });
    box.classList.toggle("many", shown.length > 3);
    if (mine && !shown.length) {
      fill(box, [el("p", "None yet. Import takes the Sim Soaring Club packages you have downloaded.", "none")]);
      return;
    }
    fill(box, shown.map(function (pair) {
      var c = pair[0], n = pair[1];
      var b = el("button", "", "poster"), words = el("div", "", "words");
      b.type = "button";
      if (c.cover) {
        var img = el("img");
        img.loading = "lazy";
        img.alt = "";
        img.src = c.cover;
        b.appendChild(img);
      }
      words.appendChild(el("h2", c.name));
      if (c.place) words.appendChild(el("p", c.place, "place"));
      if (c.about) words.appendChild(el("p", c.about, "about"));
      if (c.short.length) {
        var short = el("p", "", "short");
        c.short.forEach(function (s) { short.appendChild(el("span", s)); });
        words.appendChild(short);
      }
      if (c.lacking) words.appendChild(el("p", c.lacking, "lacks"));
      b.appendChild(words);
      b.addEventListener("click", function () { send({cmd: "open", n: n}); });
      return b;
    }));
    arrange();
  }

  // More than three: in the rows and columns that show them all at once, their pictures as near to their own
  // shape as the window lets them. With too many for that they scroll (adventures.css).
  function arrange() {
    var box = $("posters"), n = box.querySelectorAll(".poster").length, best = null;
    var wide = box.clientWidth, high = box.clientHeight;
    if (!wide || !high) return;  // not on the cover
    for (var columns = 1; n > 3 && columns <= n; columns++) {
      var rows = Math.ceil(n / columns);
      var w = (wide - GAP * (columns - 1)) / columns, h = (high - GAP * (rows - 1)) / rows;
      if (w < LEAST_W || h < LEAST_H) continue;
      var off = Math.abs(Math.log(w / h / SHAPE));
      if (!best || off < best.off) best = {off: off, columns: columns, rows: rows, small: w < 300 || h < 230, least: w < 240 || h < 175};
    }
    box.classList.toggle("fit", !!best);
    box.classList.toggle("small", !!best && best.small);
    box.classList.toggle("least", !!best && best.least);
    box.style.gridTemplate = best ? "repeat(" + best.rows + ", minmax(0, 1fr)) / repeat(" + best.columns + ", minmax(0, 1fr))" : "";
  }

  // The packages to import from.
  function setImport(list) {
    var some = list.files.length > 0;
    $("import-said").textContent = list.busy ? "Looking for packages..." : some ? "Choose a Sim Soaring Club package. You see what it makes before anything is flown."
      : "No Sim Soaring Club package found. Download one (.zip or .dphx), leave it as it comes, not unzipped, and look again.";
    fill($("packages"), list.files.map(function (f, n) {
      var b = el("button", "", "package");
      b.type = "button";
      b.appendChild(el("span", f.name, "file"));
      b.appendChild(el("span", f.folder));
      b.appendChild(el("span", f.day));
      b.addEventListener("click", function () { send({cmd: "pick", n: n}); });
      return b;
    }));
    $("import-from").textContent = "Looked for in " + list.folders.join(" and ");
  }

  function choice(key, value, label, chosen) {
    var b = el("button", label, chosen ? "chosen" : "");
    b.type = "button";
    b.addEventListener("click", function () { if (!chosen) send({cmd: "answer", key: key, value: value}); });
    return b;
  }

  // What only a package's card has: what to answer, where each thing comes from, and what was left out.
  function setDraft(c) {
    var draft = !!c.draft;
    fill($("questions"), (draft ? c.questions : []).map(function (q) {
      var box = el("div", "", q.chosen === null ? "open" : "");
      box.appendChild(el("p", q.text));
      q.options.forEach(function (o) { box.appendChild(choice(q.key, o[0], o[1], o[0] === q.chosen)); });
      return box;
    }));
    fill($("notes"), (draft ? c.notes : []).map(function (n) { return el("li", n); }));
    hide($("details"), !draft || !c.details.length);
    fill($("details").lastElementChild, (draft ? c.details : []).map(function (d) {
      var box = el("div"), head = el("h3", d[0]);
      head.appendChild(el("span", d[3], "how"));
      box.append(head, el("p", "In the package: " + d[1]), el("p", "Here: " + d[2]));
      return box;
    }));
  }

  function draftFact(f) {
    var dd = el("dd");
    if (f.set && f.set.chosen !== null) {
      f.set.options.forEach(function (o) { dd.appendChild(choice(f.set.key, o[0], o[1], o[0] === f.set.chosen)); });
    } else {
      dd.appendChild(document.createTextNode(f.text));
      if (f.set) f.set.options.forEach(function (o) {
        var b = choice(f.set.key, o[0], o[1], false);
        b.classList.add("nudge");
        dd.appendChild(b);
      });
    }
    if (f.how) dd.appendChild(el("span", f.how, "how"));
    if (f.note) dd.appendChild(el("p", f.note, "note"));
    return dd;
  }

  function setCard(c) {
    var same = card && c.draft && card.draft && card.name === c.name;  // an answer given: the pilot stays where they were
    card = c;
    setDraft(c);
    var known = !!c.name;
    $("name").textContent = known ? c.name : "This adventure cannot be read";
    $("kind").textContent = known ? c.kind : "";
    $("goal").textContent = known ? c.goal : "";
    $("about").textContent = known ? c.about : "";
    hide($("question"), !known || !c.question);
    if (known) {
      $("question").children[0].textContent = c.question;
      $("question").children[1].textContent = c.hint;
    }
    var facts = [];
    (known ? c.facts : []).forEach(function (f) {
      facts.push(el("dt", c.draft ? f.name : f[0]), c.draft ? draftFact(f) : el("dd", f[1]));
    });
    fill($("facts"), facts);
    hide($("tips"), !known || !c.tips.length);
    $("tips").open = true;  // Bishop's first is about oxygen: not to be missed
    fill($("tips").lastElementChild, (known ? c.tips : []).map(function (t) { return el("li", t); }));
    var banner = $("banner");
    hide(banner, !known || !c.banner);
    if (known && c.banner) banner.src = c.banner;
    var map = known ? c.map : null;
    hide($("chart"), !map);
    $("card").classList.toggle("no-chart", !map);
    document.getElementById("profile").classList.toggle("hidden", !map || !map.profile);
    drawWind(map);
    if (!same) $("read").scrollTop = 0;
  }

  function show(s) {
    state = s;
    clicked = 0;
    document.body.setAttribute("data-mode", s.mode);
    if (s.mode === "import") setTab("import");
    if (s.mode === "cover" && tab === "import") setTab("mine");  // back from one just imported
    var said = function () { return s.said.map(function (line) { return el("p", line[0], line[1]); }); };
    var main = {fly: true, take_over: true};
    if (s.mode === "card") {
      // The result has its own box: its lines are not said twice.
      var lines = s.result ? s.result.lines : [];
      hide($("result"), !lines.length);
      fill($("result"), lines.map(function (line, i) { return el("p", line, i === 0 && s.result.completed ? "good" : ""); }));
      fill($("said"), s.said.filter(function (line) { return lines.indexOf(line[0]) < 0 && line[0].indexOf("Your last try") !== 0; })
        .map(function (line) { return el("p", line[0], line[1]); }));
      var buttons = s.waits ? [] : [button("Back", "back")];
      // In flight the card is there to be read: "Fly again" is not the one to press.
      fill($("buttons"), buttons.concat(s.buttons.map(function (b) { return button(b[0], b[1], main[b[1]] && !s.in_flight); })));
      draw();
    } else if (s.mode === "draft") {
      hide($("result"), true);
      fill($("said"), said());
      fill($("buttons"), s.buttons.map(function (b) { return button(b[0], b[1], b[1] === "import_fly" || b[1] === "open_twin"); }));
      draw();
    } else if (s.mode === "strip") {
      $("strip-name").textContent = s.name;
      fill($("strip-said"), said());
      // In flight "Fly again" is not the one to press.
      var rest = s.buttons.map(function (b) { return button(b[0], b[1], main[b[1]] && !s.flying); });
      if (s.flying) rest.splice(1, 0, button("See the card", "card"));
      fill($("strip-buttons"), rest);
    }
  }

  // --- asking --------------------------------------------------------------------

  function data(r) { return typeof r === "string" ? JSON.parse(r) : r; }

  function ask() {
    var x = bridge();
    if (!x || asking) return;
    asking = true;
    x.xpg_adventures().then(function (r) {
      var s = data(r), wants = [];
      if (s.cards_rev !== cardsRev) wants.push(x.xpg_cards().then(function (c) { setCards(data(c).cards || []); cardsRev = s.cards_rev; }));
      if (s.mode === "import" && s.import_rev !== importRev) wants.push(x.xpg_import().then(function (c) { setImport(data(c)); importRev = s.import_rev; }));
      if (s.card_rev !== cardRev) wants.push(x.xpg_card().then(function (c) { setCard(data(c)); cardRev = s.card_rev; }));
      return Promise.all(wants).then(function () {
        var now = JSON.stringify(s);
        // A click that changed nothing: its words go, and the buttons work again.
        if (now !== last || clicked && Date.now() - clicked > CLICK_MS) {
          last = now;
          show(s);
        }
      });
    }).then(function () { asking = false; }, function (e) {
      asking = false;
      send({cmd: "log", text: String(e)});
    });
  }

  // After a click the keys would stay with the page: Python hands them back to the simulator.
  window.addEventListener("pointerup", function () { send({cmd: "release_keys"}); }, true);
  window.addEventListener("error", function (e) {
    send({cmd: "log", text: String(e.message) + " @ " + e.filename + ":" + e.lineno});
  });
  document.querySelectorAll("#tabs button").forEach(function (b) {
    b.addEventListener("click", function () {
      var name = b.getAttribute("data-tab");
      if (name === tab) return;
      if (name === "import") send({cmd: "import"});
      else {
        setTab(name);
        if (state && state.mode === "import") send({cmd: "back"});
      }
    });
  });
  $("import-look").addEventListener("click", function () { send({cmd: "import"}); });
  setTab(tab);
  new ResizeObserver(draw).observe($("card"));
  new ResizeObserver(arrange).observe($("posters"));
  document.fonts.ready.then(draw);
  setInterval(ask, POLL_MS);
  ask();
})();
