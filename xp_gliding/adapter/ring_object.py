"""One object that draws a whole sky of a cloud style's clouds, written from the style's own files.

A style's object is one cloud: emitters that take their rate and their scale from two datarefs of
the instance. Here its particle types and emitters are repeated for each ring of distance, the
farthest ring's first, so that X-Plane draws the nearer rings over the farther ones
(`engine/cloud_order.py` has why), and each ring's emitters take their rate from a dataref of the
ring's own. The looks are the style's: nothing else in its types or emitters changes.

How an emitter gives out its particles, as seen in X-Plane 12.4.4 (2026-12-24): in the frame its
rate goes from 0 to anything, one particle of each kind, whatever the rate; in the next, rate x the
frame's time. So a visit to a cloud is two frames long, and gives each kind 1 + k x c particles: c
is written into the file, from the kind's own steady rate, and k is what the instance's dataref
says, over the frame's time. With c = the kind's rate x BATCH_S - 1, k = 1 gives BATCH_S seconds of
the steady cloud, exactly, and other amounts very nearly in the style's own proportions.

Pure Python: no `xp`.
"""

import os
import re
import shutil

BATCH_S = 40.0  # seconds of the steady rate that a visit gives at k = 1 (`Feeder.batch_s`)
RATE = "xp_gliding/clouds/rate"
SCALE = "xp_gliding/clouds/scale"
MAX_PARTICLES = 16384  # of a kind in a ring: a ring's clouds share it
TOP = 100000.0  # the end of the rate's table; it is a straight line from 0

_TYPE = re.compile(r"(?m)^PARTICLE\n.*?^END_PARTICLE\n", re.S)
_EMITTER = re.compile(r"(?m)^EMITTER\n.*?^END_EMITTER\n", re.S)
_TABLE = re.compile(r"(?m)^EMIT_RATE\n(.*?)^END_KEYFRAME_TABLE\n", re.S)


class StyleError(ValueError):
    """A style that cannot be drawn this way, with why."""


def ring_ref(ring):
    return f"{RATE}_{ring}"


def _steady(rows):
    """(least, most) particles a second of a rate table at the rate 1."""
    if len(rows) == 1 or rows[0][0] >= 1.0:
        return rows[0][1:]
    for (x0, *low), (x1, *high) in zip(rows, rows[1:]):
        if x0 <= 1.0 <= x1 and x1 > x0:
            part = (1.0 - x0) / (x1 - x0)
            return tuple(a + part * (b - a) for a, b in zip(low, high))
    return rows[-1][1:]


class RingObject:
    """What `convert` made: the two files' text, and the numbers to feed it by."""

    def __init__(self, obj, pss, texture, rates, rings):
        self.obj, self.pss, self.texture, self.rings = obj, pss, texture, rings
        self.kinds = len(rates)
        self.steady = sum(rates)  # particles a second of the steady cloud
        self.each = sum(max(rate * BATCH_S - 1.0, 0.0) for rate in rates)
        # A visit gives one of each kind at least, which is this many seconds of the steady cloud.
        self.least_s = self.kinds / self.steady

    def k_for(self, seconds):
        """How far over its least a visit goes, to give this many seconds of the steady cloud."""
        if self.each <= 0.0:
            return 0.0
        return max(seconds * self.steady - self.kinds, 0.0) / self.each


def convert(obj, pss, rings, max_particles=MAX_PARTICLES):
    """A `RingObject` from the text of a style's object and of its particle system."""
    pss = pss.replace("\r\n", "\n")
    types, emitters = _TYPE.findall(pss), _EMITTER.findall(pss)
    if not types or not emitters:
        raise StyleError("its particle system has no particles or no emitters")
    head = pss[:pss.index(types[0])]
    foot = pss[pss.rindex("END_EMITTER\n") + len("END_EMITTER\n"):]
    lines = obj.replace("\r\n", "\n").split("\n")
    placed = [line for line in lines if line.startswith("EMITTER ")]
    if not placed:
        raise StyleError("its object places no emitter")
    if any(re.match(r"\s*(TRIS|LINES|LIGHTS)\s", line) for line in lines):
        raise StyleError("its object has geometry as well as particles")
    count = len(types)
    types = [re.sub(r"(?m)^( *MAX_PARTICLES) .*$", rf"\1 {max_particles}", text) for text in types]
    names, rates = {}, []

    def fed(text):
        """An emitter with its rates' tables rewritten, and what they give at the steady rate."""
        refs = re.findall(r"(?m)^DREF (\S+)$", text)
        if RATE not in refs:
            raise StyleError(f"an emitter does not read {RATE}")
        mine = []

        def table(match):
            slot = re.search(r"(?m)^SLOT (\d+)$", match[1])
            if slot is None or int(slot[1]) >= len(refs) or refs[int(slot[1])] != RATE:
                raise StyleError(f"an emitter's rate does not follow {RATE}")
            rows = [tuple(map(float, row.split())) for row in match[1].splitlines() if re.match(r"\s*[-\d.]", row)]
            low, high = _steady(rows)
            mean = (low + high) / 2.0
            mine.append(mean)
            each = max(mean * BATCH_S - 1.0, 0.0) / mean if mean > 0.0 else 0.0
            return (f"EMIT_RATE\nSLOT {slot[1]}\nINTERP_MODE LINEAR\n\t0.000000\t0.000000\t0.000000\n"
                    f"\t{TOP:.6f}\t{TOP * low * each:.6f}\t{TOP * high * each:.6f}\nEND_KEYFRAME_TABLE\n")

        return _TABLE.sub(table, text), mine

    done = []
    for text in emitters:
        name = re.search(r"(?m)^ *NAME (\S+)$", text)
        text, mine = fed(text)
        if name is None or not mine:
            raise StyleError("an emitter has no name or no rate")
        names[name[1]] = mine
        done.append(text)
    for line in placed:
        rates += names.get(line.split()[1], ())
    if not rates or sum(rates) <= 0.0:
        raise StyleError("its object places no emitter of its particle system")

    out_types, out_emitters, out_placed = [], [], []
    for place, ring in enumerate(reversed(range(rings))):  # drawn in this order: the last on top
        for text in types:
            out_types.append(re.sub(r"(?m)^( *NAME) (\S+)$", rf"\1 r{ring}_\2", text))
        for text in done:
            text = re.sub(r"(?m)^( *NAME) (\S+)$", rf"\1 r{ring}_\2", text)
            text = re.sub(r"(?m)^( *PARTICLE_TYPE) (\d+)$",
                          lambda m: f"{m[1]} {int(m[2]) + place * count}", text)
            out_emitters.append(re.sub(rf"(?m)^DREF {RATE}$", f"DREF {ring_ref(ring)}", text))
        out_placed += [re.sub(r"^EMITTER (\S+)", rf"EMITTER r{ring}_\1", line) for line in placed]
    at = next(i for i, line in enumerate(lines) if line.startswith("EMITTER "))
    kept = [line for line in lines[:at]] + out_placed \
        + [line for line in lines[at:] if line and not line.startswith("EMITTER ")]
    texture = re.search(r"(?m)^ *TEXTURE (.+?) *$", head)
    return RingObject("\n".join(kept) + "\n", head + "".join(out_types + out_emitters) + foot,
                      None if texture is None else texture[1], rates, rings)


def write(object_path, folder, rings, max_particles=MAX_PARTICLES):
    """(path, `RingObject`) of the object for a whole sky, written in `folder` from the style whose
    object is at `object_path`. Raises OSError or `StyleError`."""
    with open(object_path, encoding="utf-8", errors="replace") as f:
        obj = f.read()
    named = re.search(r"(?m)^PARTICLE_SYSTEM (.+?) *$", obj)
    if named is None:
        raise StyleError("its object names no particle system")
    source = os.path.join(os.path.dirname(object_path), *named[1].split("/"))
    with open(source, encoding="utf-8", errors="replace") as f:
        made = convert(obj, f.read(), rings, max_particles)
    os.makedirs(folder, exist_ok=True)
    made.obj = made.obj.replace(f"PARTICLE_SYSTEM {named[1]}", "PARTICLE_SYSTEM sky.pss")
    if made.texture is not None:
        texture = "sky" + os.path.splitext(made.texture)[1]
        made.pss = re.sub(r"(?m)^( *TEXTURE) .+$", rf"\1 {texture}", made.pss, count=1)
        shutil.copyfile(os.path.join(os.path.dirname(source), *made.texture.split("/")),
                        os.path.join(folder, texture))
    for name, text in (("sky.pss", made.pss), ("sky.obj", made.obj)):
        with open(os.path.join(folder, name), "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
    return os.path.join(folder, "sky.obj"), made
