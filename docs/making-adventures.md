# Making a Soaring Adventure

A Soaring Adventure is a folder with a file, `flight.json`, that says everything the flight depends on. The plugin comes with nine, in `xp_gliding/assets/adventures/`, which are good to copy from. Yours go in X-Plane's folder, in `Output/xp-gliding/adventures/`, one folder each:

```
Output/xp-gliding/adventures/
  my-first-task/
    flight.json     the flight: it is all that is needed
    task.cup        its task, if it has one: a .cup or a .pln file
    cover.jpg       the photo on the first page
    banner.jpg      the photo at the top of its card
    map.jpg         the picture of the map
    map.json        where the map is, and what the profile under it shows
```

The plugin makes the `adventures` folder when it starts, and an update of the plugin leaves it alone. A folder put there is seen the next time the window is opened: X-Plane does not have to be restarted, and neither does it after a change in a file.

A file with a mistake is shown on the first page with what is wrong and where, for example *briefing.tips is missing*, and it cannot be flown. The other adventures work as usual.

## `flight.json`

Every key is needed except those marked as optional. Copy one of the plugin's and change it.

| Part | Keys |
| --- | --- |
| (top) | `format`: 1. `id`, `revision`, `author`, `name`, `place` |
| `briefing` | `about`, `goal`, `tips` (six at most), `lift` (*Thermals*), `level`, `minutes`. Optional: `question`, what the flight asks of the pilot, in the white box of the card, and `hint`, the line under it |
| `glider` | `name`; `path`, its `.acf` file from X-Plane's folder, under `Aircraft/`; `payload_kg`, the weight on each seat. Optional: `water_kg`, the water ballast, none if not given |
| `start` | `kind`: `aerotow` or `air`, see below |
| `time` | `month`, `day`, `local_hour` (14.5 is 14:30) |
| `weather` | `ground_msl_m`, `visibility_km`, and `wind`: 1 to 13 layers from the lowest up, each with `altitude_msl_ft`, `speed_kt` and `from_true_deg` |
| `sky` | The plugin's own settings that make the day, by their names in `config.json`: `wstar_ms` (thermal strength), `zi_m` (how high they go), `seed`, `streets_enabled`, `wave_ms` and others. One not given has the plugin's default, never the pilot's |
| `task` | Optional: `file`, a `.cup` file in the same folder, whose first task is used, or a PLN soaring task (`.pln`), with its height limits. Optional in it: `height_when_left`, with `point` (1 is the first turn point) and `within_m`: the height at which the pilot leaves that point is told at the end |

An `aerotow` start needs `airport_id`, `runway`, the place and height of the field (`latitude`, `longitude`, `elevation_msl_m`), the `tug` (`name` and `path`), `tow_route` (`straight`, `left_circuit`, `right_circuit`, `out_left` or `out_right`) and `release_above_field_m`. An `air` start needs `latitude`, `longitude`, `altitude_msl_m`, `heading_true_deg`, `indicated_airspeed_kmh`, `pitch_deg`, `sink_ms` and `trim`: the last three hold the glider in steady flight until the pilot takes over.

The glider and the tug have to be installed. If one is not, the card says so and the flight you are in goes on.

## Pictures

All of them are optional. Without `cover.jpg` the first page shows the name on a plain background. Without `map.jpg` and `map.json` a task is still drawn on the card, with its zones and distances, on a plain background.

`map.json` gives the map's edges in degrees: `west`, `east`, `south` and `north`. The plugin places the task on the picture from them. The picture has to be in the proportions of the ground it shows, with north up. It may have `names`, places to write on the map (`lat`, `lon`, `text`), and a `profile`, the ground along the flight. A `map.json` with a mistake is left out, and the task is drawn on a plain background.

## From a Sim Soaring Club task

The Sim Soaring Club's tasks come as a package, a `.zip` or `.dphx` file with the task (`.pln`), its sheet and its weather for MSFS. `tools/ssc_to_adventure.py`, in the repository, makes an adventure of one, in your own folder. It needs Python with numpy and Pillow, and X-Plane's scenery of the place:

```
python tools/ssc_to_adventure.py "package.zip" --xplane "D:/X-Plane 12" --utc-offset 2
```

It takes the task, the airfield, the date and the hour as they are. The weather it reads for what it means: those presets are tuned for MSFS, with 25 kt at the ground and 1 kt at 1900 m where the name says *N15*, so the wind is the one in the name, the same at every height, and *T8-12* is taken as thermals of 8 to 12 kt. It chooses the tow, the seed of the sky, a glider (`--glider`), the words of the card and the map. Read the card before you fly, and change in `flight.json` what you like. An airfield that X-Plane does not have is told, and nothing is made. `--again` makes an adventure anew over the one already there, which stays as it was if anything goes wrong.

These tasks belong to their authors. Ask them before you give one out as an adventure.

## The plugin's own maps

The plugin's own maps are made by `tools/make_adventure_pictures.py`, in the repository, from the terrain of X-Plane's scenery.
