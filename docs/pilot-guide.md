# Pilot guide

How to install XP-Gliding, make a first flight and read its sky, or fly under X-Plane's own clouds. This guide is for version 3.0. Its known limits are listed at the end. For a first flight in mountain wave, see the [wave tutorial](wave-tutorial.md).

![A Laminar ASK 21 banked in a climbing turn over Santiago, Chile, with cumulus over the foothills of the Andes beyond. The HUD on the left reads +1.5 m/s](images/climbing-among-cumulus.jpg)

## What you need

- **X-Plane 12.** The plugin has been flown in versions 12.4.3 and 12.4.4 under Vulkan, on Windows 11, and a pilot reports it working on Linux. Other versions and macOS have not been tried.
- **[XPPython3](https://xppython3.readthedocs.io/),** the plugin that runs Python plugins in X-Plane. Install it as its page explains, and start X-Plane once, so that it creates the folder `Resources/plugins/PythonPlugins/`. Versions 4.7.1 and 4.8.0 have been tried. With 4.8.0 or later on X-Plane 12.4.4, the HUD draws with X-Plane's newer Panel Graphics and costs much less, and the Flight Computer is there. With an earlier version the HUD draws as before and the Flight Computer is greyed out in the menu. Nothing else is needed.
- **A glider.** The reference is the Laminar ASK 21 that comes with X-Plane. The ASG29 B21 in its X-Plane 12 conversion (on x-plane.org, plain or NG) has a measured polar too, so its HUD shows netto. The HpH 304S Shark has been tried by script: it gets the lift and its HUD shows no netto. A motor glider gets in through the menu (see [The menu](#the-menu)).

## Installing

1. Download `xp-gliding-3.0.zip` from the [releases page](https://github.com/jlgabriel/xp-gliding/releases) and unzip it.
2. Close X-Plane.
3. From the unzipped folder, copy `PI_xp_gliding.py`, the whole `xp_gliding` folder and the `xp-gliding-cloud-styles` folder into `X-Plane 12/Resources/plugins/PythonPlugins/`. They must sit side by side there. The last one is for cloud styles of your own, and the plugin makes it if it is missing. `README.txt` and `LICENSE` do not need to be copied.
4. Start X-Plane. *Plugins → XP-Gliding* appears in the menu.

The plugin comes ready to fly: no file to edit, and nothing to set in X-Plane's thermal settings. It holds X-Plane's own thermal rate at 0 while it is active and puts it back afterwards.

**Updating:** delete the old `xp_gliding` folder first, then copy the new one, so that no old file is left behind. Your settings are kept, and so are your cloud styles in the `xp-gliding-cloud-styles` folder beside it: leave that one as it is, or copy the new one over it.

**Removing:** delete `PI_xp_gliding.py` and the `xp_gliding` folder. Your cloud styles are in `xp-gliding-cloud-styles`, beside them, and your settings in `X-Plane 12/Output/xp-gliding/config.json`; both can be deleted too.

**If the settings file has a mistake in it,** after editing it by hand for instance, XP-Gliding starts with its defaults and keeps your file beside it, as `config.json.bad`.

## A first flight

1. **Set the weather.** Fly by day, best from late morning to mid-afternoon: the thermals follow the day (see *Daily cycle* in [The menu](#the-menu)), weak and low in the morning, strongest around 1 pm solar time, gone soon after the sun drops under 10°. Leave out X-Plane's own cumulus clouds: in a normal flight the plugin draws its own over its thermals, and X-Plane's clouds mark none of them, so flying towards one finds nothing. To fly under X-Plane's clouds instead, see [X-Plane's sky](#x-planes-sky). Wind is fine, steady or not, and a firm one lines the thermals up in [streets](#flying-a-street).
2. **Choose the glider.** The Laminar ASK 21. The plugin acts only on gliders, and does nothing on the rest. A motor glider counts once you choose *Treat this aircraft as a glider* in the menu (see [The menu](#the-menu)).
3. **Turn on the markers for the first climb.** *Plugins → XP-Gliding → Training markers* puts a ring at your height over each nearby thermal, and a thin column up to its cloud. It helps while learning how a climb feels. Turn them off later and fly by the clouds.
4. **Get airborne,** by tow, winch or an air start, and fly towards a cloud. Or choose *Plugins → XP-Gliding → Put me near a cloud*: the glider is set flying 1.5 km from a cloud, heading for it, a little over halfway from the ground to the cloud's base.
5. **Check that the airbrakes are closed.** The ASK 21 can start with them open, which feels like a heavy glider and reads as strong sink.
6. **Circle where the lift is.** When the vario goes up, turn. A bank of 28–35° at 90–95 km/h has worked in the ASK 21, flown by hand in X-Plane 12.4.3. Steeper turns cost a lot of climb in this glider.
7. **Listen, if you like.** The AUDIO switch on the ASK 21's panel turns on X-Plane's own audio vario, which hears the plugin's thermals. In a glider with no such switch, choose *Plugins → XP-Gliding → Instruments → X-Plane's audio vario*.

![Training markers around an ASK 21 circling over Santiago, Chile: on the right a yellow column, for a thermal of 2 to 3 m/s at its core, with its ring at the glider's height seen edge on, and a red one behind it for 4 m/s or more; in the middle a thinner yellow one farther off](images/training-markers.jpg)

In calm air the sky is the same every time for the same place, date, time and seed, so a good thermal can be found again. With wind the sky drifts from where it stood when the flight began, so the same thermal turns up over different ground.

## Reading the sky

This is the sky of a normal flight, with the plugin's own clouds. Under X-Plane's clouds, see [X-Plane's sky](#x-planes-sky).

![The view ahead from a glider over Santiago, Chile: a few separate cumulus, each over a thermal, with blue sky between them and more cumulus in the distance. The HUD is on the left](images/clouds-ahead.jpg)

- **A cloud means a thermal.** Each of the plugin's clouds sits over a thermal. A few thermals have no cloud, and they are weaker.
- **Clouds are born with their thermal and outlive it.** A thermal lives between 5 and 30 minutes, growing and then fading, and never vanishes at once. A full cloud has a thermal at its best. A cloud that thins has a thermal that is weakening, and it stays a few minutes after its thermal has died, fading. A thin cloud may have nothing left under it.
- **A bigger cloud usually means a stronger thermal.** This holds on average when the two are compared offline, and in the three thermals flown by hand to check it, which is too few to rely on.
- **Some areas are better than others,** with *Good and bad areas* ticked (off by default). Over tens of kilometres the air varies: where it is good there are more thermals, stronger, under more and bigger clouds; where it is poor there are few, weaker, under few small clouds, though never with none at all. Choosing where to fly by the look of the sky pays. Each date has its own map, and with wind the areas drift with it.
- **Everything moves with the wind.** Thermals and clouds drift with X-Plane's wind, as the glider does, so a circle needs no correction for it, even while the ground passes underneath. In strong wind a thermal can carry you towards high ground.
- **In a firm wind the clouds stand in rows.** From about 8 kt the thermals begin to line up along the wind, and by 18 kt they stand in streets, with sink between them. See [Flying a street](#flying-a-street).
- **A climb ends near its cloud.** The lift fades towards the cloud's base, and usually stops some way under it.
- **Clouds keep to a level for the area,** and stand higher where the ground under them, or along their drift, would reach them.
- **A deeper day spaces the thermals out.** With the cloud base from X-Plane's weather, a high base gives wider thermals and clouds farther apart, and a low base narrower thermals and clouds closer together. The sink between them stays the same.
- **X-Plane's own clouds take the sun away.** Under a layer set in X-Plane's weather the thermals weaken, more the more it covers and the thicker it is: about half as strong under a closed overcast, a little weaker under scattered cloud, hardly at all under thin cirrus. In rain there are none. Fewer of our cumulus form there, and smaller, by as much, and none in rain. The change comes over a few minutes, as the weather changes from place to place. A clear sky changes nothing.
- **No thermal starts over water.** One born over land can drift out over the sea.
- **X-Plane's ridge lift stays on,** and adds to the thermals where the wind meets a slope.

### Flying a street

In a firm wind the thermals line up along it, and their clouds stand in rows: cloud streets. Between the rows the air sinks. Under a row the lifts come one after another, so you can fly a long way straight ahead, taking height from each as you pass instead of stopping to circle.

![From the seat of an ASK 21 between two streets, over the plain at Hobbs, New Mexico: a row of cumulus crosses the whole view, large and near on the left, smaller and farther to the right, with blue sky above and under it. The HUD on the left reads NET -0.3, the sink between the streets, and STF 128 with two arrows pointing down, to fly faster](images/street-cockpit.jpg)

**When there are streets.** They need wind: none under 8 kt, loose ones around 13, full ones from 18 kt, taking the average from 300 m above the ground up to the clouds' base. Its direction must hold with height: where it turns more than 20 degrees from that average they weaken, and at 45 there are none. With X-Plane's manual weather, set one wind layer of 15 to 20 kt. Fly in the early afternoon. The rows run along the wind, on average 2.8 times as far apart as the thermals are deep: 5.6 km on a 2000 m day.

![Two maps of the air's vertical speed 1000 m above the plain at Hobbs, 24 km across, north up. Calm: thermals scattered everywhere over air that sinks a little. With 20 kt from the west: most of the same thermals stand in four bands of rising air that run from west to east, with blue bands of sinking air between them, and two of the bands have a gap](images/street-map.jpg)

The same sky without wind and with 20 kt from the west, worked out by the plugin's own engine. Warm colours rise, blue ones sink, and each dark dot is a thermal with a cumulus. The wind gathers the thermals into rows and puts the sink between them.

![The view from above over the same plain, north up, with 20 kt of wind from the west: two rows of cumulus run from left to right across the picture, the glider's mark between them, and a gap in the lower row on the right](images/street-above.jpg)

**How to fly one,** if you never have:

1. **Find the row.** From below it is a line of clouds along the wind, with wide blue lanes to either side. Look across the wind for it; looking along it the clouds hide one another. *Look at the clouds from above* shows it at once while you learn.
2. **Climb first.** Circle under one of its clouds until the climb weakens, near the base. Stay out of the cloud. Starting high gives you the whole layer to work with, and time to choose.
3. **Turn along the row and fly from cloud to cloud,** upwind or downwind. The row runs through the air the same both ways; over the ground downwind is much faster. The lift is under the clouds, not on a ruled line, so steer a little left or right for the next good one.
4. **Play with the speed.** In the lift, ease back and slow down; as it ends, lower the nose and speed up through the weaker air. That is the [speed to fly](#speed-to-fly): follow the arrows beside `STF`. Do not stop for each lift. Circle only when a climb is clearly better than your `MC`, or when you are getting low.
5. **Look ahead for the end.** A row lasts about 40 km, then breaks for about 9 km before it goes on. When the clouds ahead thin out, take a good climb before you leave the last one.
6. **Cross straight and fast.** To change rows, turn square to the wind, point the nose at a good cloud of the next one and fly the speed `STF` asks for. The sink is strongest about midway. A slanting path keeps you in it for longer. On a 2000 m day a crossing costs an ASK 21 about 200 m and two and a half minutes, worked out from its polar at `MC` 1 in the plugin's own sky.

Flown by hand in the ASK 21 at Hobbs, with 20 kt from the west and a 2000 m day, about 7 km along a street without a circle cost 56 m of height, starting 1140 m above the ground. The lifts on the way read up to `NET` +2.4 m/s, and the air between streets about -0.3.

The rows are not ruled: they wander, some thermals stray from them, and a day has good and poor stretches. They drift with the air, as you do. When the wind changes, no thermal moves: the new rows form as new thermals are born, over about half an hour. To fly the same wind without streets, untick *Thermals → Streets in wind*. There are none in X-Plane's sky or in a hotspot flight.

### Slopes in the sun

On a blue day there is no cloud to show the way, and a pilot in the hills looks at the ground instead: which slope has had the sun square on it. *Sunny slopes*, off by default, gives that look a meaning. Part of the thermals then come from the slopes that face the sun.

![Two maps of the same hills east of Santiago, Chile, at 10:00 and at 18:00 on 22 December, coloured by how much direct sun each slope gets. In the morning, with the sun in the east, the red dots, thermals that started on a sunny slope, stand on the east faces; in the afternoon, with the sun in the west, on the west faces. Small white dots, the other thermals, are spread everywhere. Under each map, a section of the ground shows on which side of the ridges the dots are](images/sunny-slopes.jpg)

The colours show how much direct sun each slope gets, against flat ground. Each red dot is where a thermal of a sunny slope started, in one sky of the plugin worked out over X-Plane's ground, with 4 kt from the west: 37 of the 114 on the map at 10:00, and 52 of 125 at 18:00. At 14:00, with the sun almost overhead, there are none. The strip under each map is the ground along the dashed line, seen from the south. It helps if the morning map looks inside out: the eye expects light from the left, so with the sun on the right, ridges can look like valleys.

**Setting it up.** Tick *Thermals → Sunny slopes, blue days only* and choose *Day → Blue: no clouds to read*. Leave *Daily cycle* on and *Good and bad areas* off. Start over hills, in the late morning or in the afternoon: early in the morning the thermals are still too low to work over high ground, and with the sun high no slope has an advantage. A light wind, under 5 kt, is best to begin with, and *Depth of the thermal layer* at 3000 m leaves room over the hills.

**How to use them:**

1. **Choose the slope.** Of 10° or more, facing the sun: the east faces in the morning, the west ones in the afternoon.
2. **Look just downwind of it,** up to about 1 km. The thermal starts on the slope and drifts with the wind.
3. **Circle at once.** In calm air these thermals live 12 to 30 minutes, but in wind they live less, 5 to 7 minutes at 10 kt. After a pause the same slope sends up another, so it is worth coming back to.
4. **Keep some height over a slope that faces away from the wind.** X-Plane's own air sinks there: with 10 kt across a crest, up to 1.2 m/s some 500 m above the lee slope, and almost none more than 900 m above the ground, measured by script in X-Plane 12.4.4.

A slope is a good bet, not a promise: some have none for a while, and there are always thermals elsewhere. The sky as a whole has as much lift as without them. *Training markers* show whether you guessed right.

Flown once by hand, in the ASG29 B21 NG east of Santiago, Chile, at 11:00 on 22 December with 4 kt from the west and the training markers on: two climbs in thermals from east slopes.

## The HUD

A small panel on the left of the screen. The vario readings and the centring arrow use only what a real glider could sense, not the plugin's knowledge of where the thermals are.

![The soaring HUD in a straight glide: the total energy rate, −1.2, large in amber, NET 0.0 in green, AVG, THM --, TOP, MC 1.0, STF 126 in cyan with one arrow pointing down, to fly a little faster, WIND calm, the tape on the left and, at the bottom, the circle where the centring arrow shows while you turn](images/hud.png)

| Item | What it shows |
| --- | --- |
| Large amber number, and the tape | Total energy rate, m/s, or knots with aviation units (the tape then spans ±10 kt). Gusts that only change your airspeed are left out, so in turbulence it is steadier than X-Plane's own vario |
| `NET` | Netto: the air's own motion, from total energy and the glider's sink. Only the Laminar ASK 21 and the ASG29 B21 for X-Plane 12 have a measured polar, and any other glider shows `NET --` |
| `AVG` | The average climb over the last 30 s, m/s or knots |
| `THM` | The average climb since you began circling in this thermal, after 10 s of circling. A few straight seconds to move the circle stay in the same thermal. After 20 s straight it turns grey and keeps the last thermal's figure until the next |
| `TOP` | Height up to the nearest thermal's cloud, m, or feet to the nearest 10 with aviation units. It can jump when the nearest cloud changes. In X-Plane's sky, up to the thermals' top, at X-Plane's cumulus base |
| `MC` | The MacCready setting: the climb you expect in the next thermal, m/s, or knots with aviation units. Set it in *Instruments → MacCready*, or with keys bound to `xp_gliding/maccready/up` and `down` |
| `STF`, and its arrows | The speed to fly for that setting, in IAS, km/h or knots as *Instruments → Speed unit* says: [MacCready's speed](#speed-to-fly) between thermals, slower where the air rises and faster where it sinks. Cyan arrows beside it point down to fly faster and up to fly slower, two when you are more than 15 km/h (8 kt) off it, none within 5 km/h (3 kt). `STF --` while circling, and in gliders without a polar, as for `NET` |
| `WIND` | The wind at the glider, in knots with either units, with an arrow pointing where it goes, relative to the nose |
| Centring arrow | Which way the core lies, when the lift changes enough around the circle to tell. It is most useful 60–100 m off centre, and says little closer in |

### Speed to fly

Between thermals, how fast you fly decides how far and how fast you get. MacCready's answer: the stronger the next climb you expect, the faster you fly; faster still through sinking air, and slower through rising air, where the glider gains what it can. Following `STF` through lift and sink is *dolphin flying*: pull up and slow down in the lift, push and speed up in the sink. Along a line of good clouds you may go a long way without circling.

Set `MC` to the climb you expect from the next thermal: low when the day is weak or you are low and need to stay up (0 gives the speed of the best glide in still air), higher on a strong day with height to spare. The arrows follow the air you are in, smoothed over a couple of seconds so that a gust does not swing them. The speed comes from the glider's measured polar, the ASK 21's up to 170 km/h and the ASG29's up to 175 km/h (more with water in the wings, in proportion to the polar), so it never asks for more than that. In the ASG29, set the flaps for the speed you fly: its polar takes them as its checklist does. In the ASK 21, MC 1 asks about 127 km/h in still air and MC 3 about 145.

Both computers show the same `MC` and `STF`, with the same arrows: the Flight Computer in its FLIGHT view, the Glide Computer on its map. The Glide Computer also uses the setting for its final glide, `DDH` and `TTG`. One setting serves all of them. The ASG29's own computer, on its panel, has a MacCready knob and a speed to fly of its own: turning that knob does not change this setting, nor the other way round.

## Which computer to fly with

**[XP-Soar](https://github.com/jlgabriel/xp-soar) is the one we recommend,** above all in VR. It is a free soaring computer by the same author, installed apart: an instrument in the cockpit of the ASK 21, with a map, tasks, a thermal page, final glide, MacCready and speed to fly. It is drawn as part of the panel, and in our flights it has not made X-Plane stutter.

The two computers that come with XP-Gliding, the [Flight Computer](#the-flight-computer) and the [Glide Computer](#the-glide-computer), do their work well, but their window can make X-Plane stutter a little while it is open (see [Known limits](#known-limits)). They need nothing more installed, and they work in any glider.

- **With XP-Soar 0.10 or later,** load the task once, in XP-Gliding's window, and close the window: XP-Soar follows the task. With 0.9, load the task in XP-Soar itself.
- **In the Soaring Adventures** the ASK 21 is X-Plane's own, and XP-Soar's installer puts it in a copy of that glider, so an adventure in the ASK 21 begins without it. There, fly with the HUD, and open a computer when you want the map or the task.

## The Flight Computer

The other instrument, in place of the HUD: a window of its own that you can move and resize, with the same readings as the HUD, larger, and room for more to come. Choose it in *Plugins → XP-Gliding → Instruments*. It needs X-Plane 12.4.4 and XPPython3 4.8.0 or later, since its window is X-Plane's built-in browser; with anything earlier the menu greys it out and the HUD stays. In VR the window goes into the headset, and back to its place on the monitor when VR ends; the Glide Computer's does the same.

![The Flight Computer in X-Plane: its window in the top left corner, the map showing the circles just flown, while the ASK 21 climbs at +1.5 m/s in a banked turn over Santiago, with cumulus over the foothills beyond, on the first leg of a task](images/flight-computer.jpg)

A strip across the top always shows the total energy rate, with a bar whose half height is 5 m/s or 10 kt, the 30 s average and the altitude above sea level. With a task loaded, a row under it names the point you are flying to, with an arrow showing which way to turn to it, its bearing and its distance (see [TASK](#task)). Below, three tabs choose the view, MAP, FLIGHT or TASK; the one you leave it on is the one it opens with. Beside the tabs is the simulator's local time, which stands still while X-Plane is paused.

### MAP

A topographic map, north up, with the glider on it, turned to its heading, and the track you have flown, coloured by height: blue at the lowest of the flight, red at the highest. The legend under the zoom buttons gives the two heights; it widens by itself in steps of 100 m (300 m at least) as the flight goes higher or lower, and then the whole line takes its new colours. The map follows the glider: it moves at most once a second, in a small step, rather than gliding along all the time, which would cost X-Plane frames. Drag the map and it stops following; the round button at the top right brings it back. Under it, an arrow shows where the wind at the glider is blowing to, with its speed in knots. The + and − buttons, or the mouse wheel, zoom; the zoom you leave is kept. The scale at the bottom left is in km, or in nautical miles with *Units* set to aviation (feet below one mile).

![The MAP view in a climb, 100 m on the scale: the track spirals up in tight circles over a neighbourhood of Santiago, blue near 1500 m turning green higher up on a legend from 1500 to 1800 m, the glider at the top of the spiral, the way in from the right in light blue, the first turn point, Cerro Manquehue, 9.3 km away at 358°, and the wind button reads calm](images/flight-computer-map.png)

The track keeps one point a second for the last six hours. It is recorded while the Flight Computer is the chosen instrument, whether its window is open or not, and starts again when the glider jumps: a new flight, a move on X-Plane's map (one that changes only your height too), *Put me near a cloud*, a change of time.

The map's tiles come from the internet, from [OpenTopoMap](https://opentopomap.org/) by default: map data © OpenStreetMap contributors and SRTM, map style © OpenTopoMap (CC-BY-SA), as the text in the map's corner says. X-Plane's browser keeps the tiles it has shown on disk, so an area you have flown over shows again without a download. Only the tiles you look at are fetched, never an area in advance. Without a network the map is a dark background with a grid of latitude and longitude, and the glider and the track draw on it as usual; the line under the window then says the tiles are not loading.

With a task loaded, the map draws its legs in magenta, each point with its name and its observation zone: a cylinder, a sector or a line. The zone of the point you are flying to is drawn stronger, and a dashed yellow line joins the glider to its point. When you choose a task, the map shows it whole and stops following until you press the follow button.

Another tile server can be set in `Output/xp-gliding/config.json` with X-Plane closed: `map_tiles` is the tiles' address with `{z}`, `{x}` and `{y}` in it (and `{s}` for servers named a, b and c), and `map_attribution` the text the provider asks to be shown with them. Use a provider whose terms allow it.

### FLIGHT

The readings the strip does not show:

| Item | What it shows |
| --- | --- |
| `NETTO` | The air's own motion, as the HUD's `NET`; `--` for a glider without a measured polar |
| `THM` | The climb since you began circling in this thermal, grey once you have left it, as on the HUD |
| `AGL` | Height above the ground, m, or feet to the nearest 10 |
| `IAS`, `GS` | Indicated airspeed and ground speed, km/h, or knots |
| `STF` | The HUD's [speed to fly](#speed-to-fly), in cyan, with its arrows (down: faster, up: slower), and the `MC` setting beside its name; `--` while circling and in gliders without a polar |
| `TOP` | Height up to the nearest thermal's cloud, as on the HUD; `--` with *Thermals* off |
| `WIND` | Where the wind comes from and its speed in knots, with an arrow pointing where it goes, relative to the nose |

![The FLIGHT view in a straight glide: total energy −1.2 m/s, NETTO 0.0 in green, THM --, AGL 1226 m, IAS 121 km/h, STF 126 km/h in cyan for MC 1.0 with an arrow pointing down, to fly a little faster, GS 132 km/h, TOP −58 m and WIND calm](images/flight-computer-flight.png)

The numbers grow and shrink with the window, so a small window in a corner still reads well.

The readings are the HUD's own: the two instruments never disagree. Like the HUD, they use only what a glider could sense. *Instruments → Units* in the menu sets both.

### TASK

A task from a SeeYou CUP file, or from a PLN soaring task (an MSFS flight plan holding a task, such as the Sim Soaring Club's), to fly without leaving X-Plane. Put CUP or PLN files in `Output/xp-gliding/tasks/` in your X-Plane folder (the plugin makes the folder on its first start). While the folder holds no task file, the plugin puts an example in it when X-Plane starts: `santiago-short-triangle.cup`, a 29.5 km triangle from Tobalaba airfield in Santiago, Chile, round Cerro Manquehue and Cerro San Cristóbal, with the default zones. Start south of Tobalaba and cross its start line heading north. Once the folder has a file of yours, the example is not put back if you delete it. Open the TASK tab: it lists each file and the tasks in it, with their length; press one to load it. ↻ reads the folder again, so a file you add while flying shows at once. The task you load is kept and loaded again at the next start, from its beginning. If you edit the file in the meantime, the same task is found wherever it now is in the file; if it was changed or removed, nothing is loaded and you choose again.

A CUP file can hold waypoints only, with no task: turn point files for a site or a competition are often like that. Such a file is listed with "no tasks in this file". Make the task in SeeYou (or another program that writes CUP files with tasks) from those waypoints and save it, then put that file in the folder.

![Left, the TASK tab with the example task, Santiago short triangle, 29.5 km: the start at Tobalaba taken and dimmed, the first turn point, Cerro Manquehue, in yellow, 7 % done and 27.4 km left, the Prev, Next and Clear buttons, and the tasks folder with its one file, santiago-short-triangle.cup. Right, the same task on the map, 5 km on the scale: magenta legs from Tobalaba to Cerro Manquehue, Cerro San Cristóbal and back, the zone of Cerro Manquehue drawn stronger, and the glider on the first leg](images/flight-computer-task.png)

The TASK tab shows the task's points, each with the length of the leg to it; the point you are flying to is in yellow and those behind you are dimmed, and once started, the distance left and the share done. Each point is taken by itself as you fly:

- **the start** when you leave its zone, or cross its line going the way of the first leg; crossing it again before the first turn point starts the task again. In one of the [Soaring Adventures](making-adventures.md) begun behind the tug it counts only once you are off the tow, and both computers say *START after release* until then;
- **each turn point and the finish** when you enter their zones.

*Prev* and *Next* step back and forward by hand, for a point you want to skip or one taken by mistake; *Clear* unloads the task. Once the task is started, *Clear* and a click on another task ask first, and say which task you would lose; until you answer, and if the new one cannot be loaded, yours goes on. A point you step back to stays the one you fly to until you leave its zone and enter it again. A move on X-Plane's map, *Put me near a cloud* or a new flight does not take any point or cross any line, even when it puts you inside a zone: fly out and back in. A new flight, or another glider, keeps the task and begins it again, not yet started and without the last flight's times.

The zones are those the file gives (`ObsZone` lines). A point the file gives no zone gets the plugin's: a start line 2 km long across the first leg, and a 500 m cylinder at each turn point and at the finish. The task is shown and followed, not scored: start opening times, task times and assigned areas in the file are not used, and with several starts (`STARTS=`) only the task's own one is.

#### PLN soaring tasks

MSFS's soaring task tools save a task as a flight plan (`.pln`) in a common form, which they call "B21/NB21-compatible": the SSC Task Generator, WeSimGlide's Task Builder and B21 Task Planner among them. To fly the route alone, put the `.pln` in the tasks folder: your weather stays as it is. To fly a Sim Soaring Club task with its author's weather, keep its package whole and [import it as an adventure](#more-flights). Each PLN holds one task, listed under the file's name with the plan's title. The plugin reads it as those tools do:

- the plan begins at the departure airfield and ends at the destination; these are the task's takeoff and landing, not task points. The start is the first waypoint whose name begins with `*` and the finish the second; without them, the second waypoint and the one before last. Waypoints between the departure and the start, or between the finish and the destination, are left out;
- the name carries the rest, in feet above sea level and metres: `*Start+725|5000x5000` is a start at 725 ft elevation, at most 5000 ft, 5000 m across. `+` is the elevation, `|` the most height allowed in the zone, `/` the least, and `x` the zone's diameter, so the radius is half of it;
- the start is a line across the first leg, as long as its diameter (5 km by default), crossed going the way of the leg; each turn point a cylinder (1 km across by default); the finish the half of its cylinder beyond the point, on the far side from the point before it (4 km across by default), entered.

A zone with height limits counts only within them, as in MSFS's soaring tools: a start line crossed too high is no start, so come back and cross it lower; a turn point or the finish is taken once you are inside its zone and within its limits, so if you arrive over a turn point's maximum, descend inside it. The TASK tab shows each point's limits beside its name (`≤1520 m`, `≥460 m`, in your height units), and the row under the strip shows those of the point you are flying to, in red with TOO HIGH or TOO LOW while you are outside them; the Glide Computer's header shows them in red after the target's name. Assigned areas (`;AAT` in a name) are flown as cylinders to be entered, and a minimum task time is not used: the TASK tab says so under the task's name when it loads. The task's length is worked out on a sphere, so it can differ from the tools' figure, worked out on the WGS-84 ellipsoid, by up to 0.3 %.

Distances are in km, or nautical miles with *Units* set to aviation. Bearings and distances are worked out on a sphere, as soaring instruments show them, within about 0.5 % of the true distance.

Where you leave the window, and its size, are kept for the next session. Its close box closes the Flight Computer (choose it again in the menu to bring it back). It stays inside X-Plane's window: its pop-out button puts it back at once, because X-Plane 12.4.4 draws a popped-out browser window wrong (a corner of the page, enlarged). A click in the window leaves the keyboard with X-Plane, so your keys and their commands work as before.

## The Glide Computer

A second computer, in the same window: *Plugins → XP-Gliding → Instruments → Glide Computer*. It follows the functions of the flight computer in Condor 3, which many soaring pilots know: three screens with six readings each, the same map colours, a target you can look ahead to, and control from keys or joystick buttons. The map, the glider and the track are the plugin's own, as in the Flight Computer. It needs what the Flight Computer needs, X-Plane 12.4.4 and XPPython3 4.8.0.

The header shows the screen, `TO:` and the target, and the simulator's local time. The map fills the window under it, and the six readings sit below the map (beside it in a wide window).

| Screen | Readings |
| --- | --- |
| GLIDE | `Dis`, `DH`, `E` / `VMG`, `DDH`, `ReqE` |
| INFO | `tTime`, `tSpd`, `hAGL` / `TTG`, `GS`, `tDelta` |
| THERMAL | `Dis`, `DH`, `TAve` / `T4Ave`, `DDH`, `TGain` |

![Left, GLIDE with the target moved ahead to the second turn point: TO: 2 Cerro San Cristobal, Dis 19.8 km through the first turn point, DH 985 m, E 31, VMG 132 km/h, ReqE 20 and DDH +312 m; the thin black line runs from the glider north towards Cerro Manquehue, the way to fly, the heading tape's red mark sits in the middle at the top, the glide-slope bar's red mark below the middle on the right, height to spare, MC 1.0 and STF 126 with its arrow above the map's width, 9.4 km. Right, INFO on the same glide, the target back at 1 Cerro Manquehue, a summit out of reach from here at that setting, with the bar's mark above the middle: tTime 00:33, tSpd 132 km/h, hAGL 1197 m, TTG 06:35, GS 132 km/h and tDelta --](images/glide-computer-glide-info.png)

| Reading | What it shows |
| --- | --- |
| `Dis` | Distance to the target, through the points on the way when the target is further along the task |
| `DH` | Your height above the target's elevation, from the task's file; `--` if the file gives none |
| `E` | The glide ratio you are getting: the ground covered in the last 30 s over the height lost. `--` while you hold or gain height, and for 15 s after you are moved on X-Plane's map or open the computer again |
| `ReqE` | The glide ratio needed to reach the target with no height to spare: `Dis` over `DH`, or over your height above the zone's minimum when the task sets one higher than the target's elevation, as `DDH` does. `--` when you are already below that height. It knows nothing of the wind, the glider or the hills on the way |
| `VMG` | Your ground speed towards the target's direction: negative when you fly away from it |
| `tTime`, `tSpd` | Time since the start, and the task's average speed: the distance done along the task over that time |
| `hAGL`, `GS` | Height above the ground, ground speed |
| `TAve`, `TGain` | The climb since you began circling in this thermal and the height gained in it (the HUD's `THM`). Both count total energy, as the vario does: speed traded for height as you pull up into the thermal is not counted as climb |
| `T4Ave` | The climb of your last four thermals together: their gain over their time. The thermal you are in does not count |
| `DDH` | Arrival height: how high you would reach the target, above its elevation (or above its zone's minimum height when the task sets a higher one), if you flew there now, leg by leg along the task, each leg at MacCready's speed for the `MC` setting and the wind on it. The speed for the first leg is on GLIDE's map, as *DDH at 117 km/h* (see below). Below zero you cannot reach it without climbing. The wind is the wind at the glider now, taken as the same all the way; the air on the way is taken as neither rising nor sinking, and the hills on the way are not counted. There is no safety margin in it: `DDH` 0 means arriving at ground level |
| `TTG` | Time to go to the target, flying those legs at those speeds. If you need to climb, to reach the target or to pass a point on the way at the minimum height the task sets, it adds the time for the most climb needed, at `MC`; with `MC` at 0 it then shows `--`. It takes for granted that there is lift before the point that needs it |
| `tDelta` | For assigned area tasks, which the plugin does not fly: `--` |

`DDH` and `TTG` need the glider's measured polar, as `NET` does: the ASK 21 and the ASG29 have one, other gliders show `--`. In the ASK 21 at MC 0 in still air, 10 km cost about 325 m. Once you have finished, both show `--` for the finish.

*DDH at 117 km/h*, above `MC` on GLIDE's map, is the IAS `DDH` supposes on the first leg. It is not `STF`: `STF` answers to the air rising or sinking around you, for cruising between thermals, while this one supposes still air and answers to the wind along the leg. For a final glide into a strong headwind it is the faster of the two, and holding `STF` instead would bring you in lower than `DDH` says.

With the target further along the task, the header can also say something of a point on the way. *1 needs +124 m*, in red: point 1 has a minimum height, and you must climb that much to pass it; `TTG` counts it. *56 m under 1*: without climbing, you would pass point 1 that much below its elevation, so there may be a hill in the way; it changes neither `DDH` nor `TTG`. A point's elevation is only the ground at that place: the hills between the points are not looked at.

On the map, the zone you fly to is red, those still to come green and those you have taken a fainter green. The start is red, turns yellow while you are in its zone ready to start, and green once you have started. Yellow tags name the points: `T` the takeoff, `S` the start, `1`, `2`… the turn points, `F` the finish; a yellow cross marks each point. A thin black line runs from the glider to the way to fly. Along the top, a tape of blue ticks shows where the target lies against your track: its red mark is in the middle when you fly straight at it, and hollow at an end when the target lies further round. Down the right edge is the glide-slope bar: a red mark shows `DDH` against the longer tick in the middle, above it when you are below the glide (`DDH` below zero) and below it when you have height to spare. Each tick is 100 m (300 ft with aviation units), five each way; beyond that the mark stays at the end, hollow. No mark without a polar. Bottom left is the wind, where it comes from and its speed in knots; bottom right, the map's width, and above it, from the top, the speed for `DDH` (on GLIDE only), `MC` and the HUD's `STF` with its arrows in red, down to fly faster and up to fly slower (not shown in gliders without a polar).

The target is the point you fly to, unless you choose another: ◀ and ▶ in the header move it along the rest of the task, and back to the takeoff. `Dis`, `DH`, `ReqE` and the tape then speak of that point, through the points between; the task itself does not change. When you reach a point, the target moves on with it. Once you have finished, the header says FINISHED in green in place of TO:, and `tTime` and `tSpd` keep your task's time and speed. TASK in the header opens the Flight Computer's task list over the map, to choose a task or step a point by hand; it closes when you choose a task or press TASK again. The name of the screen in the header changes the screen. GLIDE and INFO keep their own zoom. THERMAL always opens close in, about 1 km across, whatever the window's size; zoom there as you like, and it opens close in again next time. On THERMAL the track is coloured by climb instead of height, on a scale that never moves, so a circle shows where you climbed and where you sank: red for 3 m/s or more, orange 2 to 3, yellow 1 to 2, green 0 to 1, light blue sinking up to 1 m/s, dark blue sinking more (with aviation units the steps are 2 kt: red from 6 kt, dark blue below −2 kt). Each stretch of track is coloured by the total-energy climb flown along it, second by second, with no vario's lag, and the legend shows the scale. A stretch with no climb measured, such as the first second after the vario starts, is grey.

![THERMAL in a climb, the map 1.2 km wide: the circles coloured by climb, red and orange on the side towards the core, through yellow and green to blue on the far side, the way in from the north-east in blue, and the legend from +3 to −1 m/s; TAve +1.1 in red, TGain 193 m, T4Ave −1.2 in blue, Dis 9.2 km and DH −240 m to Cerro Manquehue](images/glide-computer-thermal.png)

When you circle, the computer goes to THERMAL by itself, once you have turned the same way for 15 s, so a turn onto a new course does not. After 20 s of straight flight it goes back to the screen you were on; a few straight seconds to move the circle keep THERMAL. A screen you choose while circling is kept. To turn this off, set `computer_auto_thermal` to `false` in `Output/xp-gliding/config.json` with X-Plane closed.

The computer can be used without the mouse. These X-Plane commands come with no key: bind the ones you want in X-Plane's keyboard or joystick settings (search for "XP-Gliding computer"). They also work in the Flight Computer, where the screens are its tabs.

| Command | What it does |
| --- | --- |
| `xp_gliding/computer/screen_next`, `screen_prev` | Next or previous screen |
| `xp_gliding/computer/zoom_in`, `zoom_out` | Zoom the map |
| `xp_gliding/computer/map_mode_next`, `map_mode_prev` | The map with its tiles, or the plain grid |
| `xp_gliding/computer/target_next`, `target_prev` | Move the target along the task |

## The menu

Everything is in *Plugins → XP-Gliding*. What you use in flight is at the top; the rest is in a submenu for each subject: *Kind of flight*, *Day*, *Thermals*, *Mountain wave*, *Clouds*, *Instruments*, *Aerotow* and *Winch*. What you choose is saved for the next session, and each switch is also a command you can bind to a key or a joystick button in X-Plane's keyboard or joystick settings.

![The XP-Gliding menu with its default settings in a normal flight: Enabled, Oxygen for the pilot, Training markers, Look at the clouds from above, Put me near a cloud and Soaring Adventures... at the top, then the submenus from Kind of flight to Winch, with Thermals open: Thermals, Sky, Strength of the day, Depth of the thermal layer, Seed of the sky, Daily cycle, Good and bad areas, Thermals follow the wind, Streets in wind, Sunny slopes (blue days only), Wing feel, Marker ring size, and after a line four switches off by default. At the bottom Treat this aircraft as a glider, Read X-Plane's weather, the two lines on X-Plane's weather and the status line](images/menu.png)

**At the top**

| Item | What it does | Command |
| --- | --- | --- |
| Enabled | The plugin's whole effect, the HUD included | `xp_gliding/toggle` |
| Oxygen for the pilot | Holds the height your pilot feels at 8000 ft at most, as a mask would: without it X-Plane's hypoxia blacks the screen out within a minute or so at wave heights in a glider with no oxygen, as the ASK 21. Off at the start of every flight, new or restarted: turn it on when you need it, here or with a button assigned to the command, wave or no wave. While it is off X-Plane's hypoxia goes on; forgetting it is part of the training. A pause keeps your choice, and turning it off gives X-Plane its own oxygen system back at once | `xp_gliding/oxygen/toggle` |
| Training markers | A ring at your height over each nearby thermal, and a column up to its cloud. With a mountain wave, a line of the widest rings along each of the first bands, where its lift is best at your height | `xp_gliding/markers/toggle` |
| Look at the clouds from above | The camera 20 km above the highest cloud top at the glider, looking straight down, with the glider's nose up the screen, following it, and a glider shape in the middle where it is. With *Training markers* on it also shows the thermals around (see [X-Plane's sky](#x-planes-sky)), and with a mountain wave its band marks, as diamonds. Choose it again, or another view, to come back. Not in VR or in a replay | `xp_gliding/view/from_above` |
| Put me near a cloud | Sets the glider flying 1.5 km from the nearest cloud that will last a few minutes more, on the side you were on, heading for it, a little over halfway from the ground to the cloud's base. Needs *Cumulus clouds* on, and the clouds take a few seconds to form after a flight starts. Not in X-Plane's sky | `xp_gliding/airstart/near_cloud` |
| Soaring Adventures... | The window of the prepared flights, and of the Sim Soaring Club's packages: see [Soaring Adventures](#soaring-adventures) | `xp_gliding/adventures/toggle`, `xp_gliding/adventures/fly`, `xp_gliding/adventures/next`, `xp_gliding/adventures/take_over` |

**Kind of flight and Day**

| Item | What it does | Command |
| --- | --- | --- |
| Kind of flight | *Normal flight* (the default); *X-Plane's sky* at low, medium or high difficulty: X-Plane draws the clouds and the plugin lays its thermals out in X-Plane's weather (see [X-Plane's sky](#x-planes-sky)); or a file of hotspots: then the only thermals are the ones its hotspots start (see [A hotspot flight](#a-hotspot-flight)). The files found when X-Plane starts are listed | |
| Day | A whole day at once, setting *Sky*, *Strength of the day* and *Depth of the thermal layer* in *Thermals*: *Easy* (wide, strong thermals), *Typical* (the default), *Demanding* (narrower, stronger and higher), *Weak and low*, and *Blue*, a day with the same thermals and no clouds to read. The day you are on is ticked; change one of those three and none is. With *Cloud base from X-Plane's weather* on, the weather sets the depth instead | |

**Thermals ›**

The thermals, and the day one item at a time. After a line come four switches that are off by default: sharper edges, two about the wind, and the cloud base from X-Plane's weather.

| Item | What it does | Command |
| --- | --- | --- |
| Thermals | The thermals' lift. Unticked, the thermals go, and with them XP-Gliding's own clouds and the thermals' markers; the wind, the mountain wave and its marks, oxygen and the instruments stay. In *X-Plane's sky* X-Plane's clouds stay, since X-Plane draws them, and the plugin stops reading its cloud map until *Thermals* is ticked again | `xp_gliding/thermals/toggle` |
| Sky | How wide the thermals are: wide (the default and easiest), medium, or narrow (hardest) | |
| Strength of the day (w\*) | How strong the thermals are at the best time of the day, with *Daily cycle* on, or all day with it off. 3 m/s by default | |
| Depth of the thermal layer (zi) | How high they go, and so the height of the clouds: in the afternoon, with *Daily cycle* on. 2000 m by default | |
| Seed of the sky | Another arrangement of thermals | |
| Daily cycle | The thermals follow the sun. None is born with the sun under 10°. They start weak and low a little after sunrise and grow stronger and deeper through the morning; the *Strength of the day* is reached around 1 pm solar time, and they weaken through the afternoon. Each thermal keeps the depth of the hour it was born: around 10 am solar time they end at less than half the afternoon's height, and they reach it by mid-afternoon. The early morning is blue: the first cumulus come between about 10 and 10:40 am solar time, at about half the afternoon's base, and the base rises to it by mid-afternoon. Solar time is not your clock: at Santiago in November, solar noon is at 13:26 local time, so the first clouds come around 11:30. Off: the same strength and depth all day and night, as in 0.1. On by default | `xp_gliding/day/cycle/toggle` |
| Good and bad areas | The thermals' number and strength vary over tens of kilometres: in the best areas about 1.6 times as many as on average and a fifth stronger, in the worst about 0.4 times as many and a fifth weaker, and never fewer than a fifth as many, so no stretch of sky is left without clouds. The sky as a whole holds as many thermals as with it off. Each date has its own map. Off: the same sky everywhere. Off by default, so you start with the easier sky; tick it when you want choosing where to fly to matter | `xp_gliding/day/areas/toggle` |
| Thermals follow the wind | The wind carries thermals, clouds and markers. On by default | `xp_gliding/wind/toggle` |
| Streets in wind | With a firm wind of steady direction the thermals line up along it, with sink between the rows (see [Flying a street](#flying-a-street)): none under 8 kt, full from 18. As many thermals as without, of the same size and strength. Ticked or unticked in flight, the whole sky is made again within seconds; when the wind changes, only the thermals still to be born follow it, over about half an hour. Needs *Thermals follow the wind*. On by default | `xp_gliding/streets/toggle` |
| Sunny slopes, blue days only | In the hills, part of the thermals come one after another from the slopes that face the sun: the east ones in the morning, the west ones in the afternoon, none in particular with the sun high. Look just downwind of the slope, up to about 1 km. In wind these thermals live less, 5 to 7 minutes at 10 kt. The sky as a whole has as much lift as without them. It only works on a day with no clouds (*Day → Blue: no clouds to read*), with *Daily cycle* on and *Good and bad areas* off; on any other day the tick changes nothing. Off by default. See [Slopes in the sun](#slopes-in-the-sun) | `xp_gliding/slopes/toggle` |
| Wing feel | How much a thermal lifts the wing that is in it: *As physics gives it* (x1), *Noticeable* (x2, the default), *Marked* (x3) or *Strong* (x5). Fly past a thermal's core and the wing on its side rises, telling you which way to turn; left alone, the glider banks and turns away from the thermal, more so the stronger the setting. The physics alone gives about 3° of bank, which you would feel in a real glider and hardly see here. Only the roll changes, never the climb, and only a thermal's: the mountain wave rolls the wing as physics gives it | |
| Marker ring size | How tall the markers' rings are: large (6 m, the default), medium (4 m) or small (2 m). Circling inside a ring, a smaller one hides less of the landscape; the columns stay as they are. For *Training markers*, at the top | |
| Sharper thermal edges | A jolt when you fly into lift and out of it, bumps at a thermal's edge (more low down), a ring of sink around each thermal, and twice the sink between thermals. Gliding between clouds costs more, and the edge tells you where the lift is. The climb in the thermal is the same. Off by default, so you can learn the thermals first; tick it when you want rougher air, and untick it in flight to compare | `xp_gliding/edge/toggle` |
| Thermals lean with the wind | Lift upwind of the cloud when low. Off by default, best left off | `xp_gliding/lean/toggle` |
| Sky moves with the wind at the clouds | Makes a climb much harder in changing wind. Off by default, best left off | `xp_gliding/wind/clouds/toggle` |
| Cloud base from X-Plane's weather | The clouds' height from the temperature and dew point of the weather you fly, kept between 1000 m and 3500 m above the ground, in place of *Depth of the thermal layer*, which is greyed out, and of a named day's height (said when you choose one). A cumulus layer set in X-Plane's weather moves it too, though our clouds can sit a few hundred metres off that layer. Off by default | `xp_gliding/day/weather/toggle` |

**Mountain wave ›**

Smooth lift in bands in the lee of a ridge, with the wind across it, flown straight rather than circled. One ridge has it so far: the Sierra Nevada west of Bishop, California. Set the wind in X-Plane's weather, 15 kt or more across the crest (from within 30 degrees of 250, or of 070 for the other side), and choose a strength here. The bands stand still over the ground; the first is about half a band's spacing downwind of the crest. Close to the ground X-Plane's own lift and sink over the slopes take over. Wave flying goes high: turn *Oxygen for the pilot* on before you climb, second in the top menu; it is off at the start of every flight. For a first wave flight, step by step, see [Flying mountain wave](wave-tutorial.md).

| Item | What it does | Command |
| --- | --- | --- |
| None, Weak: 1 m/s, 2, 3, 4 m/s, Strong: 6 m/s | How strong the wave's lift is at its best, with sink between the bands. None, the default, is no wave | Dataref `xp_gliding/wave_ms` |
| Wave from X-Plane's weather | Off, the air over the ridge is set by hand: bands about 15 km apart, the first about 7 km downwind, whenever the wind blows across the crest. On, the temperatures and winds of the weather you fly decide: a wind that grows fast enough with height holds the wave down in bands, and their spacing follows the wind; one that does not lets it go up over the ridge, with its lift high above and close downwind of the crest, leaning upwind as you climb. Its strength follows the wind across the crest: none at 15 kt, the one chosen above at 30 kt, a quarter more at most beyond. X-Plane's own weather has a standard atmosphere, so bands need the wind to grow fast: for instance 30 kt at 13000 ft and 60 kt at 18000 ft gives bands about 15 km apart, and 26 kt at 11000 ft growing to 50 kt at 25000 ft about 13 km, while the same 30 kt at every height above the crest gives the wave that goes up. Where the wind across dies out or turns back high up, the wave fades out under that height. The wave also needs stable air over the crest: where the air there is as unstable as a hot afternoon's, up to 4 km above it, there is less wave or none, and the last line of this submenu says so. When the weather changes the wave, the old one fades into the new over 5 s. Off by default | `xp_gliding/wave/weather/toggle` |
| Wave over any terrain | Off, the wave stands only in the lee of the one ridge at Bishop, and that ridge does not know the ground under its band marks: low down, near the Sierra, some rings stand where little lift is left, or under the ground (high up, from about 4500 m, they are right). On, it comes from the ground itself wherever you fly: the plugin reads X-Plane's terrain on lines along the wind around you, 80 km upwind and 20 km downwind, and each line's rises and drops make the bands, so a range of several cordons makes its own, adding where they fall in step and cancelling where they do not. It reads the ground again each time you have flown 8 km or the wind has turned 10 degrees, and eases the new bands in over 10 s. The air over it is set by hand, or with *Wave from X-Plane's weather* that weather's, as for the ridge; the crest that counts for the wind is the highest ground upwind of you. A drop of about 1500 m to the lee, such as the Sierra's east face, gives the strength chosen above; smaller ground less. The bands follow the real ground: at Bishop the first stands over the Owens Valley just past the foot of the Sierra's east face, a few km further east than the ridge's. Off by default | `xp_gliding/wave/terrain/toggle` |
| Lenticular cloud | A lens-shaped cloud over each band of a trapped wave near you (up to four), fixed to the ground as the bands are, each about 6 km long along the ridge and 2 km across, at the higher of the top of the wave's lower layer and 500 m over the crest. It marks the band as real lenticulars do: the climb is upwind of the cloud, about a quarter of the bands' spacing (some 3.5 km at Bishop). Each stands over its band's strongest stretch within 32 km and stays there as you fly; a band that comes into reach gets its lens in a few seconds, and they go when the wave does. It assumes there is moisture for it: the plugin reads no humidity, so it is there on every wave day with it ticked. Also with *Thermals* and the training markers off; not in *X-Plane's sky*. Off by default | `xp_gliding/wave/lens/toggle` |
| The last line, greyed | What the wave is now: the wind across the crest and whether it makes bands, how far apart, goes up over the ridge, or is no wave; over any terrain, the crest's height too, that the ground is still being read, or that the wind is too weak to read it: the ground is read only with a wind of 7.5 kt or more, and a wave needs 15 kt across the crest | |

![A lenticular cloud over the mountain wave at Bishop, California, seen from the cockpit of an ASK 21 about 4 km downwind and 1300 m below it: a smooth white lens some 6 km long against a blue sky, faintly shaded underneath, the Sierra Nevada below. The band's climb is upwind of it, beyond the cloud.](images/lenticular.jpg)

**Clouds ›**

| Item | What it does | Command |
| --- | --- | --- |
| Cumulus clouds | The plugin's clouds | `xp_gliding/clouds/toggle` |
| Cloud style | How the cumulus look, as a livery for the sky: *Standard* (the default), *Cotton*, *Cauliflower*, *Popcorn*, *Billow*, *Billow light*, and for VR *VR Smooth*, *VR Ragged* and *VR Grain*, whose clouds do not turn as you tilt your head, and any style you install. Only the look changes, never where the clouds are or what they say about their thermals. See [Cloud styles](cloud-styles.md). The command, not in the menu, steps to the next style, for a key to compare them | `xp_gliding/clouds/style/next` |

**Instruments ›**

| Item | What it does | Command |
| --- | --- | --- |
| Soaring HUD, Flight Computer, Glide Computer, None | The instrument shown, at most one: the *Soaring HUD* is the default. Each command turns its instrument on or off, and turning one on turns the others off. Both computers are greyed out without X-Plane 12.4.4 and XPPython3 4.8.0 | `xp_gliding/hud/toggle`, `xp_gliding/computer/toggle`, `xp_gliding/glide_computer/toggle` |
| Units | For both instruments: metric (m/s, m and km/h, the default) or aviation (knots, feet and nautical miles). The wind is in knots with both | |
| Speed unit | The speeds' unit in both instruments (`STF`, and `IAS`, `GS`, `VMG` and `tSpd` on the computers): as *Units* says (the default), or km/h or knots whatever *Units* is, to read as your glider's airspeed indicator does: the ASK 21's is in km/h, the ASG29's in knots | |
| MacCready | The setting for the [speed to fly](#speed-to-fly) on the HUD and the computers, and for the Glide Computer's `DDH` and `TTG`, 0 to 5 m/s (0 to 10 kt) in the menu and up to 7.5 m/s with the commands; 1 m/s at first. The commands step it 0.5 m/s, about 1 kt, for keys or buttons; it is saved | `xp_gliding/maccready/up`, `xp_gliding/maccready/down` |
| X-Plane's audio vario | X-Plane's own audio vario on or off: the same switch as the AUDIO on the ASK 21's panel, for gliders without one. The tick follows the panel's switch. X-Plane's setting, not saved by the plugin | `xp_gliding/audio_vario/toggle` |

**Aerotow ›**

| Item | What it does | Command |
| --- | --- | --- |
| Tow route | Where the tug takes you in X-Plane's aerotow: *X-Plane's tug pilot* (X-Plane flies it), *Straight out*, *Left circuit over the field*, *Right circuit over the field*, *Out, then left* (the default), *Out, then right* or *Any of these, at random*. See [Launching](#launching) | |
| Tow release height | Where the tug levels off and tells you to release: 300, 400, 600 (the default) or 900 m above the field | |
| Tug's wake on the glider | X-Plane simulates the wake turbulence of the aircraft around you, the tug's included, and on tow you fly in it. While on tow the plugin scales it to *A quarter* (the default) or *None*, and brings your own setting back over 5 s after you release. *X-Plane's, in full* leaves it alone. It works with X-Plane's tug pilot too | |
| Our tow rope | In X-Plane's aerotow, a rope drawn by the plugin in place of X-Plane's straight line. It lies on the runway before the roll, nearly straight to the tug, goes taut as the tug pulls and stays nearly straight while it pulls, as a real rope does, hangs when the tug eases, and after you release it trails behind the tug for a minute and a half. Only the look changes: the rope's pull on the glider stays X-Plane's. On by default | `xp_gliding/tow/rope/toggle` |

**Winch ›**

| Item | What it does | Command |
| --- | --- | --- |
| Our winch driver | In X-Plane's winch launch, the plugin drives the winch: see [Launching](#launching). Off: X-Plane's winch reels in at its own speed and power. On by default | `xp_gliding/winch/driver/toggle` |
| Winch cable length | X-Plane's own (1425 m unless changed in X-Plane), 800, 1000, 1200 or 1500 m. A longer cable gives a higher launch: about a quarter to a third of its length. It counts from the next winch launch. *X-Plane's own*, or the plugin turned off, puts X-Plane's length back | |
| Cable break practice | In each winch launch the cable breaks once, at a random height between 50 m and about two-thirds of the way to the top: lower the nose at once and land ahead or fly a short circuit. Needs *Our winch driver*. Off by default | `xp_gliding/winch/break_practice/toggle` |

**At the bottom,** above the two lines on X-Plane's weather and the status line

| Item | What it does | Command |
| --- | --- | --- |
| Treat this aircraft as a glider | For a motor glider: the plugin acts on the aircraft loaded, with its engine running or not, and remembers it by its file. Ticked and greyed out for a glider | `xp_gliding/aircraft/glider/toggle` |
| Read X-Plane's weather (X-Plane's sky, first step) | Reads the weather set in X-Plane and says back what it understood, in the two greyed lines above the menu's last one, with a short spoken line: whether it suits the kind of flight you are in, or what to change. In [X-Plane's sky](#x-planes-sky) it checks the weather against that mode's conditions. In a normal flight it asks only for no rain and none of X-Plane's cumulus, since the plugin draws its own, and adds when the weather would also suit X-Plane's sky. It changes nothing, in any kind of flight | `xp_gliding/xpsky/read` |

Markers appear for up to 20 thermals within 3 km with at least 1.5 m/s at the core. The colour shows the lift at the core at your height: pale below 2 m/s, yellow from 2, orange from 3, and red from 4.

Another cloud style chosen in flight replaces the clouds at once, and new ones fill in. Another sky, seed or depth takes a moment to be made: until it is ready you fly in the old one, its clouds with it, and then both change together.

The menu's last line, greyed out, says what the plugin is doing: how many thermals are within reach and the depth of the day in use (with *Daily cycle* on, the depth now and the afternoon's), or why there are none. The two greyed lines above it say what was read from X-Plane's weather, in X-Plane's sky or after *Read X-Plane's weather*.

In X-Plane's sky, *Day*, *Sky*, *Strength of the day* and *Depth of the thermal layer* are greyed out, since the weather and the difficulty set them; your choices there are kept for the other kinds of flight. The difficulty also decides *Good and bad areas* and *Sharper thermal edges*, whatever their ticks say, and *Cumulus clouds* and *Cloud style* do nothing, since the clouds are X-Plane's.

## Soaring Adventures

Nine prepared flights, each with everything set: the glider, the place, the hour, the wind and the plugin's sky. *Plugins → XP-Gliding → Soaring Adventures...* opens their window. Click one for its card, with its map, the ground along the flight and tips; looking at them changes nothing. *Fly Adventure* ends the flight you are in and loads the adventure's. *Fly again* starts it over.

These nine, under *Featured*, are where to begin. For the next one, [bring in a Sim Soaring Club task with its weather](#more-flights), which is then kept in *My Adventures*.

![The Soaring Adventures window in X-Plane, under the title What do you want to fly today?: nine cards in three rows, each with a picture, its name, its place, its kind of lift, its task or air start and how long it takes, from Santiago: First Triangle to Omarama: The Next Band. At the top right, Featured, My Adventures and Import](images/soaring-adventures.jpg)

From the first to fly to the hardest:

| Adventure | Where | Lift | Glider, and how it begins |
| --- | --- | --- | --- |
| *Santiago: First Triangle* | Tobalaba, Chile, 29.5 km | Thermals | ASK 21, aerotow |
| *Bishop: First Wave* | Sierra Nevada, California | Mountain wave | ASK 21, in the air |
| *Bariloche: The Lens over the Lake* | Nahuel Huapi, Argentina | Mountain wave, with its cloud | ASK 21, in the air |
| *Bariloche: When the Lens Is Gone* | Nahuel Huapi, Argentina | The same wave, without it | ASK 21, in the air |
| *Vitacura: The Blue Foothills* | Santiago, Chile, 55 km | Thermals from the slopes in the sun, no clouds | ASK 21, aerotow |
| *Saint-Auban: Three Equal Sides* | France, 91 km | Thermals | ASK 21, aerotow |
| *Bitterwasser: The Long Way Home* | Namibia, 120 km | Thermals, in streets | ASG29 NG, in the air |
| *Minden: The Return Ticket* | Nevada, 103 km | Thermals | ASG29 NG, aerotow |
| *Omarama: The Next Band* | New Zealand, 59 km | Mountain wave | ASG29 NG, in the air |

### What they need

- **To fly one:** X-Plane 12.4 and XPPython3 4.8.0 or later. With earlier versions the cards can be read, and say so.
- **The gliders:** the ASK 21 that comes with X-Plane, and its Piper Super Cub for the tow. Three of them name the ASG29 B21 NG, which can be in any folder under `Aircraft/`. A card says so if a glider is missing, and where to get it.
- **For the window with maps, and its *Import* page:** the same browser windows as the Flight Computer, so X-Plane 12.4.4. Where they are not available, or the page does not load, a plain window takes its place, with the same texts and the buttons to fly; its *Next adventure* goes from one to the other, and it has no map and no *Import*.

### Flying one

**Begun in the air,** the glider is held until the wind, the lift and the clouds near it are there, some seconds and never more than 35, and the flight then waits paused. *Take over*, or X-Plane's own pause key, gives you the stick. Take it at once, as the nose drops if nobody holds it. If the adventure needs *Oxygen for the pilot*, the small window reminds you: turn it on in the menu before you take over.

**Behind the tug,** the tug waits until you release the wheel brake. A glider that does not stand braked, as the ASG29 with its airbrakes closed, waits paused instead, and the tug goes when you press *Take over*.

**With a task,** the computer opens with it. After a tow the start line counts only once you have released the rope. When you have landed the card comes back with the points you reached marked on its map, how far you came and the time from the start line.

Once the flight is loaded the window is only a small strip at the left, away from the tug. Opened from the menu in flight, it shows the card of the adventure you are flying, to read again.

Your own settings, instrument and task come back with your next flight, except one you change in the menu while you fly the adventure, which stays as you put it.

### More flights

The [Sim Soaring Club](https://simsoaring.club/) has hundreds of tasks to explore, made for Microsoft Flight Simulator. Browse them on the [WeSimGlide map](https://wesimglide.org/index.html?tab=map) or in the club's group flight channels, and look at the distance and the kind of lift before you choose.

**Which file to download**

| What you want to fly | What to download | Where to open it |
| --- | --- | --- |
| The task with its author's weather, adapted for X-Plane | The whole package. On WeSimGlide: the DPHX file, or all the files as a ZIP | *Soaring Adventures... → Import* |
| The route alone, in weather you choose yourself | The flight plan (`.pln`) | Put it in `Output/xp-gliding/tasks/` and open *TASK* in the Flight Computer: see [PLN soaring tasks](#pln-soaring-tasks) |

**Tasks with Dynamic Weather.** Tasks marked *DW* on WeSimGlide, most of the newest ones, have a weather that changes during the flight, in a `.DWPR` file. The plugin does not read it. Their route can be imported all the same, and the card then offers a standard day of the plugin's: thermals and cumulus with no wind, so no lift along the ridges. For the author's weather, choose a task without that mark: its package has a `.wpr` file.

#### Your first import

1. Leave the package in your Downloads folder, as it comes: a `.zip` or a `.dphx`. One already unzipped is not seen. You can also put it in `Output/xp-gliding/import/` in your X-Plane folder.
2. Choose *Plugins → XP-Gliding → Soaring Adventures...*, open *Import* and click the package. Its card takes some seconds to appear.
3. Look at the airfield, the hour and the route. *Weather details* shows what the package says beside what is flown. If the card asks something, such as which weather to use, answer it to go on.
4. *Save for later* keeps the adventure and leaves the flight you are in as it is. *Import & Fly* ends that flight and loads the new one. Either way it stays in *My Adventures*, and the package is not needed again.

**Reading the weather.** On a ridge task look first at the wind's direction, as the lift is on the side it blows against; on a thermal task, at the cloud base and the thermals. Beside each thing the card says where it comes from: *Read* in the package, *Interpreted* from it, *Estimated*, a *Default* of the plugin's or your own *Pilot choice*. Thermals given as *T8-12* are taken as cores of 8 to 12 kt; the variometer shows less as you circle. [From a Sim Soaring Club task](making-adventures.md#from-a-sim-soaring-club-task) explains how the wind, the clouds and the airfield are adapted.

**A new route each day.** The [SSC Task Generator](https://task-generator.simsoaring.club/) has a *Daily Challenge*, the same for every pilot. It saves a flight plan alone, with no weather in it: load it in [TASK](#pln-soaring-tasks), and set the weather, the date and the hour it suggests yourself.

**If something is missing**

- **No *Import*:** it needs X-Plane 12.4.4 and XPPython3 4.8.0 or later. The plain window, which opens where the page with maps is not available, does not have it.
- **The package is not in the list:** see that it is in one of the folders the page names and still packed, as some browsers unzip what they download. Then click *Look again*.
- **"There is no weather in the package":** it has no `.wpr` file, as with Dynamic Weather. Choose the standard day, or fly the route from *TASK* in weather of your own.

You can also write flights of your own: see [Making a Soaring Adventure](making-adventures.md).

## Launching

**Aerotow.** Start an aerotow from X-Plane's flight configuration. With a *Tow route* other than *X-Plane's tug pilot*, the plugin flies X-Plane's tug; you can choose the route and the release height after the flight has loaded, while the tug waits on the runway. Release the wheel brake when you are ready: the tug takes up the slack and accelerates. It lifts off at its own speed, before you or after you as you fly it; while you are still on the runway it stays within 5 m of the ground. Hold the glider a little above the tug's height. The tug climbs at 2.5 m/s at a tow speed for your glider: 1.45 times its stall speed as X-Plane gives it, between 100 and 140 km/h, 115 km/h for the ASK 21. It turns at 20° of bank, and not below 120 m. At the release height you hear "release height, release when ready". If you have not released 45 s later, it rocks its wings, and 30 s after that it releases you. After the release it turns away to the left and down (released low, it first climbs straight ahead to 120 m), flies a circuit, lands on the runway it left from and taxis off it to park beside it. While a traffic plugin controls X-Plane's AI aircraft, X-Plane flies the tug, also if the plugin takes them during the tow.

**Winch.** Start a winch launch from X-Plane's flight configuration. With *Our winch driver* on, the winch waits until you release the wheel brake: "take up slack", then "all out!". Put the brake on again before "all out!" and the winch waits again. The ground run takes about 5 s; let the glider lift off, then raise the nose gradually to the climb. The driver keeps your airspeed near the glider's winch speed: 1.35 times its stall speed as X-Plane gives it, between 90 and 125 km/h, 108 km/h for the ASK 21. It eases off as the cable steepens near the top. Release when the climb flattens out, or the hook lets go by itself with the cable steeper than 75°. Pulled too hard for too long, the weak link breaks: "weak link broken". With *Cable break practice* on you hear "cable break!" once in each launch; ticked or unticked while you wait on the brake, it counts for that launch. Measured by script in X-Plane 12.4.4, the Laminar ASK 21 at 541 kg on a 1425 m cable in calm air: 108 to 112 km/h through the climb and about 395 m when released at 70°.

## A hotspot flight

A normal flight has thermals everywhere, drawn by the plugin. A hotspot flight has thermals only where a file says pilots find them, and none anywhere else: it is the sky of a site you know, as sparse as the file is.

1. Open [thermal.kk7.ch](https://thermal.kk7.ch/), a map of thermal hotspots worked out from paragliding and hang-gliding tracks, and move it to the area you want to fly.
2. Under *Download currently visible hotspots*, choose *Comma Separated List (csv)*. The file has the hotspots in view.
3. Put the file in `Output/xp-gliding/hotspots/` inside your X-Plane folder (the plugin makes the folder the first time it starts), and restart X-Plane.
4. Choose the file in *Plugins → XP-Gliding → Kind of flight*.

Each hotspot works in cycles, one thermal at a time, and its probability is the share of the time it has one: a hotspot of 100% almost always (a short pause now and then), one of 60% a little more than half the time. Each starts within 250 m of its hotspot, then drifts with the wind, and each carries a cloud, so you find them as in a normal flight. The daily cycle, the wind, the clouds, the HUD and *Put me near a cloud* work as in a normal flight; *Good and bad areas* does not apply. Where the file has no hotspots there are no thermals: kk7 has data where those pilots fly, and none for many places. The menu's last line says *Hotspot flight* while you fly one.

A file of your own works too: one line per hotspot with latitude, longitude, altitude in metres and probability in percent, separated by commas; a first line that is not a hotspot is skipped. The data on thermal.kk7.ch is under its own licence (CC BY-NC-SA 4.0), so the plugin brings no file: download your own.

## X-Plane's sky

In a normal flight the plugin draws its own clouds over its thermals. In X-Plane's sky the clouds are X-Plane's: you set the day in X-Plane's weather, as for any aircraft, and the plugin reads that weather and lays its thermals out in it, many of them under X-Plane's own cumulus. It is a sky to fly, not a forecast: the weather sets the base, the strength and the wind, and the plugin places thermals that fly well in it, not the ones that would really be there that day. The kind of flight is new: it has been flown by hand in a few weathers, and its numbers are first guesses that flying keeps or changes.

### Setting it up

1. **Set the weather** in X-Plane's weather window: one cumulus layer, *Few* or *Scattered*, its base between 500 and 3500 m above the ground, no other cloud layer and no rain. This is where the mode has been tried, not a limit: any other weather flies too, with what it gives. Real weather works as well.
2. **Choose the strength, or leave it.** At the bottom of the window, under *Thermals*, *Climb Rate under Cumulus Clouds* at 0 (X-Plane's default) lets the plugin choose the strength by the difficulty. Set above 0, it is the climb of the air in the core of a typical thermal halfway up to the base.
3. **Choose** *Plugins → XP-Gliding → Kind of flight → X-Plane's sky* at low, medium or high difficulty.
4. **Read the two greyed lines** above the menu's last one. The first says what was read: the cumulus cover and its base above the ground, the wind, and the thermal rate, or *rate not set*. The second says what the plugin makes of it: the difficulty, how strong the cores you will meet under the clouds are now, and how many cells of X-Plane's clouds it knows, or what to change in the weather to come within the conditions above.

### The thermals

- **Under X-Plane's clouds.** The plugin reads where X-Plane draws its cumulus, from a cloud map X-Plane sends on request, and has thermals born under them: in each stretch of cloud about 1.9 km across, up to two, one at a time each. Not every cloud has a thermal at every moment. The small single puffs X-Plane draws are not in its map and carry none.
- **Between the clouds,** blue thermals with no cloud to mark them: as wide as those under the clouds, weaker, and fewer.
- **They reach X-Plane's cumulus base, all day.** On a blue day, with no cumulus layer, they reach the height where the air at the ground would condense, from its temperature and dew point. Either way the top is kept between 1000 and 3500 m above the ground; outside that, the menu's line says so.
- **The daily cycle sets their strength only.** In the morning they are weaker, but already reach the base. None is born with the sun under 10°.
- **X-Plane's other cloud layers take the sun away,** and rain stops the thermals, as in a normal flight.
- **In wind they drift with the air,** as the glider does, so a circle needs no correction. X-Plane's clouds drift faster than the wind: each thermal is born under its cloud, and its cloud runs on ahead of it. At 10 kt an older thermal is about 1 km upwind of its cloud after 5 minutes, so a young cloud has its lift under it, and an older one on its upwind side. So that none ends far from its cloud, the thermals live shorter in wind: about 5 to 7 minutes at 15 kt, against 12 to 30 in calm, and new ones come as much more often. The cloud map is read again every 5 minutes while the clouds drift, since X-Plane's clouds change their outlines in a few minutes.

| Difficulty | Low | Medium | High |
| --- | --- | --- | --- |
| Width of the thermals, against a normal flight's *Sky* | wider than *wide* | as *wide* | as *medium* |
| Share of the time each thermal place under a cloud has one | 0.8 | 0.7 | 0.5 |
| Strength with no thermal rate set, under a base 1500 m above the ground (w\*) | 3.5 m/s | 3.0 m/s | 2.5 m/s |
| *Good and bad areas*, for the blue thermals | off | on | on |
| *Sharper thermal edges* | off | off | on |

With no rate set, a higher base gives a little more strength, as a deeper day does. The strength of the day, w\*, is kept between 1.5 and 5 m/s, whatever the rate.

### In flight

- **The view from above.** *Look at the clouds from above* shows X-Plane's clouds around the glider from 20 km over them. With *Training markers* on it also draws every climbable thermal within 10 km, read halfway up its layer and coloured as the markers are: a disc for one under X-Plane's clouds, a ring for a blue one, and a faint circle at 10 km. The thermals need X-Plane 12.4.4 and XPPython3 4.8.0 or later.
- **A change of the weather in flight** makes a new sky once X-Plane has brought the clouds at the glider to the new setting. X-Plane waits for its next weather update, then eases the clouds over about a minute, so this can take up to two minutes; the old sky flies until then. A new wind can take up to 5 minutes more to settle in the thermals: until the next reading of the cloud map, their lives and their place against the clouds follow the wind the map was read in. X-Plane's own updates of real weather are followed without a new sky, unless a cumulus layer comes or goes.
- **The thermal rate.** While the plugin is active, the weather window shows *Climb Rate under Cumulus Clouds* at 0: that is the plugin holding X-Plane's own thermals off, and it keeps the rate you set. A change of the other settings keeps it too. A new rate typed in flight counts within about a minute, with no new sky. A 0 typed there cannot be told from the plugin's own, so it keeps the rate you had. Turning real weather on or off takes real weather's rate, or none.
- *Put me near a cloud* does not work in X-Plane's sky.

### The cloud map

X-Plane sends its cloud map over the network, on your own computer: the plugin asks X-Plane at its receive port, 49000, and reads the answer for about 15 s at a time at 60 frames per second (longer at fewer), at the start of a flight, again about 90 s later, and every 5 minutes in wind. If you changed that port in X-Plane's Network settings, set `xplane_udp_port` to the same in `Output/xp-gliding/config.json` with X-Plane closed. X-Plane sends the map only to the last program that asked for it, so another program that reads it at the same time cuts the plugin off, and the plugin asks again later. Without the map the thermals are still there, laid out over the whole sky as with no clouds to follow, and the menu's line names no cells of cloud.

At the start of a flight the sky is usually made twice in the first two minutes, since X-Plane's clouds settle after the first map is read. The new sky is loaded a little each frame while the old one flies on.

## When there are no thermals

First look at the last line of *Plugins → XP-Gliding*.

| It says | What to do |
| --- | --- |
| *Off: Enabled is unticked* | Tick *Enabled* |
| *Waiting for an aircraft* | Load an aircraft and start a flight |
| *Inactive: this aircraft has engines and is not treated as a glider* | Choose a glider, or, for a motor glider, *Treat this aircraft as a glider* |
| *No thermals: Thermals is unticked* | Tick *Thermals*. With the mountain wave on, it says so: the wave flies without thermals |
| *No thermals: the sun is under 10 degrees* | Fly by day, or move X-Plane's clock. The first thermals come about an hour after sunrise, and the first clouds late in the morning, solar time |
| *No thermals within reach* | Over a wide stretch of water, or far out at sea, there are none. Fly towards land |
| *Hotspot flight: no hotspot working within reach* | In a hotspot flight there are thermals only at the file's hotspots. Fly towards them, use *Put me near a cloud*, or choose *Normal flight* in *Kind of flight* |
| *Normal flight: hotspot file … not found* | The file chosen in *Kind of flight* is no longer in `Output/xp-gliding/hotspots/`: put it back and restart X-Plane, or choose another |
| *Stopped by an error, see XPPython3Log.txt* | Start a new flight, or untick and tick *Enabled*, and [report it](#reporting-a-problem) |
| *Active: … thermals within reach* | The plugin is working. If no clouds show, tick *Cumulus clouds*; if the climb feels weak, check that the airbrakes are closed |
| *X-Plane's sky, …: … thermals within reach* | The plugin is working. Read the two lines above for what to change in the weather, and look for the thermals with *Look at the clouds from above* and *Training markers* on |

If *Plugins → XP-Gliding* is not in the menu at all, XPPython3 did not load the plugin: check that `PI_xp_gliding.py` and the `xp_gliding` folder sit side by side in `Resources/plugins/PythonPlugins/`, and read the end of `XPPython3Log.txt` in your X-Plane folder.

## Known limits

- **In a normal flight the day is chosen in the menu.** The strength does not follow X-Plane's weather, so the thermals are as strong on a dry day as on a humid one. The cloud base can follow it, with *Cloud base from X-Plane's weather*, off by default. In X-Plane's sky the weather sets the base, and the strength comes from its thermal rate or the difficulty, not from how dry or humid the day is.
- **The day's shape is the same every day.** How strong and deep the thermals are at each hour follows the sun alone, worked out for the date and place, not X-Plane's weather: a day that should start late or end early after a cool night does not.
- **The streets are new.** How much the air sinks between them, how far apart they stand and how long they run are first guesses, partly from published measurements. One street has been flown by hand, along it, a little above half the layer's height; running close under the base and crossing from one to another have been flown by script only.
- **The sunny slopes work on blue days only.** Which slopes work, how much and for how long are first guesses, with one flight by hand behind them, in one place and in a light wind. The shadow of another ridge, the kind of ground and what grows on it do not count.
- **Between two clouds at nearly the same distance,** a small patch of the farther one can show over the nearer one's base. Which of a lenticular and a cumulus is drawn in front is X-Plane's choice, so the farther can be. A cloud you have just come near can look denser for a few minutes.
- **In a normal flight X-Plane's own cumulus mark none of these thermals.** The two can share a sky, but to read it, leave X-Plane's off, or choose X-Plane's sky.
- **X-Plane's sky is new.** Its widths, strengths and number of thermals per cloud are first guesses, flown by hand in a few weathers with one cumulus layer. Two layers, storms and long cross-country flights have not been tried. Under a low base, about 1200 m above the ground, the thermals have been hard to stay in by hand low down. X-Plane's small single puffs carry no thermal, and only where X-Plane's cloud map can be read do its clouds have one.
- **The Flight Computer and the Glide Computer can make X-Plane stutter a little while their window is open.** The window is X-Plane's built-in browser, and the stops come from X-Plane drawing it, not from the work the plugin does. In one flight by hand over Santiago, in the ASK 21, 1 to 5 frames in every 10 s took 90 to 170 ms with the window open, and none did with it closed; over lighter scenery it is hardly seen. Close the window and it goes. The HUD does not do it, nor does XP-Soar: see [Which computer to fly with](#which-computer-to-fly-with).
- **The Laminar ASK 21 is the reference.** Other gliders get the lift, but no netto, speed to fly, `DDH` or `TTG`, except the ASG29 B21 for X-Plane 12 and its NG, whose polars were measured with the flaps their checklist sets for each speed: with other flaps these readings are off by the difference. A glider whose wings are not in the usual parts of its file is treated as an ASK 21 for the roll. An aircraft with engines gets nothing unless you treat it as a glider from the menu, which is how a motor glider gets the lift, with its engine running or not, since the air rises for it either way.
- **A glider flies as well as its own flight model allows.** The Laminar ASK 21 sinks about 2.1 m/s circling at 45°, measured by a scripted autopilot in X-Plane 12.4.3, so steep turns cost a lot of climb.
- **Lift is a push on the aircraft, not moving air,** since a plugin has no way to move X-Plane's air at a point. A climbing turn tends to overbank a little, and a glider's own netto instrument may read wrong. Its total energy vario reads right.
- **The rope's pull is X-Plane's.** The plugin flies the tug and draws the rope, but the rope and its pull on the glider are X-Plane's, and the rope is drawn from where X-Plane pulls. A tug whose aircraft file sets no tow hook pulls from its middle, and the rope comes out of its belly: Laminar's PA-18 and Cessna 172 set one at the tail, the Cirrus SR22 does not. In a replay X-Plane's own straight line shows instead, and X-Plane flies the tug.
- **A winch cable released before the glider moves is not seen.** On a winch X-Plane gives no sign of a release while the cable's end stays at the hook, so released with the wheel brake still on, you hear "take up slack" and "all out!" when you let the brake off, until the glider has rolled a few decimetres. Put the brake on and start a new flight instead.
- **The tow and winch speeds come from X-Plane's stall speed for the glider,** the number its author gave it. For the ASK 21 it is 43 kt (80 km/h), above the real glider's 65 km/h, and the factors are set for it. A glider whose stall speed is given lower or higher gets slower or faster tows and launches, within the limits above.
- **Most of the Soaring Adventures have not been flown whole by hand.** All nine have been begun in X-Plane, and the tows flown to their release. The tasks were flown whole in a simulation of a glider in the plugin's sky, so how long and how hard each one is, as its card says, is an estimate.
- **The mountain wave is new.** Its strength is the pilot's choice, not the theory's: linear theory's own amplitude is not reliable over real mountains. Out of the box it stands only at Bishop, over one ridge set by hand. From X-Plane's weather and over any terrain it has been flown by hand at Bishop and across the Andes at 33° S: other ranges and weathers are little tried, and there are no rotors. The lenticular cloud is a sign drawn for the band, not weather: it says nothing about humidity, and it marks only the bands near you (up to four), all at one height.
- **Two pilots at the same place and time do not see the same sky.**

## Reporting a problem

Open an [issue on GitHub](https://github.com/jlgabriel/xp-gliding/issues) saying what you did and what you saw, with your X-Plane and XPPython3 versions and the aircraft. Attach `XPPython3Log.txt` from your X-Plane folder: the plugin's lines start with `[xp-gliding]`, and the first one gives its version. If something goes wrong in flight, the plugin stops its effect, writes the error there, and its menu's first item reads *Enabled: stopped by an error*. A new flight or aircraft starts it again, and so does unticking and ticking *Enabled*.

A note on how the thermals feel is welcome too. The plugin has been tried on Windows, and by a pilot on Linux; a report from macOS, working or not, helps.

## More

[How it works](how-it-works.md) explains the thermals, the clouds and the lift behind what this guide describes, and the [documentation](README.md) has what was measured about X-Plane along the way.
