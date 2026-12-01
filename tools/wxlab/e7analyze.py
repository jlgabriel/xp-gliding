"""Experiment E7 of X-Plane's sky, the analysis: do X-Plane's RADR points and the
`precip_rate_alt` of `getWeatherAtLocation` say where X-Plane draws its clouds?

Each capture of `run_wx.py e7` holds one picture straight down, the RADR points and two grids.
The picture's cloud pixels (E1b's threshold) are laid on a level plane at the layer's base with a
pinhole camera, north up (E1c: the base is the plane where pictures from different heights agree
best). Then, for the RADR points and the grid points that fall in the picture: the share of cloud
pixels around each against its value, and the shift that lays each field best on the picture (a
field that is right but misplaced shows as a large best shift). Between the two wind captures:
how far the picture's clouds moved, and how far the RADR field moved.

Measurement tool, not part of the plugin. License: GPL-3.0-or-later.
"""

import json
import math
import os
import statistics

import numpy as np

M_PER_DEG = 111320.0
STEP = 4  # every 4th pixel of the picture


def cloud_mask(path, step=STEP):
    from PIL import Image

    rgb = np.asarray(Image.open(path).convert("RGB"), dtype=np.float32)[::step, ::step] / 255.0
    hi, lo = rgb.max(axis=2), rgb.min(axis=2)
    return (hi > 0.75) & ((hi - lo) / np.maximum(hi, 1e-6) < 0.15)


class Plane:
    """The picture's cells on the level plane at `plane_m` MSL, in metres east and north of the camera."""

    def __init__(self, series, mask, plane_m):
        w, h = series["window"]
        d = series["cam_alt_m"] - plane_m
        self.m_px = 2.0 * d * math.tan(math.radians(series["fov"] / 2.0)) / w
        self.m_cell = self.m_px * STEP
        rows, cols = mask.shape
        x = (np.arange(cols) * STEP + STEP / 2.0 - w / 2.0) * self.m_px
        y = (h / 2.0 - (np.arange(rows) * STEP + STEP / 2.0)) * self.m_px
        self.east, self.north = np.meshgrid(x, y)
        self.lat0, self.lon0 = series["cam_lat"], series["cam_lon"]
        self.cos = math.cos(math.radians(self.lat0))
        self.w_m, self.h_m = w * self.m_px, h * self.m_px
        self.shape = mask.shape

    def en(self, lat, lon):
        return (lon - self.lon0) * M_PER_DEG * self.cos, (lat - self.lat0) * M_PER_DEG

    def cell(self, east, north):
        c = int((east / self.m_px + self.w_m / self.m_px / 2.0 - STEP / 2.0) / STEP + 0.5)
        r = int((self.h_m / self.m_px / 2.0 - north / self.m_px - STEP / 2.0) / STEP + 0.5)
        return r, c

    def inside(self, east, north, margin_m=0.0):
        return abs(east) < self.w_m / 2.0 - margin_m and abs(north) < self.h_m / 2.0 - margin_m


def share_around(mask, plane, east, north, half_m):
    r0, c0 = plane.cell(east - half_m, north + half_m)
    r1, c1 = plane.cell(east + half_m, north - half_m)
    r0, c0 = max(r0, 0), max(c0, 0)
    r1, c1 = min(r1 + 1, mask.shape[0]), min(c1 + 1, mask.shape[1])
    if r1 <= r0 or c1 <= c0:
        return None
    return float(mask[r0:r1, c0:c1].mean())


def corr(a, b):
    a, b = np.asarray(a, float), np.asarray(b, float)
    if len(a) < 3 or a.std() == 0 or b.std() == 0:
        return float("nan")
    return float(np.corrcoef(a, b)[0, 1])


def radr_raster(points, plane):
    """The RADR clouds ratio at each cell of the picture: the nearest point (lattice of one minute)."""
    if not points:
        return None
    lat = np.array([p["lat"] for p in points])
    lon = np.array([p["lon"] for p in points])
    val = np.array([p["clouds"] for p in points])
    # The lattice's own step, from the points (expected one minute, 1/60 degree).
    ulat, ulon = np.unique(np.round(lat, 5)), np.unique(np.round(lon, 5))
    dlat = float(np.median(np.diff(ulat))) if len(ulat) > 1 else 1 / 60
    dlon = float(np.median(np.diff(ulon))) if len(ulon) > 1 else 1 / 60
    i = np.round((lat - lat.min()) / dlat).astype(int)
    j = np.round((lon - lon.min()) / dlon).astype(int)
    grid = np.full((i.max() + 1, j.max() + 1), np.nan)
    grid[i, j] = val
    cell_lat = plane.lat0 + plane.north / M_PER_DEG
    cell_lon = plane.lon0 + plane.east / (M_PER_DEG * plane.cos)
    ci = np.round((cell_lat - lat.min()) / dlat).astype(int)
    cj = np.round((cell_lon - lon.min()) / dlon).astype(int)
    ok = (ci >= 0) & (ci < grid.shape[0]) & (cj >= 0) & (cj < grid.shape[1])
    out = np.full(plane.shape, np.nan)
    out[ok] = grid[ci[ok], cj[ok]]
    return out, dlat, dlon


def best_shift(field, mask, m_cell, max_m=4000.0):
    """The shift (metres east, north) of `field` that correlates best with `mask`, and that correlation;
    plus the correlation unshifted. NaN cells are left out."""
    f = np.where(np.isnan(field), np.nan, field)
    k = int(max_m / m_cell)
    best = (-2.0, 0, 0)
    step = max(1, int(250.0 / m_cell))
    m = mask.astype(float)
    rows, cols = m.shape
    for dy in range(-k, k + 1, step):
        for dx in range(-k, k + 1, step):
            a = f[max(0, -dy):rows - max(0, dy), max(0, -dx):cols - max(0, dx)]
            b = m[max(0, dy):rows - max(0, -dy), max(0, dx):cols - max(0, -dx)]
            ok = ~np.isnan(a)
            if ok.sum() < 100:
                continue
            c = corr(a[ok], b[ok])
            if c > best[0]:
                best = (c, dx, dy)
    ok = ~np.isnan(f)
    c0 = corr(f[ok], m[ok])
    return c0, best[0], best[1] * m_cell, -best[2] * m_cell


def mask_shift(a, b):
    """Phase correlation: the shift (rows, cols) that lays b on a."""
    fa, fb = np.fft.fft2(a.astype(float)), np.fft.fft2(b.astype(float))
    r = fa * np.conj(fb)
    c = np.fft.ifft2(r / np.maximum(np.abs(r), 1e-9)).real
    i, j = np.unravel_index(np.argmax(c), c.shape)
    h, w = c.shape
    return (i - h if i > h // 2 else i), (j - w if j > w // 2 else j)


def table(pairs, edges):
    """Mean share of cloud pixels per band of the field's value."""
    lines = []
    for lo, hi in zip(edges[:-1], edges[1:]):
        s = [p for v, p in pairs if lo <= v < hi]
        if s:
            lines.append(f"{lo:.2f}-{hi:.2f}: n {len(s):4d}, cloud share {statistics.mean(s):.2f}")
    return lines


def clouds_in(mask, block=3):
    """Separate clouds of the picture: connected cells (4-neighbours) of the mask taken in blocks of
    `block` cells (a block is cloud when any cell is). Returns a list of lists of (row, col) of the
    block grid, and the block grid."""
    rows, cols = mask.shape[0] // block, mask.shape[1] // block
    b = mask[:rows * block, :cols * block].reshape(rows, block, cols, block).any(axis=(1, 3))
    seen = np.zeros_like(b)
    found = []
    for r0 in range(rows):
        for c0 in range(cols):
            if not b[r0, c0] or seen[r0, c0]:
                continue
            stack, cells = [(r0, c0)], []
            seen[r0, c0] = True
            while stack:
                r, c = stack.pop()
                cells.append((r, c))
                for rr, cc in ((r + 1, c), (r - 1, c), (r, c + 1), (r, c - 1)):
                    if 0 <= rr < rows and 0 <= cc < cols and b[rr, cc] and not seen[rr, cc]:
                        seen[rr, cc] = True
                        stack.append((rr, cc))
            found.append(cells)
    return found, b


def resolution(mask, plane, raster, grid, block=3):
    """Per size of cloud in the picture: how many RADR sees (its raster above 0.02 on any cell of the
    cloud) and how many the grid sees (a grid point above 0.02 inside the cloud)."""
    clouds, b = clouds_in(mask, block)
    m_block = plane.m_cell * block
    gp = {}
    if grid:
        for s in grid["samples"]:
            v = s["precip_rate_alt"]
            if v is None:
                continue
            e, n = plane.en(s["lat"], s["lon"])
            if plane.inside(e, n):
                r, c = plane.cell(e, n)
                gp.setdefault((r // block, c // block), []).append(v)
    bands = ((0, 500), (500, 1000), (1000, 2000), (2000, 4000), (4000, 1e9))
    stats = {band: [0, 0, 0, 0] for band in bands}  # clouds, seen by RADR, with a grid point, seen by grid
    for cells in clouds:
        d = 2.0 * math.sqrt(len(cells) / math.pi) * m_block
        band = next(x for x in bands if x[0] <= d < x[1])
        st = stats[band]
        st[0] += 1
        if raster is not None:
            vals = [raster[min(r * block + block // 2, raster.shape[0] - 1), min(c * block + block // 2, raster.shape[1] - 1)]
                    for r, c in cells]
            vals = [v for v in vals if not np.isnan(v)]
            if vals and max(vals) > 0.02:
                st[1] += 1
        inside = [v for rc in cells for v in gp.get(rc, [])]
        if inside:
            st[2] += 1
            if max(inside) > 0.02:
                st[3] += 1
    lines = [f"{len(clouds)} clouds in the picture ({m_block:.0f} m blocks); by equivalent diameter:"]
    for band in bands:
        n, sr, ng, sg = stats[band]
        if n:
            hi = "up" if band[1] > 1e8 else f"{band[1]:.0f}"
            lines.append(f"  {band[0]:.0f}-{hi} m: {n:3d} clouds, RADR sees {sr} ({sr / n:.0%}); "
                         f"grid point inside {ng}, of which the grid sees {sg}")
    # The other way: RADR cells with cloud where the picture has none.
    if raster is not None:
        has = ~np.isnan(raster)
        radr_cloud = has & (raster > 0.02)
        pic = np.zeros_like(mask)
        pic[:b.shape[0] * block, :b.shape[1] * block] = np.repeat(np.repeat(b, block, 0), block, 1)
        lines.append(f"  picture area RADR calls cloudy: {radr_cloud.sum() / has.sum():.2f}; of it with cloud "
                     f"within one block: {(radr_cloud & pic).sum() / max(1, radr_cloud.sum()):.2f}; "
                     f"picture cloud (blocks) covered by RADR cloudy: {(radr_cloud & pic).sum() / max(1, (pic & has).sum()):.2f}")
    return lines


def overlay(path, plane, cap, out_path):
    """The picture with the RADR points (circles: white empty, red with cloud) and the grid at 3000 m
    (small dots: yellow where precip_rate_alt > 0.02)."""
    from PIL import Image, ImageDraw

    im = Image.open(path).convert("RGB")
    d = ImageDraw.Draw(im)
    for p in cap["radr"]["points"]:
        e, n = plane.en(p["lat"], p["lon"])
        if not plane.inside(e, n):
            continue
        x, y = e / plane.m_px + plane.w_m / plane.m_px / 2.0, plane.h_m / plane.m_px / 2.0 - n / plane.m_px
        r = 6 + 20 * min(1.0, p["clouds"])
        d.ellipse((x - r, y - r, x + r, y + r), outline=(255, 40, 40) if p["clouds"] > 0.02 else (255, 255, 255), width=3)
    g = cap["grids"][-1]
    for s in g["samples"]:
        v = s["precip_rate_alt"]
        if v is None:
            continue
        e, n = plane.en(s["lat"], s["lon"])
        if not plane.inside(e, n):
            continue
        x, y = e / plane.m_px + plane.w_m / plane.m_px / 2.0, plane.h_m / plane.m_px / 2.0 - n / plane.m_px
        if v > 0.02:
            d.ellipse((x - 4, y - 4, x + 4, y + 4), fill=(255, 220, 0))
    im.thumbnail((1600, 1600))
    im.save(out_path, quality=85)


def analyze(path, pictures=""):
    with open(path, encoding="utf-8") as f:
        result = json.load(f)
    for s in result["series"]:
        print(f"\n=== {s['label']}")
        masks, radrs = [], []
        for cap in s["captures"]:
            mask = cloud_mask(cap["file"])
            plane = Plane(s, mask, s["base_m"])
            masks.append(mask)
            pts = cap["radr"]["points"]
            print(f"-- {cap['label']}: picture {plane.w_m / 1000:.1f} x {plane.h_m / 1000:.1f} km on the base, "
                  f"{plane.m_cell:.0f} m a cell, cloud {mask.mean():.3f}")
            print(f"   RADR: {len(pts)} points, {cap['radr']['packets']} packets, sizes {cap['radr']['sizes']}")
            if pts:
                lat = [p["lat"] for p in pts]
                lon = [p["lon"] for p in pts]
                print(f"   RADR extent lat {min(lat):.3f}..{max(lat):.3f}, lon {min(lon):.3f}..{max(lon):.3f} "
                      f"({(max(lat) - min(lat)) * M_PER_DEG / 1000:.0f} x "
                      f"{(max(lon) - min(lon)) * M_PER_DEG * plane.cos / 1000:.0f} km)")
                for k in ("base_m", "top_m", "clouds", "precip"):
                    v = [p[k] for p in pts]
                    nz = [x for x in v if x]
                    print(f"   {k}: {min(v):.3f}..{max(v):.3f}, nonzero {len(nz)}"
                          + (f", distinct {sorted(set(round(x) for x in nz))[:12]}" if k in ("base_m", "top_m") and nz else ""))
                ras = radr_raster(pts, plane)
                if ras is not None:
                    raster, dlat, dlon = ras
                    radrs.append(raster)
                    print(f"   lattice step {dlat * 60:.3f}' lat ({dlat * M_PER_DEG:.0f} m), "
                          f"{dlon * 60:.3f}' lon ({dlon * M_PER_DEG * plane.cos:.0f} m)")
                    pairs = []
                    half = 0.5 * dlat * M_PER_DEG
                    for p in pts:
                        e, n = plane.en(p["lat"], p["lon"])
                        if plane.inside(e, n, half):
                            sh = share_around(mask, plane, e, n, half)
                            if sh is not None:
                                pairs.append((p["clouds"], sh))
                    print(f"   RADR points in the picture {len(pairs)}: correlation of clouds ratio with the cloud "
                          f"share of its cell {corr([a for a, _ in pairs], [b for _, b in pairs]):.2f}")
                    for line in table(pairs, (0.0, 0.0001, 0.02, 0.1, 0.3, 0.6, 1.01)):
                        print("     " + line)
                    c0, cb, de, dn = best_shift(raster, mask, plane.m_cell)
                    print(f"   RADR raster against the mask: correlation {c0:.2f} as placed; best {cb:.2f} "
                          f"shifted E {de:+.0f} N {dn:+.0f} m")
            raster = radrs[-1] if pts and len(radrs) == len(masks) else None
            for line in resolution(mask, plane, raster, cap["grids"][-1] if cap["grids"] else None):
                print("   " + line)
            for g in cap["grids"]:
                pairs = []
                vals = [x["precip_rate_alt"] for x in g["samples"] if x["precip_rate_alt"] is not None]
                for x in g["samples"]:
                    if x["precip_rate_alt"] is None:
                        continue
                    e, n = plane.en(x["lat"], x["lon"])
                    if plane.inside(e, n, 250.0):
                        sh = share_around(mask, plane, e, n, 250.0)
                        if sh is not None:
                            pairs.append((x["precip_rate_alt"], sh))
                covers = [x["cover"] for x in g["samples"] if x["cover"] is not None]
                print(f"   grid at {g['alt_m']:.0f} m: precip_rate_alt {min(vals):.3f}..{max(vals):.3f}, "
                      f"> 0.02 at {sum(v > 0.02 for v in vals) / len(vals):.2f} of points; layer cover "
                      f"{min(covers):.2f}..{max(covers):.2f}; call {g['call_us_mean']:.0f} us")
                print(f"     {len(pairs)} points in the picture: correlation with the cloud share within 250 m "
                      f"{corr([a for a, _ in pairs], [b for _, b in pairs]):.2f}")
                for line in table(pairs, (0.0, 0.0001, 0.02, 0.1, 0.2, 0.4, 1.01)):
                    print("       " + line)
            if pictures:
                os.makedirs(pictures, exist_ok=True)
                name = "".join(ch if ch.isalnum() else "_" for ch in cap["label"]) + ".jpg"
                overlay(cap["file"], plane, cap, os.path.join(pictures, name))
        if s.get("radr_cost"):
            c = s["radr_cost"]
            print(f"-- X-Plane CPU (cores busy): RADR off {c['off']:.2f}, on at {c['per_frame']} a frame {c['on']:.2f}, "
                  f"off again {c['off_again']:.2f}")
        if len(masks) == 2:
            caps = s["captures"]
            dt = caps[1]["t_wall"] - caps[0]["t_wall"]
            dy, dx = mask_shift(masks[1], masks[0])
            e, n = dx * plane.m_cell, -dy * plane.m_cell
            print(f"-- the picture's clouds moved E {e:+.0f} N {n:+.0f} m in {dt:.0f} s "
                  f"({math.hypot(e, n) / dt:.1f} m/s toward {math.degrees(math.atan2(e, n)) % 360:.0f})")
            if len(radrs) == 2:
                a, b = radrs
                both = ~np.isnan(a) & ~np.isnan(b)
                print(f"   RADR raster then against now, unmoved: correlation {corr(a[both], b[both]):.2f}")
                c0, cb, de, dn = best_shift(radrs[0], masks[1], plane.m_cell, max_m=6000.0)
                print(f"   the first RADR raster against the second picture: as placed {c0:.2f}, best {cb:.2f} "
                      f"shifted E {de:+.0f} N {dn:+.0f} m")
