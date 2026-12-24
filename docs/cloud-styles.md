# Cloud styles

A cloud style sets how XP-Gliding's cumulus look, the way a livery sets how an aircraft looks. Where the clouds are, how big, how high and how long they live stay the plugin's, because a cloud tells the pilot about the thermal under it. A style changes only how the cloud is drawn.

*Plugins → XP-Gliding → Clouds → Cloud style* lists the styles found when X-Plane starts. The one ticked is the one drawn. Choosing another replaces the clouds at once, and new ones fill in over a few seconds. The choice is saved. The command `xp_gliding/clouds/style/next` steps to the next style; bound to a key in X-Plane's keyboard settings, it compares styles in flight. In X-Plane's sky the clouds are X-Plane's, and no style is drawn.

![The Cloud style submenu of Plugins → XP-Gliding → Clouds: Standard, the default, ticked, then Cotton (soft edges), Cauliflower (crisp, bright lobes), Popcorn (round white puffs), Billow (rendered heaps), Billow light (lighter, softer edges), VR Smooth (round puffs, steady in VR), VR Ragged (uneven edges, steady in VR) and VR Grain (faint texture, steady in VR)](images/menu-cloud-style.png)

## Installing a style

A style is a folder. Put it in `X-Plane 12/Resources/plugins/PythonPlugins/xp-gliding-cloud-styles/`, beside the plugin's `xp_gliding` folder. The plugin's zip brings that folder, and the plugin makes it if it is missing. Updating the plugin replaces only `xp_gliding` and `PI_xp_gliding.py`, so your styles survive updates. Restart X-Plane, and the style is in the menu.

The plugin comes with nine styles, in `xp_gliding/assets/clouds/`:

- *Standard*: lobes of several sizes, soft edges, no layer under the base. It is the default, and the one drawn when a style cannot be loaded.
- *Cotton (soft edges)*: the cumulus of version 0.8, softer and fuller, with a light layer of flat puffs and wisps under the base.
- *Cauliflower (crisp, bright lobes)*: a whiter cloud of round lobes with firm outlines, with the same layer under the base.
- *Popcorn (round white puffs)*: *Standard* with another texture, drawn with ChatGPT: rounder, whiter puffs. It shows how far a new texture alone goes.
- *Billow (rendered heaps)*: another way of drawing a cloud. Each particle is a whole heap of cumulus, rendered in Blender as a lit volume, with sunlit bulges, grey creases, a shaded underside and soft edges that fray into loose tufts, so a cloud is 34 large particles instead of many small puffs. Made by `tools/cloud_render/`.
- *Billow light (lighter, softer edges)*: *Billow* with lighter shade and a wider fringe.
- *VR Smooth (round puffs, steady in VR)*, *VR Ragged (uneven edges, steady in VR)* and *VR Grain (faint texture, steady in VR)*: styles for flying in VR. One cloud, about 380 small puffs, drawn in three ways that differ only in each puff's edge: a smooth circle, an uneven one, and an uneven one with a faint grain inside. Made by `tools/make_vr_styles.py`.

**Why VR needs its own styles.** X-Plane turns each particle to face the viewer, including when the viewer's head tilts. A particle's place stays fixed in the world, but whatever is painted inside its texture turns with it: lit sides, shaded creases, the outline of a heap. On a monitor this is hardly seen; in a VR headset, the clouds of the first six styles visibly turn as the head tilts, the large rendered heaps of *Billow* and *Billow light* most. The VR styles leave nothing in the texture that could show the turn: each puff is pure white and round, with no direction of its own, and starts at a random angle. The cloud's shape comes from where the puffs are, and its shade from their height, grey-white at the base to white at the top, so both stay fixed in the world. Flown in VR with all three (X-Plane 12.4.4, by hand): no cloud turned with the head. They can be flown on a monitor as well.

![The same stretch of sky over Santiago, Chile, drawn in six of the styles: Billow light and Billow, then Standard and Cotton, then Cauliflower and Popcorn](images/cloud-styles.jpg)

The six views were taken in X-Plane 12.4.4 from six identical flights, one per style: the same air start over Tobalaba at 14:00 on 2 November, flying north-west, each view 70 s after the start. The same seed, date, place and time give the same thermals, so the clouds stand in the same places in every view and only the style changes. The particles are scattered afresh each time, so the details of each cloud differ a little.

![Another stretch of sky over Santiago, Chile, drawn in Standard and the three VR styles: VR Smooth, VR Ragged and VR Grain, whose clouds are made of small round puffs](images/cloud-styles-vr.jpg)

The VR styles were taken the same way, from four identical flights in X-Plane 12.4.4 (Standard and the three VR styles): an air start over Tobalaba at 14:00 on 2 November, flying north-west at 1500 m, each view 70 s after the start, on a monitor. The three differ only in each puff's edge, which shows best close up.

All the styles are drawn at about the same size over the same thermals. A style of your own with the same folder name as one of the plugin's is left out.

If a style cannot be loaded, the clouds are drawn with *Standard* and the log, `XPPython3Log.txt`, says why. The menu then ticks *Standard*. Your choice stays saved, for when the style is mended. The log also lists the styles found at start, and any folder left out.

## What a style holds

```
xp-gliding-cloud-styles/
  my-style/
    cumulus.obj    the object each cloud is an instance of (required)
    cumulus.pss    its particle system, named in cumulus.obj
    cumulus.png    its texture, named in cumulus.pss
    style.txt      its name, author and license, for the menu (optional)
```

`style.txt` holds up to three lines:

```
name: Soft cumulus
author: Your name
license: CC-BY-4.0
```

The menu shows "Soft cumulus, by Your name". Without the file, it shows the folder's name. The menu can only show plain ASCII, so accents are dropped there: they stay in the file.

## Making one: repaint the texture

The simplest style is a copy of *Standard* with a new texture, the way a livery is a new paint on the same model.

1. Copy `xp_gliding/assets/clouds/standard/` to `xp-gliding-cloud-styles/my-style/`, both in `PythonPlugins/`.
2. Edit `style.txt`.
3. Repaint `cumulus.png`.
4. Restart X-Plane and choose *my-style* in the menu.

The texture is a 1024 × 1024 RGBA image cut into 4 × 4 cells of 256 px, numbered 0 to 15 from the top left, row by row. Each particle draws one cell, picked at random from the cells of its kind. In *Standard* only cells 4 to 11, the middle two rows, are drawn: shaded lobes of the cloud's body. The top row (wide, flat-bottomed puffs) and the bottom row (small lobes and wisps) are in the image but no particle uses them.

The image's alpha is the cloud's shape: each puff should fade to fully transparent before the edge of its cell. A puff cut by its cell shows as a straight line from close up. Particles are billboards that always face the camera, so the light is painted into the texture: lit from above and shaded below. X-Plane's own light on them is set in `cumulus.pss` (`DIFFUSE` and `AMBIENT`).

X-Plane may keep a texture or particle system it has loaded until it restarts. After you edit a file, restart X-Plane to see the change.

## Going further: the particle system

`cumulus.pss` sets each layer of particles: which cells it draws, how big its billboards are, where in the cloud they appear and how opaque they get. The file format has no public specification. The concepts are in Laminar's [particle system article](https://developer.x-plane.com/article/x-plane-11-particle-system/), and *Standard*'s file is written by `tools/make_cloud_objs.py`, whose comments say what each part does. What was found about X-Plane's emitters while building it is in [this finding](findings/particle-emitters.md).

A style keeps the clouds honest to their thermals only if it keeps these:

- **The two datarefs.** Every emitter must read `xp_gliding/clouds/rate` and `xp_gliding/clouds/scale` as its slots, as *Standard*'s do. The plugin sets both for each cloud. It draws all the clouds from one object, which it writes from yours with each particle type and emitter repeated for ten rings of distance, so it needs to find the rate in them: every `EMIT_RATE` table must have the rate as its slot, and the object must hold emitters only, no geometry. Your files are not changed. *Rate* 0 stops feeding the cloud, 1 keeps it steady, and up to 20 fills it fast. *Scale* 1 is the cloud's base size, and it goes up to 2: the emission offsets and the particle sizes grow with it. It also changes through each cloud's life: a forming cloud is fed at about a third of its size, growing to full over three minutes, and a dying one shrinks back toward its centre, so the offsets should be measured from the cloud's centre and base, as *Standard*'s are. An emitter that does not read *rate* cannot be fed cloud by cloud: the plugin then draws *Standard* instead and says so in X-Plane's `XPPython3Log.txt`. One that ignores scale draws every cloud the same size and forms and fades it as a scatter of puffs through its whole size.
- **The size.** At scale 1 *Standard*'s particles are emitted up to 500 m each side of the cloud's centre and up to 450 m above its base; a typical cloud is drawn about 850 m wide and 420 m tall. A much wider or narrower cloud no longer says how wide its thermal is.
- **The base.** The object's origin is the cloud's base. Particles below it put cloud where the pilot expects clear air under the base.
- **The life of a particle.** The plugin times a cloud's fading on particles living at most 216 s. Longer-lived particles linger after their cloud has gone.
- **No speed and no gravity.** Particles stay where they are born and drift only with the wind (`DRAG_CURVE` 1), so a cloud stays over its thermal.

Three things about feeding, cost and stability, measured in X-Plane 12.4.3 under Vulkan while building *Standard*:

- **How `rate` is used.** The plugin reads from each table how many particles a second it gives at rate 1, and keeps those proportions between a cloud's particle types. The rest of the table is not used.
- **At most three sub-emitters per emitter.** Eight in one emitter crashed X-Plane a few seconds after the first cloud appeared. Three were always fine.
- **Particles cost frame time.** *Standard* keeps 183 alive in a full cloud, and dozens of clouds can be in view. Check your frame rate with the clouds on and off before you share a style.

## Sharing a style

Share the folder, zipped, with its `style.txt`. Say in it under which license others may use it. Use only images you made or may share: textures taken from another simulator or add-on usually may not be shared. *Standard* is GPL-3.0-or-later, like the plugin, and a style made from it carries that license unless all of its files are your own.
