"""Motion output card (YawVR GameLink is an EARLY ALPHA, docs/YAWVR.md): which program gets motion and
haptics, switchable while everything runs.

0.3.1: "Install YawVR GameLink" shows the early-alpha warning, the outstanding issues (scm_yawvr.ALPHA_ISSUES,
also docs/YAWVR.md#known-issues) and a tick box; Install is enabled only after the tick. Then the routing matrix:
SimHub  Motion + shakers / Shakers only / Off;  GameLink  Motion + vibration / Vibration only / Off, with quick
buttons SimHub, GameLink, Off. Motion goes to ONE program at most (user rule 2026-12-08): choosing Motion for
one program moves the other to its haptics (shakers / vibration only); haptics may be on for both.

With YawVR installed (installer motion outputs "yawvr" or "both") it switches the output. Without it,
0.3.1: the card shows only "Install YawVR GameLink" (scm_yawvr.add_output: the installer's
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
INSTALL_TEXT = "Install YawVR GameLink"
ADD_STEPS = ("What Install does:\n"
             "- builds the Star Citizen plugin (0.4.0-alpha) with dotnet against GameLink's own YawGLAPI.dll and copies "
             "ScMotionYawVR.dll into GameLink's Gameplugins folder (an older copy goes to ~/sc_yawvr/backup)\n"
             "- writes the YawVR tap file (UDP 61705)\n"
             "- records YawVR GameLink as installed next to SimHub\n"
             "SimHub keeps motion: nothing moves on the YawVR side until you change the routing. GameLink must be "
             "closed. Afterwards: Restart motion, then Motion profiles -> Create GameLink profile.")
SWITCH_WARNING = ("Star Citizen is running. A program whose motion turns on starts moving about 1.5 s after this "
                  "(1.0 s hand-over, then its own fade-in); one whose motion turns off ramps to its rest position.\n\n"
                  "YawVR GameLink support is an EARLY ALPHA. E-stop within reach; first runs with nobody in "
                  "the seat.\n\nChange the routing to:\n%s ?")
class AlphaDialog(QtWidgets.QDialog):
    """Install YawVR GameLink: early-alpha warning, outstanding issues, tick box, Install / Cancel."""

    def __init__(self, parent=None, doc_path=None):
        super().__init__(parent)
        self.setWindowTitle(YV.ALPHA_TITLE if YV else INSTALL_TEXT)
        self.setMinimumWidth(620)
        lay = QtWidgets.QVBoxLayout(self)
        head = QtWidgets.QLabel("<b style='color:#c0392b'>EARLY ALPHA</b> - %s" % (YV.ALPHA_WARNING if YV else ""))
        head.setWordWrap(True)
        lay.addWidget(head)
        lay.addWidget(QtWidgets.QLabel("<b>Outstanding issues</b>"))
        self.issues = QtWidgets.QTextBrowser()
        self.issues.setOpenExternalLinks(False)
        items = "".join("<li><b>%s</b>: %s</li>" % (t, d) for t, d in (YV.ALPHA_ISSUES if YV else ()))
        self.issues.setHtml("<ul>%s</ul>" % items)
        self.issues.setMinimumHeight(220)
        lay.addWidget(self.issues)
        self.doc_path = doc_path
        link = QtWidgets.QLabel('<a href="doc">Full list and details: docs/YAWVR.md, Known issues</a>')
        link.linkActivated.connect(self.open_doc)
        lay.addWidget(link)
        steps = QtWidgets.QLabel(ADD_STEPS)
        steps.setWordWrap(True)
        lay.addWidget(steps)
        self.tick = QtWidgets.QCheckBox("I have read the warning and the outstanding issues; YawVR support is an "
                                        "early alpha")
        lay.addWidget(self.tick)
        self.bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        self.ok = self.bb.button(QtWidgets.QDialogButtonBox.Ok)
        self.ok.setText("Install")
        self.ok.setEnabled(False)
        self.tick.toggled.connect(self.ok.setEnabled)
        self.bb.accepted.connect(self.accept)
        self.bb.rejected.connect(self.reject)
        lay.addWidget(self.bb)

    def open_doc(self, _link=None):
        if self.doc_path and os.path.isfile(self.doc_path):
            QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(self.doc_path))


class Panel(Base):
    def build(self):
        self.info = self.detail()
        # 0.3.1 routing matrix: one row per program
        grid = QtWidgets.QGridLayout()
        grid.setHorizontalSpacing(8)
        self.combo = {}
        for row, o in enumerate(("simhub", "yawvr")):
            lab = QtWidgets.QLabel(O.NAMES[o] if O else o)
            cb = QtWidgets.QComboBox()
            for m in (O.MODES if O else ()):
                cb.addItem(O.MODE_NAMES[o][m], m)
            cb.setToolTip("What %s gets: motion (moves its platform) and %s, %s only, or nothing"
                          % (O.NAMES[o] if O else o, "shakers" if o == "simhub" else "vibration",
                             "shakers" if o == "simhub" else "vibration"))
            grid.addWidget(lab, row, 0)
            grid.addWidget(cb, row, 1)
            self.combo[o] = cb
            cb.currentIndexChanged.connect(lambda _i, o=o: self.combo_changed(o))
            setattr(self, "lab_" + o, lab)
        self._syncing = False
        self.b_apply = QtWidgets.QPushButton("Apply")
        self.b_apply.setToolTip("Write the routing; the running bridge follows within 0.25 s")
        self.b_apply.clicked.connect(self.apply_combos)
        grid.addWidget(self.b_apply, 0, 2, 2, 1)
        grid.setColumnStretch(3, 1)
        self.body.addLayout(grid)
        self.matrix = [self.lab_simhub, self.lab_yawvr, self.combo["simhub"], self.combo["yawvr"], self.b_apply]
        self.b = {}
        for value, text, tip in (("simhub", "SimHub", "SimHub: motion + shakers; GameLink off"),
                                 ("yawvr", "GameLink", "GameLink: motion + vibration; SimHub: shakers only"),
                                 ("off", "Off", "No motion anywhere; SimHub shakers only")):
            self.b[value] = self.button(text, lambda _c=False, v=value: self.preset(v), tip=tip)
            self.b[value].setCheckable(True)
        self.b_add = self.button(INSTALL_TEXT, self.add,
                                 tip="YawVR GameLink next to SimHub (early alpha): shows the warning and the "
                                     "outstanding issues first")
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
        self._shown = None

    def visible_for(self, snap):
        return O is not None

    def doc_path(self):
        return os.path.join(os.path.dirname(_SCRIPTS), "docs", "YAWVR.md")

    def add(self):
        dlg = AlphaDialog(self, self.doc_path())
        if dlg.exec() != QtWidgets.QDialog.Accepted or not dlg.tick.isChecked():
            return
        self.control.say("YawVR GameLink: early-alpha warning accepted; installing")
        self.control.run_task("yawvr-add", self.control.add_yawvr)

    def preset(self, value):
        if O is None:
            return
        want = dict(O.PRESETS[value])
        for o in O.OUTPUTS:
            if o not in O.installed():
                want[o] = "off" if o != "simhub" else want[o]
        self.set_routes(want)

    def combo_changed(self, o):
        """Motion is for one program only: picking Motion here moves the other combo to its haptics."""
        if self._syncing or O is None or self.combo[o].currentData() != "motion":
            return
        self._syncing = True
        try:
            for other, cb in self.combo.items():
                if other != o and cb.currentData() == "motion":
                    cb.setCurrentIndex(cb.findData(O.fallback_mode(other)))
        finally:
            self._syncing = False

    def apply_combos(self):
        if O is None:
            return
        self.set_routes({o: cb.currentData() for o, cb in self.combo.items()})

    def set_routes(self, want, ask=None):
        """Check, confirm while the game runs, write. ask: tests pass a value to skip the dialogs."""
        cur, _why = O.read_routes()
        if want == cur and os.path.exists(O.active_file()):
            self.refresh(self.control.snapshot())
            return False
        why = O.routes_problem(want)
        if why:
            QtWidgets.QMessageBox.information(self, "Not possible", why)
            self.refresh(self.control.snapshot())
            return False
        snap = self.control.snapshot()
        turns_on = [o for o in O.OUTPUTS if want.get(o) == "motion" and cur.get(o) != "motion"]
        if ask is None and turns_on and snap.get("game", {}).get("game") and QtWidgets.QMessageBox.warning(
                self, "Change motion routing", SWITCH_WARNING % O.routes_text(want),
                QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No) != QtWidgets.QMessageBox.Yes:
            self.refresh(snap)
            return False
        try:
            O.write_routes(want)
        except (OSError, ValueError) as e:
            QtWidgets.QMessageBox.warning(self, "Not saved", "Could not write %s: %s" % (O.active_file(), e))
            self.refresh(self.control.snapshot())
            return False
        self.control.say("motion routing: %s -> %s" % (O.routes_text(cur), O.routes_text(want)))
        if ask is None and want.get("yawvr") == "motion" and cur.get("yawvr") != "motion":
            self.next_step_note()
        self.refresh(self.control.snapshot())
        return True

    def switch(self, value):
        """Older callers / tests: the quick buttons."""
        self.preset(value)

    def next_step_note(self):
        """Profile set-up is a step of enabling YawVR through GameLink (user decision 2026-12-02)."""
        QtWidgets.QMessageBox.information(
            self, "Next: your GameLink profile",
            "YawVR GameLink now gets motion.\n\nThe plugin uses ONE profile for every vehicle (GameLink's default "
            "profile; plugin 0.3.0). Tune it in GameLink, Emulator or an empty seat first.\n\n"
            "Optional, untested: one profile per vehicle class. Opt in with Use multiple profiles... on this card (it "
            "warns first), then Motion profiles card -> Create GameLink profile. Back to a single profile at any time.\n\n"
            "A YawVR seat driven by SimHub instead: set GameLink to Off and use Create SimHub profiles.")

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
        old_plugin = have and O.plugin_version() < O.ROUTE_MIN_PLUGIN
        self.b_add.setVisible(not have or old_plugin)
        self.b_add.setText(INSTALL_TEXT if not have else "Update YawVR GameLink plugin")
        self.b_add.setEnabled(not snap.get("task"))
        for w in self.matrix:
            w.setVisible(have)
        for b in self.b.values():
            b.setVisible(have)
        if not have:
            self.light.set("green")
            self.status.setText("SimHub: motion + shakers (the only program installed)")
            self.info.setText("YawVR GameLink can be installed next to SimHub (<b>early alpha</b>, docs/YAWVR.md). "
                              "Then each program gets motion, haptics only, or nothing.")
            return
        routes, why = O.read_routes()
        moving = [O.NAMES[o] for o in O.OUTPUTS if routes.get(o) == "motion"]
        self.light.set("green" if moving else "off")
        self.status.setText(O.routes_text(routes))
        note = ("<b>The settings file asked for motion on both</b>: SimHub keeps it, GameLink vibration only. "
                if "not allowed" in why else "")
        if old_plugin:
            note += ("<b>GameLink plugin %s is older than 0.4</b>: vibration only is not possible until you press "
                     "Update YawVR GameLink plugin (GameLink closed). " % (".".join(map(str, O.plugin_version())) or "?"))
        self.info.setText(note + "Installed: %s. Motion goes to one program at a time; haptics can be on for both. "
                          "MFD and other add-ons always get telemetry. YawVR GameLink is an "
                          "<b>early alpha</b> (docs/YAWVR.md, Known issues)." % ", ".join(O.NAMES[o] for o in inst))
        if self._shown != routes:            # do not undo a choice the user is still making in the combos
            self._syncing = True
            try:
                for o, cb in self.combo.items():
                    i = cb.findData(routes.get(o, "off"))
                    if i >= 0:
                        cb.setCurrentIndex(i)
            finally:
                self._syncing = False
            self._shown = dict(routes)
        hap = self.combo["yawvr"].model().item(self.combo["yawvr"].findData("haptics"))
        if hap is not None:
            hap.setEnabled(not old_plugin)
        for value, b in self.b.items():
            b.setChecked(routes == O.PRESETS[value])
            b.setEnabled(True)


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
