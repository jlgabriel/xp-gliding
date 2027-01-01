"""Install the xp-gliding plugin into X-Plane's PythonPlugins folder.

Usage:
    python tools/install_plugin.py [--xplane "D:/.../X-Plane 12"] [--dry-run]

Copies `PI_xp_gliding.py` and the `xp_gliding` package (without caches) into
`Resources/plugins/PythonPlugins/`, replacing a previous copy of the package
so that deleted modules do not linger. X-Plane must be restarted afterwards:
XPPython3's "Reload scripts" does not reload submodules and is unreliable
with numpy (XPPython3's own documentation). The X-Plane folder defaults to
the XPLANE_DIR environment variable.

License: GPL-3.0-or-later.
"""

import argparse
import os
import shutil
import sys
import tempfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENTRY = "PI_xp_gliding.py"
PACKAGE = "xp_gliding"
IGNORE = shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo")


def install(xplane_dir, dry_run=False):
    dest = os.path.join(xplane_dir, "Resources", "plugins", "PythonPlugins")
    if not os.path.isdir(dest):
        raise SystemExit(f"not found: {dest} (is XPPython3 installed and run once?)")
    pkg_dest = os.path.join(dest, PACKAGE)
    if os.path.exists(pkg_dest) and not os.path.isfile(os.path.join(pkg_dest, "__init__.py")):
        raise SystemExit(f"{pkg_dest} exists but is not a Python package; not touching it")
    entry_dest = os.path.join(dest, ENTRY)
    if os.path.lexists(entry_dest) and not os.path.isfile(entry_dest):
        raise SystemExit(f"{entry_dest} exists but is not a file; not touching it")
    actions = [f"copy {ENTRY} -> {dest}"]
    if os.path.exists(pkg_dest):
        actions.append(f"replace {pkg_dest}")
    else:
        actions.append(f"create {pkg_dest}")
    for line in actions:
        print(("[dry run] " if dry_run else "") + line)
    if dry_run:
        return
    # Both whole first, in a folder of this install's own beside them, and only then the old ones away: a full disk,
    # or a file held by X-Plane, left none. Nothing else there is touched: what an install cut short left is not
    # this one's to delete, and may be the only copy.
    work = tempfile.mkdtemp(prefix="xp-gliding-install-", dir=dest)
    moved = []  # (from, to), to go back over
    try:
        shutil.copytree(os.path.join(REPO, PACKAGE), os.path.join(work, PACKAGE), ignore=IGNORE)
        shutil.copy2(os.path.join(REPO, ENTRY), os.path.join(work, ENTRY))
        for name in (PACKAGE, ENTRY):
            there = os.path.join(dest, name)
            steps = [(there, os.path.join(work, "old-" + name))] if os.path.exists(there) else []
            for a, b in steps + [(os.path.join(work, name), there)]:
                os.rename(a, b)
                moved.append((a, b))
    except BaseException:
        try:
            for a, b in reversed(moved):
                os.rename(b, a)
        except OSError as exc:
            print(f"could not put the old one back ({exc}): it is in {work}")
        else:
            shutil.rmtree(work, ignore_errors=True)
        raise
    shutil.rmtree(work, ignore_errors=True)
    count = sum(len(files) for _, _, files in os.walk(pkg_dest))
    print(f"installed {count} package files; restart X-Plane to load them")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Install xp-gliding into X-Plane 12")
    parser.add_argument("--xplane", default=os.environ.get("XPLANE_DIR"),
                        help="X-Plane 12 folder (default: $XPLANE_DIR)")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    if not args.xplane:
        parser.error("give --xplane or set XPLANE_DIR")
    install(args.xplane, args.dry_run)


if __name__ == "__main__":
    sys.exit(main())
