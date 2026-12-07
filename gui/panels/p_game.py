"""RSI Launcher / game card: detect, launch (or restart a launcher left open). Opening the launcher
is always safe for the rig: no motion before you are spawned in the game. The launcher is never
closed from here; Wine clean-up does that on request."""
from html import escape as esc

from PySide6 import QtCore, QtWidgets

import ui_base
from ui_base import Panel as Base

PANEL = {"id": "game", "title": "RSI Launcher / Star Citizen"}
MOTION_WARNING = ("PLATFORM MOVEMENT VALUES HAVE CHANGED in an update applied in this window. Check your SimHub "
                  "Motion settings (Motion tab and Motion haptics) before anyone rides. First run: nobody in the rig "
                  "and motion power OFF, then power ON with nobody in the rig, then a person.")


class Panel(Base):
    def build(self):
        self.info = self.detail()
        lrow = QtWidgets.QHBoxLayout()
        self.lt_light = ui_base.Light(12)
        lrow.addWidget(self.lt_light)
        self.lt_text = QtWidgets.QLabel("")
        self.lt_text.setTextFormat(QtCore.Qt.PlainText)
        self.lt_text.setWordWrap(True)
        lrow.addWidget(self.lt_text, 1)
        self.lt_box = QtWidgets.QCheckBox("Local telemetry")
        self.lt_box.setToolTip(
            "The game's own telemetry stream (127.0.0.1:2942) for the MFD and the LT recorder. On: the export line in "
            "LUG-Helper's sc-launch.sh (4.10.3) and the user.cfg line (5.0) are kept in place, and put back before "
            "every launcher start after a LUG-Helper update rewrote the script (dated backups first). Off: our lines "
            "are removed. It applies at the next game start.")
        self.lt_box.clicked.connect(self.lt_toggle)
        lrow.addWidget(self.lt_box)
        self.lt_row = QtWidgets.QWidget()
        self.lt_row.setLayout(lrow)
        self.body.addWidget(self.lt_row)
        self.lt_row.setVisible(self.control.platform != "windows")
        self.b_launch = self.button("Start RSI Launcher", self.launch)

    def lt_toggle(self, on):
        what = ("adds `export GRPC_CLIENT_SERVER_ENABLED=true` as line 2 of sc-launch.sh and "
                "`server.game.telemetry.enabled=1` to user.cfg in each game channel folder, and puts them back before "
                "every launcher start") if on else "removes those two lines (only ours)"
        if QtWidgets.QMessageBox.question(
                self, "Local telemetry", "This %s. Dated backups are made first; it applies at the next game start.\n\n"
                "Go ahead?" % what) != QtWidgets.QMessageBox.Yes:
            self.lt_box.setChecked(not on)
            return
        self.control.run_task("lt", self.control.set_local_telemetry, on)

    def launch(self):
        why = self.control.game_gate()
        if why:
            QtWidgets.QMessageBox.information(self, "Not now", "The RSI Launcher cannot start:\n- " + "\n- ".join(why))
            return
        snap = self.control.snapshot()
        if snap.get("motion_changed") and QtWidgets.QMessageBox.warning(
                self, "Platform movement values changed", MOTION_WARNING + "\n\nStart the RSI Launcher?",
                QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No) != QtWidgets.QMessageBox.Yes:
            return
        if snap["game"]["launcher"] and self.control.platform != "windows" and QtWidgets.QMessageBox.question(
                self, "Restart the RSI Launcher",
                "An RSI Launcher is already open (perhaps without a window). Starting it again closes it and Wine in "
                "the game prefix first (sc-launch.sh does that), then opens a new one. Restart it?") != QtWidgets.QMessageBox.Yes:
            return
        self.control.run_task("game", self.control.launch_game)

    def refresh(self, snap):
        if self.control.platform != "windows":
            light, text = self.control.lt_summary(snap)
            self.lt_light.set(light)
            self.lt_text.setText(text)
            want = self.control.lt_want()
            self.lt_box.blockSignals(True)
            self.lt_box.setChecked(bool(want))
            self.lt_box.blockSignals(False)
            self.lt_box.setEnabled(not snap.get("task"))
        g = snap["game"]
        self.light.set(g["light"])
        self.status.setText(g["text"])
        busy = bool(snap.get("task"))
        if g["game"]:
            self.info.setText("Motion follows the game while the bridge runs.")
        else:
            why = self.control.game_gate(snap=snap)
            notes = self.control.launch_notes(snap)
            if why:
                self.info.setText("Cannot start: " + esc("; ".join(why)))
            elif notes:
                self.info.setText("Note: " + esc("; ".join(notes)))
            else:
                self.info.setText("Ready: motion bridge and SimHub are running.")
        self.b_launch.setEnabled(not busy and not g["game"])
        if self.control.platform == "windows":
            # Windows: starting it again only brings the open launcher to the front
            self.b_launch.setText("Show RSI Launcher" if g["launcher"] else "Start RSI Launcher")
        else:
            self.b_launch.setText("Restart RSI Launcher…" if g["launcher"] else "Start RSI Launcher")
