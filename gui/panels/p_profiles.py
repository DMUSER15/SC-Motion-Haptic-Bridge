"""Motion profiles card: per-class motion profiles from YOUR base profile, for the active motion path.

One tool, and it always says which motion path it is making profiles for (the active output from the
Motion output card; SimHub when YawVR is not installed):
  SimHub          your exported SimHub motion profile -> one profile per class (Small / Medium / Large ships,
                  Gravlev, Ground, On Foot), each an exact copy of yours with its own vehicle list. A YawVR seat
                  driven by SimHub uses this path too.
  YawVR GameLink  your exported GameLink profile -> one GameLink profile with your rows copied per class
                  (Small_PitchRate, ...). Shown ONLY while YawVR is the active output: it is the step after
                  switching to YawVR.
Both: you tune each class by hand afterwards (SimHub / GameLink), nothing is written into SimHub's or
GameLink's folders, and the checks look for two motion paths at once (a vehicle in two SimHub profiles;
plain and class rows both on in a GameLink profile). Logic: setup/common/scm_motion_profiles.py.
"""
import os
import subprocess
import sys

from PySide6 import QtCore, QtWidgets

from ui_base import Panel as Base

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for _d in (os.path.join(_ROOT, "scripts"), os.path.join(_ROOT, "setup", "common")):
    if _d not in sys.path:
        sys.path.insert(0, _d)
try:
    import scm_motion_profiles as MP
except Exception:  # noqa: BLE001  an incomplete install: the card stays hidden
    MP = None
try:
    import scm_output as O
except Exception:  # noqa: BLE001
    O = None

PANEL = {"id": "profiles", "title": "Motion profiles"}

SIMHUB_STEPS = ("Import them in SimHub: Motion -> Profiles -> Import, one file at a time (answer Yes when SimHub asks "
                "to overwrite a profile with the same name). Set profile switching to Automatic. Every class profile is "
                "a copy of your base profile: tune each one by hand for your platform.")
GAMELINK_STEPS = ("Import it in GameLink: Motion profiles -> import (the arrow-in icon beside the profile list), pick "
                  "the file, make it the active profile. Each class has its own rows (Small_..., Medium_..., "
                  "OnFoot_...): tune them by hand. The plain-input rows of your old profile are not in it, so only one "
                  "motion path is active.")


def active_path():
    """-> (path, text): "simhub" / "yawvr" / None (motion output off, or nothing to make profiles for)."""
    if O is None:
        return "simhub", "SimHub"
    try:
        inst = O.installed()
        act, _why = O.read_active(default=inst[0])
    except Exception:  # noqa: BLE001
        return "simhub", "SimHub"
    if act == "off":
        return None, "motion output is OFF"
    return act, O.NAMES.get(act, act)


class Panel(Base):
    def build(self):
        self.path_label = QtWidgets.QLabel("")
        self.path_label.setTextFormat(QtCore.Qt.RichText)
        self.path_label.setWordWrap(True)
        self.body.addWidget(self.path_label)
        self.info = self.detail()
        self.last_folder = None
        self.b_sh = self.button("Create SimHub profiles...", self.create_simhub,
                                tip="Pick your exported SimHub motion profile; writes one copy per class")
        self.b_shc = self.button("Check SimHub profiles", self.check_simhub,
                                 tip="Reads SimHub's profiles (read-only): a vehicle in two profiles, vehicles in none")
        self.b_gl = self.button("Create GameLink profile...", self.create_gamelink,
                                tip="Pick your exported GameLink profile; writes one profile with your rows per class")
        self.b_glc = self.button("Check a GameLink profile...", self.check_gamelink,
                                 tip="Two motion paths (plain and class rows both on), Ground rows on")
        self.b_open = self.button("Open folder", self.open_folder, tip="The folder with the files made last")

    def visible_for(self, snap):
        return MP is not None

    # ---------------------------------------------------------------- dialogs (one place: tests replace them)
    def ask_file(self, title, pattern):
        f, _ = QtWidgets.QFileDialog.getOpenFileName(self, title, os.path.expanduser("~"), pattern)
        return f or None

    def ask_folder(self, title, start):
        d = QtWidgets.QFileDialog.getExistingDirectory(self, title, start or os.path.expanduser("~"))
        return d or None

    def report(self, title, text, warn=False):
        (QtWidgets.QMessageBox.warning if warn else QtWidgets.QMessageBox.information)(self, title, text)

    # ---------------------------------------------------------------- SimHub
    def create_simhub(self):
        base = self.ask_file("Your SimHub motion profile (the base for every class)",
                             "SimHub motion profile (*.shmotionprofile);;All files (*)")
        if not base:
            return None
        try:
            r = MP.create_simhub(base)
        except MP.ProfileError as e:
            self.report("Not a usable base profile", str(e), warn=True)
            return None
        self.last_folder = r["folder"]
        c = r["check"]
        lines = ["Motion path: SimHub. %d profiles made from %s in:\n%s\n" % (len(r["files"]), os.path.basename(base), r["folder"])]
        lines += ["  %-22s %3d vehicles" % (n, k) for n, k in r["groups"].items()]
        if c["duplicates"]:
            lines.append("\nBUG: vehicles in two profiles: %s" % ", ".join(sorted(c["duplicates"])))
        lines += ["", SIMHUB_STEPS, "", "Afterwards: Check SimHub profiles finds vehicles you listed in two profiles by hand."]
        self.control.say("motion profiles: SimHub set made in %s" % r["folder"])
        self.report("SimHub profiles made", "\n".join(lines), warn=bool(c["duplicates"]))
        return r

    def simhub_folders(self):
        sc = getattr(self.control, "sc", None)
        d = getattr(sc, "SIMHUB_DIR", None) if sc else None
        return [x for x in (d,) if x and os.path.isdir(x)]

    def check_simhub(self):
        found, where = [], None
        for d in self.simhub_folders():
            found = MP.scan_simhub(d)
            where = d
            if found:
                break
        if not found:
            d = self.ask_folder("Where are your SimHub motion profiles? (SimHub's folder, or a folder of exported profiles)",
                                where)
            if not d:
                return None
            found, where = MP.scan_simhub(d), d
        c = MP.check_simhub(found)
        store = MP.simhub_profiles_file(where) if where and os.path.isdir(where) else None
        lines = ["Motion path: SimHub. Read %d Star Citizen motion profiles from %s (nothing changed)."
                 % (c["count"], store or where)]
        if c["duplicates"]:
            lines.append("\nIN TWO OR MORE PROFILES (SimHub's choice between them is not documented: remove each vehicle "
                         "from all but one profile, or create the set again and import it):")
            lines += ["  %s: %s" % (vid, ", ".join(names)) for vid, names in sorted(c["duplicates"].items())[:40]]
        if c["missing"]:
            lines.append("\nIn no profile (SimHub keeps the LAST profile for these): %d, e.g. %s"
                         % (len(c["missing"]), ", ".join(c["missing"][:8])))
        if c["empty"]:
            lines.append("\nProfiles without vehicles (used only before any vehicle profile was picked): %s"
                         % ", ".join(c["empty"][:8]))
        ok = not c["duplicates"] and not c["missing"] and c["count"] > 0
        if ok:
            lines.append("\nOK: every vehicle is in exactly one profile.")
        if c["count"] == 0:
            lines.append("\nNo Star Citizen motion profiles found there.")
        self.report("SimHub profiles", "\n".join(lines), warn=not ok)
        return c

    # ---------------------------------------------------------------- GameLink
    def create_gamelink(self):
        if active_path()[0] != "yawvr":
            self.report("YawVR is not the active output", "Switch the Motion output card to YawVR first: this makes a "
                        "profile for YawVR GameLink. For a YawVR seat driven by SimHub use Create SimHub profiles.", warn=True)
            return None
        base = self.ask_file("Your GameLink profile for Star Citizen (SC Motion Bridge) (the base for every class)",
                             "GameLink profile (*.yawglprofile);;All files (*)")
        if not base:
            return None
        try:
            r = MP.create_gamelink(base)
        except MP.ProfileError as e:
            self.report("Not a usable base profile", str(e), warn=True)
            return None
        self.last_folder = r["folder"]
        lines = ["Motion path: YawVR GameLink. Profile made from %s (%d rows) in:\n%s\n"
                 % (os.path.basename(base), r["rows"], r["files"][0])]
        lines += ["NOTE: " + n for n in r["notes"]]
        lines += ["CHECK: " + p for p in r["check"]]
        lines += ["", GAMELINK_STEPS, "", "YawVR plugin 0.2.1 or newer is needed (it has the class inputs). UNTESTED on a seat: "
                  "Emulator first, then nobody in the seat."]
        try:   # 0.3.0: class rows move only after the multiple-profiles opt-in
            import scm_yawvr as YV
            if YV.profiles_mode()["mode"] != "multiple":
                lines += ["", "MULTIPLE PROFILES ARE OFF (plugin 0.3.0 default: single profile): this per-class profile "
                          "keeps the seat STILL until you opt in on the Motion output card (Use multiple profiles..., "
                          "with its warning). Back to one profile there at any time."]
        except Exception:  # noqa: BLE001  older plugin folders: no opt-in
            pass
        self.control.say("motion profiles: GameLink profile made in %s" % r["folder"])
        self.report("GameLink profile made", "\n".join(lines), warn=bool(r["check"]))
        return r

    def check_gamelink(self):
        f = self.ask_file("A GameLink profile to check", "GameLink profile (*.yawglprofile);;All files (*)")
        if not f:
            return None
        try:
            probs = MP.check_gamelink(MP.load_gamelink_base(f))
        except MP.ProfileError as e:
            self.report("Not a GameLink profile", str(e), warn=True)
            return None
        self.report("GameLink profile", "Motion path: YawVR GameLink. %s\n\n%s" % (
            os.path.basename(f), "\n\n".join(probs) if probs else "OK: one motion path (no plain-input motion rows "
            "together with class rows), Ground rows off."), warn=bool(probs))
        return probs

    def open_folder(self):
        d = self.last_folder or (MP.out_dir("") if MP else None)
        if not d:
            return
        os.makedirs(d, exist_ok=True)
        try:
            if os.name == "nt":
                os.startfile(d)  # noqa: S606
            else:
                subprocess.Popen(["xdg-open", d], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            self.report("Folder", d)

    # ---------------------------------------------------------------- refresh
    def refresh(self, snap):
        path, text = active_path()
        yaw = path == "yawvr"
        self.light.set("green" if path else "off")
        if path == "simhub":
            self.path_label.setText("Making profiles for: <b>SimHub</b> (per-class SimHub motion profiles)")
            self.status.setText("Motion path: SimHub")
        elif yaw:
            self.path_label.setText("Making profiles for: <b>YawVR GameLink</b> (one GameLink profile, rows per class)")
            self.status.setText("Motion path: YawVR GameLink")
        else:
            self.path_label.setText("Motion output is <b>off</b>: pick SimHub or YawVR in the Motion output card first.")
            self.status.setText("Motion path: none")
        self.info.setText("Every class profile starts as an exact copy of your own profile; you tune each class by hand "
                          "afterwards. Classes: Small / Medium / Large ships, Gravlev, Ground, On Foot (unknown vehicles "
                          "count as Medium). A YawVR seat driven by SimHub uses the SimHub profiles."
                          + (" Step after switching to YawVR: create the GameLink profile from your own." if yaw else ""))
        for b in (self.b_sh, self.b_shc):
            b.setVisible(path == "simhub")
        for b in (self.b_gl, self.b_glc):
            b.setVisible(yaw)
        self.b_open.setEnabled(path is not None)
