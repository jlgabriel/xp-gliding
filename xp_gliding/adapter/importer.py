"""The adventures' window's page to import from: the Sim Soaring Club packages the pilot has downloaded, and the one
chosen, read and made ready (`ssc/`).

The packages are looked for where they already are, in the pilot's Downloads folder, and in
`Output/xp-gliding/import/`: nothing has to be moved, and in VR one is chosen with a click, as a card is. A ZIP is
taken for one if it has a .pln inside; nothing else of the others is read. It is only done when the pilot opens
the page, and no package is changed, moved or sent anywhere.

All that takes time is done in `step`, a few milliseconds a frame; what is left behind (another package chosen, the
page closed) is dropped with its generator. An error is told on the page and never leaves it.

Pure Python: no `xp`.
"""

import os
import re
import sys
import time
import traceback
import zipfile
import zlib

from ..ssc.flight import Import
from ..ssc.package import ENDINGS, PackageError
from .adventure_card import card

MOST_FILES = 300  # the newest of each folder looked at
PROGRESS_S = 0.3  # the page hears of the progress this often: each time costs X-Plane a repaint


def downloads():
    """The pilot's Downloads folder, which in Windows may have been moved."""
    if sys.platform == "win32":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as key:
                return os.path.expandvars(winreg.QueryValueEx(key, "{374DE290-123F-4565-9164-39C4925E467B}")[0])
        except (OSError, ImportError):
            pass
    home = os.path.expanduser("~")
    try:  # Linux names it in the pilot's language, and says where it is
        with open(os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.join(home, ".config"), "user-dirs.dirs"), encoding="utf-8") as f:
            said = re.search(r'^\s*XDG_DOWNLOAD_DIR="(.+)"\s*$', f.read(), re.M)
        if said:
            folder = re.sub(r"\\(.)", r"\1", said[1]).replace("$HOME", home)
            if os.path.isdir(folder):
                return folder
    except (OSError, ValueError):
        pass
    return os.path.join(home, "Downloads")


class Importer:
    """xplane, adventures: X-Plane's folder and the one of the pilot's adventures. folders: [(name for the pilot, path)]
    looked into."""

    def __init__(self, xplane, adventures, folders, log):
        self.xplane, self.adventures, self.folders, self.log = xplane, adventures, folders, log
        self.rev = 0  # changes with what the page shows
        self.files = []  # {name, folder, day}, and their paths beside
        self._paths = []
        self.item = None  # the `Import` of the one chosen
        self.name = ""  # its file's name
        self.problem = ""  # why it, or the last thing done with it, did not go
        self.twin = None  # the folder of the same one imported before
        self._work, self._told, self._doing = None, 0.0, ""

    @property
    def busy(self):
        return self._work is not None

    @property
    def ready(self):
        return not self.busy and self.item is not None and not self.problem and self.item.ready

    def look(self):
        """The list, made again."""
        self.drop()
        self.files, self._paths = [], []
        self._work = self._look()

    def pick(self, n):
        if isinstance(n, int) and not isinstance(n, bool) and 0 <= n < len(self._paths):
            self.drop()
            self.name, self.item = self.files[n]["name"], Import(self._paths[n], self.xplane)
            self._again()

    def answer(self, key, value):
        """What the pilot chose on the card: one of what was offered."""
        if self.item is None or self.busy:
            return
        offered = {q["key"]: [v for v, _ in q["options"]] for q in self.item.questions}
        offered.update({f["set"]["key"]: [v for v, _ in f["set"]["options"]] for f in self.item.facts if f["set"]})
        if value in offered.get(key, ()):
            self.item.answer(key, value)
            self._again()

    def drop(self):
        """Back to the list; what was being done is left."""
        if self._work is not None:
            self._work.close()
        self.item, self.name, self.problem, self.twin, self._work, self._doing = None, "", "", None, None, ""
        self.rev += 1

    def _again(self):
        self.problem, self.twin = "", None
        self._work = self.item.steps()
        self.rev += 1

    def step(self, budget_s, clock=time.perf_counter):
        """Some of the work. True while there is more."""
        if self._work is None:
            return False
        began = clock()
        try:
            while clock() - began < budget_s:
                next(self._work)
            if self.item is not None and self.item.doing != self._doing and clock() - self._told > PROGRESS_S:
                self._told, self._doing = clock(), self.item.doing
                self.rev += 1
            return True
        except StopIteration:
            if self.item is not None:
                self.twin = self.item.twin(self.adventures)
        except PackageError as exc:
            self.problem = f"This package cannot be used: {exc}."
        except Exception:
            self.problem = "This package cannot be used: an error, see XPPython3Log.txt."
            self.log(f"error reading the package {self.name}, ignored:\n" + traceback.format_exc())
        self._work = None
        self.rev += 1
        return False

    def _look(self):
        found = []
        for label, folder in self.folders:
            try:
                with os.scandir(folder) as entries:
                    there = [e for e in entries if e.name.lower().endswith(ENDINGS)]
            except OSError:
                continue
            here = []
            for entry in there:
                try:
                    if entry.is_file():
                        here.append((entry.stat().st_mtime, entry.name, entry.path))
                except OSError:  # a link to nowhere, or one that cannot be read: the others are there
                    pass
            for when, name, path in sorted(here, reverse=True)[:MOST_FILES]:
                yield
                if name.lower().endswith(".dphx") or has_task(path):
                    found.append((when, {"name": name, "folder": label, "day": time.strftime("%Y-%m-%d", time.localtime(when))}, path))
        found.sort(key=lambda row: row[0], reverse=True)
        self.files, self._paths = [row[1] for row in found], [row[2] for row in found]

    def save(self):
        """The new adventure's folder, or None with the problem told."""
        try:
            folder = self.item.save(self.adventures)
            self.log(f"{self.name} imported to {folder}")
            return folder
        except PackageError as exc:
            self.problem = f"Not saved: {exc}."
        except Exception:
            self.problem = "Not saved: an error, see XPPython3Log.txt."
            self.log(f"error saving the package {self.name}, ignored:\n" + traceback.format_exc())
        self.rev += 1
        return None

    # --- for the page -------------------------------------------------------------------------

    def listing(self):
        return {"files": self.files, "busy": self.busy and self.item is None, "folders": [path for _, path in self.folders]}

    def draft(self):
        """The card of the one chosen, as far as it is known."""
        item = self.item
        out = {"draft": True, "name": item.title or self.name, "kind": f"{item.author}, imported from SSC format" if item.author else "", "goal": "", "about": "",
               "question": "", "hint": "", "tips": [], "facts": [], "banner": None, "map": None, "questions": [], "details": [], "notes": []}
        if self.busy:
            return out
        if item.adventure is not None:
            shown = card(item.adventure)
            out.update({key: shown[key] for key in ("goal", "about", "map")})
        out.update(facts=item.facts, questions=item.questions, details=item.details, notes=item.notes)
        return out

    def words(self):
        """([(text, good or wait)], [(label, action)]) under the card."""
        item, back = self.item, ("Cancel", "cancel")
        if self.busy:
            return [(f"{item.doing}...", "wait")], [back]
        if self.problem:
            return [(self.problem, "wait")], [back]
        if item.problems:
            return [("This package cannot be flown: " + "; ".join(item.problems) + ".", "wait")], [back]
        if not item.ready:
            return [("Answer the question above to go on.", "wait")], [back]
        if self.twin is not None:
            return [("You have this one already, in My Adventures.", "")], [back, ("Save a copy", "save"), ("Open it", "open_twin")]
        return [("Import & Fly ends the flight you are in. Save for later leaves it as it is.", "")], [back, ("Save for later", "save"), ("Import & Fly", "import_fly")]


def has_task(path):
    """A ZIP with a .pln inside."""
    try:
        with zipfile.ZipFile(path) as z:
            return any(name.lower().endswith(".pln") for name in z.namelist())
    except (OSError, zipfile.BadZipFile, zlib.error, EOFError, ValueError, RuntimeError, NotImplementedError):
        return False
