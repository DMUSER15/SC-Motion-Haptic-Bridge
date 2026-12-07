"""MFD add-on card for MFD2 (the Rust MFD, add-on "mfd2"), which replaces MFD 0.4: status, MFD2
configurator, Restart MFD2, Remove MFD2 (uninstall), and Remove old MFD while MFD 0.4 is still installed. Shown only when
MFD2 is installed (`sc_motion_install.py addon install <package>`); otherwise the old MFD card
(p_mfd.py) is shown.

MFD2 starts and stops with the motion bridge (its tap file) and only receives a copy of the
telemetry; nothing on this card stops or restarts motion, SimHub or the bridge.

The configurator is a normal window: open it on any monitor while MFD2 runs on the touch screen.
Saving applies to the running MFD2 within a second (layouts, pages, keys, looks, functions,
profiles, drawer). Screens, Stream Decks, ports, key output and frame rate need Restart MFD2,
which stops MFD2 and starts it again (its virtual keyboard is made again).

With MFD2 installed the launcher no longer starts MFD 0.4 (SC_START_OLD_MFD=1 still does);
Remove old MFD deletes its program files (its settings are kept). Remove MFD2 does the same for MFD2
(its own remove step takes away its Start menu entries); the card then offers Install MFD again.
"""
import time

from ui_base import Panel as Base

PANEL = {"id": "mfd2", "title": "MFD add-on"}


class Panel(Base):
    def build(self):
        self.info_cache = None
        self.t_info = 0.0
        self.b_conf = self.button("MFD2 configurator", self.control.open_mfd2_configurator,
                                  "Open MFD2's configurator. Saved changes show on the running MFD2 within a second "
                                  "(layouts, keys, looks, functions, profiles); screens, decks, ports and key output "
                                  "need Restart MFD2. Motion is never touched.")
        self.b_restart = self.button("Restart MFD2", self.control.mfd2_restart,
                                     "Stop MFD2 and start it again (or start it if it stopped while motion runs). "
                                     "Motion, SimHub and the bridge are not touched.")
        self.b_old = self.button("Remove old MFD", self.remove_old,
                                 "MFD2 replaces the old MFD 0.4. This stops it and deletes its program files; its settings "
                                 "stay. You are asked first.")
        self.b_remove = self.button("Remove MFD2…", lambda: self.ctx.window.remove_mfd(self.control.MFD2),
                                    "Uninstall MFD2 from this PC: it is stopped, its Start menu entries go, its program "
                                    "files are deleted. Its settings are kept. Motion is not touched. You are asked first.")
        self.old_cache = None
        self.t_old = 0.0
        self.last_task = None

    def _info(self):
        now = time.time()
        if self.info_cache is None or now - self.t_info > 15:   # picks up an install made meanwhile
            self.info_cache = self.control.mfd2_info()
            self.t_info = now
        return self.info_cache

    def _old_installed(self):
        now = time.time()
        if self.old_cache is None or now - self.t_old > 15:
            self.old_cache = bool(self.control.mfd_info().get("installed"))
            self.t_old = now
        return self.old_cache

    def remove_old(self):
        from PySide6 import QtWidgets
        ok = QtWidgets.QMessageBox.question(
            self.ctx.window, "Remove old MFD",
            "MFD2 replaces the old MFD 0.4.\n\nRemove MFD 0.4 now? It is stopped, its own remove step runs and its "
            "program files are deleted. Its settings folder is kept. Motion, SimHub and the bridge are not touched.")
        if ok == QtWidgets.QMessageBox.Yes:
            self.control.remove_old_mfd()
            self.old_cache = None

    def visible_for(self, snap):
        return bool(self._info().get("installed"))

    def refresh(self, snap):
        task = snap.get("task")
        if self.last_task and not task:      # an install / remove just finished: read again
            self.info_cache = self.old_cache = None
        self.last_task = task
        info = self._info()
        if not info.get("installed"):
            self.light.set("off")
            self.status.setText("MFD2 not installed")
            self.b_conf.setEnabled(False)
            self.b_restart.setEnabled(False)
            self.b_remove.setEnabled(False)
            return
        ver = info.get("version", "?")
        running = dict(snap["addons"]).get(self.control.MFD2)
        busy = bool(snap.get("task"))
        if running is None:
            self.light.set("off")
            self.status.setText("MFD2 %s installed; it starts with the motion bridge" % ver)
        elif running:
            self.light.set("green")
            self.status.setText("MFD2 %s running" % ver)
        else:
            self.light.set("red")
            self.status.setText("MFD2 %s has STOPPED (its log: ~/lm_capture/launch/addon_mfd2.log); Restart MFD2 starts "
                                "it again without touching motion" % ver)
        old = self._old_installed()
        self.b_old.setVisible(old)
        self.b_old.setEnabled(not busy)
        if old:
            self.status.setText(self.status.text() + " · old MFD 0.4 still installed (not started; Remove old MFD)")
        self.b_conf.setEnabled(bool(info.get("configurator")))
        self.b_remove.setEnabled(not busy)
        self.b_restart.setEnabled(not busy and (bool(running) or (running is False and snap.get("pipeline") == "running")))
