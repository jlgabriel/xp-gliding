"""A Sim Soaring Club package: a .zip or .dphx with a soaring task (.pln), its sheet (.dph: airfield, runway,
date, hour, author) and its weather for MSFS (.wpr).

Held in memory: nothing is unpacked, so no name in it leads anywhere. Only those three kinds are read, each up
to a size. The files in it are never taken by their order: with more than one that could be, `Package` says
which and the pilot chooses. Seven of the eleven tasks at hand in December 2026 have two .wpr, for MSFS 2024
and 2020, and the sheet names the one it means; in one of them by its whole path in the author's computer, so
only the file's name is compared.

Pure Python: no `xp`.
"""

import hashlib
import re
import xml.etree.ElementTree as ET
import zipfile
import zlib

ENDINGS = (".zip", ".dphx")
MAX_MEMBERS = 500
MAX_PART = 2_000_000  # bytes of one file, unpacked: they have some tens of thousands at most
MAX_PARTS = 40  # files of the three kinds


class PackageError(ValueError):
    """Why a package cannot be used, for the pilot to read."""


class Part:
    """One of its files: `path` as in the package, `name` alone."""

    def __init__(self, path, data):
        self.path, self.data = path, data
        self.name = base_name(path)


class Package:
    def __init__(self, path):
        self.plans, self.sheets, self.weathers = [], [], []
        kinds = {".pln": self.plans, ".dph": self.sheets, ".wpr": self.weathers}
        try:
            with zipfile.ZipFile(path) as z:
                members = z.infolist()
                if len(members) > MAX_MEMBERS:
                    raise PackageError(f"it has {len(members)} files, too many for a task's package")
                wanted = {}
                for info in members:
                    kind = info.filename.lower()[-4:]
                    if kind in kinds and not info.is_dir():
                        if info.filename in wanted:
                            raise PackageError(f"it has two files with the name {info.filename}")
                        wanted[info.filename] = info
                if len(wanted) > MAX_PARTS:
                    raise PackageError("it has too many tasks and weather files")
                for name in sorted(wanted, key=str.lower):
                    with z.open(wanted[name]) as f:
                        data = f.read(MAX_PART + 1)  # what it says of its size may be wrong
                    if len(data) > MAX_PART:
                        raise PackageError(f"{base_name(name)} is too large")
                    kinds[name.lower()[-4:]].append(Part(name, data))
        except OSError as exc:
            raise PackageError(f"it could not be read: {exc.strerror or exc}") from None
        except (zipfile.BadZipFile, zlib.error, EOFError):
            raise PackageError("it is damaged, or not a ZIP file") from None
        except (RuntimeError, NotImplementedError):  # with a password, or packed in a way Python does not know
            raise PackageError("its files are locked or packed in a way that is not known") from None
        if not self.plans:
            raise PackageError("there is no task (.pln) in it")

    def named_weather(self, sheet):
        """The .wpr files the sheet means, by name alone: usually one. [] if it names none that is here."""
        wanted = base_name(sheet.get("WeatherFilename", "")).lower()
        return [part for part in self.weathers if part.name.lower() == wanted] if wanted else []


def base_name(path):
    return re.split(r"[\\/]", path)[-1].strip()


def digest(*parts):
    """What tells one task from another with the same title."""
    total = hashlib.sha256()
    for part in parts:
        data = b"" if part is None else part.data
        total.update(len(data).to_bytes(8, "big") + data)
    return total.hexdigest()


def xml(data):
    """An XML file's root element. PackageError if it is not one, or has definitions of its own."""
    text = data.decode("utf-16", "replace") if data[:2] in (b"\xff\xfe", b"\xfe\xff") else data.decode("utf-8-sig", "replace")
    if "<!DOCTYPE" in text.upper() or "<!ENTITY" in text.upper():
        raise PackageError("an XML file in it has definitions of its own: not read")
    try:
        return ET.fromstring(text)
    except (ET.ParseError, ValueError) as exc:
        raise PackageError(f"an XML file in it is damaged ({exc})") from None


def read_sheet(data):
    """The sheet as {tag: text}, the first of each, on one line and with nothing that does not print."""
    sheet = {}
    for element in xml(data).iter():
        if len(element) == 0:
            sheet.setdefault(element.tag, plain(element.text or ""))
    return sheet


def plain(text):
    """On one line. The club's sheets write a new line as ($*$)."""
    return "".join(c for c in " ".join(text.replace("($*$)", " ").split()) if c.isprintable())


def date_and_hour(sheet):
    """((month, day), local hour) or None for what it does not say. SimDate and SimTime both have a date:
    the day is SimDate's and the hour SimTime's."""
    date = re.match(r"\d{4}-(\d\d)-(\d\d)", sheet.get("SimDate", "") or sheet.get("SimTime", ""))
    clock = re.search(r"T(\d\d):(\d\d)", sheet.get("SimTime", ""))
    day = (int(date[1]), int(date[2])) if date and 1 <= int(date[1]) <= 12 and 1 <= int(date[2]) <= 31 else None
    hour = int(clock[1]) + int(clock[2]) / 60.0 if clock and int(clock[1]) < 24 and int(clock[2]) < 60 else None
    return day, hour
