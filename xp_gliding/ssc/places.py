"""The airfield, its runways, the ground and the clock of a place, from X-Plane's own files.

**Airfields.** The packages come from MSFS, whose codes are not always X-Plane's: of eleven tasks (December
2026) five leave from a code X-Plane does not have. So a field is looked for by its code and by its place, which
the task gives: Feshiebridge, EGZL there, is EG38 here. The file is 383 MB; read in pieces of 256 KB, a
millisecond each, all of it takes some 0.4 s. The packs switched on in Custom Scenery come first, in their order.

**Ground.** The elevation raster of X-Plane's Global Scenery (DSF), tile by tile: a 7z archive with one LZMA
stream, unpacked in pieces of a millisecond, 0.2 to 0.4 s a tile. It is good to some 10 m against the
simulator's own ground. A tile that is not there is open sea or scenery the pilot has not installed, and the two
are not the same: X-Plane's own map (`WATER`), installed with it whatever scenery is, has a file for each tile with
land. Without that map, or with an airfield on a tile it has not, a tile that is not there is not known. Counted on 2026-12-30 with all the scenery installed: south of 73 degrees north, where that map ends, only 17
tiles with scenery are not in it, all of atolls and reefs, and 79 in it have none.

**Clock.** X-Plane keeps each place's own time, summer time too, but only says it once the flight is
there. Before that it is worked out here from the field's code, that of the nearest one whose code says it, or the
longitude: an estimate the pilot can change.

Pure Python: no `xp`, no numpy.
"""

import array
import functools
import glob
import lzma
import math
import os
import re
import struct
import sys

from ..engine.geo import wrap_lon_deg

FT = 0.3048
KM_PER_DEG = 111.132
APT = os.path.join("Earth nav data", "apt.dat")
GLOBAL_AIRPORTS = os.path.join("Global Scenery", "Global Airports")
SCENERY = tuple(os.path.join("Global Scenery", name) for name in ("X-Plane 12 Global Scenery", "X-Plane 12 Demo Areas"))
WATER = os.path.join("Resources", "map data", "water")
WATER_NORTH = 73  # from this latitude on that map has nothing
KT_MS = 0.514444
PIECE = 1 << 18
PACKED_PIECE = 1 << 14
SAME_KM = 3.0  # an airfield this near the task's is the same one under another code
OTHER_KM = 10.0  # and with the same code this far from it, another one
NEAR_KM = 60.0  # the nearest is told up to here
WIDEST_KM = 10.0  # between two runways of a field
_ROWS = re.compile(rb"\n(?:1 |16 |17 |100 )[^\n]*")


def km_apart(lat, lon, lat2, lon2):
    east = ((lon2 - lon + 180.0) % 360.0 - 180.0) * math.cos(math.radians((lat + lat2) / 2.0))
    return KM_PER_DEG * math.hypot(lat2 - lat, east)


# --- airfields ------------------------------------------------------------------------------


class Airfield:
    """code, name, elev_m; ends: [Runway end], both of each runway; km: from the place asked for."""

    def __init__(self, code, name, elev_m):
        self.code, self.name, self.elev_m, self.ends, self.km = code, name, elev_m, [], math.inf


class End:
    """One end of a runway, where a takeoff that way begins. heading: radians, true."""

    def __init__(self, name, lat, lon, to_lat, to_lon):
        self.name, self.lat, self.lon = name, lat, lon
        self.heading = math.atan2(wrap_lon_deg(to_lon - lon) * math.cos(math.radians(lat)), to_lat - lat)
        self.length_m = 1000.0 * km_apart(lat, lon, to_lat, to_lon)


def apt_files(xplane):
    """The apt.dat files in the order X-Plane takes them, the first with a field having the say."""
    packs = []
    try:
        with open(os.path.join(xplane, "Custom Scenery", "scenery_packs.ini"), encoding="utf-8", errors="replace") as f:
            packs = [line.split(" ", 1)[1].strip() for line in f if line.startswith("SCENERY_PACK ")]
    except OSError:
        pass
    places = [GLOBAL_AIRPORTS if pack == "*GLOBAL_AIRPORTS*" else pack for pack in packs]
    if GLOBAL_AIRPORTS not in places:
        places.append(GLOBAL_AIRPORTS)
    files = [os.path.join(xplane, place, APT) for place in places]  # join leaves a whole path as it is
    return [path for path in files if os.path.isfile(path)]


def find_airfield(xplane, code, lat, lon):
    """Steps to (the field or None, the nearest there is within NEAR_KM or None, the nearest there whose code tells the
    time or None). By its code if it is where the task has it, or else the one that is there. Only land airfields
    with a runway."""
    fields = {}
    for path in apt_files(xplane):
        here = {}
        for field in (yield from _read_apt(path, code.upper().encode("latin-1", "replace"), lat, lon)):
            here[field.code] = field
        for name, field in here.items():
            fields.setdefault(name, field)
    near = sorted((f for f in fields.values() if f.ends), key=lambda f: f.km)
    same = next((f for f in near if f.code == code.upper() and f.km <= OTHER_KM), None)
    if same is None and near and near[0].km <= SAME_KM:
        same = near[0]
    near = [f for f in near if f.km <= NEAR_KM]
    return same, near[0] if near else None, next((f for f in near if zone_of(f.code, lon) is not None), None)


def _read_apt(path, code, lat, lon):
    """Steps to the fields of a file within NEAR_KM."""
    found, header, field, taken = [], None, None, False
    with open(path, "rb") as f:
        rest = b"\n"
        while True:
            piece = f.read(PIECE)
            text = rest + piece
            end = text.rfind(b"\n") if piece else len(text)
            text, rest = text[:end], text[end:]
            for row in _ROWS.findall(text):
                if row.startswith(b"\n100 "):
                    if header is None:
                        continue
                    if field is None or field.ends == []:
                        try:
                            near = abs(float(row.split(None, 10)[9]) - lat) < (NEAR_KM + WIDEST_KM) / KM_PER_DEG
                        except (ValueError, IndexError):
                            continue
                        if not near:
                            continue
                    if field is None:
                        field, taken = _field(header), False
                    if field is not None and _add_runway(field, row, lat, lon) and not taken and field.km <= NEAR_KM:
                        taken = True  # by any of its runways: the first may be a little too far
                        found.append(field)
                else:
                    header, field = row if row.startswith(b"\n1 ") else None, None
            if not piece:
                return found
            yield


def _field(header):
    part = header.split(None, 5)
    try:
        name = part[5].decode("utf-8", "replace").strip() if len(part) > 5 else part[4].decode("latin-1")
        return Airfield(part[4].decode("latin-1"), name, float(part[1]) * FT)
    except (ValueError, IndexError):
        return None


def _add_runway(field, row, lat, lon):
    part = row.split()
    try:
        a = part[8].decode("latin-1"), float(part[9]), float(part[10])
        b = part[17].decode("latin-1"), float(part[18]), float(part[19])
    except (ValueError, IndexError):
        return False
    field.ends += [End(*a, *b[1:]), End(*b, *a[1:])]
    field.km = min(field.km, km_apart(lat, lon, (a[1] + b[1]) / 2.0, a[2] + wrap_lon_deg(b[2] - a[2]) / 2.0))
    return True


def headwind_kt(end, wind):
    """What a wind (m/s toward the east, toward the north) blows against a takeoff; less than 0 from behind."""
    return -(wind[0] * math.sin(end.heading) + wind[1] * math.cos(end.heading)) / KT_MS


def choose_runway(field, asked, wind):
    """(the end, True if it is the one asked for, what to say if not). asked: "Rwy 13", or with no number. One of the same
    number, or within 30 degrees: a field may have been numbered anew. Else the one most into the wind at the field
    (m/s toward the east, toward the north), and of those as good to the knot, the longest."""
    wanted = ""
    number = None if re.search("park|ramp|gate|stand", asked or "", re.I) else re.search(r"(?<!\d)(\d{1,2})([LRC]?)(?![\dA-Z])", (asked or "").upper())
    if number and 1 <= int(number[1]) <= 36:
        wanted = number[1].zfill(2) + number[2]
        for end in field.ends:
            if end.name.upper() == wanted:
                return end, True, ""

        def off(end):
            digits = re.match(r"\d+", end.name)
            return 99 if digits is None else abs((int(digits[0]) - int(number[1]) + 18) % 36 - 18)
        end = min(field.ends, key=off)
        if off(end) <= 3:
            return end, False, f"the package asks for {wanted}, which X-Plane does not have"
    end = max(field.ends, key=lambda end: (round(headwind_kt(end, wind)), end.length_m))
    return end, False, ((f"the package asks for {wanted}, which X-Plane does not have" if wanted else "the package names no runway")
                        + ("; the one into the wind" if round(headwind_kt(end, wind)) > 0 else "; the longest, as the wind does not decide"))


# --- the ground -----------------------------------------------------------------------------


SEA = "sea"  # a tile of nothing else


class Ground:
    """Heights above sea level, by tiles of a degree that are read once (`load`)."""

    def __init__(self, xplane):
        # (lat, lon) of a tile: (heights from the south-west, wide, high, scale, offset), SEA, or None if not known
        self.xplane, self.tiles = xplane, {}

    def load(self, places):
        """Steps that read the tiles of these (lat, lon); each says (tiles done, tiles in all)."""
        wanted = sorted({(math.floor(lat), math.floor(lon)) for lat, lon in places} - set(self.tiles))
        for n, tile in enumerate(wanted):
            for _ in self._read(*tile):
                yield n, len(wanted)

    def _read(self, lat, lon):
        block, name = f"{lat // 10 * 10:+03d}{lon // 10 * 10:+04d}", f"{lat:+03d}{lon:+04d}"
        self.tiles[lat, lon] = None
        for scenery in SCENERY:
            path = os.path.join(self.xplane, scenery, "Earth nav data", block, name + ".dsf")
            if os.path.isfile(path):
                try:
                    self.tiles[lat, lon] = yield from read_elevation(path)
                except (OSError, ValueError, KeyError, StopIteration, IndexError, struct.error, lzma.LZMAError, EOFError):
                    pass  # as one that is not installed
                return
        if lat < WATER_NORTH and self._mapped and not os.path.isfile(os.path.join(self.xplane, WATER, block, name + ".shp")):
            self.tiles[lat, lon] = SEA

    @functools.cached_property
    def _mapped(self):
        """Is there anything in X-Plane's own map? An empty folder would make everything sea."""
        return any(glob.iglob(os.path.join(glob.escape(self.xplane), WATER, "*", "*.shp")))

    def land_at(self, lat, lon):
        """There is an airfield there: if its tile was taken for the open sea, it is one that is not known."""
        tile = math.floor(lat), math.floor(lon)
        if self.tiles.get(tile) is SEA:
            self.tiles[tile] = None

    def has(self, lat, lon):
        """Is the scenery there? The open sea is not."""
        return self.tiles.get((math.floor(lat), math.floor(lon))) not in (None, SEA)

    def at(self, lat, lon):
        """The height there, 0 on the open sea; None where it is not known: the scenery is not installed."""
        tile = self.tiles.get((math.floor(lat), math.floor(lon)))
        if tile is None or tile is SEA:
            return None if tile is None else 0.0
        z, wide, high, scale, offset = tile
        y, x = (lat - math.floor(lat)) * (high - 1), (lon - math.floor(lon)) * (wide - 1)
        a, c = min(int(y), high - 2), min(int(x), wide - 2)
        t, u, k = y - a, x - c, a * wide + c
        return offset + scale * ((1.0 - t) * ((1.0 - u) * z[k] + u * z[k + 1]) + t * ((1.0 - u) * z[k + wide] + u * z[k + wide + 1]))


def read_elevation(path):
    """Steps to the elevation raster of a DSF: (its numbers, rows from the south; wide, high, scale, offset)."""
    with open(path, "rb") as f:
        b = f.read()
    yield
    if b[:6] == b"7z\xbc\xaf'\x1c":
        size = struct.unpack_from("<Q", b, 12)[0]  # the packed stream lies between the two headers
        # What X-Plane's own files have: lc 3, lp 0, pb 2, a dictionary of 16 MB.
        lzma1 = {"id": lzma.FILTER_LZMA1, "dict_size": 1 << 24, "lc": 3, "lp": 0, "pb": 2}
        unpack, out = lzma.LZMADecompressor(lzma.FORMAT_RAW, filters=[lzma1]), bytearray()
        for at in range(32, 32 + size, PACKED_PIECE):
            out += unpack.decompress(b[at:min(at + PACKED_PIECE, 32 + size)])
            yield
        b = out
    if b[:8] != b"XPLNEDSF":
        raise ValueError("not a DSF file")

    def atoms(at, end):
        while at + 8 <= end:
            size = struct.unpack_from("<I", b, at + 4)[0]
            if size < 8:
                return
            yield bytes(b[at:at + 4][::-1]).decode("latin-1"), at + 8, at + size
            at += size

    top = {name: (at, end) for name, at, end in atoms(12, len(b) - 16)}
    names = next(bytes(b[at:end]).split(b"\0") for name, at, end in atoms(*top["DEFN"]) if name == "DEMN")
    which = names.index(b"elevation")
    parts = [(name, at) for name, at, _ in atoms(*top["DEMS"])]
    info = [at for name, at in parts if name == "DEMI"][which]
    data = [at for name, at in parts if name == "DEMD"][which]
    _, post, flags, wide, high, scale, offset = struct.unpack_from("<BBHIIff", b, info)
    z = array.array({(0, 4): "f", (1, 2): "h", (2, 2): "H"}[flags & 3, post])
    z.frombytes(b[data:data + wide * high * post])
    if sys.byteorder == "big":
        z.byteswap()
    if len(z) != wide * high or wide < 2 or high < 2:
        raise ValueError("its elevation is cut short")
    return z, wide, high, scale, offset


# --- the clock ------------------------------------------------------------------------------

# By the beginning of an airfield's code: (hours from UTC in winter, whose summer time). The longest wins.
EU, US, CHILE, NZ, AU, NONE = "eu", "us", "chile", "nz", "au", None
ZONE_OFF_H = 3.5  # a clock is not further than this from its longitude's: the west of China, 3.1 h, is the furthest here
ZONES = {
    "EG": (0, EU), "EI": (0, EU), "LP": (0, EU), "GC": (0, EU), "BI": (0, NONE), "GM": (1, NONE),
    "EF": (2, EU), "EE": (2, EU), "EV": (2, EU), "EY": (2, EU), "LG": (2, EU), "LR": (2, EU), "LB": (2, EU), "UK": (2, EU), "LU": (2, EU),
    "LC": (2, EU), "E": (1, EU), "L": (1, EU), "LT": (3, NONE), "UG": (4, NONE), "UD": (4, NONE), "UB": (4, NONE), "UM": (3, NONE),
    "FA": (2, NONE), "FY": (2, NONE), "FV": (2, NONE), "FB": (2, NONE), "HK": (3, NONE), "VN": (5.75, NONE), "VI": (5.5, NONE), "VO": (5.5, NONE),
    "VA": (5.5, NONE), "VE": (5.5, NONE), "VQ": (6, NONE), "OP": (5, NONE), "RJ": (9, NONE), "RO": (9, NONE), "RK": (9, NONE), "Z": (8, NONE),
    "SA": (-3, NONE), "SB": (-3, NONE), "SC": (-4, CHILE), "SU": (-3, NONE), "SP": (-5, NONE), "SE": (-5, NONE), "SK": (-5, NONE),
    "TN": (-4, NONE), "TF": (-4, NONE), "PH": (-10, NONE), "NZ": (12, NZ), "YB": (10, NONE), "YS": (10, AU), "YM": (10, AU), "YP": (8, NONE),
}


def zone_of(code, lon):
    """What ZONES has for a code, or None if that says nothing of a place at this longitude: numbers in it, a beginning
    not known, or a clock too far from the sun there. A package's author may make a code up: ZZZZ is none of China's."""
    code = code.upper()
    zone = next((ZONES[code[:n]] for n in (2, 1) if len(code) == 4 and code.isalpha() and code[:n] in ZONES), None)
    if zone is not None and abs((zone[0] - lon / 15.0 + 12.0) % 24.0 - 12.0) > ZONE_OFF_H:
        return None
    return zone


def in_america(lat, lon):
    """The 48 states and Canada, whose fields have codes of all kinds and whose clock goes by the longitude."""
    return 24.0 < lat < 60.0 and -128.0 < lon < -60.0


def utc_offset(code, lat, lon, month, day):
    """Hours of the place's clock from UTC that day, as well as can be told."""
    zone = zone_of(code, lon)
    if zone is None:
        zone = (-8 + sum(lon > edge for edge in (-115.0, -101.0, -86.0, -67.5)), US) if in_america(lat, lon) else (round(lon / 15.0), NONE)
    hours, summer = zone
    # Between the middle days of the change: a week at each end may be out.
    begin, end = {EU: ((3, 28), (10, 28)), US: ((3, 11), (11, 4)), CHILE: ((9, 5), (4, 5)), NZ: ((9, 27), (4, 4)), AU: ((10, 4), (4, 4)),
                  NONE: ((1, 1), (1, 1))}[summer]
    now = (month, day)
    return hours + (begin <= now < end if begin < end else begin != end and not end <= now < begin)
