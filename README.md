# XP-Gliding

A soaring plugin for X-Plane 12: thermals you can find by reading the clouds and climb in by hand, and mountain wave in the lee of ridges.

It is an independent take on thermals, offered as another option for soaring in X-Plane 12. The weather, the wind, the ridge lift and the flight model stay X-Plane's, and the plugin brings thermals tied to clouds of their own.

![A Laminar ASK 21 seen from below, circling under the cumulus that marks its thermal, with more cumulus over the hills of Santiago, Chile. The soaring HUD on the left reads +1.4 m/s](docs/images/circling-under-its-cloud.jpg)

> **Version 3.0.** Its limits are stated in the guide. Download it from the [releases page](https://github.com/jlgabriel/xp-gliding/releases) and follow the [pilot guide](docs/pilot-guide.md) to install it: it needs X-Plane 12 and [XPPython3](https://xppython3.readthedocs.io/), and recent versions of both for the Soaring Adventures and the two computers.

## What it does today

- **Thermals** with a life cycle: they grow, peak and fade, and never vanish abruptly. In calm air, the same seed, date, place and time give the same sky.
- **A daily cycle.** The thermals follow the sun: weak and low in the morning, strongest in the early afternoon, gone around sunset. The early morning is blue, and the first cumulus come late in the morning, low, under a base that rises through the day.
- **Cumulus** drawn by the plugin over the thermals that carry one. Each forms with its thermal, thins as it weakens and lingers a few minutes after it dies, so a cloud means something and an old one can deceive. Clouds keep to a level for the area, and stand higher where the ground under them and along their drift would reach them.
- **Streets in wind.** With a firm, steady wind the thermals line up along it under rows of cumulus, with sink between the rows, so you can fly long stretches straight, without circling. In light wind there are none.
- **Slopes in the sun.** In the hills on a blue day, part of the thermals come from the slopes that face the sun: the east ones in the morning, the west ones in the afternoon. Off by default.
- **Good and bad areas.** Over tens of kilometres the thermals are more numerous and stronger in some areas, under more and bigger clouds, and fewer and weaker in others, so choosing where to fly by the look of the sky pays. Each date has its own map. Off by default, for an easier start.
- **Less lift under X-Plane's clouds,** by how much of the sky its layers cover and how thick they are, and none in rain.
- **Lift that ends with its cloud,** over any ground, rather than following the ground under the glider. No thermal is born over water.
- **Lift with no per-aircraft calibration.** It is applied as the energy rising air would give the glider, and measured within 0.01 m/s of the intended climb at different speeds, banks and frame rates. The reference glider is the Laminar ASK 21. Other gliders get the lift, but no netto and no speed to fly, except the ASG29 B21 for X-Plane 12 and its NG, whose polars are measured too. A motor glider gets it once treated as a glider from the menu.
- **Thermals and clouds that follow the wind.** The wind is X-Plane's, real or set by hand: the plugin reads it and has no wind of its own.
- **A soaring HUD:** total energy, netto, average climb, the speed to fly for your MacCready setting, height up to the clouds, the wind and a centring aid.
- **A Flight Computer,** in place of the HUD if you prefer: a window with a topographic map of the track flown coloured by height, the HUD's readings larger, and tasks to fly from SeeYou CUP files or PLN soaring tasks such as the Sim Soaring Club's (from the SSC Task Generator and other MSFS task tools, height limits included), with the point you are flying to, its bearing and distance. Or the Glide Computer, the same window with the functions of Condor 3's flight computer: its three screens, its map colours, its final glide and control from keys. Both go into the headset in VR, and need X-Plane 12.4.4 and XPPython3 4.8.0 or later. Their window can make X-Plane stutter a little, so the computer we recommend is [XP-Soar](https://github.com/jlgabriel/xp-soar), a free instrument for the cockpit of the ASK 21, installed apart ([why, and how they work together](docs/pilot-guide.md#which-computer-to-fly-with)).
- **A menu** in *Plugins → XP-Gliding* to choose the day, by name (easy, typical, demanding, weak and low, or blue, with no clouds to read) or one setting at a time, saved between sessions. The cloud base can come from X-Plane's weather instead.
- **X-Plane's sky:** X-Plane draws the clouds, and the plugin reads the weather set in X-Plane and lays its thermals out in it, under X-Plane's own cumulus and between them, at low, medium or high difficulty. A view from above shows X-Plane's clouds and, with the training markers, the thermals under them.
- **Soaring Adventures:** nine prepared flights, in thermals and in mountain wave, from Santiago, Bishop and Bariloche to Namibia, France and New Zealand. Each has a card with its map and tips, and one click loads the glider, the place, the hour, the wind and the sky. For your next flight, [import a Sim Soaring Club package](docs/pilot-guide.md#more-flights): the same window makes a flight of its task, with its wind, clouds and thermals adapted for X-Plane. To fly them, X-Plane 12.4 and XPPython3 4.8.0 or later; for the maps and the import, X-Plane 12.4.4. [In the pilot guide](docs/pilot-guide.md#soaring-adventures).
- **A hotspot flight:** a file of hotspots from [thermal.kk7.ch](https://thermal.kk7.ch/) in place of the plugin's own sky, so the thermals are where pilots find them at that site, and nowhere else.
- **Put me near a cloud:** from the menu, the glider starts flying towards a cloud, with no tow.
- **Mountain wave:** smooth lift in bands in the lee of a ridge, flown straight, at the strength chosen in the menu, with oxygen for the pilot at its heights. Out of the box over the Sierra Nevada at Bishop; to turn on in the menu, the air from X-Plane's weather, the bands from the ground itself wherever you fly, and a lenticular cloud standing over each band near you. A [tutorial](docs/wave-tutorial.md) takes you through a first wave flight.
- **Optional training markers** showing where the thermals are, and the wave's bands.

![The Soaring Adventures window in X-Plane, under the title What do you want to fly today?: nine cards in three rows, each with a picture, its name, its place, its kind of lift, its task or air start and how long it takes, from Santiago: First Triangle to Omarama: The Next Band. At the top right, Featured, My Adventures and Import](docs/images/soaring-adventures.jpg)

![The Flight Computer's window in the top left corner of X-Plane, its map showing the circles just flown, while the ASK 21 climbs at +1.5 m/s in a banked turn over Santiago, Chile, with cumulus over the foothills beyond, on the first leg of a task](docs/images/flight-computer.jpg)

## Where it is going

Next, a sky tuned further by flying it: how much sink belongs between clouds, where a climb ends under its cloud, the clouds' width on deep and shallow days, X-Plane's sky made ready to fly, and a better HUD. Later, and not promised: the slopes in the sun on days with cumulus too, measured polars so other gliders get netto, and the same sky for two pilots at the same place and time. Tools around soaring beyond the Flight Computer, such as a link to XCSoar, task scoring or other gliders in the sky, are outside this project. What changed in each version is in the [changelog](CHANGELOG.md).

## Documentation

- **[Documentation](docs/README.md):** start here, including [measurements of X-Plane's native soaring](docs/findings/native-soaring.md).
- **[Pilot guide](docs/pilot-guide.md):** installing, a first flight, reading the sky, and the known limits.
- **[Flying mountain wave](docs/wave-tutorial.md):** a first wave flight, step by step: setting up the day, reading the lenticulars, finding the band and staying in it.
- **[How it works](docs/how-it-works.md):** the thermal model, the day, the clouds, the wind and how the lift is applied.

## What it is not

It is not a simulation of the atmosphere. The thermals start from a published model ([Allen, 2006](https://ntrs.nasa.gov/citations/20060004052)) and are tuned by flying, with each departure from the paper [documented](docs/how-it-works.md#the-shape-of-a-thermal). It is not a soaring simulator either: tasks are shown and followed but not scored, and there is no traffic. A glider still flies as well as its own flight model allows.

## Principles

1. **The sky must be readable.** What you see tells you where the lift is.
2. **Native first, apart from the thermals.** The thermals are this project's own proposal. Beyond them, what X-Plane does well is left alone, and that is decided with measurements.
3. **The flight decides.** Papers give the first numbers, and a number stays only if it flies well by hand.

## How it is built

- **Atmospheric engine:** pure Python, deterministic, independent of X-Plane, tested and plotted outside the simulator.
- **X-Plane adapter:** an [XPPython3](https://xppython3.readthedocs.io/) plugin that applies the lift as forces and draws the clouds, markers and HUD.

## Dedication

To the Vitacura aerodrome (SCLC), in Santiago, Chile, and its glider pilots.

## Acknowledgements

Inspired by Alex Ferrer's [xplane_thermals](https://github.com/alexferrer/xplane_thermals), which proved that thermal soaring in X-Plane 12 through a plugin is possible.

The Flight Computer's map is drawn with [Leaflet](https://leafletjs.com/) (BSD-2-Clause, included with its licence in `xp_gliding/web/vendor/leaflet/`). Its tiles are not part of the plugin: by default they come from [OpenTopoMap](https://opentopomap.org/) (map style CC-BY-SA), drawn from [OpenStreetMap](https://www.openstreetmap.org/copyright) data (© OpenStreetMap contributors, ODbL) and SRTM elevation data.

The Soaring Adventures window is set in [Barlow Semi Condensed](https://github.com/jpt/barlow), by Jeremy Tribby (SIL Open Font License 1.1, included with its licence in `xp_gliding/web/vendor/barlow/`).

## License

[GPL-3.0-or-later](LICENSE).
