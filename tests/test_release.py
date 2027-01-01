"""The version the public text names must be the package's."""

import os
import re
import shutil
import subprocess

import pytest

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


def tool(name):
    import importlib.util
    spec = importlib.util.spec_from_file_location(name, os.path.join(REPO, "tools", f"{name}.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_what_git_ignores_does_not_go_into_the_zip(tmp_path, monkeypatch):
    """In a repository of its own: nothing is put in this one, which another run may be reading."""
    release = tool("make_release")
    monkeypatch.setattr(release, "REPO", str(tmp_path))
    for name in ("PI_xp_gliding.py", "xp_gliding/__init__.py", "xp_gliding/new.py", "xp_gliding/pilots.log"):
        (tmp_path / name).parent.mkdir(exist_ok=True)
        (tmp_path / name).write_text("")
    (tmp_path / ".gitignore").write_text("*.log\n")
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "add", "xp_gliding/__init__.py"], cwd=tmp_path, check=True)
    assert [name for _, name in release.package_files()] == ["PI_xp_gliding.py", "xp_gliding/__init__.py", "xp_gliding/new.py"]


@pytest.fixture
def plugins(tmp_path):
    """X-Plane's folder with a plugin installed, and two folders that are someone's own."""
    there = tmp_path / "Resources" / "plugins" / "PythonPlugins"
    for name in ("xp_gliding", "xp_gliding.old", "xp_gliding.new"):
        (there / name).mkdir(parents=True)
        (there / name / "__init__.py").write_text("old")
    (there / "PI_xp_gliding.py").write_text("old")
    return there


def all_of(folder):
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


@pytest.mark.parametrize("fails", ["the package", "the entry", "a move 1", "a move 2", "a move 3", "a move 4"])
def test_an_install_that_fails_leaves_all_as_it_was(tmp_path, plugins, monkeypatch, fails):
    install, before, moves, rename = tool("install_plugin"), all_of(plugins), [], os.rename

    def full(src, dst, **_):
        with open(dst, "w") as f:
            f.write("up")
        raise OSError("no space left")

    def held(a, b):
        moves.append(a)
        if len(moves) == int(fails[-1]):
            raise PermissionError("held by another program")
        rename(a, b)
    if fails == "the package":
        monkeypatch.setattr(shutil, "copytree", lambda src, dst, **_: full(src, dst))
    elif fails == "the entry":
        copy2 = shutil.copy2
        monkeypatch.setattr(shutil, "copy2", lambda src, dst, **kw: (full if str(src).endswith("PI_xp_gliding.py") else copy2)(src, dst, **kw))
    else:
        monkeypatch.setattr(install.os, "rename", held)
    with pytest.raises(OSError):
        install.install(str(tmp_path))
    assert all_of(plugins) == before


def test_an_install_changes_the_plugin_and_nothing_else(tmp_path, plugins):
    tool("install_plugin").install(str(tmp_path))
    assert "__version__" in (plugins / "xp_gliding" / "__init__.py").read_text(encoding="utf-8")
    assert (plugins / "PI_xp_gliding.py").read_text(encoding="utf-8") != "old"
    assert sorted(p.name for p in plugins.iterdir()) == ["PI_xp_gliding.py", "xp_gliding", "xp_gliding.new", "xp_gliding.old"]
    assert (plugins / "xp_gliding.old" / "__init__.py").read_text() == (plugins / "xp_gliding.new" / "__init__.py").read_text() == "old"


@pytest.mark.parametrize("name", ["xp_gliding", "PI_xp_gliding.py"])
def test_an_install_does_not_take_a_folder_of_someones_for_the_plugin(tmp_path, plugins, name):
    there = plugins / name
    shutil.rmtree(there) if there.is_dir() else there.unlink()
    there.mkdir()
    (there / "test.txt").write_text("someone's own")
    before = all_of(plugins)
    with pytest.raises(SystemExit, match="not touching it"):
        tool("install_plugin").install(str(tmp_path))
    assert all_of(plugins) == before
