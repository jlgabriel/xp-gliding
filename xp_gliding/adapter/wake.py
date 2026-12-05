"""The tug's wake on the glider, softened during an aerotow.

X-Plane 12 simulates the wake turbulence of the aircraft around the pilot's, the tug's included,
and a glider on tow flies in it. X-Plane scales the wake's forces on the pilot's aircraft by
`sim/flightmodel/forces/wake_turbulence_effect` (0 to 1; X-Plane 12.4.4's DataRefs.txt). While an
aerotow is under way (`tow_in_progress`, 1 from the moment the glider's brake is released), this
sets it to the menu's share, never above the pilot's own; after the release it brings the pilot's
value back over RESTORE_S, and at once with a new flight, a replay, the plugin turned off or an
error. The menu's "X-Plane's, in full" (1) leaves it alone.

This scales the wake of every aircraft on the glider, not only the tug's, while on tow.

No `xp` here: the SDK calls are in `xpio.LaunchIO`.
"""

import math

RESTORE_S = 5.0
MAX_DT_S = 0.1


class WakeControl:
    """io: `xpio.LaunchIO` or a stand-in; log: the log."""

    def __init__(self, io, log):
        self.io = io
        self.log = log
        self.saved = None  # the pilot's own multiplier, while ours is set
        self._back_s = None  # time since the release, while the pilot's value comes back

    def update(self, dt, r, share, enabled=True):
        """One frame. r: `xpio.LaunchReading`; share: the menu's, 0 to 1."""
        if not enabled or r.replay or share >= 1.0:
            self.restore("a replay" if r.replay else "turned off" if not enabled else "X-Plane's in full")
            return
        if r.paused:
            return
        if r.towing:
            if self.saved is None:
                saved = self.io.wake_effect()
                # Not a number from X-Plane: its default, in full, to come back to.
                self.saved = saved if math.isfinite(saved) else 1.0
                self.log(f"tug's wake: {share:.0%} of X-Plane's on the glider while on tow "
                         f"(the pilot's setting {self.saved:.2f})")
            self._back_s = None
            self.io.set_wake_effect(min(self.saved, share))
        elif self.saved is not None:
            # Released: the pilot's value back, gradually.
            self._back_s = (self._back_s or 0.0) + min(MAX_DT_S, max(0.0, dt))
            f = min(1.0, self._back_s / RESTORE_S)
            low = min(self.saved, share)
            self.io.set_wake_effect(low + (self.saved - low) * f)
            if f >= 1.0:
                self.log("tug's wake: the pilot's setting back")
                self.saved = None
                self._back_s = None

    def restore(self, why):
        """The pilot's own multiplier back at once."""
        if self.saved is not None:
            self.io.set_wake_effect(self.saved)
            self.log(f"tug's wake: the pilot's setting back ({why})")
        self.saved = None
        self._back_s = None
