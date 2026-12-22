import io
import json
import zipfile

import pytest

from jarvis import updater


def make_zip(path, files, prefix=""):
    with zipfile.ZipFile(path, "w") as z:
        for name, data in files.items():
            z.writestr(prefix + name, data)


def test_version_compare():
    assert updater.is_newer("0.6.0", "0.5.0") and updater.is_newer("v1.0", "0.9.9")
    assert not updater.is_newer("0.5.0", "0.5.0") and not updater.is_newer("", "0.5.0")


@pytest.mark.parametrize("prefix", ["", "jarvis-main/"])
def test_install_replaces_code_but_keeps_user_files(tmp_path, monkeypatch, prefix):
    root = tmp_path / "JARVIS"
    (root / "jarvis").mkdir(parents=True)
    (root / "data").mkdir()
    (root / "jarvis" / "__init__.py").write_text('__version__ = "0.5.0"')
    (root / "config.json").write_text('{"mine": 1}')
    (root / "data" / "memory.json").write_text("[1]")
    (root / "requirements.txt").write_text("a")
    src = tmp_path / "rel.zip"
    make_zip(src, {"jarvis/__init__.py": '__version__ = "0.6.0"', "jarvis/app.py": "# new",
                   "config.json": '{"theirs": 1}', "data/memory.json": "[]", "requirements.txt": "a",
                   "install.bat": "@echo off"}, prefix)
    monkeypatch.setattr(updater, "_download", lambda url, dest, progress: dest.write_bytes(src.read_bytes()))
    v = updater.install({"url": "x", "version": "0.6.0"}, root=root, pip=False)
    assert v == "0.6.0"
    assert (root / "jarvis" / "app.py").read_text() == "# new"
    assert (root / "install.bat").exists()
    assert json.loads((root / "config.json").read_text()) == {"mine": 1}
    assert (root / "data" / "memory.json").read_text() == "[1]"
    assert not (root / "data" / "update.zip").exists()


def test_rejects_foreign_or_unsafe_archives(tmp_path, monkeypatch):
    root = tmp_path / "J"
    root.mkdir()
    bad = tmp_path / "bad.zip"
    make_zip(bad, {"readme.txt": "hi"})
    monkeypatch.setattr(updater, "_download", lambda url, dest, progress: dest.write_bytes(bad.read_bytes()))
    with pytest.raises(updater.UpdateError):
        updater.install({"url": "x"}, root=root, pip=False)
    evil = tmp_path / "evil.zip"
    make_zip(evil, {"jarvis/__init__.py": "", "jarvis/app.py": "", "../../evil.txt": "x"})
    monkeypatch.setattr(updater, "_download", lambda url, dest, progress: dest.write_bytes(evil.read_bytes()))
    with pytest.raises(updater.UpdateError):
        updater.install({"url": "x"}, root=root, pip=False)
    assert not (tmp_path / "evil.txt").exists()


def test_latest_reads_version_from_main(monkeypatch):
    seen = {}

    class R(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def urlopen(req, timeout=0):
        seen["url"] = req.full_url
        return R(b'"""x"""\n__version__ = "0.7.1"\n')
    monkeypatch.setattr(updater.urllib.request, "urlopen", urlopen)
    info = updater.latest("o/r")
    assert seen["url"] == "https://raw.githubusercontent.com/o/r/main/jarvis/__init__.py"
    assert info["version"] == "0.7.1" and info["url"] == "https://codeload.github.com/o/r/zip/refs/heads/main"


def test_private_repo_gives_clear_error(monkeypatch):
    def urlopen(req, timeout=0):
        raise updater.urllib.error.HTTPError(req.full_url, 404, "nf", {}, None)
    monkeypatch.setattr(updater.urllib.request, "urlopen", urlopen)
    with pytest.raises(updater.UpdateError, match="private"):
        updater.latest("o/r")
