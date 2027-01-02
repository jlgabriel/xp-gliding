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
| `briefing` | `about`, `goal`, `tips` (six at most), `lift` (*Thermals*), `level`, `minutes`. Optional: `question`, what the flight asks of the pilot, in the white box of the card; `hint`, the line under it; and `oxygen`, true for a flight so high that the pilot is told to turn it on, in the small window, before it begins; an aerotow without a task does not tell it, so write it in `tips` |
| `glider` | `name`; `path`, its `.acf` file from X-Plane's folder, under `Aircraft/`; `payload_kg`, the weight on each seat. Optional: `water_kg`, the water ballast, none if not given, and `from`, where a pilot who does not have it can get it |
| `start` | `kind`: `aerotow` or `air`, see below |
| `time` | `month`, `day`, `local_hour` (14.5 is 14:30) |
| `weather` | `ground_msl_m`, `visibility_km`, and `wind`: 1 to 13 layers from the lowest up, each with `altitude_msl_ft`, `speed_kt` and `from_true_deg` |
| `sky` | The plugin's own settings that make the day, by their names in `config.json`: `wstar_ms` (thermal strength), `zi_m` (how high they go), `seed`, `streets_enabled`, `wave_ms` and others. One not given has the plugin's default, never the pilot's |
| `task` | Optional: `file`, a `.cup` file in the same folder, whose first task is used, or a PLN soaring task (`.pln`), with its height limits. Optional in it: `height_when_left`, with `point` (1 is the first turn point) and `within_m`: the height at which the pilot leaves that point is told at the end |

An `aerotow` start needs `airport_id`, `runway`, the place and height of the field (`latitude`, `longitude`, `elevation_msl_m`), the `tug` (`name` and `path`), `tow_route` (`straight`, `left_circuit`, `right_circuit`, `out_left` or `out_right`) and `release_above_field_m`. An `air` start needs `latitude`, `longitude`, `altitude_msl_m`, `heading_true_deg`, `indicated_airspeed_kmh`, `pitch_deg`, `sink_ms` and `trim`: the last three hold the glider in steady flight until the pilot takes over.

The glider and the tug have to be installed. One that is not in the folder of its `path` is looked for by the name of its `.acf` file in the other folders under `Aircraft/`, ten levels down at most: Laminar's own first, then the one in the fewest folders. The window looks again each time it is opened. If it is in none, the card says so and the flight you are in goes on.

## Pictures

All of them are optional. Without `cover.jpg` the first page shows the name on a plain background. Without `map.jpg` and `map.json` a task is still drawn on the card, with its zones and distances, on a plain background.

`map.json` gives the map's edges in degrees: `west`, `east`, `south` and `north`. The plugin places the task on the picture from them. The picture has to be in the proportions of the ground it shows, with north up. It may have `names`, places to write on the map (`lat`, `lon`, `text`), and a `profile`, the ground along the flight. A `map.json` with a mistake is left out, and the task is drawn on a plain background.

## From a Sim Soaring Club task

The Sim Soaring Club's tasks come as a package, a `.zip` or `.dphx` file with the task (`.pln`), its sheet (`.dph`) and its weather for MSFS (`.wpr`). The plugin makes an adventure of one by itself:

1. Download the package, and leave it in your Downloads folder or put it in `Output/xp-gliding/import/`. Don't unzip it.
2. In the Soaring Adventures window, open *Import* and click the package. It takes some 5 to 10 seconds to read.
3. Look at the card. Beside each thing it says where it comes from: *Read* in the package, *Interpreted* from it, *Estimated*, a *Default* of the plugin's or your own *Pilot choice*. *Weather details* shows what the package says and what is flown.
4. *Import & Fly* ends the flight you are in and loads this one. *Save for later* only keeps it.

It stays in *My Adventures*, and the package is not needed again. The package itself is never changed or moved.

You can choose the glider, the ASK 21 or the ASG29 B21 NG if you have both, and correct the field's clock from UTC if the one estimated is wrong; the card says where it was taken from if it was not the field itself. Where the package leaves something open, the card asks: which weather, if the one it names is not there or has nothing to read; which to follow, if its sheet and its weather say different things. With no weather it can be flown on a standard day of the plugin's, and the card says so; so it is with the club's Dynamic Weather (`.DWPR`), which the plugin does not read. If you then choose another task or weather, what you answered about the one before is asked again.

What is not taken as it is:

- **The wind.** Most of these presets are tuned for MSFS and are no real atmosphere: 25 kt at the ground and 1 kt at 1900 m where the name says *N15*. They are told by their 60 °C at sea level. The wind flown is then the one in the name, the same at every height, or 0.6 of the lowest layer if the name has none. A weather that is a real one keeps its layers.
- **The thermals.** *T8-12* is taken as cores of 8 to 12 kt. The variometer shows less, as the glider circles beside the core and sinks through the air.
- **The clouds.** The base of the lowest layer, half an hour after the start. A package that counts it above the ground is taken above the mean ground along the task. A weather that says the sky is clear makes a day with thermals and no cumulus. So does one with clouds only under 300 m or over 5000 m, which the plugin does not make, and the card says where they were. A weather that says nothing of clouds has cumulus 1500 m above the mean ground, and the card says so.
- **The airfield.** By its place, when X-Plane knows it by another code. If X-Plane has none there, the card says which is the nearest and offers to begin in the air instead: 5 km before the start line and pointing at it, as high over the ground as the tug would have taken you, but not over the height the line allows. If the ground is too high for that the flight begins higher, and the card says that you have to come down before the line. If the line asks for more height than a glide leaves you with, it says to climb on the way. As in any start in the air, the flight waits in a pause until you take over.
- **The start line.** If the most height it allows is under the ground in the middle, the card says where along the line there is room to cross it; if only at its sides, as across a gorge, how much of it is open. If it is under the ground from end to end, in X-Plane's scenery, no start would count: the card says so and asks whether to fly it all the same.
- **The runway.** The one the package asks for, and the card says how much tailwind it has, from 2 kt on. If it asks for none, the one most into the wind at the airfield's height.
- **The ground.** From X-Plane's Global Scenery. Where part of it is not installed the card says so, and it asks before a launch from an airfield without it, as there may be only water round the runway. With none of it along the task, as with scenery of another kind alone, it asks too, and takes all the ground to be at the airfield's height for the clouds and the wind.
- **The rules of a task with assigned areas or a minimum time** are not flown. The card says so, and it can be flown as practice.

Beside `flight.json` the folder has `import.json`, a record of what was read and decided. The flight does not use it.

`tools/ssc_to_adventure.py`, in the repository, does the same from outside X-Plane and adds what the plugin does not make: the map and the profile drawn from the terrain, the package's cover, the height to leave the last point with, and a sky chosen for the whole way round. It needs Python with numpy and Pillow:

```
python tools/ssc_to_adventure.py "package.zip" --xplane "D:/X-Plane 12"
```

`--again` makes an adventure anew over the one already there, which stays as it was if anything goes wrong.

These tasks belong to their authors. Ask them before you give one out as an adventure.

## The plugin's own maps

The plugin's own maps are made by `tools/make_adventure_pictures.py`, in the repository, from the terrain of X-Plane's scenery.
