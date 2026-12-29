"""Sim Soaring Club task packages turned into Soaring Adventures, on the pilot's own computer.

`package` reads the package, `weather` says what its MSFS weather means, `places` finds the airfield and
the ground in X-Plane's own files, and `flight` puts them together as a `flight.json`. What takes long is
a generator that yields after every millisecond or so of work, so that the plugin does it a little a frame
(`adapter/importer.py`) and `tools/ssc_to_adventure.py` in one go (`run`).

Pure Python: no `xp`, no numpy.
"""


def run(steps):
    """A generator's work done to its end: what it returns."""
    while True:
        try:
            next(steps)
        except StopIteration as end:
            return end.value
