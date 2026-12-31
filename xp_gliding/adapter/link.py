"""The link to an instrument in the cockpit, such as XP-Soar: the task, its progress and the final glide
through datarefs, with no window of the plugin's open.

  xp_gliding/link/version   VERSION; there while the plugin runs. It changes when an instrument made for the one before
                            would no longer be understood, or would misread
  xp_gliding/link/ask       write any number, at least every ASK_S seconds, and the computers' work
                            goes on for the instrument, whatever the Instruments menu has chosen
  xp_gliding/link/chosen    the `task_rev` of the task in use if the pilot chose it since the plugin started, in the
                            window, on an instrument or by an adventure; 0 with no task, or with only the one kept
                            from the last time. There without `ask`: an instrument with tasks of its own looks here
                            to know when to follow the plugin's (since 2026-12-31; not there before)
  xp_gliding/link/seq       changes with each state made (5 a second), to see it is alive
  xp_gliding/link/state     text (bytes, UTF-8): the readings now; empty while there is nobody to work for,
                            the plugin's effect is off, the aircraft is not a glider or the computer stopped
  xp_gliding/link/task      text: the task loaded; new when the state's `task_rev` changes
  xp_gliding/link/tasks     text: the tasks to choose from; new when its `tasks_rev` changes
  xp_gliding/link/do        write a request, text

The texts are `nav/link.py`'s. A read with no buffer gives the length, as X-Plane's byte datarefs do. MacCready
has its own dataref, `xp_gliding/maccready_ms`: one setting for all the instruments.
"""

import os
import time
import traceback

import xp

VERSION = 3
ASK_S = 3.0  # real time, so that a pause does not end it
MAX_REQUESTS, MAX_REQUEST_BYTES = 20, 2000
TEXTS = ("state", "task", "tasks")


class Link:
    def __init__(self, log):
        self.log = log
        self.seq = 0
        self.chosen = 0
        self.run = "r" + os.urandom(4).hex()  # this start of the plugin (`nav/link.py`)
        self._flights = 0
        self.requests = []  # texts written, done by the computer's next tick
        self._asked_at = None
        self._bytes = dict.fromkeys(TEXTS, b"")
        ints = {"version": (lambda _: VERSION, None), "seq": (lambda _: self.seq, None),
                "chosen": (lambda _: self.chosen, None),
                "ask": (lambda _: int(self.asked()), self._on_ask)}
        self._refs = [xp.registerDataAccessor(f"xp_gliding/link/{name}", xp.Type_Int, int(write is not None),
                                              readInt=read, writeInt=write)
                      for name, (read, write) in ints.items()]
        self._refs += [xp.registerDataAccessor(f"xp_gliding/link/{name}", xp.Type_Data, 0, readData=self._read,
                                               readRefCon=name) for name in TEXTS]
        self._refs.append(xp.registerDataAccessor("xp_gliding/link/do", xp.Type_Data, 1, readData=self._read_nothing,
                                                  writeData=self._on_do))

    def stop(self):
        for ref in self._refs:
            xp.unregisterDataAccessor(ref)
        self._refs = []

    @property
    def flight(self):
        """This flight of this start of the plugin: what is asked for another one is not done."""
        return f"{self.run}.{self._flights}"

    def new_flight(self):
        """The readings of the one before are taken away, for an instrument that has not read them yet. `seq` stays:
        one that has goes on with the next ones."""
        self._flights += 1
        self._bytes["state"] = b""

    def asked(self):
        """Is an instrument there, asking for the readings?"""
        return self._asked_at is not None and time.monotonic() - self._asked_at <= ASK_S

    def put(self, name, text):
        self._bytes[name] = text.encode("utf-8")

    def clear(self):
        """No readings: what was there is not to be shown any more."""
        if self._bytes["state"]:
            self._bytes["state"] = b""
            self.seq += 1
        self.requests.clear()

    # --- X-Plane's side ---------------------------------------------------------------

    def _on_ask(self, refCon, value):
        self._asked_at = time.monotonic()

    def _read(self, name, values, offset, count):
        data = self._bytes[name]
        if values is None:
            return len(data)
        part = data[offset:offset + count] if offset >= 0 else b""
        values.extend(part)
        return len(part)

    def _read_nothing(self, refCon, values, offset, count):
        return 0

    def _on_do(self, refCon, values, offset, count):
        try:
            if offset == 0 and 0 < len(values) <= MAX_REQUEST_BYTES and len(self.requests) < MAX_REQUESTS:
                self.requests.append(bytes(v & 0xFF for v in values).decode("utf-8", "replace"))
        except Exception:
            self.log("link: a request could not be read:\n" + traceback.format_exc())
