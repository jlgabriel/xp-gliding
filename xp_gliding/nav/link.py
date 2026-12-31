"""What the plugin tells an instrument in the cockpit, and what that instrument asks of it, as text.

X-Plane's datarefs carry numbers, and a number cannot say "not known": an arrival height of 0 m and
one that cannot be worked out would read the same. So the link (`adapter/link.py`) gives texts, each
read whole at once:

  state   the readings now, one `key<TAB>value` a line, in SI units and degrees true. A reading not
          known has no line. `nav_...` is the point flown to, `target_...` the target looked at. `run`
          is another text each time the plugin starts: the revs begin again, so a task or a list kept
          from another run is not this one's, whatever its rev. `flight` is another text at each new
          flight too, for the requests. `task_chosen` is 1 if the pilot chose the task in use since the plugin
          started, 0 if it is only the one kept from the last time, or there is none; `adventure` is 1 while
          an adventure is flown, whose task is lent for that flight.
  task    the task loaded, one line each, its fields between tabs, "-" for a height not given:
            task     rev, metres in all, the file, the name
            remark   a remark of the file's reader
            takeoff  lat, lon, elevation, name
            point    index, role, lat, lon, elevation, minimum, maximum, metres from the point before,
                     zone, name
            line     index, lat, lon, lat, lon         its zone, to be drawn
            circle   index, lat, lon, radius in metres
            ring     index, lat, lon, lat, lon, ...
          Empty of all but `task` with its rev when none is loaded.
  tasks   the tasks folder:
            tasks    rev, the row loaded or 0, a note
            row      its number from 1, points, metres in all, the file, the name, and what tells it from the file's
                     others while they are as they are: with the file, it knows the row again in a newer list
            bad      the file, why it offers no task

What the instrument asks for is one line, words between tabs. The first word is the `flight` it read last:
a request of another flight, or of another run of the plugin, is not done, as the pilot asked it of what
was on the screen then. After it, the request (`parse_request`):
  target +1|-1        look at the next or the previous target; the task's progress stays
  follow              look at the point flown to again
  step +1|-1          move the point flown to, by hand
  step +1|-1 REV AT   the same, only if the task still has that rev and stands at that point (AT: its
                      index, or `nav_count` once finished): what the pilot confirmed may be over by now
  list                read the tasks folder again
  load ROW REV        load that row of the list with that rev; not done if a task is being flown, begun and
                      not finished: the pilot may have asked before it began
  load ROW REV OVER   the same, confirmed by the pilot: done over the task with rev OVER, begun or not, and
                      over no other
  clear               no task; its file stays. As load, not done if a task is being flown
  clear REV           the same, confirmed by the pilot: only the task with that rev, begun or not
  polar KG TURN V S V S ...   the glider's polar (level flight at sea level at that mass: km/h and m/s;
                      TURN: what a turn adds at 90 km/h), used where the plugin has none of its own

Pure Python: no `xp`, nothing of the engine.
"""

import math

STATE_FIELDS = (  # of the computer's values, as they are named there
    "units", "speed_units", "circling", "has_polar", "mc_ms", "ld", "vmg_ms", "thm_active", "thm_gain_m",
    "thm4_ms", "task_rev", "tasks_rev")
MIN_POINTS, MAX_POINTS = 4, 40  # of a polar
TURN_V_KMH = 90.0


def clean(text):
    """A text without what separates the fields and lines."""
    return " ".join(str(text).split())


def _text(value):
    """A value as text, or None if there is nothing to say."""
    if value is None:
        return None
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, float):
        if not math.isfinite(value):
            return None
        text = f"{value:.3f}".rstrip("0").rstrip(".")
        return "0" if text == "-0" else text
    return clean(value)


def _field(value):
    return _text(value) or "-"


def state_text(values, seq, extra=()):
    """The state from the computer's values (`adapter/computer.py`, `values`), and `extra` pairs."""
    pairs = [("seq", seq)] + [(key, values.get(key)) for key in STATE_FIELDS]
    # The average since circling began, only once it says something.
    pairs.append(("thm_ms", values.get("thm_ms") if values.get("thm_valid") else None))
    nav = values.get("nav")
    if isinstance(nav, dict):
        pairs += [("nav_" + key, value) for key, value in nav.items() if not isinstance(value, dict)]
        for key, value in nav["target"].items():
            if isinstance(value, dict):  # needs, under: {label, m}
                pairs += [(f"target_{key}_{k}", v) for k, v in value.items()]
            else:
                pairs.append(("target_" + key, value))
    lines = []
    for key, value in [*pairs, *extra]:
        text = _text(value)
        if text is not None and text != "":
            lines.append(f"{key}\t{text}\n")
    return "".join(lines)


def zone_text(zone):
    """A zone in a few words: what it is and its size."""
    def size(m):
        return f"{m / 1000.0:.3g} km" if m >= 1000.0 else f"{m:.0f} m"
    if zone.line:
        return "line " + size(2.0 * zone.r1)
    return ("cylinder " if zone.is_cylinder else "sector ") + size(zone.r1)


def task_text(task, rev):
    if task is None:
        return f"task\t{rev}\n"
    lines = [("task", rev, task.total_m, task.source, task.name)]
    lines += [("remark", remark) for remark in task.remarks]
    if task.takeoff is not None:
        w = task.takeoff
        lines.append(("takeoff", _place(w.lat), _place(w.lon), w.elev_m, w.name))
    for i, (p, zone) in enumerate(zip(task.points, task.zones)):
        lines.append(("point", i, task.role(i), _place(p.lat), _place(p.lon), p.elev_m, zone.min_m, zone.max_m,
                      task.legs_m[i - 1] if i else 0.0, zone_text(zone), p.name))
        shape = zone.shape()
        if shape["kind"] == "circle":
            lines.append(("circle", i, _place(shape["lat"]), _place(shape["lon"]), shape["r_m"]))
        elif shape["kind"] == "line":
            lines.append(("line", i, *(_place(v) for end in shape["ends"] for v in end)))
        else:
            lines += [("ring", i, *(_place(v) for at in ring for v in at)) for ring in shape["rings"]]
    return "".join("\t".join(_field(v) for v in line) + "\n" for line in lines)


def _place(degrees):
    return f"{degrees:.6f}"


def tasks_text(rev, files, current, note):
    """(the text, [(file, index, key) of each row]) from the picker's list (`computer._list_tasks`)."""
    rows, lines, loaded = [], [], 0
    for entry in files:
        seen = {}
        for task in entry["tasks"]:
            rows.append((entry["file"], task["index"], task["key"]))
            if current is not None and (current["file"], current["index"]) == rows[-1][:2]:
                loaded = len(rows)
            nth = seen[task["key"]] = seen.get(task["key"], 0) + 1  # a file may have the same task twice
            lines.append(("row", len(rows), task["points"], task["total_m"], entry["file"], task["name"],
                          f"{task['key']}.{nth}"))
        if entry["error"]:
            lines.append(("bad", entry["file"], entry["error"]))
    lines.insert(0, ("tasks", rev, loaded, note))
    return "".join("\t".join(_field(v) for v in line) + "\n" for line in lines), rows


def parse_request(text):
    """A request to (word, its arguments), or None for what is not one."""
    words = text.strip().split("\t")
    word, args = words[0], words[1:]
    try:
        if word in ("list", "clear", "follow") and not args:
            return word, ()
        if word == "clear" and len(args) == 1:
            return word, (int(args[0]),)
        if word in ("target", "step") and len(args) == 1 and args[0] in ("+1", "-1"):
            return word, (int(args[0]),)
        if word == "step" and len(args) == 3 and args[0] in ("+1", "-1"):
            return word, (int(args[0]), int(args[1]), int(args[2]))
        if word == "load" and len(args) in (2, 3):
            numbers = tuple(int(v) for v in args)
            return (word, numbers) if numbers[0] >= 1 else None
        if word == "polar":
            return _polar([float(v) for v in args])
    except ValueError:
        pass
    return None


def _polar(numbers):
    """A polar only if a cubic can be fitted to it from its least sink on (`nav/polar.py`)."""
    if not all(math.isfinite(v) for v in numbers) or len(numbers) < 2 + 2 * MIN_POINTS or len(numbers) % 2:
        return None
    mass, turn, table = numbers[0], numbers[1], list(zip(numbers[2::2], numbers[3::2]))
    if not (mass > 0.0 and turn >= 0.0 and len(table) <= MAX_POINTS and table[0][0] > 0.0
            and all(sink > 0.0 for _, sink in table)
            and all(a[0] < b[0] for a, b in zip(table, table[1:]))):
        return None
    least = min(sink for _, sink in table)
    if len(table) - max(i for i, (_, sink) in enumerate(table) if sink == least) < MIN_POINTS:
        return None
    return "polar", (tuple(table), mass, turn)
