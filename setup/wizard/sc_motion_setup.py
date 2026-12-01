#!/usr/bin/env python3
"""sc_motion_setup.py - SC Motion setup: install, update, check and report, in one window.

Built into SC-Motion-Setup.exe (Windows) and SC-Motion-Setup (Linux) with PyInstaller
(tools/build_setup.py; GitHub Actions builds both for every release tag). Double-click it:
there is nothing to type. It can also run from a program folder:

  python3 setup/wizard/sc_motion_setup.py           (needs PySide6)
  python3 setup/wizard/sc_motion_setup.py --check   no window: print what it finds and exit
  python3 setup/wizard/sc_motion_setup.py --selftest FOLDER   run the helper in a program folder

Pages: Welcome -> Get ready (Python, program files: download or update) -> Checks (what is
needed, with a Fix button for each problem) -> Install (every step, none hidden) -> Verify ->
Connection test (live checklist while you start the game) -> Done. "Report a problem" is on
every page: it builds one zip with every log and opens a pre-filled GitHub issue.

The work itself is done by the program folder's own installer, verifier and updater, run with
your Python (wiz_core.py explains how); this file is only the window.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import wiz_core as W  # noqa: E402

TITLE = "SC Motion setup"


def check_mode():
    """--check: what the setup program would start with (no window, nothing changed)."""
    py, v = W.find_python()
    ex = W.find_existing()
    print("%s %s (%s)" % (TITLE, W.SETUP_VERSION, W.PLATFORM))
    print("Python:          %s" % ("%s (%s)" % (" ".join(py), ".".join(map(str, v))) if py else "not found"))
    print("Program folder:  %s" % ("%s (%s, version %s)" % (ex["root"], ex["kind"], ex["version"]) if ex else
                                   "none yet; would download into %s" % W.free_folder(W.default_folder())))
    print("Channel:         %s" % W.channel_title(W.channel_for((ex or {}).get("version"), W.load_config().get("setup_channel"))))
    print("Installs:        %s" % (W.setup_release() or "the newest release (no release built in)"))
    print("Saved choices:   %s" % W.config_path())
    print("Setup logs:      %s" % W.state_dir())
    ok = os.path.isfile(W.runner_path())
    print("Helper:          %s" % ("present" if ok else "MISSING: %s" % W.runner_path()))
    return 0 if ok else 3


def selftest(folder):
    """--selftest FOLDER: start the helper with your Python in a program folder (what every page
    does) and print its answer. For build checks; changes nothing."""
    py, _v = W.find_python()
    if not py:
        print("no Python found")
        return 2
    code, lines, events = W.run_capture(W.runner_argv(py, os.path.abspath(folder), "info"), timeout=120)
    info = next((e for e in events if e.get("ev") == "info"), None)
    print(info if info else "no answer (exit %s): %s" % (code, " | ".join(lines[-5:])))
    return 0 if info else 3


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--check" in argv:
        return check_mode()
    if "--selftest" in argv:
        i = argv.index("--selftest")
        return selftest(argv[i + 1] if len(argv) > i + 1 else ".")
    try:
        import PySide6.QtWidgets  # noqa: F401
    except ImportError:
        print("The setup window needs PySide6 (the built SC-Motion-Setup program has it). From a program "
              "folder: pip install --user PySide6, or use --check.")
        return 2
    import wiz_window
    return wiz_window.run(argv)


if __name__ == "__main__":
    sys.exit(main())
