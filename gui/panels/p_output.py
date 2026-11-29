"""Motion output card (testing branch; YawVR is UNTESTED, docs/YAWVR.md): which platform gets the
motion - SimHub or YawVR GameLink, never both - switchable while everything runs.

Shown only when YawVR is installed (installer motion outputs "yawvr" or "both"). It only writes
motion_output.json (scripts/scm_output.py, the same as sc_output.py); the running tee reads it
within 0.25 s, sends motion to neither output for 1.0 s (hand-over) and then to the new one.
The shakers (SC Haptics) and the MFD are not affected.
"""
import os
import sys

from PySide6 import QtWidgets

from ui_base import Panel as Base

_SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "scripts")
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)
try:
    import scm_output as O
except Exception:  # noqa: BLE001  an incomplete install: the card stays hidden
    O = None

PANEL = {"id": "output", "title": "Motion output"}
SWITCH_WARNING = ("Star Citizen is running. The platform you switch to starts moving about 1.5 s after this "
                  "(1.0 s with no motion output, then its own fade-in), the other one ramps to its rest position.\n\n"
                  "YawVR support is UNTESTED (testing branch). E-stop within reach of both; first runs with "
                  "nobody in the seat.\n\nSwitch to %s now?")


class Panel(Base):
    def build(self):
        self.info = self.detail()
        self.b = {}
        for value, text in (("simhub", "SimHub"), ("yawvr", "YawVR"), ("off", "Off")):
            self.b[value] = self.button(text, lambda _c=False, v=value: self.switch(v),
                                        tip="Send motion to %s only" % O.NAMES[value] if O else None)
            self.b[value].setCheckable(True)

    def visible_for(self, snap):
        return O is not None and "yawvr" in O.installed()

    def switch(self, value):
        if O is None:
            return
        cur, _why = O.read_active()
        if value == cur:
            self.refresh(self.control.snapshot())
            return
        why = O.switch_problem(value)
        if why:
            QtWidgets.QMessageBox.information(self, "Not possible", why)
            self.refresh(self.control.snapshot())
            return
        snap = self.control.snapshot()
        if snap.get("game", {}).get("game") and value != "off" and QtWidgets.QMessageBox.warning(
                self, "Switch motion output", SWITCH_WARNING % O.NAMES[value],
                QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No) != QtWidgets.QMessageBox.Yes:
            self.refresh(snap)
            return
        try:
            O.write_active(value)
            self.control.say("motion output: %s -> %s" % (O.NAMES[cur], O.NAMES[value]))
        except OSError as e:
            QtWidgets.QMessageBox.warning(self, "Not saved", "Could not write %s: %s" % (O.active_file(), e))
        self.refresh(self.control.snapshot())

    def refresh(self, snap):
        if O is None:
            return
        inst = O.installed()
        act, why = O.read_active()
        self.light.set({"simhub": "green", "yawvr": "green", "off": "off"}.get(act, "off"))
        self.status.setText("Active: %s" % O.NAMES[act])
        self.info.setText("Installed: %s. One output at a time; the shakers and the MFD always get telemetry. "
                          "YawVR is an <b>untested</b> testing option (docs/YAWVR.md)."
                          % ", ".join(O.NAMES[o] for o in inst))
        for value, b in self.b.items():
            b.setChecked(value == act)
            b.setEnabled(value == "off" or value in inst)
