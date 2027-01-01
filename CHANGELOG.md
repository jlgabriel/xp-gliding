# Changelog

What changes for a pilot in each version. Each release on [GitHub](https://github.com/jlgabriel/xp-gliding/releases) has the zip and the same notes, with how to update.

## Unreleased

- **Soaring Adventures: prepared flights, ready to fly.** *Soaring Adventures...* in the menu opens a window with the prepared flights, each with its card: a map, the ground along the flight and tips. *Fly Adventure* loads the glider, the place, the hour, the wind and the plugin's settings, and *Fly again* starts it over. Your own settings come back with your next flight. In *Bishop: First Wave* the ASK 21 is in the air east of the Sierra Nevada, in a 30 kt wind, with the first band of mountain wave and its lenticular cloud ahead; the flight waits paused until you take the stick. In *Santiago: First Triangle* it is on the runway at Tobalaba behind the tug, with a 29.5 km task round two hills already in the Flight Computer; the start counts once you are off the tow, and the computer says *START after release* until then; at the end the card shows the points you reached on its map, how far you came, the time from the start line and your height when you left the first hill. Seven more, five of them with a task, each ask one thing of you in flight: *Bitterwasser: The Long Way Home* along cloud streets, *Vitacura: The Blue Foothills* over sunny slopes with no clouds, *Saint-Auban: Three Equal Sides*, *Minden: The Return Ticket* over a ridge and back, *Omarama: The Next Band* from one band of wave to another, and *Bariloche* twice over, with the lens-shaped cloud and without it. Bitterwasser, Minden and Omarama are for the ASG29 B21 NG, which is installed apart, in any folder under `Aircraft/`. The window shows them from the first to fly to the hardest. Where the flight is so high that you need oxygen, the small window says so while the flight waits for you. You can add adventures of your own in `Output/xp-gliding/adventures/`, with no new version of the plugin: [Making a Soaring Adventure](docs/making-adventures.md). It needs X-Plane 12.4 and XPPython3 4.8.0.
- **Sim Soaring Club tasks as adventures.** The *Import* page of the Soaring Adventures window lists the club's packages in your Downloads folder. Click one and its card shows the flight it makes: the task, the airfield, the day, the wind, the thermals and the clouds, and for each whether it was read, interpreted or estimated. *Import & Fly* takes you to the runway behind the tug; the adventure stays in *My Adventures*. If X-Plane does not have its airfield, the card offers to begin in the air, just before the start line: [how it is done](docs/making-adventures.md#from-a-sim-soaring-club-task).
- **The tug and the rope through a hitch.** When X-Plane stopped for a moment during a tow, the tug could run ahead and then fall behind by several metres, and the rope went slack and whipped taut; the second after a pause could do it too. The tug, the winch and the rope now keep the glider's own time.
- **The vario in turbulence.** X-Plane's gusts change the airspeed, and the vario read each one as height won or lost. It now leaves them out, on the HUD and on both computers, and so in `NET`, `STF`, the averages and the centring arrow. In smooth air it reads as before.
- **Turbulence no longer clears the map's track.** A sharp gust was taken for a glider moved to another place: the track, `E`, the thermal's average and the centring arrow started over, and a start line crossed at that moment could be missed.
- **`NET` above 170 km/h.** The glider's sink stayed at that of the polar's fastest measured speed, so in a dive `NET` showed sink that was the glider's own. It now grows with the speed.
- **`ReqE` counts from the same height as `DDH`:** the zone's minimum when a PLN task sets one higher than the target's elevation.
- **A PLN task with a damaged point is refused,** and the list of tasks says why. Before, it was loaded without that point, as a shorter task.
- **A start crossed just before a pause, or just after one, counts,** also in a task loaded in the pause. Moved over the line in a pause, it does not.
- **A new flight begins the task again,** not yet started and without the last flight's times.
- **The map's + and − in VR.** Pressed with a VR controller they did nothing: the hand's shake was taken for a drag. The button that follows the glider had the same fault.
- **MacCready up to 7.5 m/s** with the commands; the menu goes to 5.
- **A task being flown is not lost by one click.** Once you have started, choosing another task or pressing *Clear* asks first, with the name of the task you would lose and of the new one. Before the start one click still does it. If the new task cannot be loaded, yours goes on as it was. When the list moves because the task above it has changed, a click in that moment is not taken, so it does not load the wrong one.
- **One reading from X-Plane that is not a number** no longer leaves the vario without a figure until the next flight.
- **An instrument in the cockpit can show the Glide Computer's work,** with no window of XP-Gliding's open. [How it works](docs/how-it-works.md) says how, for who makes one. [XP-Soar](https://github.com/jlgabriel/xp-soar), an instrument for the cockpit, follows the task you load here.
- **A settings file with a mistake in it is kept,** as `config.json.bad`, when X-Plane starts and the plugin cannot read it. Before, your next choice in the menu wrote over it. One saved by Notepad with its mark at the beginning is now read.
- **Released from the tow just off the ground in a cross wind, the tug climbs straight ahead to 120 m before it turns,** as from any low release. It could bank 30 degrees a few metres up.
- **The HUD keeps the averages of your last thermals when the wind changes in a step.** X-Plane gives its wind in steps, and each cleared them.
- **No jolt when you untick *Thermals* inside one with *Sharper thermal edges* on.**
- **With time sped up, clouds no longer fill for too long.** At 4x a new one could get nearly four times its share.
- **In a hotspot flight in wind, the clouds of the hotspots you drift to appear while you circle,** not up to half an hour later.
- **Four options lose the word *trial* in the menu:** *Sunny slopes, blue days only*, *Wave from X-Plane's weather*, *Wave over any terrain* and *Lenticular cloud*. They do what they did and are still off by default.

## 2.13 — 2026-12-24

- **Near clouds are drawn in front of far ones.** Small far clouds could show stuck on the face of big near ones, most of all along a street: X-Plane draws the clouds of a plugin in an order of its own, which changes from one moment to the next. The plugin now draws them all as one X-Plane object, with a set of particles for each distance, which X-Plane does draw in order. Between two clouds at nearly the same distance, a small patch of the farther one can still show over the nearer one's base.
- **Lenticular clouds too:** a nearer one is drawn in front of a farther one. Between a lenticular and a cumulus the order is still X-Plane's own.
- **A flight begun again has the same thermals in the same places.** Restarted with the same glider, at the same place, hour and wind, a flight kept its sky where the last one's wind had carried it: a few hundred metres after two minutes, some 15 km after an hour in 8 kt. Each new flight now begins with its sky in place, as loading another glider already did. *Put me near a cloud* goes on in the sky you are flying.
- **A cloud style whose emitters do not follow the clouds' feed rate is no longer drawn:** the standard style is drawn in its place, and X-Plane's `XPPython3Log.txt` says why. The nine styles that come with the plugin look as they did.
- **What a script sets is no longer saved with your next choice in the menu.** Settings changed through the plugin's datarefs could end up as yours for good.

## 2.12.2 — 2026-12-23

Fixes from an outside review of 2.12.1, most of them for *Mountain wave*.

- **Two short gaps in X-Plane's wind are not taken for one long one.** Wind that came back for a few seconds between them could go unnoticed, and the streets then went as if there had been none for half a minute.
- **Lenticular clouds with the wave from X-Plane's weather.** With *Wave from X-Plane's weather* on, the clouds were placed up by the jet, at 7500 to 9000 m, where the wave no longer lifts, so on classic wave days there were few or none. They now stand at the top of the air that holds the wave, about 5000 to 5700 m at Bishop, one for each band near you. The columns of the wave's training markers now end there too.
- **Bands and lenticulars over a valley with a higher range beyond it.** Over any terrain, north of Bishop the White Mountains, higher than the Sierra, hid the marks and the clouds over the valley between them. The lift was there all along.
- **A valley's own wind no longer keeps the wave off.** Over any terrain, when the wind in the valley blew from another side than the wind at the crest, the menu could say *the crest's wind blows 33 deg off the plan's: no wave* for as long as that weather held. The ground is now read again along the crest's wind.
- **No false lift or sink far above a trapped wave,** which a very strong inversion under a high jet could give near 10 km.
- **Lenticulars pause and speed up with the simulator.** At 4x they could fade out and come back when they appeared, and a pause at that moment left them thin.
- **Moving X-Plane's clock by up to two minutes keeps the thermals from the slopes.** Moved back, some slopes went without theirs until the clock caught up, and the next ones could stand off their slopes if the wind had changed.
- **A new flight at the same place asks again for ground that X-Plane did not give in the last one,** for *Sunny slopes*.

## 2.12.1 — 2026-12-23

Fixes from an outside review of 2.11 and 2.12. The first two are for *Sunny slopes*, which is off by default.

- **Thermals from the slopes stand by their slopes in a flight begun again.** After loading another glider, or restarting the flight in another wind, some of them could stand where the last flight's wind had taken them, up to a few kilometres off. The thermals are now worked out again from the new flight's wind.
- **One point of ground that X-Plane does not give at once no longer holds up the rest.** The plugin could go on waiting for ground it already had: the training markers stopped being brought up to date, and a sky chosen in flight never came. The lift itself went on.
- **Streets go when X-Plane has no wind at all.** With every layer of wind taken out of X-Plane's weather in flight, they stayed for the rest of it. They now fade as in a calm, once there has been no wind for half a minute, so that a short gap in X-Plane's weather leaves them alone.

## 2.12 — 2026-12-22

- **Thermals from the slopes in the sun, on trial.** In the hills on a blue day, part of the thermals come one after another from the slopes that face the sun: the east ones in the morning, the west ones in the afternoon, none in particular with the sun high. Look just downwind of the slope, up to about 1 km. The plugin reads X-Plane's own ground, with nothing to download. In wind these thermals live less, 5 to 7 minutes at 10 kt, so they stay near their slope, and the sky as a whole has as much lift as before. Off by default: *Thermals → Sunny slopes, blue days only (trial)*, or `xp_gliding/slopes/toggle` on a key, with *Day → Blue*, *Daily cycle* on and *Good and bad areas* off. Unticked, the sky is the same as in 2.11. [Slopes in the sun](docs/pilot-guide.md#slopes-in-the-sun) in the pilot guide says how to use them.

## 2.11 — 2026-12-22

- **Streets in wind.** With a firm wind of steady direction, the thermals line up along it under rows of cumulus, with sink between the rows, so you can fly a long way straight ahead, taking height from each lift instead of circling. None under 8 kt of wind, full streets from 18, on average 2.8 times as far apart as the day is deep: 5.6 km with a 2000 m day. The rows wander, break and start again, and when the wind changes the new ones form as thermals are born: no thermal or cloud moves. There are as many thermals as before, as wide and as strong, and in light wind the sky is the same as in 2.10.1. On by default: *Thermals → Streets in wind*, or `xp_gliding/streets/toggle` on a key. Not in X-Plane's sky or a hotspot flight. If you have never flown one, [Flying a street](docs/pilot-guide.md#flying-a-street) in the pilot guide says how.
- **No hitch when the sky is made again in flight,** as when you choose another day: X-Plane was asked for the ground under every thermal in one frame, up to 72 ms in a test. The far ones are now read a few at a time, and the same test takes 3.6 ms.
- **The glider's mark goes with the view from above.** Leaving that view for another with X-Plane paused left the white mark in the middle of the screen until the pause ended.

## 2.10.1 — 2026-12-17

Fixes from an outside review of 2.10, for the final glide and for VR.

- **`TTG` counts the climb to a minimum height on the way.** With the target moved ahead along a PLN task, a point on the way that must be passed above a minimum height was left out: `TTG` could say you would reach the finish sooner than the point before it. It now adds the most climb the route needs, at `MC`, and the header says which point needs it, as *1 needs +124 m* in red. With `MC` at 0 and a climb needed, `TTG` shows `--`. `DDH` is as before, the height you arrive with without climbing.
- **The header says when the glide passes below a point on the way,** as *56 m under 1*: without climbing, you would pass point 1 that much below its elevation in the task's file. It is a warning only and adds nothing to `TTG`.
- **GLIDE shows the speed `DDH` is worked out at,** as *DDH at 117 km/h* above `MC`. It can differ from `STF`: `STF` answers to the air you are in, and this one to the wind along the first leg, faster into a headwind. Fly `STF` against a strong headwind and you arrive lower than `DDH` says.
- **No arrival at a finish already taken.** After FINISHED, `DDH` and `TTG` went on counting the way back to the finish. They now show `--`, and work as usual with the takeoff as the target.
- **The computers in VR get over two faults.** If X-Plane refuses to move the window into or out of the headset, the plugin tries again, up to three times, where the computer stopped for the rest of the session. If the page stops asking for its readings after the move, it is reloaded once.
- **A position that is not a number clears the readings worked out from it,** instead of leaving the last ones on the screen.

## 2.10 — 2026-12-16

- **MacCready and speed to fly.** Set the climb you expect in the next thermal, and the HUD and both computers show the speed to fly for it between thermals: slower where the air rises, faster where it sinks. Arrows point down to fly faster and up to fly slower. The setting, 0 to 5 m/s, is in *Plugins → XP-Gliding → Instruments → MacCready*, or on keys bound to `xp_gliding/maccready/up` and `down`; it starts at 1 m/s and is saved. It needs a glider whose polar has been measured: the Laminar ASK 21, the ASG29 B21 for X-Plane 12 and the ASG29 B21 NG. See *Speed to fly* in the pilot guide.
- **Final glide on the Glide Computer.** `DDH`, the height you would arrive with at the target, and `TTG`, the time to it, were `--` until now. They follow the task leg by leg at MacCready's speed, in the wind at the glider, and the glide-slope bar down the right edge shows `DDH` too. There is no safety margin in them, and hills on the way are not counted.
- **The Flight Computer and the Glide Computer in VR.** Their window stayed on the monitor, grey, and never reached the headset. It now goes into the headset with VR, and back to its place on the monitor after it.
- **The HUD no longer stays on with a computer.** With both on in the saved settings, the plugin started with the two of them, though the menu offers one instrument at a time. The computer now stays and the HUD goes.
- **Truer netto at speed.** The ASK 21's polar now reaches 170 km/h; at that speed its netto read up to 2 m/s low. The ASG29's was flown again, up to 175 km/h, and the NG has one of its own, as it sinks less at high speed and in a turn.
- **Speed unit.** *Instruments → Speed unit* sets km/h or knots for the speeds alone, so they read as your glider's airspeed indicator does: the ASK 21's is in km/h, the ASG29's in knots.
- **A tutorial for flying mountain wave:** [Flying mountain wave: a first flight](docs/wave-tutorial.md) takes a pilot who has never flown wave from setting up the day at Bishop to a climb in the band: oxygen, reading the lenticulars, flying along the band nose into the wind, the common mistakes and leaving the wave safely.

## 2.9.4 — 2026-12-13

- ***Lenticular cloud (trial)* puts a lens over every band near you, not only the strongest.** Each band of a trapped wave within reach (about 30 km along the wind) gets its own lens, over its strongest stretch, up to four; at Bishop that is usually three, one behind the other downwind of the Sierra. Each stays put as you fly, as the single lens did, and a band that comes into reach gets one in a couple of seconds.
- ***Read X-Plane's weather* checks the weather for the kind of flight you are in.** In a normal flight it said *To change: no cumulus layer: set one*, which is what *X-Plane's sky* needs, not a normal flight, where the plugin draws its own clouds and X-Plane's cumulus mark no thermal. It now says *Fits a normal flight*, or asks only for no rain and none of X-Plane's cumulus, and adds when the weather would also suit X-Plane's sky. In X-Plane's sky nothing changes.

## 2.9.3 — 2026-12-13

- **A lenticular cloud over the wave** (on trial, off by default): *Mountain wave → Lenticular cloud (trial)*. One smooth white lens, about 6 km along the ridge and 2 km across, stands still over a trapped wave's band, where the air is lifted most, so the climb is upwind of it, about a quarter of the bands' spacing (some 3.5 km at Bishop). It forms in a couple of seconds, stays put as you fly, and goes when the wave does; it works with *Thermals* and the training markers off too, and does nothing in *X-Plane's sky*. The plugin reads no humidity, so the cloud is a sign for the band, not weather. Its puffs are round, white and turned at random, so it does not turn with your head in VR. First made by Astra 6.3 (ChatGPT), finished in XP-Gliding.

## 2.9.2 — 2026-12-12

Fixes from outside reviews of 2.9 and 2.9.1, for flying the mountain wave.

- ***Wing feel* is for the thermals only.** It multiplied the mountain wave's roll too: at *Strong (x5)*, five times what the wave's smooth bands give. The wave now rolls the wing as physics gives it, whatever the setting, and *Sharper thermal edges* no longer reacts to crossing a wave band.
- **A wave flight in X-Plane's sky asks nothing of X-Plane's clouds, at any time.** 2.9.1 stopped reading X-Plane's clouds with *Thermals* unticked, but with a cloud map already in use the plugin still prepared the next half hour's thermals two minutes before it, and asked about X-Plane's clouds 360 times to place them. It now holds the map's thermals back while *Thermals* is unticked. Ticked again, it first asks where they are a few at a time, then the thermals under X-Plane's clouds come back, about a second later, with no hitch. The wave flies on throughout.
- **The pilot guide says where the ridge's band marks fall short.** With *Wave over any terrain* off, the single ridge at Bishop does not know the ground under its rings: low down, near the Sierra, some stand where little lift is left, or under the ground.

## 2.9.1 — 2026-12-12

Fixes from an outside review of 2.9, for flying the mountain wave.

- **The band marks show the lift you will meet there.** Over the terrain, a ring was coloured by the wave aloft, without the fade into X-Plane's own lift near the ground: low over the Owens Valley most rings stood where the lift was under 0.5 m/s, some of them under the ground. Each ring now has the lift a glider meets at it, also while new bands ease in, and rings with less than 0.5 m/s are not drawn. The same goes for the diamonds on *Look at the clouds from above*. High up nothing changes.
- **A wave flight in X-Plane's sky no longer reads X-Plane's clouds.** With *Thermals* unticked, the plugin stopped placing thermals but still read X-Plane's cloud map and asked about its clouds hundreds of times. It now leaves them alone until *Thermals* is ticked again, and the thermals come back without a new flight. The wind, the weather and the wave are read as before.
- **The wave over any terrain says when the wind is too weak.** With under 7.5 kt of wind it does not read the ground, and the menu's last line said *probing the ground* for good. It now says *wind under 7.5 kt, too weak to survey the ground*, and says so too when no ground is loaded to read.
- **The pilot guide is right about *Thermals*:** unticked, XP-Gliding's own clouds go too, not only the lift.

## 2.9 — 2026-12-12

- **Mountain wave.** A new submenu, *Plugins → XP-Gliding → Mountain wave*: smooth lift in bands in the lee of a ridge with the wind across it, flown straight rather than circled, at the strength you choose, from 1 to 6 m/s at its best, with sink between the bands. *None*, the default, is no wave. Out of the box it stands over the Sierra Nevada west of Bishop, California, with the air over the ridge set by hand: whenever X-Plane's wind blows 15 kt or more across the crest, bands about 15 km apart, the first about 7 km downwind of the crest. The bands stand still over the ground, and near the ground X-Plane's own lift and sink over the slopes take over. See *Mountain wave* under *The menu* in the pilot guide.
- **Wave from X-Plane's weather** (on trial, off by default). The winds and temperatures of the weather you fly decide the wave: a wind that grows fast enough with height holds it down in bands, spaced by the wind; one that does not lets it go up over the ridge, its lift high above and close downwind of the crest. Its strength follows the wind across the crest, and it needs stable air over the crest; the menu's last line says what the wave is, or why there is none. When the weather changes the wave, the old one fades into the new over 5 s.
- **Wave over any terrain** (on trial, off by default). The bands come from the ground itself wherever you fly: the plugin reads X-Plane's terrain along the wind, 80 km upwind of you and 20 km downwind, and each rise and drop makes its own bands, adding where they fall in step. It reads the ground again as you fly on or the wind turns. With the wave from X-Plane's weather it was flown by hand across the Andes at 33° S, from the main band over the foot of the range to the next one, about 18 km further east.
- **The training markers show the bands:** a line of rings at your height along each of the first bands, where its lift is best, coloured by that lift. On *Look at the clouds from above* they are diamonds.
- **Oxygen for the pilot,** second in the top menu: it holds the height your pilot feels at 8000 ft at most, as a mask would, since X-Plane's hypoxia blacks the screen out within a minute or so at wave heights in a glider with no oxygen. It is off at the start of every flight: turn it on before you climb.

## 2.8.2 — 2026-12-10

A suggestion from a pilot on the forum.

- **Wing feel: the wing in a thermal rises so you can see it.** Flying past a thermal's core, the wing on its side was lifted as much as physics says, about 3° across the edge: felt in a real glider, hardly seen in a simulator (a pilot on the forum noticed). *Plugins → XP-Gliding → Thermals → Wing feel* multiplies that roll: *As physics gives it* (x1, as before), *Noticeable* (x2, the new default), *Marked* (x3) or *Strong* (x5). The wing that rises banks the glider away from the thermal, as in a real glider: turn towards the rising wing. The climb is unchanged, and so is the roll that keeps a climbing turn from overbanking.
- ***Marker ring size* moved to the *Thermals* submenu,** after *Wing feel*: it is set once, and the top of the menu keeps what you use in flight. Its setting is the same.
- **Linux.** A pilot reports XP-Gliding working on Linux; the pilot guide says so.

## 2.8.1 — 2026-12-09

- **The tow rope no longer goes wild in the air.** X-Plane's tow line is elastic, and its length breathes a little through the tow. When it shortened during a frame, our rope snapped straight and was thrown metres out the next frame, worst at low frame rates: in VR, at about 36 frames a second, 30 cm of breathing was enough. On the runway it looked right. It now stays nearly straight through the tow, hanging under a metre.

## 2.8 — 2026-12-09

Two suggestions from a pilot on the forum.

- **Marker ring size.** *Plugins → XP-Gliding → Marker ring size* sets how tall the training markers' rings are: large (6 m, as before, and the default), medium (4 m) or small (2 m). Circling inside a ring, a smaller one hides less of the landscape. The columns are unchanged, and the choice is saved.
- **On the runway the tow rope's slack lies downwind.** It always curved to the right of the line to the tug. With 1 m/s (2 kt) or more of wind across the runway it now curves to the downwind side; in less wind, to the right as before.
- **X-Plane's notices can be closed with the HUD's window there.** The HUD told X-Plane whether its window was shown ten times a second, and X-Plane's own windows lost their clicks: the notice at the start of an aerotow could not be closed with *Understood*. It is now told only when it changes.

## 2.7.1 — 2026-12-09

- **No more stutter every half hour.** At each half hour of the sim's clock the plugin loaded the next 30 minutes' thermals in a single frame: 35 ms on the default day, over 100 ms on a shallow one. They are now loaded over the two minutes before, a few milliseconds a frame.
- **The tug, the winch driver and our tow rope follow X-Plane's time acceleration.** At 2x the tug flew at half its speed for the glider, 50 km/h, under the ASK 21's stall. Under 19 frames a second, where X-Plane slows its clock, it flew faster than the speed it reported. They now move in simulated time, as the glider does.
- **A PLN file in an encoding that cannot be read no longer stops the Flight Computer,** or the plugin's start if it was the saved task. It is listed with a note, like any file that is not a task.

## 2.7 — 2026-12-08

- **X-Plane's sky: thermals under X-Plane's own clouds.** A new kind of flight, *Plugins → XP-Gliding → Kind of flight → X-Plane's sky*, at low, medium or high difficulty. X-Plane draws the clouds and owns the weather; you set the day in X-Plane's weather window as for any aircraft, and the plugin reads it and lays its thermals out in it. Their top is X-Plane's cumulus base, all day. Their strength comes from *Climb Rate under Cumulus Clouds* if you set it, or from the difficulty if you leave it at 0. The plugin reads where X-Plane draws its cumulus from the cloud map X-Plane sends, and has thermals born under them, with blue thermals between. In wind the thermals drift with the air and X-Plane's clouds run ahead of them, so an older thermal is on its cloud's upwind side, and windy days have shorter thermals. A change of the weather in flight makes a new sky once it has reached the glider. The menu's two greyed lines say what was read, and what to change if the weather is outside what the mode has been tried in: one cumulus layer, *Few* or *Scattered*, its base 500 to 3500 m above the ground. It is a sky to fly, not a forecast, and its numbers are first guesses from a few hand flights. See *X-Plane's sky* in the pilot guide.
- **Look at the clouds from above.** A new view, 20 km over the clouds, looking straight down, with a glider shape where you are. With *Training markers* on it also shows the thermals within 10 km.
- **Read X-Plane's weather.** Says back what the plugin understood of the weather set in X-Plane, in any kind of flight.
- **A shorter menu.** The long list of about 30 items is now 13: what you use in flight at the top (*Enabled*, *Training markers*, *Look at the clouds from above*, *Put me near a cloud*), then *Kind of flight*, *Day*, and a submenu for each subject: *Thermals* (the switches that change the air last, after a line), *Clouds*, *Instruments* (with *Units* and *X-Plane's audio vario*), *Aerotow* and *Winch*. No label says *(experiment)* any more. Every item does what it did, and its command, dataref and saved setting are the same, so your key and joystick bindings still work. See *The menu* in the pilot guide.
- ***Towards the clouds* is gone from *Tow route*; *Out, then left* is the default.** Chasing clouds, the tug could change thermal several times and end far from the field without circling one; the routes over the ground are flown the same every time. A saved *Towards the clouds* becomes *Out, then left*.
- **Blue thermals as wide as the sky's.** In the wide and medium skies the thermals without a cloud were much narrower than the rest, and an ASG29 never climbed in them. They now take the sky's width, and fewer of them are kept, so they lift as much air as before and the sink between thermals is the same.
- **A wide thermal has a core you can find.** A thermal two or more times Allen's width had a flat top a few hundred metres across, so the vario and the HUD could not tell you which way to move. Its core is now as narrow as Allen's and stronger, with the same air lifted in all. Marker colours read a little higher for the same climb.
- **Thermals in deep valleys strengthen all the way up,** instead of holding the same lift through a band as deep as the valley. Over a ridge near the base the sink between thermals is no longer the sink of low down.
- **The edges' bumps follow X-Plane's time acceleration:** at 2x or 4x they no longer read two to four times steeper.
- **With *Sharper thermal edges*, no more lift around a thermal near its top:** in the last tenth below the top its ring of sink turned into a weak ring of lift.
- **Netto for the ASG29 B21 in its X-Plane 12 conversion,** plain and NG, from a measured polar.
- **A cloud layer that is not a number no longer stops the plugin.** At exactly UTC+12 the sky no longer starts over every few frames, and UTC+13 reads as +13.

## 2.6.2 — 2026-12-04

- **The winch's power no longer jumps on the ground run.** Holding the pull under the weak link, the driver could cut the power nearly to nothing, faster at a higher frame rate, then give it all back in a single frame: 0.5 to 207 bhp at 120 frames a second. It now comes back up as it rose after "all out!", and is cut the same way at any frame rate.
- **The tug no longer flies its circuit at the height of the grass.** Released a few metres after lift-off, it turned away at 30° of bank 6 m over the ground and flew its whole circuit there. Released low, it now climbs straight ahead to 120 m before turning away, and climbs to its circuit's height on the way back.
- **The tug lands on a runway that slopes down.** It held the height of its touchdown point over the runway, went round again and again, and never landed.
- **The tug no longer jumps up as it goes round again or over a steep hill.** Low after a missed landing it was put 45 m higher in a single frame. Under its height over the ground it now climbs back to it.
- **A traffic plugin that takes X-Plane's AI aircraft during a tow gets the tug,** within a second. Before, both moved it.
- **A cable spent on the ground stays spent** when the plugin is turned off and on again, or a replay comes, in the seconds after the launch ended: it was taken up again as a new launch.
- ***Cable break practice* ticked or unticked while you wait on the brake** counts for that launch.
- **X-Plane's winch cable length comes back** for an aircraft that is not a glider and after an error, not only when the plugin is turned off. A cable under 400 m from `config.json` is said in the log.
- **An X-Plane without the winch's datarefs leaves only the winch to X-Plane,** not the tug and the wake too.
- **A tow route chosen from a dataref shows in the menu at once.**

## 2.6.1 — 2026-12-04

- **A winch launch that ended on the ground no longer starts again by itself.** With the glider stopped next to the cable's end, after a weak link broke on the ground run or a release there, the plugin took the same cable for a new launch: "release the wheel brake", "take up slack" and "all out!" again, with no cable on the glider.
- **The wheel brake put on again while the slack is taken up holds the winch.** Before, the driver went to "all out!" and full power 10 s later anyway.
- **A cable X-Plane lets go of is seen at any frame rate.** At 90 to 144 frames a second, in VR or on a fast screen, its last pull could count as a broken weak link.
- **"All out!" no longer drops the winch's power** for a moment before it rises.
- **The tug comes back to land over high ground.** A hill under its circuit higher than the circuit's height kept it circling there for good; it now comes down to 60 m over the hill and flies on.
- **With a traffic plugin that controls X-Plane's AI aircraft, X-Plane flies the tug,** and the plugin leaves it alone.
- **X-Plane's winch cable length is left alone while the menu says *X-Plane's own*,** and is put back when the plugin is turned off. A length set from a dataref counts at once.
- **The tug and the winch do nothing on aircraft with engines**, unless you choose *Treat this aircraft as a glider*.

## 2.6 — 2026-12-03

- **Tow routes: a tug that flies the tow you choose.** In X-Plane's aerotow the plugin now flies X-Plane's tug, with X-Plane's rope and its pull. It waits until you release the wheel brake, takes up the slack, lifts off at its own speed, stays low while you are still on the runway, then climbs at a steady 2.5 m/s at a tow speed for your glider (115 km/h for the ASK 21), not for the tug. Choose where it takes you in *Plugins → XP-Gliding → Tow route*: straight out, a left or right circuit over the field, out then left or right, towards the clouds (the default: it tows you to the nearest cloud worth flying to and circles under it), or one of these at random. *X-Plane's tug pilot* gives the tug back to X-Plane. You can choose it after the flight has loaded, while the tug waits on the runway. At the *Tow release height* (300 to 900 m, 600 m by default) it levels off and says so; 45 s later it rocks its wings, and 30 s after that it releases you itself. Then it flies a circuit, lands on the runway it left from, and taxis off it to park beside it, out of your way.
- **Less of the tug's wake on tow.** X-Plane's wake turbulence behind the tug can throw the glider about on the take-off. While on tow the plugin now scales the wake on your glider to a quarter, or to none, from *Tug's wake on the glider* in the menu, and brings your own setting back after you release. *X-Plane's, in full* leaves it alone.
- **A winch driver for X-Plane's winch launch.** X-Plane's winch reels in at its set speed until its power runs out, so an ASK 21 reached 192 km/h with 12 kN on the cable. The plugin now drives it: the winch waits until you release the wheel brake, then you hear "take up slack" and "all out!", and the driver keeps you near your glider's winch speed (108 km/h for the ASK 21) and eases off near the top. The cable has a weak link, 1.5 times the glider's weight, that breaks if the pull stays over it, and the hook lets go by itself with the cable steeper than 75°. *Cable break practice* breaks the cable once, at a random height, in each launch. *Winch cable length* sets the cable at 800 to 1500 m, or leaves X-Plane's. *Our winch driver* in the menu gives the winch back to X-Plane.

## 2.5.1 — 2026-11-29

- **Clouds grow from their core and shrink back to it.** A forming cloud started as a few single puffs scattered through its whole size, and a dying one left its last puffs loose where its edges had been: small round puffs around the clouds. A forming cloud now starts at about a third of its size around its centre and grows to full size over three minutes. As its thermal weakens it shrinks back toward its centre with the lift, so its outer puffs go first and the last ones left are near the centre. This works with every cloud style, your own included.

## 2.5 — 2026-11-29

- **Three cloud styles for VR: *VR Smooth*, *VR Ragged* and *VR Grain*.** In VR the clouds of the other styles turn as you tilt your head: X-Plane turns each particle to face you, and the light and shapes painted in it turn too. The VR styles are many small, round, white puffs with nothing in them that can turn; a cloud's shape comes from where its puffs are, and its shade from their height. The three differ only in each puff's edge: smooth, uneven, or uneven with a faint grain. Choose one in *Plugins → XP-Gliding → Cloud style*.
- ***Standard* is the default cloud style again,** the first in the menu, in place of *Billow light*. If you have flown an earlier version, your settings file keeps the style you had.
- **A start or finish line counts the height where you crossed it.** A line with a height limit took the height of the first place read beyond it, up to a few metres from where you crossed it. The start's and the finish's times are the moment of the crossing too.
- **`E` starts over when you open the Glide Computer again.** After the computer was closed a while, `E` divided the whole time it was closed, up to ten minutes and more, until 30 s had passed.
- **A THERMAL screen that came by itself is no longer saved as your choice.** Moving or closing the window while circling, or switching to the Flight Computer, could make the Glide Computer open on THERMAL next time.
- **The cloud base from X-Plane's weather no longer climbs with the terrain.** Its second reading, a minute and a half after the first, added the ground climbed in between to the base, moving the clouds and the top of the lift up by as much.
- **A wind layer that is not a number no longer stops the plugin,** with *Thermals lean with the wind* or *Sky moves with the wind at the clouds* on (both experiments, off by default).
- **Flying near a pole no longer hangs X-Plane.** Above 80° of latitude the plugin asked for millions of tiles of sky at once.

## 2.4 — 2026-11-22

- **PLN soaring tasks in both computers.** Put a task's `.pln` flight plan in `Output/xp-gliding/tasks/` beside your CUP files: the Sim Soaring Club's tasks, and those made with the SSC Task Generator, WeSimGlide's Task Builder or B21 Task Planner, load and fly like a CUP task. The plugin reads what these tools write into the waypoints' names: the start and the finish, each point's elevation, its zone's size (a diameter, so the radius is half of it) and its height limits. The start is a line across the first leg, each turn point a cylinder and the finish the half cylinder beyond its point. The departure and destination airfields are the task's takeoff and landing, not task points. The weather that comes with a task (`.wpr`) is not read yet.
- **Height limits count.** A zone with a maximum or a minimum height counts only within it: a start line crossed too high is no start, and a turn point or the finish is taken once you are inside its zone and within its limits, so you can climb or descend into the band while inside. TASK shows each point's limits, the row under the strip shows those of the point you fly to, in red with TOO HIGH or TOO LOW while you are outside them, and the Glide Computer's header shows them in red after the target's name.
- **What a task asks that is not flown as written is said when it loads,** under the task's name: assigned areas (AAT) are flown as cylinders to be entered, and a minimum task time is not used.
- On the Glide Computer, a target's name that does not fit the header gives way to its limits, and TO: no longer slides out of sight in a narrow window.

## 2.3 — 2026-11-22

- **A tow rope you can see.** In X-Plane's aerotow the plugin draws the rope in place of X-Plane's thin straight line, which it hides while its own is drawn. The rope lies on the runway before the roll, nearly straight to the tug, and pays out as the tug takes up the slack; it goes taut on the roll and hangs a few metres once you are flying, more when the tug eases and less when it pulls; after you release it falls and trails behind the tug for a minute and a half. It is drawn 25 mm thick so it can be seen from the seat. Only the look changes: the tug, how it flies and its pull on the glider stay X-Plane's. *Our tow rope (experiment)* in the menu turns it off; on by default.
- In a replay the plugin's rope gives way to X-Plane's line, and a new flight starts without the last tow's rope.

## 2.2.1 — 2026-11-20

- **The Glide Computer comes back to THERMAL as you left it.** Going from THERMAL to the Flight Computer and back showed THERMAL in the header, but the map stayed at the Flight Computer's zoom and coloured the track by height. It now opens close in again, coloured by climb.
- **A move straight up or down starts the track and `E` over.** A change of height alone on X-Plane's map, with no move across the ground, kept the glide before it: `E` mixed the two heights and THERMAL drew the drop as a climb of hundreds of metres a second. The vario already saw it; now the track, `E` and the centring aid start over with it, as after any other jump.
- **THERMAL draws a stretch with no climb measured in grey,** where it took the colour of the stretch before and could make a strong climb look longer than it was. Its legend also stayed hidden after the track started over, until you changed screen.
- **A place that is not a number no longer stops the computer.** With a task loaded, an infinite place still stopped the Flight Computer for the rest of the session, and one that was not a number showed a distance of 20 015 km for a moment. The last distance and bearing stay until the next place read right.

## 2.2 — 2026-11-20

- **THERMAL colours the track by climb.** On the Glide Computer's THERMAL screen the track shows where you climbed and where you sank, on a fixed scale: red for 3 m/s or more down to dark blue for more than 1 m/s of sink (2 kt steps with aviation units). Each stretch is the total-energy climb flown along it, second by second. The other screens and the Flight Computer still colour it by height.
- **THERMAL always opens close in,** about 1 km across whatever the window's size, so the circles are big enough to read. GLIDE and INFO keep the zoom you leave them at.
- **The Glide Computer says when you have finished.** Its header shows FINISHED in green in place of TO: once the finish is taken; `tTime` and `tSpd` stay at your task's time and speed. Before, nothing said so.
- **Bigger glider and map symbols in both computers.** The glider is half as large again, and the zoom and follow buttons, the track's legend, the wind, the scale and the map's width are about a third larger, to read at a glance in flight.
- **A zone you have taken is easier to see** on the Glide Computer's map: as wide as the green ones still to come, and only a little fainter.
- **A screen chosen by clicking its name no longer flickers.** The page showed it at once, then for a moment the screen before it, from a reading asked for before X-Plane had the click.
- **A reading that is not a number cannot take a point of the task.** While a place or time briefly read as not a number, the start could be taken from inside its cylinder or across its line, and a finish line counted as crossed from far off its end; an infinite place stopped the computer's tick. Such a reading is now skipped, as a jump is.
- **`E` starts over when you are moved on X-Plane's map.** A short move the plugin did not see as a new flight kept the glide before it, and `E` mixed the two for up to 30 s.
- **The pilot guide says that `TAve` and `TGain` count total energy,** as the vario does, so the speed traded for height as you pull up into a thermal is not counted as climb. Nothing changed in the computer.

## 2.1 — 2026-11-20

- **The Glide Computer, a second computer.** *Instrument → Glide Computer* shows the functions of the flight computer in Condor 3, which many soaring pilots know, drawn over the plugin's own map. Three screens: GLIDE (distance and height over the target, glide ratio achieved and needed, speed made good), INFO (task time and speed, height above the ground, ground speed) and THERMAL (this thermal's climb and gain, the last four thermals' climb). The map uses Condor's colours: the zone you fly to red, the others green, the start red, yellow when armed and green once taken, yellow tags T, S, 1…, F, a heading tape along the top and the wind and the map's width in its corners. The target can be moved along the task, and back to the takeoff, to see distance and height to a later point. While you circle it goes to THERMAL by itself, and back to the screen you were on when you leave the thermal. New commands, with no key until you bind one, change the screen, zoom, the map's tiles and the target, in both computers. Arrival height and time to go need a polar and a MacCready setting, and come later. How it works: [pilot guide](docs/pilot-guide.md#the-glide-computer).
- **An example task to fly at once.** While `Output/xp-gliding/tasks/` holds no CUP file, the plugin puts `santiago-short-triangle.cup` in it when X-Plane starts: a 29.5 km triangle from Tobalaba airfield in Santiago, Chile, round Cerro Manquehue and Cerro San Cristóbal, with the default zones. Choose it in the Flight Computer's TASK tab. A folder with your own files is left as it is. How it works: [pilot guide](docs/pilot-guide.md#task).

## 2.0.2 — 2026-11-19

Documentation only: the plugin works as in 2.0.1.

- **The zip's `README.txt` is up to date.** It said *Sharper thermal edges* was on by default (it has been off since 1.1) and named items the menu no longer has. It now lists *Good and bad areas*, *X-Plane's audio vario*, *Instrument* with the Flight Computer and its tasks, *Units* for both instruments, *Cloud style* and *Hotspot flight*, and says the Flight Computer needs X-Plane 12.4.4 and XPPython3 4.8.0.
- **New pictures in the documentation,** taken in X-Plane 12.4.4 with the default settings, so the clouds are *Billow light*. The pilot guide shows the Flight Computer in X-Plane and each of its views, MAP, FLIGHT and TASK, and the menu with its *Instrument* submenu. [Cloud styles](docs/cloud-styles.md) shows all six styles over the same sky.

## 2.0.1 — 2026-11-19

- **The TASK tab lists your files when the Flight Computer opens on it.** If TASK was the tab you left open, the list could say there were no CUP files until you pressed ↻.
- **Every reading is checked, not only the ones behind the force.** A place, height, heading, time or wind that is briefly not a number while X-Plane loads is now skipped with the rest of that frame. Before, a place could stop the plugin until the next flight, and a wind stayed in the sky's drift and could take the thermals away for the rest of it. The force handed to X-Plane is also checked last, after it is worked out. `xp_gliding/bad_frames` counts such frames.
- **An odd CUP file cannot stop the Flight Computer.** A radius written with hundreds of digits stopped it for the session; it is now not read, and the default zone is used. A zone's radius is held to 1000 km.
- **The map keeps the last six hours of track**, as the plugin does, so a very long session does not slow the page.
- **A task cleared while the map is hidden no longer moves the map.** When you went back to MAP, it framed the task you had just cleared.

## 2.0 — 2026-11-19

- **The Flight Computer, a second instrument.** *Plugins → XP-Gliding → Instrument* chooses the Soaring HUD (the default), the Flight Computer or none. The Flight Computer is a window you can move and resize, with a strip of total energy, the 30 s average and the altitude, the simulator's local time, and two views. MAP is a topographic map that follows the glider, with the track flown coloured by height, the wind, zoom and a scale; its tiles come from OpenTopoMap over the internet, and without a network the glider and the track still draw on a latitude and longitude grid. FLIGHT has netto, the thermal's climb, height above the ground, airspeed and ground speed, the wind and the height to the cloud: the HUD's own readings, larger. Its place and size are kept, and a click in it leaves the keyboard with X-Plane. It stays inside X-Plane's window: X-Plane 12.4.4 draws a popped-out browser window wrong, so its pop-out button puts it back. It needs X-Plane 12.4.4 and XPPython3 4.8.0 or later; otherwise it is greyed out and the HUD stays. The menu's *Soaring HUD* item is now in *Instrument*, its command `xp_gliding/hud/toggle` works as before, and `xp_gliding/computer/toggle` does the same for the Flight Computer. *Units on the HUD* is now *Units*, for both instruments. How it works: [pilot guide](docs/pilot-guide.md#the-flight-computer).
- **Tasks in the Flight Computer.** Put SeeYou CUP files in `Output/xp-gliding/tasks/` and choose a task in the Flight Computer's new TASK tab. The map draws its legs, points and observation zones, and a row under the strip names the point you are flying to, with which way to turn, its bearing and distance. Each point is taken as you fly into its zone (the start as you leave its zone or cross its line), and *Prev* and *Next* step by hand. Zones come from the file; points without one get a 2 km start line and 500 m cylinders. The task you choose is loaded again at the next start, as long as its file still has it. How it works: [pilot guide](docs/pilot-guide.md#task).
- **Works in X-Plane 12.4.4.** Flown in X-Plane 12.4.4 under Vulkan: the plugin starts, its clouds and HUD show, and a uniform lift of 2 m/s makes the ASK 21 climb 2.00 m/s faster than in still air, as in 12.4.3. Version 1.2 already worked there unchanged.
- **A lighter HUD.** With X-Plane 12.4.4 and XPPython3 4.8.0 or later, the HUD draws with Panel Graphics, X-Plane's newer 2D drawing. It looks the same, and costs about 33 µs a frame instead of about 0.3 ms. With an earlier X-Plane or XPPython3 it draws as before, and if Panel Graphics ever fails it goes back to the old way by itself and notes it in `XPPython3Log.txt`. XPPython3 updates from its own menu, *Plugins → XPPython3*, or from [its page](https://xppython3.readthedocs.io/).
- **A cloud keeps one height, whenever it comes into view.** Each cloud's base clears the high ground along its whole drift, from when it forms. Before, a cloud that came into view after drifting past a hill could sit lower than the same cloud seen earlier, and after a very long flight a cloud's lift could end at another height from the cloud drawn.
- **Settings written through datarefs keep the menu's limits.** Writing `xp_gliding/zi_m`, `xp_gliding/wstar_ms` or another setting from a script or another plugin now gets the same limits as the menu and `config.json`, so a zi of -500 m becomes 1000 m. It also does what the menu does: setting `xp_gliding/enabled` to 1 starts the plugin again after an error, and switching `xp_gliding/weather_base_enabled` reads the weather afresh.
- **No force from a reading that is not a number.** While X-Plane loads an aircraft or a scene, a reading such as the mass or the airspeed can briefly be not a number. The plugin now gives no force for that frame, and carries on with the next good one. Before, it could pass that on to X-Plane as the force, or stop until the next flight. `xp_gliding/bad_frames` counts such frames.

## 1.2 — 2026-11-15

- **Hotspot flight.** *Plugins → XP-Gliding → Hotspot flight* flies the sky of a site from a file of thermal hotspots, in place of the plugin's own sky. Download the hotspots of the area you want from [thermal.kk7.ch](https://thermal.kk7.ch/) (*Download currently visible hotspots → csv*), put the file in `Output/xp-gliding/hotspots/` in your X-Plane folder and restart X-Plane; the file is then listed in the submenu. The thermals are only where the file says pilots find them, and none elsewhere. Each hotspot works in cycles, one thermal at a time, and has one for the share of the time its probability says: a hotspot of 100% almost always, one of 60% a little more than half the time. Each thermal carries a cloud and drifts with the wind, and the daily cycle, the HUD, the training markers and *Put me near a cloud* work as in a normal flight. Where the file has no hotspots there are no thermals. *None: a normal flight* brings the plugin's sky back. How it works: [pilot guide](docs/pilot-guide.md#a-hotspot-flight).
- ***Good and bad areas* off by default.** A first flight now has the same sky everywhere, the easier one; tick the item when you want choosing where to fly to matter. If you have flown an earlier version, your settings file keeps the choice you had.
- **The worst areas are never empty.** With *Good and bad areas* on, the poorest stretches had no thermals at all, which could leave half the sky without a cloud. They now keep at least a fifth of the thermals, weak and under small clouds, so the contrast is still marked but no part of the sky is blank.

## 1.1.1 — 2026-11-15

- **Softer edges for *Billow* and *Billow light*.** Their outline still read as round balls that ended abruptly against the sky. The rendered heaps now fade out through several thinner, looser layers, so the edge frays into tufts and blends with the sky, and the round balls are gone from the outline. The inside keeps a little less relief than in 1.1. The clouds are about the same size as before. Each style's texture is larger, so the zip grows by about 4 MB. If *Billow* or *Billow light* is your style, it is still chosen after the update.
- ***Billow light* is the default cloud style**, in place of *Standard*. If you have flown an earlier version, your settings file keeps the style you had: choose *Billow light* in *Plugins → XP-Gliding → Cloud style* to see it. *Standard* is still the one drawn when a style cannot be loaded.

## 1.1 — 2026-11-14

- **Two new cloud styles: *Billow* and *Billow light*.** A new way of drawing a cloud: each particle is a whole heap of cumulus, rendered in Blender as a lit volume, with sunlit bulges, grey creases, a shaded underside and soft, hairy edges, so a cloud is a few large pieces instead of many small puffs. *Billow light* has lighter shade and a softer fringe. Choose them in *Plugins → XP-Gliding → Cloud style*. Like every style they change only the look: where the clouds are, how big and how long they live are the same.
- ***Sharper thermal edges* off by default.** A first flight now has smooth thermals, to learn them before the rougher air: the jolt into and out of lift, the bumps at the edge, the ring of sink and the sink between thermals. Tick the item when you want them. If you have flown an earlier version, your settings file keeps the choice you had.
- **A new flight takes its own wind at once.** Starting a new flight with the same aircraft, or jumping on the map, kept the last flight's lean of the thermals and training markers for a minute, or for as long as the sim was paused. The lean now follows the new flight's wind as soon as it loads.

## 1.0 — 2026-11-14

- **Cloud styles.** *Plugins → XP-Gliding → Cloud style* chooses how the cumulus look, as a livery does for an aircraft. The plugin comes with four: *Standard*, today's clouds; *Cotton*, the softer, fuller cumulus of 0.8; *Cauliflower*, whiter, with crisp round lobes; and *Popcorn*, Standard with a new texture of round white puffs. Styles of your own go in `xp-gliding-cloud-styles`, a folder the zip now brings, to copy beside the plugin in `Resources/plugins/PythonPlugins/`; a new version of the plugin leaves it alone, and they show in the menu after a restart. A style changes only the look: where the clouds are, how big, how high and how long they live, and so what they say about their thermals, are the same with every style. A style that cannot be loaded gives *Standard*. How to make one, starting from a new texture: [Cloud styles](docs/cloud-styles.md).
- **Pictures in the documentation.** The pilot guide shows the menu, the HUD, the training markers and the sky as seen from the glider, and [Cloud styles](docs/cloud-styles.md) shows its submenu and the four styles side by side, all taken in this version.

## 0.9.2 — 2026-11-13

- **Smaller cumulus.** Every cloud is drawn at 70 % of its former size: a typical one is now about 850 m wide and 420 m tall, from about 1.2 km and 600 m, and the largest no bigger than a typical one was. A cloud is closer to the width of the lift under it, and there is more blue sky between clouds, so neighbours run together less. Their look, number, place, life and lift are unchanged.

## 0.9.1 — 2026-11-13

- **Lighter cumulus.** The flat grey layer along a cloud's base and the wisps under it are gone: seen from near the base's height they drew a horizontal band. The outline is no longer a chain of small round puffs, and the top is made of fewer, larger lobes. The texture, and the clouds' size, place, life and lift are unchanged, and there are fewer particles to draw (183 per cloud, from 311).
- ***Sharper thermal edges* on by default.** The jolt into and out of lift, the bumps at the edge, the ring of sink and the sink between thermals are now part of a first flight. Untick the item to fly without them. If you have flown an earlier version, your settings file keeps the choice you had: tick it in the menu once.
- **The climb in this thermal on the HUD.** `THM` gives the average climb since you began circling, as a glider's computer does. A few straight seconds to move the circle stay in the same thermal; after 20 s straight it is greyed, and it keeps the last thermal's figure until the next one has 10 s of circling. `AVG` is still the last 30 s.
- ***X-Plane's audio vario* in the menu.** It turns X-Plane's own audio vario on and off, the same switch as the AUDIO on the ASK 21's panel, for gliders that have none. Its tick follows the panel's switch. It is X-Plane's setting, so the plugin does not save it.
- **Fewer, smaller cumulus under X-Plane's clouds, none in rain.** Where X-Plane's cloud layers weaken the thermals, fewer of our cumulus form, and smaller, by as much: under a closed overcast about half of them, half the size. In rain they drain away over a few minutes, and *Put me near a cloud* says it is raining. A clear sky changes nothing.
- ***Sharper thermal edges (experiment)*: a weaker ring of sink.** Circling wide in a narrow thermal, the ring took away much of the climb. It is now two thirds as deep (0.2 of the thermal's mean lift, from 0.3).
- **A day chosen under *Cloud base from X-Plane's weather*** now says that its height is not used, since the weather sets the cloud base. Its strength and sky still apply.

## 0.9 — 2026-11-12

- **Good and bad areas.** Over tens of kilometres the thermals are more numerous and stronger in some areas, under more and bigger clouds, and fewer and weaker in others, where some stretches have almost none. In the best areas there are about 1.6 times as many thermals as on average, a fifth stronger; in the worst about 0.4 times as many, a fifth weaker. The sky as a whole holds as many as before, so choosing where to fly by the look of the sky pays. Each date has its own map, and with wind the areas drift with it. *Plugins → XP-Gliding → Good and bad areas* turns them off, for the same sky everywhere.
- **Clouds thin as their thermal weakens, and outlive it.** A full cloud has a thermal at its best; one that thins has a thermal that is fading; and a cloud stays a few minutes after its thermal has died, draining away, so a thin cloud may have nothing left under it. Before, a long-lived thermal lost its cloud while it still climbed well.
- **Less lift under X-Plane's clouds, none in rain.** Under the cloud layers set in X-Plane's weather the thermals weaken, by how much of the sky the layers cover and how thick they are: about half as strong under a closed overcast, a little weaker under scattered cloud, hardly at all under thin cirrus. In rain there are none. The change comes over a few minutes as the weather changes from place to place; a clear sky changes nothing. The plugin's own clouds do not count.
- ***Sharper thermal edges (experiment)*: a narrower, weaker ring of sink.** Leaving a thermal pulled the glider down too hard and too far out. The ring now reaches half as far beyond the thermal and is weaker; the jolt and the bumps on entering are as they were.

## 0.8 — 2026-11-11

- **New cumulus.** The clouds are drawn anew: lighter, with lobes of several sizes shaded where one hides another, towers that rise off the centre, a light grey base and soft edges that fade out instead of a firm outline of round puffs. Each cloud is turned its own way, so no two look alike. Their size, place, life and lift are unchanged, and they cost no more to draw.
- **Clouds earlier in the day.** With *Daily cycle* on, the first cumulus now come between about 10 and 10:40 am solar time, low, instead of around noon, so a morning flight has clouds to read sooner. Solar time is often well behind the clock: at Santiago in November, they come around 11:30 local time.
- ***Put me near a cloud* says why there is none** in the blue early morning, and from what local time the first clouds form.

## 0.7 — 2026-11-11

- **Put me near a cloud.** *Plugins → XP-Gliding → Put me near a cloud* sets the glider flying 1.5 km from the nearest cloud that will last a few minutes more, heading for it, a little over halfway from the ground to the cloud's base. A first flight no longer needs a tow before there is anything to see.
- **Days with a name.** *Plugins → XP-Gliding → Day* chooses a whole day at once: *Easy*, *Typical*, *Demanding*, *Weak and low*, or *Blue*, a day whose thermals climb as usual with no clouds to show where they are. The submenus for the sky, the strength, the depth and the seed stay, for choosing one thing at a time.
- **Sharper thermal edges (experiment).** *Plugins → XP-Gliding → Sharper thermal edges* adds a jolt when you fly into lift and out of it, bumps at a thermal's edge, stronger low down, a ring of sink around each thermal, and twice the sink between thermals. The climb in the thermal is unchanged. Off by default.
- **The name is now XP-Gliding** in the menu, X-Plane's plugin list and the documentation. Commands, datarefs, the settings file and the folders keep `xp_gliding` and `xp-gliding`, so nothing needs changing on your side.

## 0.6 — 2026-11-11

- **Low thermals in the morning, a cloud base that rises.** With *Daily cycle* on, each thermal is as deep as the day was when it was born, and stays so. In the morning they are low and narrow: around 10 am solar time they end at less than half the afternoon's height, and they reach it by mid-afternoon. The first cumulus, around 1 pm solar time, stand a few hundred metres under the afternoon's base (about a sixth of its height), and the base rises to it by 3 pm. The depth chosen in the menu, or the weather's cloud base, is the afternoon's. The HUD's `TOP`, the training markers and the menu's last line follow the depth of the moment.
- **Knots and feet on the HUD.** *Plugins → xp-gliding → Units on the HUD → Aviation* shows the vario in knots and `TOP` in feet. Metric (m/s and m) stays the default, and the wind is in knots with both.

## 0.5 — 2026-11-10

- **The daily cycle.** The thermals follow the sun: weak a little after sunrise, strongest around 1 pm solar time, weaker through the afternoon, with the strength chosen in the menu as the day's best. The morning is blue, and the first cumulus come around solar noon. No thermal is born with the sun under 10° (it was 5°). *Plugins → xp-gliding → Daily cycle* turns it off, for the same strength all day.

## 0.4 — 2026-11-10

- **The thermals' density follows the depth of the day.** A deeper day has fewer, wider thermals and a shallower one more, narrower ones, as in the model the thermals come from, so the sink between thermals is the same at every depth. Under the default depth (2000 m) the sky is the same as before. Where each thermal is now depends on the depth too.
- **Cloud base from X-Plane's weather** is kept between 1000 m and 3500 m above the ground (it was 500–3500 m): under a lower base the thermals are too narrow to climb in.
- **The menu's last line says what the plugin is doing:** how many thermals are within reach and the depth in use, or why there are none (the sun is low, the aircraft has engines, a switch is off, an error).
- **An error no longer stops the plugin until X-Plane restarts.** The menu says so, and a new flight, a new aircraft, or unticking and ticking *Enabled* starts it again.
- **`config.json` is checked when read:** a value of the wrong kind, or not a number, is left out, and a number out of range is brought to the nearest end. The log says which.
- **The HUD's average climb starts over after a jump** (a new flight, a move on the map, a change of time), instead of counting the jump as a climb or a descent.
- The same sky needs calm air and the same time, besides the same place, date and seed; the guide and README said less.
- A little less work per frame.

## 0.3 — 2026-11-09

- **Cloud base from X-Plane's weather (experiment).** *Plugins → xp-gliding → Cloud base from X-Plane's weather* sets the height of the clouds from the temperature and dew point of the weather flown, real or set by hand. It takes the place of the depth chosen in the menu, and the thermals reach as high as their clouds. The weather is read when a sky begins and once more about 90 s later, then kept. Off by default; the strength of the day is still chosen in the menu.

## 0.2 — 2026-11-08

- **No sun, no thermals.** A thermal is born only while the sun is at least 5° above the horizon, so the sky empties over about half an hour around sunset and fills again after sunrise. At night the air is still.
- **Motor gliders.** *Plugins → xp-gliding → Treat this aircraft as a glider* gives the thermals to an aircraft with an engine, running or not. The plugin remembers it by the aircraft's file.

## 0.1 — 2026-11-08

The first public version.

- Thermals that grow, peak and fade, each with a cumulus of its own when it carries one, so a cloud means lift.
- Thermals and clouds drift with X-Plane's wind. The lift ends near the cloud's base, and no thermal starts over water.
- Lift with no per-aircraft calibration. The Laminar ASK 21 is the reference.
- A soaring HUD: total energy, netto, average climb, height to the cloud, wind and a centring aid.
- Optional training markers that show where the thermals are.
- A menu to choose the sky and the day, saved between sessions.
