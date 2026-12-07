#!/usr/bin/env python3
"""build_setup.py - build the standalone setup program (setup/wizard) with PyInstaller.

  python3 tools/build_setup.py [--channel release|branch:NAME] [--out DIR] [--version V]

Windows -> DIR/SC-Motion-Setup.exe (asks for administrator rights when started: the install
writes into the D-BOX and SimHub folders). Linux -> DIR/SC-Motion-Setup (x86_64; build it on
an old distribution, e.g. Ubuntu 22.04, so it runs on newer ones such as CachyOS).

PyInstaller cannot build for another system: the Windows program is built on Windows. GitHub
Actions does both for every release tag (.github/workflows/setup.yml in the public repository)
and attaches them to the release. Needs: pip install pyinstaller PySide6-Essentials truststore certifi.

--channel   the line a FRESH install downloads: release (newest GitHub release, default) or
            branch:<name> (a testing branch, e.g. branch:yawvr-testing). An existing install
            keeps its own line (saved in config.json as setup_channel).
--version   written into the program's file name record (wiz_channel.json; shown by --check)
Also writes DIR/<name>.sha256.
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
SRC = os.path.join(REPO, "setup", "wizard")
NAME = "SC-Motion-Setup"
# Qt parts the window does not use (smaller program, fewer false alarms from virus scanners)
EXCLUDE = ["PySide6.QtNetwork", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtWebEngineCore",
           "PySide6.QtWebEngineWidgets", "PySide6.QtMultimedia", "PySide6.QtPdf", "PySide6.Qt3DCore",
           "PySide6.QtCharts", "PySide6.QtDataVisualization", "PySide6.QtSql", "PySide6.QtTest",
           "PySide6.QtOpenGL", "PySide6.QtSvg", "tkinter", "unittest", "pydoc", "grpc", "google"]


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def main(argv):
    ap = argparse.ArgumentParser(prog="build_setup.py")
    ap.add_argument("--channel", default="release")
    ap.add_argument("--out", default=os.path.join(REPO, "dist"))
    ap.add_argument("--version", default="")
    a = ap.parse_args(argv)
    if a.channel != "release" and not (a.channel.startswith("branch:") and len(a.channel) > 7):
        print("--channel must be release or branch:<name>")
        return 1
    try:
        import PyInstaller.__main__ as PI
    except ImportError:
        print("PyInstaller missing: pip install pyinstaller PySide6-Essentials truststore certifi")
        return 2
    win = os.name == "nt"
    work = tempfile.mkdtemp(prefix="sc-setup-build-")
    try:
        src = os.path.join(work, "wizard")
        shutil.copytree(SRC, src, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "wiz_channel.json"))
        with open(os.path.join(src, "wiz_channel.json"), "w") as f:
            json.dump({"channel": a.channel, "version": a.version}, f)
        sep = ";" if win else ":"
        args = [os.path.join(src, "sc_motion_setup.py"), "--name", NAME, "--onefile", "--windowed", "--noconfirm",
                "--clean", "--distpath", a.out, "--workpath", os.path.join(work, "build"),
                "--specpath", work, "--paths", src,
                "--hidden-import", "wiz_window",
                # certificates on a fresh Windows: truststore (Windows checks, fetches missing
                # roots) and certifi (bundled list) - see wiz_core.ssl_context
                "--hidden-import", "truststore", "--hidden-import", "certifi", "--collect-data", "certifi",
                "--add-data", "%s%s." % (os.path.join(src, "wiz_runner.py"), sep),
                "--add-data", "%s%s." % (os.path.join(src, "wiz_channel.json"), sep)]
        for m in EXCLUDE:
            args += ["--exclude-module", m]
        if win:
            args += ["--uac-admin"]
            ico = os.path.join(REPO, "config", "icons", "sc-motion.ico")
            if os.path.isfile(ico):
                args += ["--icon", ico]
        print("pyinstaller " + " ".join(args))
        PI.run(args)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    exe = os.path.join(a.out, NAME + (".exe" if win else ""))
    if not os.path.isfile(exe):
        print("build failed: %s not written" % exe)
        return 3
    digest = sha(exe)
    with open(exe + ".sha256", "w") as f:
        f.write("%s  %s\n" % (digest, os.path.basename(exe)))
    print("RESULT: %s (%.1f MB) sha256 %s, channel %s" % (exe, os.path.getsize(exe) / 1e6, digest, a.channel))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
