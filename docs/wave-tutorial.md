# Flying mountain wave: a first flight

This tutorial takes a pilot who has never flown wave through a first climb in XP-Gliding's mountain wave: setting up the day, reading the sky, finding the band and staying in it. It is for version 2.9.4 and later. Everything in it was flown in X-Plane 12.4.4 in the Laminar ASK 21 over the Sierra Nevada at Bishop, California, on 13 December 2026, with the setup below: by hand, and once more by script for the pictures. The menu items it names are described in full in the [pilot guide](pilot-guide.md#the-menu), and the model behind the wave in [How it works](how-it-works.md#mountain-wave).

![The view ahead from the cockpit of an ASK 21 at 12 400 ft, upwind of the Owens Valley: a long, smooth lenticular cloud straight ahead over the valley, a second, smaller one beyond it, and the White Mountains on the horizon](images/wave-approach.jpg)

## What wave is

When a strong wind blows across a mountain range into stable air, the air that comes down the lee side does not settle. It bounces, the way water does behind a rock in a stream: it rises, sinks and rises again, in a train of waves downwind of the range. The waves stand still over the ground while the wind blows through them.

For a glider this makes long bands of lift parallel to the range, with bands of sink between them. The lift is smooth, without the bumps of a thermal, and it reaches far higher than thermals do: real wave flights go to 10 000 m and beyond. A thermal is climbed by circling in it. A wave band is climbed by flying straight along it, nose into the wind, so that the glider stays over the same strip of ground while the air carries it up.

![A side view of the wave: the wind comes from the left, crosses the range and, in its lee, rises and sinks in waves that fade downwind. A lenticular cloud sits on the crest of each wave. The lift, in green, is upwind of each crest, under the upwind edge of its cloud; the sink, in red, is downwind of it. From one band to the next is about 15 km at Bishop](images/wave-side-view.svg)

## Setting up the day

**The place.** Bishop (KBIH), in the Owens Valley, east of the Sierra Nevada. The Sierra runs about north-north-west to south-south-east there, and its east face drops some 2000 m to the valley: a classic wave site.

**The wind.** In X-Plane's weather, set a custom weather with the wind from 250° at 30 kt at every level from the ground up. That blows square across the Sierra. The wave needs at least 15 kt across the crest, from within 30° of square, and with the air set by hand (the default, see below) a wind the same at every height is enough.

**The glider.** The Laminar ASK 21. Its airspeed indicator is in km/h, and so are the speeds below.

**The plugin.** In *Plugins → XP-Gliding → Mountain wave*:

- **Strength: 3 m/s.** The lift at its best. Everything below was flown at this strength.
- **Wave over any terrain (trial): on.** The bands come from X-Plane's own ground, so they follow the real Sierra's east face. Off, they stand in the lee of one straight ridge set by hand.
- **Lenticular cloud (trial): on.** A lens-shaped cloud over each band near you, as real wave has when there is moisture for it.
- **Wave from X-Plane's weather (trial): off.** Off, the air over the range is set by hand, and the wave stands whenever the wind across the crest is strong enough. On, the temperatures and winds of your weather decide, and a wind the same at every height makes no bands: it has to grow with height to trap the wave. Leave that for later.

The last, greyed line of the submenu says what the wave is: the wind across the crest, whether it makes bands and how far apart. Read it once the flight has started: at Bishop, with this setup, bands about 15 km apart.

**Thermals.** Our thermals can stay on: they add to the wave, and their cumulus make the sky livelier. To learn the wave alone, untick *Thermals* in the *Thermals* submenu: the wave, its marks and the lenticulars stay.

**Training markers, for the first flight.** With *Training markers* on, at the top of the menu, the wave shows as rings at your height along each band, where its lift is best, each under a thin column. A ring is drawn only where the lift is at least 0.5 m/s, and its colour is the lift there: pale under 2 m/s, yellow from 2, orange from 3, red from 4. Turn them off once the lenticulars are enough.

![The same view as above with the training markers on: a row of thin yellow columns runs across the valley below and just upwind of the lenticular, one for each ring of the band at the glider's height](images/wave-approach-markers.jpg)

**Look at the clouds from above.** This view, at the top of the menu, puts the camera 20 km over the glider looking straight down, with the glider's nose up the screen. With the markers on it draws the bands' marks as diamonds, coloured by their lift: light blue under 2 m/s, yellow from 2, orange from 3, red from 4. It is the quickest way to see where the bands and the lenticulars are, and where you are among them.

![The view from above, the glider in the middle flying downwind, up the screen. Two lenticulars: the nearer one below and to the right of the glider, with a row of yellow diamonds just upwind of it (below it on the screen), along its band; the farther one above, over the fields of the town of Bishop, with a row of light blue diamonds, a weaker band, upwind of it. The glider is between the two bands, in the sink](images/wave-from-above.jpg)

The pictures were taken by script in the same setup, with photo scenery (OrthoStreamXP) and *VR Smooth* cumulus; the view from above with *Thermals* unticked, so that only the wave's marks show. The two drawings are sketches, made by `tools/make_wave_diagrams.py`.

## Getting up there

The wave at Bishop is best between about 3500 and 5000 m (11 500 to 16 500 ft), around the height of the lenticulars, about 4300 m (14 100 ft). An aerotow from KBIH releases at 900 m above the field at most, far below that, so for a first flight move the glider there with X-Plane's map:

1. Start on the runway at KBIH with the ASK 21.
2. Open X-Plane's map and move your aircraft about 27 km west-south-west of the airport, straight upwind of it, over the lower slopes of the Sierra's east face (near 37.28 N, 118.64 W). Set its altitude to 13 000 to 14 500 ft (the map's altitude is above sea level), its heading to 070, downwind, and an airspeed of about 85 km/h.
3. Close the map. You are upwind of the first band, flying with the wind towards it, and the lenticular is ahead.

Starting upwind and flying downwind into the band is the easier way in: the wind brings you to it, and you meet the band with the lenticular ahead of you. Starting downwind of a band means flying back into a 30 kt wind, slowly, through its sink.

## Oxygen first

At these heights X-Plane's hypoxia blacks the screen out within a minute or so, and the ASK 21 carries no oxygen. Choose *Oxygen for the pilot*, second in the top menu, before anything else. It is off at the start of every flight on purpose: a real pilot has to remember the mask too. Binding its command, `xp_gliding/oxygen/toggle`, to a button makes it one press.

## Reading the sky

A real wave pilot reads the wave from its clouds, as a thermal pilot reads cumulus. The plugin's lenticulars work the same way.

- **A lenticular sits on the crest of its wave,** where the air is highest. The air rises on its upwind side and sinks on its downwind side.
- **The climb is upwind of the cloud.** In theory the air rises fastest a quarter of the bands' spacing upwind of the cloud's centre, about 3.5 km at Bishop. In these flights the best lift was nearer: from 0.3 to 2 km upwind of the centre by hand, and about 2.5 km on the scripted crossing for the pictures (the lens's place estimated from the view from above). Each lens is about 2 km across the wind, so **fly along the cloud's upwind edge, or a little upwind of it.** From below, the cloud is then above you, on the side the wind blows to.
- **Downwind of a lens the air sinks,** as strongly as it rose. Do not look for lift there.
- **There is one lens per band near you, up to four,** each about 6 km long along the range. The bands are about 15 km apart at Bishop, and they weaken downwind: the first ones are the strongest.
- **The bands follow the ground,** not a ruler. Over the real terrain each band bends with the range's face, so the training markers along a band are not in a perfect line: each ring is the best lift on its own line across the range. Fly from ring to ring along one row.

## Flying it, step by step

![A view from above of flying along a band: the wind blows from the left, the band runs up the page, and the glider points up and to the left, into the wind, while its track goes straight up the band. Its speed through the air into the wind cancels the wind, and what is left carries it along the band](images/wave-crab.svg)

1. **Fly downwind towards the lenticular,** at about 85 km/h. Below its upwind edge, and a little before it, is the band.
2. **Cross the sink.** Between bands the vario can read 2 to 3 m/s down. Keep going: it is the way in, not a sign of a wrong turn.
3. **Turn when the vario goes up,** as you come towards the upwind edge of the cloud, or reach a row of rings. Turn to fly along the band, not across it: left to fly north along the Sierra, right to fly south.
4. **Point the nose into the wind.** Flying along the band, the 30 kt wind (about 55 km/h) still pushes you downwind, out of the band. Turn the nose upwind until your speed into the wind cancels it. At 4500 m, 85 km/h on the airspeed indicator is about 105 km/h through the air, so with a wind from 250 a heading of about **300 to 330 flies north** along the band, and about **210 flies south**. The glider then points well off the band and crabs sideways along it: it feels like flying sideways, and that is right.
5. **Fly slowly,** 80 to 85 km/h. Faster, you cross the band before you notice it; slower, the wind wins.
6. **Correct with the vario.** If it drops, you have most likely drifted downwind, the way the wind pushes you: turn 10° more into the wind. Look at where the cloud is: its upwind edge should stay beside you, a little behind.
7. **Trust the total energy vario,** the ASK 21's main vario and X-Plane's audio vario. Wave lift is smooth: no surges to feel, only the needle going up and staying up.
8. **Fly from mark to mark along one row,** or along the cloud's upwind edge. At the end of the cloud the band goes on, weaker or stronger with the ground under it.
9. **To go further, jump downwind** to the next band, about 15 km on: turn downwind, cross its sink briskly, and turn along it before the next lenticular's upwind edge. It is weaker than the first, but downwind is the easy way.

![In the band, flying north with the nose into the wind, looking back over the right wing: the lenticular stands close above and behind, long and smooth, with the next one far beyond it over the Owens Valley](images/wave-in-the-band.jpg)

Flown this way by hand: from a start like the one above, in the band at once, the wave giving +1.9 to +2.7 m/s and the TE vario up to +1.6 m/s, flying north at heading about 330 and 87 to 93 km/h, from 14 900 to 15 780 ft in about 3 minutes; in another flight, flying south at heading about 215, from 11 210 to 12 147 ft in about 8 minutes. On the scripted crossing downwind at 85 km/h and 12 400 ft, the wave rose from +0.7 to +3.0 m/s over about 4 km and the TE vario read up to +2.0 m/s. The lift goes on above the lenticulars, weaker: the plugin's wave is strongest at the height of the lower layer of air that holds it, and fades above it.

## Common mistakes

All of these were made in the first flights.

- **Crossing the band without noticing it.** At 125 to 145 km/h downwind, a band is crossed in under two minutes, and the sink behind it comes next. Slow down as you come to the cloud.
- **Too little into the wind.** With the nose pointing along the band, heading 340 to 005 to fly north, the wind carried the glider out of the band within three minutes. The nose has to point well into the wind.
- **Flying the downwind side.** 1 to 2 km downwind of the best line, the wave gave +0.8 m/s, about what the ASK 21 sinks at 98 km/h: level flight, no climb. Move upwind, towards the cloud's upwind edge.
- **Starting downwind, facing the mountains.** It works, but you fly slowly into the wind through the sink to reach the band. Start upwind and fly with the wind into it.

## Leaving the wave

- **Mind the ground.** Upwind of the bands the Sierra rises to 4000 m. Leave towards the Owens Valley, downwind, not over the range, and remember that the sink between bands can be 2 to 3 m/s.
- **Mind the speed.** The ASK 21's never-exceed speed, as X-Plane gives it, is 151 kt, 280 km/h, indicated. High up, the same indicated speed is a higher true speed, and real gliders lower their never-exceed speed with height: descend at a moderate speed, or with the airbrakes.
- **Keep the oxygen on** until you are below about 3000 m (10 000 ft).

## How the wave is shaped

A short picture of the plugin's model; [How it works](how-it-works.md#mountain-wave) has the rest.

- **Along the wind it is a cosine:** lift, sink, lift, a band every wavelength, fading downwind. Behind a single ridge it fades by a factor of e, to about a third, over four wavelengths, so a handful of bands stand.
- **Over real terrain** every rise and drop of the ground starts a train of waves downwind of it, and the trains add up: in step they make a strong band, out of step they cancel. That is why the bands differ from each other, and why the main band at Bishop stands over the Owens Valley just past the foot of the Sierra's east face.
- **In height** the wave is strongest inside a lower layer of air, at Bishop up to about the height of the lenticulars, and fades above it.
- **It stands still over the ground,** unlike thermals, which drift with the wind. The same pass at the same place and height meets the same air.
- **Its strength is yours:** the submenu sets the lift at its best. Theory's own amplitude is not reliable over real mountains.

## Where next

- **Other ranges.** With *Wave over any terrain* on, the wave comes from the ground wherever the wind blows across a range: the plugin reads X-Plane's terrain around you. Read the submenu's last line, find the lenticulars, and fly as above. Only Bishop and the Andes at 33° S have been flown so far.
- **The wave from your weather.** With *Wave from X-Plane's weather* on, the winds and temperatures you set decide whether there is a wave, and its spacing: a wind that grows with height, for instance 30 kt at 13 000 ft and 60 kt at 18 000 ft, gives bands about 15 km apart. See the [pilot guide](pilot-guide.md#the-menu).
- **Without help.** Turn off the training markers and fly by the lenticulars alone.
