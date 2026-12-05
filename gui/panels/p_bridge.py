"""Motion bridge card: heartbeat, certificates, start / stop / repair."""
from html import escape as esc

from PySide6 import QtCore, QtWidgets

import ui_base
from ui_base import Panel as Base

PANEL = {"id": "bridge", "title": "Motion bridge"}
# Start-up check boxes (the same settings as the Settings menu): what starts with the bridge
AUTO = (("start_simhub", "SimHub", "simhub",
         "Start SimHub after the bridge self-test (when it is not running already)"),
        ("start_gamelink", "YawVR GameLink", "yawvr",
         "Start YawVR GameLink after the bridge self-test (through Steam). Shown when the GameLink plugin is added"),
        ("start_launcher", "RSI Launcher", None,
         "Start the RSI Launcher once the start-up has finished (once per window; never while the game runs or "
         "after an update changed platform movement values)"))
STEP_ICON = {"ok": "✔", "warn": "⚠", "fail": "✖", "run": "…", "decide": "?"}


class Panel(Base):
    def build(self):
        row = QtWidgets.QHBoxLayout()
        self.hb_light = ui_base.Light(12)
        row.addWidget(self.hb_light)
        self.hb_text = QtWidgets.QLabel("heartbeat")
        self.hb_text.setTextFormat(QtCore.Qt.PlainText)       # log text is never markup
        self.hb_text.setWordWrap(True)
        row.addWidget(self.hb_text, 1)
        self.body.addLayout(row)
        crow = QtWidgets.QHBoxLayout()
        self.cert_light = ui_base.Light(12)
        crow.addWidget(self.cert_light)
        self.cert_text = QtWidgets.QLabel("certificates: not checked yet")
        self.cert_text.setTextFormat(QtCore.Qt.PlainText)
        self.cert_text.setWordWrap(True)
        crow.addWidget(self.cert_text, 1)
        self.body.addLayout(crow)
        arow = QtWidgets.QHBoxLayout()
        arow.addWidget(QtWidgets.QLabel("Start with the bridge:"))
        self.auto = {}
        for key, text, _need, tip in AUTO:
            cb = QtWidgets.QCheckBox(text)
            cb.setToolTip(tip)
            cb.toggled.connect(lambda on, k=key: self.control.set_setting(k, on))
            arow.addWidget(cb)
            self.auto[key] = cb
        arow.addStretch(1)
        self.body.addLayout(arow)
        self.steps = self.detail()
        self.decision = QtWidgets.QLabel("")
        self.decision.setTextFormat(QtCore.Qt.PlainText)
        self.decision.setWordWrap(True)
        self.decision.setStyleSheet("background:#78350f; color:white; padding:6px; border-radius:6px;")
        self.decision.hide()
        self.body.addWidget(self.decision)
        self.b_start = self.button("Start motion", self.start)
        self.b_stop = self.button("Stop motion", self.stop)
        self.b_repair = self.button("Repair…", self.repair,
                                    "Puts your working LiveMotion certificate / connector copies back (backups first), "
                                    "checks them, and starts the bridge again. The game must be closed.")
        self.b_fetch = self.button("Get connector from D-BOX…", self.fetch,
                                   "No working D-BOX connector on this PC: download D-BOX's own Motion Core 11.6.0 "
                                   "(504 MB, d-box.com) and take its connector 1.0.0.20036 out (needs 7-Zip).")
        self.b_fetch.hide()
        self.b_cont = self.button("Continue anyway", self.cont)
        self.b_cont.hide()
        self.b_keep = self.button("Keep capture server", self.keep,
                                  "Start or restart only the bridge and the add-ons; the running capture server stays, "
                                  "so the game keeps its motion connection.")
        self.b_keep.hide()
        self.last_seq = None

    def start(self):
        snap = self.control.snapshot()
        if snap["pipeline"] == "running":
            self.control.run_task("start", self.control.restart_pipeline)
        else:
            self.control.run_task("start", self.control.start_pipeline)

    def stop(self):
        snap = self.control.snapshot()
        if snap["game"]["game"]:
            if QtWidgets.QMessageBox.question(
                    self, "Stop motion", "Star Citizen is running. Stop motion also stops the capture server, and the game "
                    "does not reconnect to a new one: motion and shaker effects stay off until you restart the game.\n\n"
                    "To restart only the bridge (the game stays connected), cancel and use Restart motion → Keep "
                    "capture server.\n\nStop now?") != QtWidgets.QMessageBox.Yes:
                return
        self.control.run_task("stop", self.control.stop_pipeline)

    def repair(self):
        snap = self.control.snapshot()
        if snap["game"]["game"]:
            QtWidgets.QMessageBox.information(self, "Repair", "Close Star Citizen first: the certificate copies cannot be "
                                              "repaired while the game runs.")
            return
        if QtWidgets.QMessageBox.question(self, "Repair the motion bridge",
                                          "This stops the bridge and capture server, puts your working certificate and "
                                          "connector copies back from your saved copies (backups of the current ones "
                                          "first), checks them, and starts the bridge again. SimHub keeps running.\n\n"
                                          "Repair now?") != QtWidgets.QMessageBox.Yes:
            return
        self.control.run_task("repair", self.control.repair)

    def fetch(self):
        snap = self.control.snapshot()
        if snap["game"]["game"]:
            QtWidgets.QMessageBox.information(self, "D-BOX connector", "Close Star Citizen first.")
            return
        if not self.control.find_7z():
            if self.control_platform() == "windows":
                if QtWidgets.QMessageBox.question(
                        self, "7-Zip needed", "The connector sits inside D-BOX's installer; 7-Zip takes it out.\n\n"
                        "Install 7-Zip now with winget (Windows' package manager)?") != QtWidgets.QMessageBox.Yes:
                    return
                self.control.run_task("7zip", self.control.install_7zip)
            else:
                QtWidgets.QMessageBox.information(
                    self, "7-Zip needed", "The connector sits inside D-BOX's installer; 7-Zip takes it out. Install it in "
                    "a terminal, then press this button again:\n\n" + self.control.SEVENZIP_LINUX)
            return
        if QtWidgets.QMessageBox.question(
                self, "Get the D-BOX connector from D-BOX",
                "The game's D-BOX connector on this PC does not work with the bridge.\n\nThis downloads D-BOX's own "
                "Motion Core 11.6.0 (504 MB) from d-box.com, checks that it is exactly the file the bridge was tested "
                "with, takes its connector (1.0.0.20036) out with 7-Zip and puts it in place (the current one is backed "
                "up first). Nothing of D-BOX's is installed. Motion is stopped meanwhile and started again.\n\n"
                "Download now?") != QtWidgets.QMessageBox.Yes:
            return
        self.control.run_task("connector-fetch", self.control.fetch_connector)

    def control_platform(self):
        try:
            import scm_control
            return scm_control.PLATFORM
        except Exception:  # noqa: BLE001
            return "linux"

    def _decision(self):
        snap = self.control.snapshot()
        return snap.get("decision") or {} if snap["pipeline"] == "needs_decision" else {}

    def cont(self):
        dec = self._decision()
        if dec.get("kind") == "capture_restart":
            if QtWidgets.QMessageBox.warning(
                    self, "Restart everything", "This stops the capture server while Star Citizen runs. The game will not "
                    "reconnect: no motion until you restart the game.\n\nRestart everything?",
                    QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No) != QtWidgets.QMessageBox.Yes:
                return
            self.control.run_task("start", self.control.restart_pipeline,
                                  override_cert=dec.get("override_cert", False), capture="restart")
            return
        self.control.run_task("start", self.control.restart_pipeline, override_cert=True)

    def keep(self):
        dec = self._decision()
        self.control.run_task("start", self.control.restart_pipeline,
                              override_cert=dec.get("override_cert", False), capture="keep")

    def refresh(self, snap):
        inst = self.control.installed_outputs()
        for key, _text, need, _tip in AUTO:
            cb = self.auto[key]
            cb.setVisible(need is None or need in inst)
            cb.blockSignals(True)
            cb.setChecked(bool(self.control.settings.get(key, key != "start_gamelink")))
            cb.blockSignals(False)
        b = snap["bridge"]
        hb = b.get("hb") or {}
        self.light.set({"running": b["light"] if b["light"] != "off" else "amber", "starting": "amber",
                        "needs_decision": "amber", "failed": "red"}.get(snap["pipeline"], "off" if not b["alive"] else b["light"]))
        state = {"idle": "not started", "starting": "starting…", "running": "running", "needs_decision": "waiting for your choice",
                 "failed": "STOPPED: " + (snap["pipeline_detail"] or "failed"), "stopped": "stopped"}.get(snap["pipeline"], snap["pipeline"])
        extra = ""
        if snap["addons"]:
            extra = "; add-ons: " + ", ".join("%s %s" % (n, "running" if a else "STOPPED") for n, a in snap["addons"])
        self.status.setText("Pipeline %s%s" % (state, extra))
        self.hb_light.set(b["light"], b["text"])
        if hb.get("seq") is not None and hb.get("seq") != self.last_seq:
            self.last_seq = hb["seq"]
            self.hb_light.pulse()
        self.hb_text.setText("Heartbeat: " + b["text"])
        c = snap["cert"]
        self.cert_light.set(c["light"])
        st = c.get("selftest")
        self.cert_text.setText("LiveMotion certificates: %s%s%s" % (
            c["text"], "" if st is None else ("; TLS self-test %s" % ("passed" if st == 0 else "FAILED (exit %s)" % st)),
            " (you chose to continue)" if c.get("override") else ""))
        self.steps.setText("<br>".join("%s %s: %s" % (STEP_ICON.get(s, "·"), esc(n), esc(t)) for n, s, t in snap["steps"][-9:]))
        dec = snap.get("decision")
        if dec and snap["pipeline"] == "needs_decision":
            self.decision.setText(dec["text"])
            self.decision.show()
            capture = dec.get("kind") == "capture_restart"
            self.b_cont.setText("Restart everything…" if capture else "Continue anyway")
            self.b_cont.show()
            self.b_keep.setVisible(capture)
        else:
            self.decision.hide()
            self.b_cont.hide()
            self.b_keep.hide()
        busy = bool(snap.get("task"))
        running = snap["pipeline"] == "running"
        self.b_start.setText("Restart motion" if running else "Start motion")
        self.b_start.setEnabled(not busy)
        self.b_stop.setEnabled(not busy and (running or b["alive"]))
        self.b_repair.setEnabled(not busy and not snap["game"]["game"])
        con = snap.get("connector") or {}
        self.b_fetch.setVisible(con.get("check") == 10)
        self.b_fetch.setEnabled(not busy and not snap["game"]["game"])
        self.b_cont.setEnabled(not busy)
        self.b_keep.setEnabled(not busy)
        rep = snap.get("repair")
        if rep and rep.get("text") and not busy:
            self.b_repair.setToolTip("last repair: %s" % ("done" if rep.get("ok") else "did not fix it (sc_lmcert exit %s)" % rep.get("rc")))
