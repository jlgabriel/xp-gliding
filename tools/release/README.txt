XP-Gliding {version}
===================

Thermals for gliders in X-Plane 12: find them by reading the clouds, and climb
in them by hand. And mountain wave in the lee of ridges.

Its known limits are listed in the pilot guide.

Full pilot guide:
https://github.com/jlgabriel/xp-gliding/blob/main/docs/pilot-guide.md


WHAT YOU NEED
-------------

- X-Plane 12 (tried on 12.4.3 and 12.4.4, Windows 11; a pilot reports it working on Linux).
- XPPython3, the plugin that runs Python plugins in X-Plane:
  https://xppython3.readthedocs.io/
  Install it and start X-Plane once, so that it creates the folder
  X-Plane 12/Resources/plugins/PythonPlugins/
  With X-Plane 12.4 and XPPython3 4.8.0 or later you can also fly the
  Soaring Adventures. Their window with maps, its Import page, the Flight
  Computer and the Glide Computer need X-Plane 12.4.4. The rest works with
  earlier versions too.
- A glider. The Laminar ASK 21 that comes with X-Plane is the reference.
  Three of the nine Soaring Adventures are for the ASG29 B21 NG, a free
  download from x-plane.org.


INSTALLING
----------

1. Close X-Plane.
2. From this folder, copy these three items:

       PI_xp_gliding.py
       xp_gliding                (the whole folder)
       xp-gliding-cloud-styles   (the folder for cloud styles of your own)

   into:

       X-Plane 12/Resources/plugins/PythonPlugins/

   README.txt and LICENSE do not need to be copied.
3. Start X-Plane. The menu Plugins > XP-Gliding should be there.

Updating from an earlier version: delete the old xp_gliding folder first,
then copy the new one. Your settings are kept. Leave xp-gliding-cloud-styles
as it is, or copy the new one over it: your styles in it are kept.

Removing: delete PI_xp_gliding.py, the xp_gliding folder and the
xp-gliding-cloud-styles folder. Your settings are in
X-Plane 12/Output/xp-gliding/config.json, which can be deleted too.


A FIRST FLIGHT
--------------

1. Weather: fly by day, best from late morning to mid-afternoon, and turn
   off X-Plane's own cumulus clouds. The thermals follow the sun: weak and low
   in the morning, strongest around 1 pm solar time, none with the sun under 10
   degrees, and the first clouds late in the morning, lower than later on. The plugin draws its own
   clouds over its thermals, and X-Plane's clouds mark none of them. Wind is
   fine.
2. Aircraft: the Laminar ASK 21. The plugin does nothing on aircraft with
   engines, unless you choose Treat this aircraft as a glider in the menu,
   which is how a motor glider gets the thermals.
3. For the first climb, turn on Plugins > XP-Gliding > Training markers: a
   ring at your height shows where each nearby thermal is. Turn them off later
   and fly by the clouds.
4. Get airborne and fly towards a cloud, or choose Plugins > XP-Gliding >
   Put me near a cloud to start flying 1.5 km from one, heading for it.
   Check that the airbrakes are closed.
5. When the vario goes up, circle: a bank of about 30 degrees at 90-95 km/h
   works well in the ASK 21.
6. For sound, turn on the AUDIO switch on the ASK 21's panel: X-Plane's own
   audio vario hears the plugin's thermals.

Everything is ready out of the box: no file to edit and nothing to set in
X-Plane's thermal settings.

Or let the plugin set it all: Plugins > XP-Gliding > Soaring Adventures...
Santiago: First Triangle takes you up behind the tug with a short task, and
Bishop: First Wave starts in the air in front of a mountain wave.


THE MENU (Plugins > XP-Gliding)
-------------------------------

- Enabled: the plugin on or off.
- Oxygen for the pilot: turn it on before you climb high, in wave above all,
  or X-Plane's hypoxia blacks the screen out. Off at the start of every
  flight.
- Training markers: show where the thermals are.
- Marker ring size: large (6 m high), medium (4 m) or small (2 m). A smaller
  ring hides less of the landscape when you circle inside it.
- Look at the clouds from above: a view 20 km over the clouds, looking
  straight down. Choose it again to come back.
- Put me near a cloud: start flying 1.5 km from a cloud, heading for it.
- Soaring Adventures...: nine prepared flights, each with its card. Fly
  Adventure ends the flight you are in and loads the glider, the place, the
  hour, the wind and the sky; your own settings come back with your next
  flight. Import makes a flight of a Sim Soaring Club package: leave it in
  your Downloads folder as it comes, not unzipped.
- Kind of flight: a normal flight (the default); X-Plane's sky, where
  X-Plane draws the clouds and the plugin puts its thermals under them; or a
  hotspot flight, with thermals only where a file of hotspots from
  thermal.kk7.ch says pilots find them. Put the file in
  X-Plane 12/Output/xp-gliding/hotspots/ and restart X-Plane.
- Day: a whole day at once: Easy, Typical, Demanding, Weak and low, or Blue
  (the same thermals, no clouds to read).
- Thermals >
  - Thermals: the lift on or off.
  - Sky: wide thermals (the default, easiest), medium, or narrow (hardest).
  - Strength of the day, Depth of the thermal layer: stronger or weaker
    thermals (at the best time of the day), higher or lower clouds.
  - Seed of the sky: another arrangement of thermals.
  - Daily cycle: the thermals follow the sun, and are low in the morning.
    Off: the same strength and depth all day.
  - Good and bad areas: more and stronger thermals in some areas, fewer and
    weaker in others, so where you fly matters. Off by default.
  - Thermals follow the wind.
  - Streets in wind: with a firm, steady wind (from 8 kt, full from 18) the
    thermals line up along it, with sink between the rows. Climb near the
    base, fly along the row, slow in the lift and faster between.
  - Sunny slopes, blue days only: in the hills, part of the thermals
    come from the slopes that face the sun. Look just downwind of them. Off
    by default, and only with Day > Blue.
  - Wing feel: how much a thermal lifts the wing that is in it, which tells
    you the side it is on.
  - Then four switches, off by default: Sharper thermal edges (a jolt into and out of
    lift, bumps at the edge, a ring of sink, more sink between thermals),
    two about the wind, and Cloud base from X-Plane's weather (the clouds'
    height from the weather you fly, in place of the depth).
- Mountain wave >
  - None (the default), or from Weak to Strong: lift in bands in the lee of
    a ridge, with 15 kt of wind or more across it. Over the Sierra Nevada at
    Bishop, California, or with Wave over any terrain wherever there are
    ridges. Fly it straight, nose into the wind.
  - Wave from X-Plane's weather, Wave over any terrain, Lenticular cloud:
    off by default. The last one marks each band near you with its cloud.
- Clouds >
  - Cumulus clouds: turn them off if you like.
  - Cloud style: how the clouds look, like a livery. Standard is the
    default; the three VR styles do not turn as you tilt your head in VR;
    your own styles go in xp-gliding-cloud-styles.
- Instruments >
  - Soaring HUD (the default), Flight Computer, Glide Computer or None. The
    Flight Computer is a window with a map of your track, larger readings
    and tasks: put SeeYou CUP files, or the Sim Soaring Club's flight plans
    (.pln, height limits included), in X-Plane 12/Output/xp-gliding/tasks/
    and choose a task in its TASK tab. An empty folder gets an example task,
    a 29.5 km triangle from Tobalaba, Santiago, Chile. The Glide Computer is
    the same window with the functions of Condor 3's flight computer:
    GLIDE, INFO and THERMAL screens (THERMAL close in, its track coloured by
    climb), Condor's map colours, and commands to bind to keys (XP-Gliding
    computer).
  - Units: metric (m/s, m and km/h) or aviation (knots, feet and nautical
    miles), for both instruments.
  - Speed unit: km/h or knots, as your glider's airspeed indicator, whatever
    Units is.
  - MacCready: the climb you expect in the next thermal, for the speed to
    fly (STF) on the HUD and the computers.
  - X-Plane's audio vario: X-Plane's own audio vario, for gliders without an
    AUDIO switch on the panel.
- Aerotow >
  - Tow route, Tow release height: in X-Plane's aerotow the plugin flies
    the tug, out and then left (the default), on a circuit or straight out,
    levels off at the release height and says when to release. X-Plane's
    tug pilot leaves it to X-Plane.
  - Tug's wake on the glider: X-Plane's wake turbulence softened while on
    tow.
  - Our tow rope: a rope that hangs and trails, in place of
    X-Plane's straight line. The pull stays X-Plane's.
- Winch >
  - Our winch driver, Winch cable length, Cable break practice: in
    X-Plane's winch launch the plugin drives the winch from the moment you
    release the wheel brake, with a weak link, the cable's length, and a
    cable break to practise if you like.
- Treat this aircraft as a glider: for a motor glider, remembered by its file.
- Read X-Plane's weather: says what the plugin understood of the weather
  set in X-Plane, in the two greyed lines under it, and whether it suits
  the kind of flight you are in.
- The two switches about the wind are best left off.

Your choices are saved for the next session.


SOMETHING WRONG?
----------------

First look at the last line of Plugins > XP-Gliding: it says what the
plugin is doing, or why there are no thermals. The pilot guide has what to
do for each case.

If that does not help, open an issue at
https://github.com/jlgabriel/xp-gliding/issues saying what you did and what
you saw, your X-Plane and XPPython3 versions and the aircraft, and attach
XPPython3Log.txt from your X-Plane 12 folder.


License: GPL-3.0-or-later (see LICENSE).
