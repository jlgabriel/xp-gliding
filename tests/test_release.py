"""The version the public text names must be the package's."""

import os
import re

from xp_gliding import __version__

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(path):
    with open(os.path.join(REPO, path), encoding="utf-8") as f:
        return f.read()


def test_the_public_text_names_the_packages_version():
    assert f"**Version {__version__}.**" in read("README.md")
    assert f"current version is {__version__}." in read("docs/README.md")
    guide = read("docs/pilot-guide.md")
    assert f"This guide is for version {__version__}." in guide
    assert f"`xp-gliding-{__version__}.zip`" in guide
    assert f"It describes version {__version__}." in read("docs/how-it-works.md")


def test_the_changelog_has_the_version_or_it_is_unreleased():
    headings = re.findall(r"^## (.+)$", read("CHANGELOG.md"), flags=re.MULTILINE)
    released = [h.split(" ")[0] for h in headings if h != "Unreleased"]
    assert released[0] == __version__, "the newest released heading is the package's version"


def test_the_zip_brings_the_folder_for_the_pilots_cloud_styles(tmp_path):
    import sys
    import zipfile
    sys.path.insert(0, os.path.join(REPO, "tools"))
    try:
        import make_release
    finally:
        sys.path.pop(0)
    from xp_gliding.adapter.styles import OWN_FOLDER
    assert make_release.STYLES_FOLDER == OWN_FOLDER
    top = f"xp-gliding-{__version__}"
    with zipfile.ZipFile(make_release.build(str(tmp_path))) as z:
        names = set(z.namelist())
        readme = z.read(f"{top}/{OWN_FOLDER}/README.txt").decode("utf-8")
    assert {f"{top}/PI_xp_gliding.py", f"{top}/xp_gliding/assets/clouds/standard/cumulus.obj",
            f"{top}/xp_gliding/assets/tasks/santiago-short-triangle.cup",
            f"{top}/README.txt", f"{top}/LICENSE"} <= names
    assert {f"{top}/xp_gliding/assets/wave/lenticular.{ext}" for ext in ("obj", "pss", "png")} <= names
    # The Flight Computer's page: every file the page loads.
    assert {f"{top}/xp_gliding/web/{name}" for name in ("index.html", "app.css", "app.js", "format.js",
                                                        "flight.js", "map.js", "task.js", "glide.js", "vendor/leaflet/leaflet.js",
                                                        "vendor/leaflet/leaflet.css",
                                                        "vendor/leaflet/LICENSE")} <= names
    # The adventures' page with its font, and the adventures with their pictures.
    assert {f"{top}/xp_gliding/web/{name}" for name in (
        "adventures.html", "adventures.css", "adventures.js", "vendor/barlow/LICENSE",
        "vendor/barlow/barlow-semi-condensed-latin-400-normal.woff2")} <= names
    assert {f"{top}/xp_gliding/assets/adventures/{folder}/{name}"
            for folder in os.listdir(os.path.join(REPO, "xp_gliding", "assets", "adventures"))
            for name in ("flight.json", "cover.jpg", "banner.jpg", "map.jpg", "map.json")} <= names
    assert [n for n in names if f"/{OWN_FOLDER}/" in n] == [f"{top}/{OWN_FOLDER}/README.txt"]
    # What is for development only stays out.
    assert not [n for n in names if "/web/dev/" in n or "__pycache__" in n or n.endswith((".pyc", ".pyo"))
                or n.startswith((f"{top}/tools/", f"{top}/tests/", f"{top}/docs/", f"{top}/notes/"))]
    assert "Cloud style" in readme and readme.count("\r\n") == readme.count("\n")
