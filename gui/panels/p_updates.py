"""Updates card: what the update check found for each installed app. A newer release line (X.Y.0) of the
bridge is not installed in place: the card names it and opens its release page (its setup program)."""
from html import escape as esc

from PySide6 import QtCore, QtGui

from ui_base import Panel as Base

PANEL = {"id": "updates", "title": "Updates"}


class Panel(Base):
    def build(self):
        self.info = self.detail()
        self.b_check = self.button("Check now", lambda: self.ctx.window.check_updates(prompt=True))
        self.b_show = self.button("Show updates…", self.ctx.window.show_update_dialog)
        self.b_setup = self.button("Get the new setup program…", self.open_setup_page,
                                   "Opens the release page of the new version: download SC-Motion-Setup there and "
                                   "run it. Your effects and settings are kept.")
        self.setup_url = None

    def open_setup_page(self):
        if self.setup_url:
            QtGui.QDesktopServices.openUrl(QtCore.QUrl(self.setup_url))

    def refresh(self, snap):
        recs = snap.get("updates")
        busy = snap.get("task")
        self.b_check.setEnabled(not busy)
        if recs is None:
            self.light.set("off")
            self.status.setText("checking…" if busy == "checking for updates" else "not checked yet")
            self.b_show.setEnabled(False)
            self.b_setup.setVisible(False)
            return
        ups = [r for r in recs if r.get("update")]
        probs = [r for r in recs if r.get("problem") and not r.get("update")]
        setup = next((r["setup_needed"] for r in recs if r.get("setup_needed")), None)
        self.setup_url = (setup or {}).get("url")
        self.b_setup.setVisible(bool(setup))
        if ups:
            self.light.set("red" if any(r.get("motion") for r in ups) else "blue")
            self.status.setText("%d update(s) available: %s" % (len(ups), ", ".join(
                "%s %s → %s" % (r["id"], r["current"], r["available"]) for r in ups)))
        elif setup:
            self.light.set("blue")
            self.status.setText("%s is out: it needs its new setup program" % setup.get("version"))
        elif probs:
            self.light.set("amber")
            self.status.setText("could not check everything")
        else:
            self.light.set("green")
            self.status.setText("everything is up to date")
        self.b_show.setEnabled(bool(ups))
        lines = [esc("%s: %s%s" % (r["title"], r.get("current") or "?", (" — " + r["problem"]) if r.get("problem") else ""))
                 for r in recs]
        if setup:
            lines.append(esc("New release line %s: not installed in place. Press \"Get the new setup program…\", "
                             "download SC-Motion-Setup and run it." % setup.get("version")))
        self.info.setText("<br>".join(lines))
