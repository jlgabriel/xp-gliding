"""What a package's MSFS weather (.wpr) means, for our sky and X-Plane's wind.

The club's presets are tuned for MSFS and are no real atmosphere. For "N15" the file has 25 kt at 0 m, 4 kt at
500 m and 1 kt at 1900 m: taken as it is, a gale on the runway and a calm above it. What was meant is in the
name. Such a file is told by its 60 degrees C at sea level, which every tuned one of the twenty at hand has
and the one with a real wind has not (December 2026).

- **Wind.** What the preset's name says, at every height. Tuned but with no such name: 0.6 of its lowest layer,
  the share the named ones have. Any other weather keeps its layers.
- **Thermals.** "T8-12" is taken as cores of 8 to 12 kt. Measured offline on 2026-12-28, the median core of our
  thermals at 0.4 of their depth is 2.5 kt for each m/s of w*. It is not what a variometer shows.
- **Cloud base.** The lowest layer with clouds and its base from 300 to 5000 m; above the mean ground or above sea
  level, as the file says of itself. With clouds only out of there the day has no cumulus, and the pilot is told.

Each value has where it comes from: READ, INTERPRETED, ESTIMATED, DEFAULT or CHOICE (the pilot's).

Pure Python: no `xp`.
"""

import re

from .package import PackageError, xml

READ, INTERPRETED, ESTIMATED, DEFAULT, CHOICE = "Read", "Interpreted", "Estimated", "Default", "Pilot choice"
TUNED_C = 50.0  # no place on Earth is so hot at sea level: the club's presets say 60
TUNED_WIND_SHARE = 0.6
KT_PER_WSTAR = 2.5
WSTAR = (1.0, 5.0)  # what the converter lets through; the engine's own range is wider
DEFAULT_WSTAR, DEFAULT_BASE_M = 3.0, 1500.0  # the plugin's typical day
BASES_M = (300.0, 5000.0)
TOP_FT, MOST_LAYERS = 40000.0, 13  # X-Plane's, with the one at the top
FT_PER_M = 1.0 / 0.3048
FROM = {"N": 0, "NE": 45, "E": 90, "SE": 135, "S": 180, "SW": 225, "W": 270, "NW": 315}
_WIND = re.compile(r"(?<![A-Za-z])(NE|NW|SE|SW|N|E|S|W)(\d{1,2})(?![\dA-Za-z])")
_CORE = re.compile(r"(?<![A-Za-z])T(\d{1,2})(?:-(\d{1,2}))?(?![\dA-Za-z])")


class Preset:
    """A .wpr as it is written. Heights in metres, wind in knots and the degrees it comes from."""

    def __init__(self, data, file_name=""):
        root = xml(data)
        root = next(root.iter("WeatherPreset.Preset"), root)
        self.name = (root.findtext("Name") or "").strip() or re.sub(r"\.wpr$", "", file_name, flags=re.I)
        self.over_mean = (root.findtext("IsAltitudeAMGL") or "").strip().lower() == "true"
        kelvin = _value(root, "MSLTemperature")
        self.sea_level_c = None if kelvin is None else kelvin - 273.15
        self.layers = sorted(
            (m, max(0.0, kt), deg % 360.0) for m, kt, deg in (
                (_value(w, "WindLayerAltitude"), _value(w, "WindLayerSpeed"), _value(w, "WindLayerAngle"))
                for w in root.iter("WindLayer")) if None not in (m, kt, deg))
        self.clouds = [(m, cover) for m, cover in (
            (_value(c, "CloudLayerAltitudeBot"), _value(c, "CloudLayerCoverage")) for c in root.iter("CloudLayer"))
            if m is not None and cover is not None]
        self.not_taken = [f"{what} ({_value(root, tag):.2g})" for tag, what in
                          (("Precipitations", "rain"), ("ThunderstormIntensity", "thunderstorms")) if (_value(root, tag) or 0.0) > 0.0]
        # Some weather is in it: a layer of wind or of clouds, or else a name that says the wind or the thermals.
        self.says = bool(self.layers or self.clouds) or said(self.name) != (None, None)

    @property
    def tuned(self):
        """True or False by its temperature; None with none to tell by."""
        return None if self.sea_level_c is None else self.sea_level_c > TUNED_C


def _value(element, tag):
    found = element.find(tag)
    try:
        value = float(found.get("Value")) if found is not None else None
    except (TypeError, ValueError):
        return None
    return value if value is not None and abs(value) < 1e9 else None


def says_nothing(part):
    """This file of a package can be read, and has no weather in it. One that is damaged is told of when it is used."""
    try:
        return not Preset(part.data, part.name).says
    except PackageError:
        return False


def said(text):
    """((kt, from) or None, (least, most) kt of the cores or None) that a preset's name says."""
    wind, core = _WIND.search(text or ""), _CORE.search(text or "")
    core = None if core is None else (float(core[1]), float(core[2] or core[1]))
    return (None if wind is None else (float(wind[2]), float(FROM[wind[1]]))), core and (min(core), max(core))


def sheet_says(sheet):
    """The same from the package's sheet: (wind, cores, the words it was read from)."""
    for key in ("SSCPresetName", "WeatherSummary"):
        wind, core = said(sheet.get(key))
        if wind or core:
            return wind, core, sheet[key]
    return None, None, ""


class Day:
    """What the weather is taken for. layers: [(m, kt, from)], one alone being the same at every height;
    core: (least, most) kt or None; wstar: m/s, 0 with no thermals; blue: no cumulus; base_m: the clouds'
    base; base_over_mean, over_mean: it, and the layers, are above the mean ground, not above the sea; blue_how:
    READ if it says the sky is clear, INTERPRETED if it has clouds that are not made here.
    *_how: where each comes from, *_read: what was read; notes: for the pilot."""

    def __init__(self):
        self.layers, self.wind_how, self.wind_read = [(0.0, 0.0, 0.0)], DEFAULT, "nothing"
        self.core, self.wstar, self.wstar_how, self.core_read = None, DEFAULT_WSTAR, DEFAULT, "nothing"
        self.base_m, self.base_how, self.base_read = DEFAULT_BASE_M, DEFAULT, "nothing"
        self.base_over_mean, self.over_mean, self.blue, self.blue_how, self.notes = True, True, False, READ, []


def standard_day():
    """No weather of the package's: ours, and calm."""
    day = Day()
    day.notes.append("This is a standard day of XP-Gliding's, not the package's weather.")
    return day


def names_differ(preset, sheet):
    """The sheet and the .wpr name winds or thermals that are not the same: ((wind, core) of the sheet, the
    sheet's words), or None. Of no matter where the file's own layers are used."""
    wind, core, words = sheet_says(sheet)
    own_wind, own_core = said(preset.name)
    if wind and own_wind and wind != own_wind and preset.tuned is not False or core and own_core and core != own_core:
        return (wind, core), words
    return None


def interpret(preset, sheet, follow="file"):
    """The Day of a preset. follow: "sheet" to go by the sheet's names where the two differ."""
    day = Day()
    day.over_mean = preset.over_mean
    wind, core = said(preset.name)
    s_wind, s_core, words = sheet_says(sheet)
    chosen = names_differ(preset, sheet) is not None
    if follow == "sheet" and chosen:
        wind, core, name = s_wind or wind, s_core or core, words
    else:
        wind, core, name = wind or s_wind, core or s_core, preset.name if (wind or core) else words
    _the_wind(day, preset, wind, name, chosen)
    _the_thermals(day, sheet, core, name, chosen)
    _the_base(day, preset)
    if preset.not_taken:
        day.notes.append("Not taken over from the package's weather: " + ", ".join(preset.not_taken) + ".")
    return day


def _the_wind(day, preset, wind, name, chosen):
    layers = preset.layers
    day.wind_read = "; ".join(f"{kt:.0f} kt from {deg:03.0f} at {m:.0f} m" for m, kt, deg in layers) or "no layers"
    if wind and preset.tuned is not False:
        day.layers, day.wind_how = [(0.0, *wind)], CHOICE if chosen else INTERPRETED
        day.wind_read = f"{name!r}; its layers, tuned for MSFS, are not used ({day.wind_read})"
    elif preset.tuned and layers:
        m, kt, deg = layers[0]
        day.layers, day.wind_how = [(0.0, float(round(TUNED_WIND_SHARE * kt)), deg)], ESTIMATED
        day.wind_read += "; tuned for MSFS: the lowest layer less 40 %"
    elif layers:
        day.layers, day.wind_how = layers, READ


def _the_thermals(day, sheet, core, name, chosen):
    if core:
        wanted = sum(core) / 2.0 / KT_PER_WSTAR
        day.core, day.core_read = core, repr(name)
        day.wstar = round(min(WSTAR[1], max(WSTAR[0], wanted)), 1)
        day.wstar_how = CHOICE if chosen else INTERPRETED
        if not WSTAR[0] <= wanted <= WSTAR[1]:
            day.notes.append(f"The thermals asked for, {cores(core)}, are {'weaker' if wanted < WSTAR[0] else 'stronger'} than XP-Gliding "
                             f"makes them: here some {day.wstar * KT_PER_WSTAR:.0f} kt.")
    elif sheet.get("SoaringThermals", "").lower() == "false":
        day.wstar, day.wstar_how, day.core_read = 0.0, INTERPRETED, "the sheet marks no thermals, and the weather names none"


def _the_base(day, preset):
    usable = sorted((m, cover) for m, cover in preset.clouds if BASES_M[0] <= m <= BASES_M[1])
    clouds = [layer for layer in usable if layer[1] > 0.0]
    over = "above the mean ground" if preset.over_mean else "above sea level"
    if clouds:
        day.base_m, day.base_how, day.base_over_mean = clouds[0][0], READ, preset.over_mean
        day.base_read = f"{clouds[0][0]:.0f} m {over}, cover {clouds[0][1]:.0%}"
        others = sum(1 for m, cover in preset.clouds if cover > 0.0) - 1
        if others:
            day.base_read += "; the lowest layer over 300 m"
            day.notes.append(f"The package's weather has {others} more cloud layer{'s' if others > 1 else ''}, not made here.")
    elif preset.clouds:  # it says that the sky is clear, or has only clouds that are not made here
        day.blue = True
        beyond = sorted(layer for layer in preset.clouds if layer[1] > 0.0)
        there = "no clouds"
        if beyond:
            day.blue_how = INTERPRETED
            there = "clouds only at " + " and ".join(f"{m:.0f} m (cover {cover:.0%})" for m, cover in beyond) + f" {over}"
            day.notes.append(f"The package's weather has {there}. XP-Gliding makes them from {BASES_M[0]:.0f} to {BASES_M[1]:.0f} m: this day has no cumulus.")
        day.base_read = there
        if usable:
            day.base_m, day.base_how, day.base_over_mean = usable[0][0], ESTIMATED, preset.over_mean
            day.base_read += f"; an empty layer at {usable[0][0]:.0f} m {over}"
    else:
        day.base_read = "no cloud layers"
        day.notes.append(f"The package's weather says nothing of clouds: cumulus are taken, {DEFAULT_BASE_M:.0f} m above the mean ground.")


def cores(core):
    return f"{core[0]:.0f} kt" if core[0] == core[1] else f"{core[0]:.0f}–{core[1]:.0f} kt"


def for_x_plane(day, mean_m):
    """The wind as a `flight.json` has it, rounded too: [(ft MSL, kt, from)] upward, 13 at most with one on top."""
    if len(day.layers) == 1:
        rows = [(0.0, *day.layers[0][1:])]
    else:
        up = {}
        for m, kt, deg in day.layers:
            up[float(max(-1400, round((m + (mean_m if day.over_mean else 0.0)) * FT_PER_M)))] = (kt, deg)
        rows = [(ft, *up[ft]) for ft in sorted(up) if ft < TOP_FT - 1000.0] or [(0.0, *day.layers[0][1:])]
    if len(rows) >= MOST_LAYERS:  # the lowest, the highest, and as many as may be between
        last = MOST_LAYERS - 2
        rows = [rows[round(i * (len(rows) - 1) / last)] for i in range(last + 1)]
    rows = [(ft, min(200.0, round(kt, 1)), round(deg, 1)) for ft, kt, deg in rows]
    return rows + [(TOP_FT, *rows[-1][1:])]
