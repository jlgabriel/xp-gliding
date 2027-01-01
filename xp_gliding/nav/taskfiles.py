"""The Flight Computer's task files: SeeYou CUP files (`cup.py`) and PLN soaring tasks, MSFS
flight plans that hold a task (`pln.py`), told apart by their extension. Both read to a `cup.CupFile`, so a
task is loaded, kept and flown the same way whatever its file.

Pure Python: no `xp`, nothing of the engine.
"""

import os

from . import cup, pln


def find_files(folder):
    """The task files in a folder, by name, sorted without regard to case."""
    return cup.find_files(folder, cup.TASK_EXTENSIONS)


def load(path):
    """A task file to its CupFile, read by its extension. Raises OSError if it cannot be read, and nothing else:
    a damaged file the readers did not foresee is one with no task, or one kept from the last time would stop the
    plugin as it starts (an outside review before 3.0)."""
    reader = pln if os.path.splitext(path)[1].lower() == ".pln" else cup
    try:
        return reader.load(path)
    except OSError:
        raise
    except Exception as exc:
        broken = cup.CupFile()
        broken.refused = f"not read: damaged ({exc})"
        broken.notes.append(broken.refused)
        return broken
