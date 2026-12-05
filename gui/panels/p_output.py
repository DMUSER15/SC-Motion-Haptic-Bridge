"""Motion output card (testing branch; YawVR is UNTESTED, docs/YAWVR.md): which platform gets the
motion - SimHub or YawVR GameLink, never both - switchable while everything runs.

With YawVR installed (installer motion outputs "yawvr" or "both") it switches the output. Without it,
0.3.1: the card shows only "Add GameLink Plugin for YawVR" (scm_yawvr.add_output: the installer's
YawVR steps without the setup program; the active output stays SimHub). The switch only writes
motion_output.json (scripts/scm_output.py, the same as sc_output.py); the running tee reads it
within 0.25 s, sends motion to neither output for 1.0 s (hand-over) and then to the new one.
The shakers (SC Haptics) and the MFD are not affected.

0.3.0 (yawvr.4), YawVR installed: GameLink profiles row. The plugin uses a SINGLE profile unless you opt in:
"Use multiple profiles..." shows the warning (unexpected, possibly intense motion per class) and needs a typed
YES; "Back to a single profile" rolls back at any time (scm_yawvr.set_profiles_mode / back_to_single; the plugin
follows within about a second, 0.5 s fade). "YawVR test report..." asks what did and did not work and writes a zip
with the answers, the YawVR files and a Collect-logs zip (scm_yawvr_report).
"""
import os
import sys

from PySide6 import QtCore, QtGui, QtWidgets

from ui_base import Panel as Base

_SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "scripts")
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)
try:
    import scm_output as O
except Exception:  # noqa: BLE001  an incomplete install: the card stays hidden
    O = None
_COMMON = os.path.join(os.path.dirname(_SCRIPTS), "setup", "common")
if _COMMON not in sys.path:
    sys.path.insert(0, _COMMON)
try:
    import scm_yawvr as YV
    import scm_yawvr_report as YR
except Exception:  # noqa: BLE001  older folder: no profiles row
    YV = YR = None

PANEL = {"id": "output", "title": "Motion output"}
ADD_TEXT = ("Add YawVR GameLink as a second motion output (UNTESTED testing option, docs/YAWVR.md)?\n\n"
            "- builds the Star Citizen plugin with dotnet against GameLink's own YawGLAPI.dll and copies "
            "ScMotionYawVR.dll into GameLink's Gameplugins folder (an older copy is moved to ~/sc_yawvr/backup)\n"
            "- writes the YawVR tap file (UDP 61705)\n"
            "- records YawVR as installed next to SimHub\n\n"
            "SimHub stays the active output: nothing moves until you switch here. GameLink must be closed. "
            "Afterwards: restart motion, then Motion profiles -> Create GameLink profile.")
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
        self.b_add = self.button("Add GameLink Plugin for YawVR", self.add,
                                 tip="YawVR GameLink next to SimHub, without the setup program (untested option)")
        # 0.3.0 GameLink profiles: single (default) / multiple (opt-in) / rollback / test report
        self.prof_info = self.detail()
        row = QtWidgets.QHBoxLayout()
        row.setSpacing(6)
        self.b_multi = QtWidgets.QPushButton("Use multiple profiles…")
        self.b_multi.setToolTip("Opt in to one set of GameLink rows per vehicle class (untested; asks for a typed YES)")
        self.b_multi.clicked.connect(self.opt_in_multi)
        self.b_single = QtWidgets.QPushButton("Back to a single profile")
        self.b_single.setToolTip("Roll back: the plain inputs carry motion again, every class input is 0; writes the "
                                 "single profile for GameLink's import")
        self.b_single.clicked.connect(self.back_to_single)
        self.b_report = QtWidgets.QPushButton("YawVR test report…")
        self.b_report.setToolTip("What did and did not work: a zip with your answers, the YawVR files and the logs")
        self.b_report.clicked.connect(self.test_report)
        for b in (self.b_multi, self.b_single, self.b_report):
            row.addWidget(b)
        row.addStretch(1)
        self.body.addLayout(row)
        self.prof_row = [self.prof_info, self.b_multi, self.b_single, self.b_report]

    def visible_for(self, snap):
        return O is not None

    def add(self):
        if QtWidgets.QMessageBox.question(self, "Add GameLink Plugin for YawVR", ADD_TEXT) != QtWidgets.QMessageBox.Yes:
            return
        self.control.run_task("yawvr-add", self.control.add_yawvr)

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
        else:
            if value == "yawvr":
                self.next_step_note()
        self.refresh(self.control.snapshot())

    def next_step_note(self):
        """Profile set-up is a step of enabling YawVR through GameLink (user decision 2026-12-02)."""
        QtWidgets.QMessageBox.information(
            self, "Next: your GameLink profile",
            "YawVR GameLink is now the motion output.\n\nThe plugin uses ONE profile for every vehicle (GameLink's default "
            "profile; plugin 0.3.0). Tune it in GameLink, Emulator or an empty seat first.\n\n"
            "Optional, untested: one profile per vehicle class. Opt in with Use multiple profiles... on this card (it "
            "warns first), then Motion profiles card -> Create GameLink profile. Back to a single profile at any time.\n\n"
            "A YawVR seat driven by SimHub instead: switch back to SimHub and use Create SimHub profiles.")

    # ---------------------------------------------------------------- 0.3.0 GameLink profiles
    def opt_in_multi(self):
        if YV is None:
            return
        text, ok = QtWidgets.QInputDialog.getText(
            self, "Multiple GameLink profiles (opt-in, untested)",
            YV.MULTI_WARNING + "\n\nType YES to switch multiple profiles on:")
        if not ok:
            return
        done, msg = YV.set_profiles_mode(True, text.strip())
        if not done:
            QtWidgets.QMessageBox.information(self, "Not changed", msg)
            return
        try:
            path = YV.export_profile("multiple")
            msg += ("\n\nNext: Motion profiles -> Create GameLink profile (your own rows per class), or import the "
                    "starting per-class profile (0.1 values for every class):\n%s" % path)
        except OSError as e:
            msg += "\n\n(The starting per-class profile could not be written: %s)" % e
        self.control.say("YawVR GameLink: multiple profiles ON (opt-in)")
        QtWidgets.QMessageBox.warning(self, "Multiple profiles on", msg)
        self.refresh(self.control.snapshot())

    def back_to_single(self):
        if YV is None:
            return
        ok, msg, path = YV.back_to_single()
        self.control.say("YawVR GameLink: back to a single profile" if ok else "YawVR GameLink: %s" % msg)
        QtWidgets.QMessageBox.information(self, "Single profile" if ok else "Not changed", msg)
        if ok and path:
            self.control.open_path(os.path.dirname(path))
        self.refresh(self.control.snapshot())

    def test_report(self):
        if YR is None:
            return
        dlg = ReportDialog(self)
        if dlg.exec() != QtWidgets.QDialog.Accepted:
            return
        answers, facts, with_logs = dlg.result_data()
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            z = None
            if with_logs:
                try:
                    z = (self.control.collect_logs() or {}).get("zip")
                except Exception as e:  # noqa: BLE001  the report still gets written
                    self.control.say("logs NOT collected for the report: %s" % e)
            r = YR.write_report(answers, facts, collect_zip=z)
        except OSError as e:
            QtWidgets.QApplication.restoreOverrideCursor()
            QtWidgets.QMessageBox.warning(self, "Report not written", str(e))
            return
        QtWidgets.QApplication.restoreOverrideCursor()
        self.control.say("YawVR test report: %s" % r["zip"])
        box = QtWidgets.QMessageBox(self)
        box.setWindowTitle("YawVR test report")
        box.setText("Report written:\n%s\n\n%d worked, %d did not work, %d not tried.\n\nOpen an issue and drag the "
                    "zip into it (nothing is sent by this program)." % (
                        r["zip"], r["counts"]["worked"], r["counts"]["did not work"], r["counts"]["not tried"]))
        b_issue = box.addButton("Open the issue page", QtWidgets.QMessageBox.ActionRole)
        b_folder = box.addButton("Open folder", QtWidgets.QMessageBox.ActionRole)
        box.addButton(QtWidgets.QMessageBox.Close)
        box.exec()
        if box.clickedButton() is b_issue:
            QtGui.QDesktopServices.openUrl(QtCore.QUrl(r["issue_url"]))
        elif box.clickedButton() is b_folder:
            self.control.open_path(os.path.dirname(r["zip"]))

    def refresh(self, snap):
        if O is None:
            return
        inst = O.installed()
        have = "yawvr" in inst
        for w in self.prof_row:
            w.setVisible(have and YV is not None)
        if have and YV is not None:
            m = YV.profiles_mode()
            multi = m["mode"] == "multiple"
            self.prof_info.setText(
                ("GameLink profiles: <b>MULTIPLE (opt-in)</b> - each class moves with its own rows; untested, possibly "
                 "intense motion. " if multi else
                 "GameLink profiles: <b>single profile</b> (default) - one set of rows for every vehicle. ")
                + "(%s)" % m["how"])
            self.b_multi.setEnabled(not multi)
            self.b_single.setEnabled(True)
        self.b_add.setVisible(not have)
        self.b_add.setEnabled(not snap.get("task"))
        for b in self.b.values():
            b.setVisible(have)
        if not have:
            self.light.set("green")
            self.status.setText("Active: SimHub (the only motion output installed)")
            self.info.setText("YawVR GameLink can be added as a second output (an <b>untested</b> testing option, "
                              "docs/YAWVR.md); only one output is active at a time.")
            return
        act, why = O.read_active()
        self.light.set({"simhub": "green", "yawvr": "green", "off": "off"}.get(act, "off"))
        self.status.setText("Active: %s" % O.NAMES[act])
        self.info.setText("Installed: %s. One output at a time; the shakers and the MFD always get telemetry. "
                          "YawVR is an <b>untested</b> testing option (docs/YAWVR.md)."
                          % ", ".join(O.NAMES[o] for o in inst))
        for value, b in self.b.items():
            b.setChecked(value == act)
            b.setEnabled(value == "off" or value in inst)


class ReportDialog(QtWidgets.QDialog):
    """YawVR test report: per check worked / did not work / not tried + a note; setup facts; logs on/off."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("YawVR test report")
        lay = QtWidgets.QVBoxLayout(self)
        intro = QtWidgets.QLabel("What did and did not work? Nothing is sent anywhere: you attach the zip to a GitHub "
                                 "issue yourself. Leave a check on <i>not tried</i> if you did not get to it.")
        intro.setWordWrap(True)
        lay.addWidget(intro)
        area = QtWidgets.QScrollArea()
        area.setWidgetResizable(True)
        inner = QtWidgets.QWidget()
        grid = QtWidgets.QGridLayout(inner)
        self.rows = {}
        for r, (cid, title, how) in enumerate(YR.CHECKLIST):
            lab = QtWidgets.QLabel("<b>%s</b> %s<br><span style='color:gray'>%s</span>" % (cid, title, how))
            lab.setWordWrap(True)
            combo = QtWidgets.QComboBox()
            combo.addItems(["not tried", "worked", "did not work"])
            note = QtWidgets.QLineEdit()
            note.setPlaceholderText("note (what happened, which ship)")
            grid.addWidget(lab, r, 0)
            grid.addWidget(combo, r, 1)
            grid.addWidget(note, r, 2)
            self.rows[cid] = (combo, note)
        base = len(YR.CHECKLIST)
        self.facts = {}
        for i, (k, title) in enumerate(YR.FACTS):
            grid.addWidget(QtWidgets.QLabel(title), base + i, 0)
            e = QtWidgets.QLineEdit()
            grid.addWidget(e, base + i, 1, 1, 2)
            self.facts[k] = e
        grid.setColumnStretch(0, 3)
        grid.setColumnStretch(2, 2)
        area.setWidget(inner)
        lay.addWidget(area, 1)
        self.logs = QtWidgets.QCheckBox("Add a Collect-logs zip (bridge, capture server, GameLink and game logs)")
        self.logs.setChecked(True)
        lay.addWidget(self.logs)
        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        bb.button(QtWidgets.QDialogButtonBox.Ok).setText("Write the report")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.resize(900, 640)

    def set_answer(self, cid, result, note=""):   # tests
        combo, edit = self.rows[cid]
        combo.setCurrentText(result)
        edit.setText(note)

    def result_data(self):
        answers = {cid: {"result": c.currentText(), "note": e.text()} for cid, (c, e) in self.rows.items()}
        facts = {k: e.text() for k, e in self.facts.items()}
        return answers, facts, self.logs.isChecked()
