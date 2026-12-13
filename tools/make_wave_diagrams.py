"""Draw the wave tutorial's two diagrams: docs/images/wave-side-view.svg and wave-crab.svg.
Run python tools/make_wave_diagrams.py from the repository root. GPL-3.0-or-later.

The side view is a sketch, not the model: its waves fade faster than the plugin's, so that the
fading shows over three bands. The crab triangle uses 85 km/h indicated at 4500 m (about 106 km/h
true) against a 30 kt wind.
"""

import math

OUT = "docs/images"

INK = "#1f2933"
SOFT = "#52606d"
LIFT = "#2f8f46"
SINK = "#c0392b"
SKY = "#eef5fb"
GROUND = "#b9a58a"
FONT = 'font-family="Helvetica, Arial, sans-serif"'


def arrow_head(x, y, ang, size, color):
    a1, a2 = ang + math.radians(150), ang - math.radians(150)
    return (f'<polygon points="{x:.1f},{y:.1f} {x + size * math.cos(a1):.1f},{y + size * math.sin(a1):.1f} '
            f'{x + size * math.cos(a2):.1f},{y + size * math.sin(a2):.1f}" fill="{color}"/>')


def arrow(x1, y1, x2, y2, color, width=2.5, head=10):
    ang = math.atan2(y2 - y1, x2 - x1)
    xe, ye = x2 - head * 0.6 * math.cos(ang), y2 - head * 0.6 * math.sin(ang)
    return (f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{xe:.1f}" y2="{ye:.1f}" stroke="{color}" stroke-width="{width}"/>'
            + arrow_head(x2, y2, ang, head, color))


def text(x, y, s, size=15, color=INK, anchor="start", weight="normal"):
    return (f'<text x="{x:.1f}" y="{y:.1f}" {FONT} font-size="{size}" fill="{color}" text-anchor="{anchor}" '
            f'font-weight="{weight}" stroke="{SKY}" stroke-width="4" stroke-linejoin="round" paint-order="stroke">{s}</text>')


def side_view():
    W, H = 900, 400
    crest_x, lam = 170.0, 220.0
    valley_y = 345.0

    def ground(x):
        if x < crest_x:
            return valley_y - 150 * math.exp(-((x - crest_x) / 90.0) ** 2)
        return valley_y - 150 * math.exp(-((x - crest_x) / 38.0) ** 2)

    def eta(x, amp):
        s = x - crest_x
        bump = 0.55 * amp * math.exp(-(s / 80.0) ** 2) if s < 0 else 0.55 * amp * math.exp(-(s / 40.0) ** 2)
        if s <= 0:
            return bump
        ramp = 1 - math.exp(-s / 25.0)
        return bump - amp * math.sin(2 * math.pi * s / lam) * ramp * math.exp(-s / (1.7 * lam))

    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">',
           f'<rect width="{W}" height="{H}" fill="{SKY}"/>']
    # Lift and sink zones under the waves (shaded columns), for the first three waves.
    for n in range(3):
        decay = math.exp(-(lam * (0.5 + n)) / (1.7 * lam))
        lift_c = crest_x + lam * (0.5 + n)
        sink_c = crest_x + lam * (1.0 + n)
        op = 0.10 + 0.16 * decay
        out.append(f'<rect x="{lift_c - lam / 4:.1f}" y="40" width="{lam / 2:.1f}" height="{valley_y - 40:.1f}" '
                   f'fill="{LIFT}" opacity="{op:.2f}"/>')
        out.append(f'<rect x="{sink_c - lam / 4:.1f}" y="40" width="{lam / 2:.1f}" height="{valley_y - 40:.1f}" '
                   f'fill="{SINK}" opacity="{op * 0.8:.2f}"/>')
    # Streamlines.
    for y0, amp in ((95, 26), (150, 40), (205, 46), (255, 34)):
        pts = []
        for i in range(0, W + 1, 4):
            y = y0 - eta(i, amp)
            y = min(y, ground(i) - 8)
            pts.append(f"{i},{y:.1f}")
        out.append(f'<polyline points="{" ".join(pts)}" fill="none" stroke="{SOFT}" stroke-width="1.6" opacity="0.8"/>')
    # Ground.
    gpts = " ".join(f"{i},{ground(i):.1f}" for i in range(0, W + 1, 4))
    out.append(f'<polygon points="0,{H} {gpts} {W},{H}" fill="{GROUND}"/>')
    # Lenticulars on the crests of the 150-line (the air highest there).
    for n in range(3):
        cx = crest_x + lam * (0.75 + n)
        cy = 150 - eta(cx, 40) - 4
        decay = math.exp(-(lam * (0.75 + n)) / (1.7 * lam))
        rx, ry = 44 * (0.6 + 0.4 * decay), 11 * (0.6 + 0.4 * decay)
        out.append(f'<ellipse cx="{cx:.1f}" cy="{cy:.1f}" rx="{rx + 2:.1f}" ry="{ry + 2:.1f}" fill="#9aa5b1" opacity="0.5"/>')
        out.append(f'<ellipse cx="{cx:.1f}" cy="{cy:.1f}" rx="{rx:.1f}" ry="{ry:.1f}" fill="#ffffff" stroke="#9aa5b1" stroke-width="1"/>')
    # Lift and sink arrows.
    for n in range(3):
        decay = math.exp(-(lam * (0.5 + n)) / (1.7 * lam))
        lx = crest_x + lam * (0.5 + n)
        sx = crest_x + lam * (1.0 + n)
        length = 30 + 30 * decay
        out.append(arrow(lx, 300, lx, 300 - length, LIFT, 3.5, 13))
        out.append(arrow(sx, 250, sx, 250 + length, SINK, 3.5, 13))
    # Wind.
    out.append(arrow(20, 60, 110, 60, INK, 3, 14))
    out.append(text(20, 48, "wind", 16, INK, weight="bold"))
    # Labels.
    lx1 = crest_x + lam * 0.5
    out.append(text(lx1, 325, "lift", 15, LIFT, "middle", "bold"))
    out.append(text(crest_x + lam, 335, "sink", 15, SINK, "middle", "bold"))
    c1 = crest_x + lam * 0.75
    out.append(text(c1 + 30, 72, "lenticular cloud on the crest", 14, INK))
    out.append(f'<line x1="{c1 + 28:.1f}" y1="76" x2="{c1 + 8:.1f}" y2="96" stroke="{INK}" stroke-width="1"/>')
    out.append(text(lx1 - 6, 140, "climb here, under", 13, LIFT, "end", "bold"))
    out.append(text(lx1 - 6, 156, "the cloud's upwind edge", 13, LIFT, "end", "bold"))
    out.append(text(crest_x, 385, "range", 14, INK, "middle"))
    out.append(text(560, 385, "valley in the lee", 14, INK, "middle"))
    # Spacing.
    b1, b2 = crest_x + lam * 0.75, crest_x + lam * 1.75
    yb = 30
    out.append(f'<line x1="{b1}" y1="{yb}" x2="{b2}" y2="{yb}" stroke="{SOFT}" stroke-width="1.2"/>')
    out.append(f'<line x1="{b1}" y1="{yb - 6}" x2="{b1}" y2="{yb + 6}" stroke="{SOFT}" stroke-width="1.2"/>')
    out.append(f'<line x1="{b2}" y1="{yb - 6}" x2="{b2}" y2="{yb + 6}" stroke="{SOFT}" stroke-width="1.2"/>')
    out.append(text((b1 + b2) / 2, yb - 7, "one band to the next: about 15 km at Bishop", 13, SOFT, "middle"))
    out.append(text(W - 10, 385, "the waves fade downwind", 13, INK, "end"))
    out.append("</svg>")
    return "\n".join(out)


def glider(cx, cy, heading_deg, scale=1.0, color=INK):
    """A glider seen from above, nose along heading (0 = up the page)."""
    a = math.radians(heading_deg)

    def p(x, y):  # x right, y forward
        return (cx + scale * (x * math.cos(a) + y * math.sin(a)), cy - scale * (-x * math.sin(a) + y * math.cos(a)))

    parts = []
    for (x1, y1), (x2, y2), w in (((0, 22), (0, -30), 4), ((-60, 6), (60, 6), 4.5), ((-14, -28), (14, -28), 3)):
        (ax, ay), (bx, by) = p(x1, y1), p(x2, y2)
        parts.append(f'<line x1="{ax:.1f}" y1="{ay:.1f}" x2="{bx:.1f}" y2="{by:.1f}" stroke="{color}" '
                     f'stroke-width="{w}" stroke-linecap="round"/>')
    return "\n".join(parts)


def crab():
    W, H = 900, 520
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">',
           f'<rect width="{W}" height="{H}" fill="{SKY}"/>']
    # The band.
    bx0, bx1 = 380, 540
    out.append(f'<rect x="{bx0}" y="20" width="{bx1 - bx0}" height="{H - 40}" fill="{LIFT}" opacity="0.18"/>')
    out.append(f'<line x1="{(bx0 + bx1) / 2}" y1="20" x2="{(bx0 + bx1) / 2}" y2="{H - 20}" stroke="{LIFT}" '
               f'stroke-width="1.5" stroke-dasharray="7 6"/>')
    out.append(text((bx0 + bx1) / 2, 42, "the band", 16, LIFT, "middle", "bold"))
    out.append(text((bx0 + bx1) / 2, H - 30, "runs along the range", 13, LIFT, "middle"))
    out.append(f'<rect x="{bx1}" y="20" width="160" height="{H - 40}" fill="{SINK}" opacity="0.10"/>')
    out.append(text(bx1 + 80, 42, "sink", 16, SINK, "middle", "bold"))
    out.append(text(bx1 + 80, 60, "downwind of it", 13, SINK, "middle"))
    # Wind arrows.
    for y in (120, 260, 400):
        out.append(arrow(40, y, 150, y, SOFT, 3, 14))
    out.append(text(40, 100, "wind from 250, 30 kt", 15, INK, weight="bold"))
    out.append(text(40, 290, "(55 km/h)", 13, SOFT))
    # Vector triangle: air (along heading), wind, track.
    tas, wind = 106.0, 55.6
    theta = math.asin(wind / tas)
    s = 2.4  # px per km/h
    gx, gy = (bx0 + bx1) / 2, 420
    ax, ay = gx - s * tas * math.sin(theta), gy - s * tas * math.cos(theta)
    tx, ty = ax + s * wind, ay
    out.append(arrow(gx, gy, ax, ay, INK, 3, 14))
    out.append(arrow(ax, ay, tx, ty, SOFT, 3, 14))
    out.append(arrow(gx, gy, tx, ty, LIFT, 4, 16))
    out.append(glider(gx, gy, -math.degrees(theta), 1.3))
    out.append(text(ax - 10, ay + 70, "heading: nose", 14, INK, "end", "bold"))
    out.append(text(ax - 10, ay + 88, "into the wind", 14, INK, "end", "bold"))
    out.append(text(ax - 10, ay + 106, "about 300 to fly north", 13, SOFT, "end"))
    out.append(text(ax + s * wind / 2, ay - 10, "the wind", 13, SOFT, "middle"))
    out.append(text(gx + 14, (gy + ty) / 2 + 40, "track: along", 14, LIFT, "start", "bold"))
    out.append(text(gx + 14, (gy + ty) / 2 + 58, "the band", 14, LIFT, "start", "bold"))
    out.append(text(gx - 270, gy + 52, "85 km/h on the airspeed indicator", 13, SOFT, "middle"))
    out.append(text(gx - 270, gy + 68, "is about 105 km/h through the air at 4500 m", 13, SOFT, "middle"))
    out.append("</svg>")
    return "\n".join(out)


for name, svg in (("wave-side-view.svg", side_view()), ("wave-crab.svg", crab())):
    with open(f"{OUT}/{name}", "w", encoding="utf-8", newline="\n") as f:
        f.write(svg + "\n")
    print("wrote", name)
