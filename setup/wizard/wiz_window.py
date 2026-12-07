"""wiz_window.py - the setup program's window (PySide6). Logic lives in wiz_core.py.

Every long job (download, plan, apply, verify, fixes) runs in a worker thread; results come
back to the window through Ui.call (a queued signal), so the window never freezes.
"""
import json
import os
import sys
import threading
import time

from PySide6 import QtCore, QtGui, QtWidgets

import wiz_core as W

TITLE = "SC Motion setup"
COLORS = {"off": "#9ca3af", "green": "#22c55e", "blue": "#3b82f6", "amber": "#f59e0b", "red": "#ef4444"}
LIVE_INTERVAL_MS = 3000
PAGES = ("welcome", "ready", "checks", "install", "verify", "connect", "done")
PAGE_TITLES = {"welcome": "Welcome", "ready": "Get ready", "checks": "Checks", "install": "Install",
               "verify": "Verify", "connect": "Connection test", "done": "Done"}


# ----------------------------------------------------------------------------- small widgets
class Light(QtWidgets.QWidget):
    def __init__(self, color="off", size=14, parent=None):
        super().__init__(parent)
        self.color, self.size_ = color, size
        self.setFixedSize(size, size)

    def set(self, color):
        if color != self.color:
            self.color = color
            self.update()

    def paintEvent(self, _ev):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        p.setPen(QtGui.QPen(QtGui.QColor(0, 0, 0, 80), 1))
        p.setBrush(QtGui.QColor(COLORS.get(self.color, COLORS["off"])))
        p.drawEllipse(QtCore.QRectF(0.5, 0.5, self.size_ - 1.0, self.size_ - 1.0))
        p.end()


class Row(QtWidgets.QFrame):
    """[light] Title — state word / plain detail / [Fix buttons] [Details].
    A red row (something broke) always gets a "Report a problem" button (on_red, set by the window)."""
    on_red = None

    def __init__(self, title, parent=None):
        super().__init__(parent)
        self.setObjectName("row")
        lay = QtWidgets.QGridLayout(self)
        lay.setContentsMargins(8, 6, 8, 6)
        lay.setHorizontalSpacing(8)
        lay.setVerticalSpacing(2)
        self.light = Light()
        lay.addWidget(self.light, 0, 0, QtCore.Qt.AlignTop)
        self.title = QtWidgets.QLabel("<b>%s</b>" % title)
        lay.addWidget(self.title, 0, 1)
        self.state = QtWidgets.QLabel("")
        self.state.setAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
        lay.addWidget(self.state, 0, 2)
        self.detail = QtWidgets.QLabel("")
        self.detail.setWordWrap(True)
        self.detail.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        self.detail.setStyleSheet("color: #6b7280;")
        lay.addWidget(self.detail, 1, 1, 1, 2)
        self.more = QtWidgets.QPlainTextEdit()
        self.more.setReadOnly(True)
        self.more.setMaximumHeight(140)
        self.more.hide()
        lay.addWidget(self.more, 2, 1, 1, 2)
        self.buttons = QtWidgets.QHBoxLayout()
        self.buttons.addStretch(1)
        lay.addLayout(self.buttons, 3, 1, 1, 2)
        lay.setColumnStretch(1, 1)
        self.fix_buttons = []
        self.report_button = None
        # rows keep their full height (word-wrapped text); the list scrolls instead of squeezing them
        self.setSizePolicy(QtWidgets.QSizePolicy.Preferred, QtWidgets.QSizePolicy.Minimum)
        lay.setSizeConstraint(QtWidgets.QLayout.SetMinimumSize)

    def set(self, state, detail="", color=None, output=None):
        color = color or W.color_for(state)
        self.light.set(color)
        if color == "red" and Row.on_red and self.report_button is None:
            self.report_button = QtWidgets.QPushButton("Report a problem…")
            self.report_button.setToolTip("Puts every log into one zip and opens a GitHub issue for it.")
            self.report_button.clicked.connect(lambda _=False: Row.on_red())
            self.buttons.addWidget(self.report_button)
        if self.report_button is not None:
            self.report_button.setVisible(color == "red")
        self.state.setText(W.STATE_WORDS.get(state, state or ""))
        self.detail.setText(W.redact(detail))
        if output:
            self.more.setPlainText("\n".join(W.redact(x) for x in output))
            self.more.show()
        else:
            self.more.hide()

    def clear_fixes(self):
        for b in self.fix_buttons:
            b.setParent(None)
            b.deleteLater()
        self.fix_buttons = []

    def add_button(self, text, slot, tip=""):
        b = QtWidgets.QPushButton(text)
        if tip:
            b.setToolTip(tip)
        b.clicked.connect(slot)
        self.buttons.insertWidget(self.buttons.count() - 1, b)
        self.fix_buttons.append(b)
        return b


class RowList(QtWidgets.QScrollArea):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QtWidgets.QFrame.NoFrame)
        inner = QtWidgets.QWidget()
        self.lay = QtWidgets.QVBoxLayout(inner)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(4)
        self.lay.addStretch(1)
        self.lay.setSizeConstraint(QtWidgets.QLayout.SetMinAndMaxSize)
        self.setWidget(inner)
        self.rows = {}

    def clear(self):
        for r in list(self.rows.values()):
            r.setParent(None)
            r.deleteLater()
        self.rows = {}
        while self.lay.count() > 1:
            it = self.lay.takeAt(0)
            if it.widget():
                it.widget().deleteLater()

    def heading(self, text):
        lab = QtWidgets.QLabel("<b>%s</b>" % text)
        lab.setContentsMargins(0, 8, 0, 2)
        self.lay.insertWidget(self.lay.count() - 1, lab)
        return lab

    def row(self, key, title, top=False):
        r = self.rows.get(key)
        if r is None:
            r = Row(title)
            self.rows[key] = r
            self.lay.insertWidget(0 if top else self.lay.count() - 1, r)
        return r

    def add_widget(self, w):
        self.lay.insertWidget(self.lay.count() - 1, w)


class Ui(QtCore.QObject):
    """Runs a function on the window's thread (from a worker)."""
    call = QtCore.Signal(object)

    def __init__(self):
        super().__init__()
        self.call.connect(lambda fn: fn())


# ----------------------------------------------------------------------------- the window
class Setup(QtWidgets.QMainWindow):
    def __init__(self, argv=()):
        super().__init__()
        self.setWindowTitle(TITLE)
        self.resize(820, 640)
        self.ui = Ui()
        self.log = W.SessionLog()
        self.busy = False
        self.python, self.pyver = None, None
        self.program = W.find_existing()          # {"root", "kind", "version"} or None
        cfg = W.load_config()
        self.channel = W.channel_for((self.program or {}).get("version"), cfg.get("setup_channel"))
        self.target = (self.program or {}).get("root") or W.free_folder(W.default_folder())
        self.choices = {"motion_hw": cfg.get("motion_hw") or "none"}
        self.plan_events, self.apply_events, self.verify_events = [], [], []
        self.last_live = None
        self.failed_summary = []
        self.update_rec = None
        self.collected_zip = None
        self.verify_report = None
        self.log.write("program folder: %s; channel %s" % (self.program, self.channel))

        central = QtWidgets.QWidget()
        self.setCentralWidget(central)
        outer = QtWidgets.QVBoxLayout(central)
        self.crumbs = QtWidgets.QLabel()
        self.crumbs.setTextFormat(QtCore.Qt.RichText)
        outer.addWidget(self.crumbs)
        self.stack = QtWidgets.QStackedWidget()
        outer.addWidget(self.stack, 1)
        self.status = QtWidgets.QLabel("")
        self.status.setWordWrap(True)
        outer.addWidget(self.status)
        nav = QtWidgets.QHBoxLayout()
        self.report_btn = QtWidgets.QPushButton("Report a problem…")
        self.report_btn.clicked.connect(self.report)
        nav.addWidget(self.report_btn)
        nav.addStretch(1)
        self.back_btn = QtWidgets.QPushButton("Back")
        self.back_btn.clicked.connect(lambda: self.go(self.page_index() - 1))
        nav.addWidget(self.back_btn)
        self.next_btn = QtWidgets.QPushButton("Next")
        self.next_btn.setDefault(True)
        self.next_btn.clicked.connect(self.next_clicked)
        nav.addWidget(self.next_btn)
        outer.addLayout(nav)

        self.pages = {}
        for name in PAGES:
            w = QtWidgets.QWidget()
            lay = QtWidgets.QVBoxLayout(w)
            head = QtWidgets.QLabel("<h2>%s</h2>" % PAGE_TITLES[name])
            lay.addWidget(head)
            self.pages[name] = (w, lay)
            self.stack.addWidget(w)
            getattr(self, "build_" + name)(lay)
        Row.on_red = self.report
        self.live_timer = QtCore.QTimer(self)
        self.live_timer.timeout.connect(self.live_poll)
        self.go(0)

    # ------------------------------------------------------------------ navigation
    def page_index(self):
        return self.stack.currentIndex()

    def page_name(self):
        return PAGES[self.page_index()]

    def go(self, i):
        i = max(0, min(len(PAGES) - 1, i))
        self.stack.setCurrentIndex(i)
        self.crumbs.setText("  ›  ".join(("<b>%s</b>" if k == i else "<span style='color:gray'>%s</span>")
                                         % PAGE_TITLES[n] for k, n in enumerate(PAGES)))
        name = PAGES[i]
        self.status.setText("")
        if name != "connect":
            self.live_timer.stop()
        getattr(self, "enter_" + name, lambda: None)()
        self.update_nav()

    def next_clicked(self):
        if self.page_name() == "done":
            self.close()
            return
        self.go(self.page_index() + 1)

    def update_nav(self):
        name = self.page_name()
        self.back_btn.setEnabled(not self.busy and self.page_index() > 0)
        can = not self.busy and getattr(self, "can_leave_" + name, lambda: True)()
        self.next_btn.setEnabled(can)
        self.next_btn.setText({"checks": "Install", "done": "Close"}.get(name, "Next"))
        self.report_btn.setEnabled(not self.busy)

    def say(self, text):
        self.status.setText(W.redact(text))
        self.log.write("ui: " + text)

    # ------------------------------------------------------------------ worker helpers
    def work(self, label, fn, done=None):
        """fn() in a thread; done(result) back on the window's thread."""
        if self.busy:
            return
        self.busy = True
        self.say(label + " …")
        self.update_nav()
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.BusyCursor)

        def run():
            try:
                res = fn()
                err = None
            except Exception as e:  # noqa: BLE001
                res, err = None, e
                self.log.write("error in %s: %s: %s" % (label, type(e).__name__, e))

            def back():
                self.busy = False
                QtWidgets.QApplication.restoreOverrideCursor()
                if err is not None:
                    self.say("%s failed: %s" % (label, err))
                elif self.status.text().startswith(label):
                    self.say("")
                if done:
                    done(res if err is None else err)
                self.update_nav()
            self.ui.call.emit(back)
        threading.Thread(target=run, daemon=True).start()

    def later(self, fn):
        if not getattr(self, "closed", False):
            self.ui.call.emit(fn)

    def run_engine(self, argv, on_event=None, cwd=None):
        """Blocking (call from a worker): the child's events go to on_event on the window's thread."""
        def ev(e):
            if on_event:
                self.later(lambda e=e: on_event(e))
        r = W.Run(argv, cwd=cwd, on_event=ev, log=self.log)
        code = r.wait()
        return code, r.lines, r.events

    def ask(self, text, title=TITLE, yes="Yes", no="Cancel"):
        box = QtWidgets.QMessageBox(self)
        box.setWindowTitle(title)
        box.setText(text)
        y = box.addButton(yes, QtWidgets.QMessageBox.AcceptRole)
        box.addButton(no, QtWidgets.QMessageBox.RejectRole)
        if os.environ.get("SC_SETUP_AUTO_ANSWER"):
            return os.environ["SC_SETUP_AUTO_ANSWER"] == "yes"
        box.exec()
        return box.clickedButton() is y

    def info(self, text):
        if os.environ.get("SC_SETUP_AUTO_ANSWER"):
            self.log.write("info: " + text)
            return
        QtWidgets.QMessageBox.information(self, TITLE, text)

    def control_open(self):
        """Motion Bridge Control (or the terminal launcher) is running: say so and -> True. The install, an update,
        a fresh copy and the uninstaller replace or remove the files it runs from (VM 2026-12-07: an update ran
        under an open window)."""
        h = W.pipeline_holder()
        if not h:
            return False
        self.log.write("refused: pipeline held by %s" % h)
        self.info(W.pipeline_holder_text(h))
        return True

    # ------------------------------------------------------------------ page: welcome
    def build_welcome(self, lay):
        t = QtWidgets.QLabel(
            "This sets up the Star Citizen motion bridge: it lets SimHub drive your motion rig and "
            "shakers from the game's motion data.<br><br>"
            "It will:<ul>"
            "<li>check that Star Citizen, D-BOX HaptiSync Center and SimHub are installed, and help with what is missing;</li>"
            "<li>download (or update) the motion bridge;</li>"
            "<li>set up the game's motion connector, SimHub's game definition and the SC Haptics plugin;</li>"
            "<li>check everything and test the connection with the game.</li></ul>"
            "Nothing is sent anywhere unless you press <b>Report a problem</b> and send the report yourself. "
            "Your SimHub profiles and motion settings are not changed.")
        t.setWordWrap(True)
        t.setTextFormat(QtCore.Qt.RichText)
        lay.addWidget(t)
        box = QtWidgets.QGroupBox("Program folder")
        bl = QtWidgets.QHBoxLayout(box)
        self.folder_label = QtWidgets.QLabel()
        self.folder_label.setWordWrap(True)
        bl.addWidget(self.folder_label, 1)
        self.folder_btn = QtWidgets.QPushButton("Change…")
        self.folder_btn.clicked.connect(self.change_folder)
        bl.addWidget(self.folder_btn)
        lay.addWidget(box)
        self.admin_note = QtWidgets.QLabel("")
        self.admin_note.setWordWrap(True)
        lay.addWidget(self.admin_note)
        lay.addStretch(1)

    def enter_welcome(self):
        if self.program:
            self.folder_label.setText("Found <b>%s</b> (%s%s). It will be checked for updates and repaired if "
                                      "something is missing." % (W.redact(self.program["root"]), {
                                          "git": "a git clone", "release": "a downloaded copy",
                                          "folder": "program files"}.get(self.program["kind"], self.program["kind"]),
                                          ", version %s" % self.program["version"] if self.program.get("version") else ""))
            self.folder_btn.setText("Use another folder…")
            if W.IS_WIN and not getattr(self, "_uninst_btn", None):
                self._uninst_btn = QtWidgets.QPushButton("Uninstall…")
                self._uninst_btn.setToolTip("Starts the uninstaller of the installed Motion Bridge Control (it lists "
                                            "what it will do and asks first). Same as Settings → Apps → Uninstall.")
                self._uninst_btn.clicked.connect(self.uninstall)
                self.folder_btn.parentWidget().layout().addWidget(self._uninst_btn)
        else:
            self.folder_label.setText("Not installed yet. It will be downloaded into <b>%s</b> (%s)." % (
                W.redact(self.target), W.channel_title(self.channel)))
        if W.IS_WIN and not W.is_admin() and not getattr(self, "_admin_btn", None):
            self.admin_note.setText("Some steps write into the D-BOX and SimHub folders and need administrator "
                                    "rights. Restart the setup as administrator before you install.")
            self._admin_btn = QtWidgets.QPushButton("Restart as administrator")
            self._admin_btn.clicked.connect(self.elevate)
            self.pages["welcome"][1].insertWidget(3, self._admin_btn)

    def uninstall(self):
        if self.control_open():
            return
        if not self.python:
            py, _v = W.find_python()
            self.python = py
        argv = W.uninstaller_argv(self.python)
        if not argv:
            self.info("No uninstaller found in this install (it comes with 0.3.0). Use Settings → Apps, or install "
                      "0.3.0 first.")
            return
        if not self.ask("Start the uninstaller? It opens in its own window, lists everything it will do and asks "
                        "before it changes anything. Close this setup program afterwards.", yes="Start it"):
            return
        ok = W.start_console(argv)
        self.say("The uninstaller runs in its own window." if ok else "Could not start the uninstaller.")

    def change_folder(self):
        d = QtWidgets.QFileDialog.getExistingDirectory(self, "Program folder", os.path.dirname(self.target))
        if not d:
            return
        info = W.describe_folder(d)
        if info["kind"] != "none":
            self.program, self.target = info, d
        elif os.path.isdir(d) and os.listdir(d):
            self.program, self.target = None, W.free_folder(os.path.join(d, W.FOLDER_NAME))
        else:
            self.program, self.target = None, d
        self.channel = W.channel_for((self.program or {}).get("version"), W.load_config().get("setup_channel"))
        self.log.write("folder chosen: %s -> %s" % (d, self.program or self.target))
        self.enter_welcome()

    def elevate(self):
        if W.relaunch_as_admin():
            self.log.write("restarted elevated")
            QtWidgets.QApplication.quit()
        else:
            self.say("Windows did not start the setup as administrator (cancelled?).")

    # ------------------------------------------------------------------ page: get ready
    def build_ready(self, lay):
        self.ready_rows = RowList()
        lay.addWidget(self.ready_rows, 1)
        self.r_python = self.ready_rows.row("python", "Python 3 (the motion bridge runs on it)")
        self.r_files = self.ready_rows.row("files", "Motion bridge program files")
        self.changes_box = QtWidgets.QPlainTextEdit()
        self.changes_box.setReadOnly(True)
        self.changes_box.setMaximumHeight(160)
        self.changes_box.hide()
        lay.addWidget(self.changes_box)

    def can_leave_ready(self):
        return (bool(self.python) and bool(self.program) and not W.engine_problem(self.program["root"])
                and not W.pipeline_holder())

    def enter_ready(self):
        self.check_python()

    def check_python(self):
        self.r_python.clear_fixes()
        self.r_python.set("RUNNING", "looking for Python …")
        self.work("Looking for Python", W.find_python, self.python_found)

    def python_found(self, res):
        if isinstance(res, Exception) or not res or not res[0]:
            self.python, self.pyver = None, None
            self.r_python.set("BLOCKED", "Python 3.9 or newer was not found." + (
                " Install installs Python 3.13 for your user with winget." if W.IS_WIN else
                " Install installs it with pacman (asks for your password)."))
            self.r_python.add_button("Install Python", self.install_python, " ".join(W.python_install_command()))
            self.r_python.add_button("Look again", self.check_python)
            self.r_files.set("off", "waits for Python")
            return
        self.python, self.pyver = res
        self.r_python.set("DONE", "Python %s (%s)" % (".".join(map(str, self.pyver)), " ".join(self.python)))
        self.log.write("python: %s %s" % (self.python, self.pyver))
        self.check_files()

    def install_python(self):
        if W.winget_missing():
            self.info("winget (Windows' package manager) is not installed on this PC. The Python download page "
                      "opens: install Python 3 (tick \"Add python.exe to PATH\"), then press Look again.")
            W.open_url(W.WINGET_URLS["Python.Python.3.13"])
            return
        cmd = W.python_install_command()
        if not self.ask("Install Python now?\n\n%s" % " ".join(cmd)):
            return
        self.work("Installing Python", lambda: self.run_engine(cmd), lambda _r: self.check_python())

    def check_files(self):
        self.r_files.clear_fixes()
        self.changes_box.hide()
        if self.program:
            # look again: the folder may have changed since the window opened (an uninstall removed it)
            self.program = W.describe_folder(self.program["root"])
            if self.program["kind"] == "none":
                self.program = None
        if not self.program:
            what = (("release %s" % W.setup_release()) if W.setup_release() else "newest release") \
                if self.channel == "release" else "newest " + W.channel_title(self.channel)
            self.r_files.set("TODO", "Not downloaded yet: the %s goes into %s." % (what, self.target))
            self.r_files.add_button("Download", self.download)
            self.update_nav()
            return
        kind, text = W.line_advice(self.program.get("version")) if (
            self.channel == "release" and self.program["kind"] == "release") else ("same", "")
        if kind == "upgrade":
            self.r_files.set("TODO", text)
            self.r_files.add_button("Upgrade to %s" % W.setup_release(), self.fresh_copy)
            self.update_nav()
            return
        if kind == "older_setup":
            self.log.write("line advice: " + text)
        if self.engine_note():
            return
        holder = W.pipeline_holder()
        if holder:
            self.r_files.set("BLOCKED", W.pipeline_holder_text(holder))
            self.r_files.add_button("Check again", self.check_files)
            self.update_nav()
            return
        self.r_files.set("RUNNING", "checking for updates …")
        root = self.program["root"]
        argv = W.runner_argv(self.python, root, "update-check", "--channel", self.channel)
        self.work("Checking for updates", lambda: self.run_engine(argv), self.update_checked)

    def engine_note(self):
        """Amber row (Next stays off) when the program folder's installers cannot report to the setup program.
        -> True when shown."""
        why = W.engine_problem(self.program["root"])
        if not why:
            return False
        p = self.program
        self.log.write("engine problem: " + why)
        if p["kind"] == "git":
            self.r_files.set("BLOCKED", "Version %s: %s. Update that copy (Motion Bridge Control's Updates card, or "
                             "git pull on a branch that has the setup program), or choose another folder." % (
                                 p.get("version") or "unknown", why))
        else:
            self.r_files.set("BLOCKED", "%s. Replace it with a fresh copy (the old folder is kept as a backup), or "
                             "choose another folder." % (why[:1].upper() + why[1:]))
            self.r_files.add_button("Replace with a fresh copy", self.fresh_copy,
                                    "Downloads the newest version; the old folder is kept as a backup.")
        self.r_files.add_button("Use another folder…", self.other_folder)
        self.r_files.add_button("Check again", self.check_files)
        self.update_nav()
        return True

    def other_folder(self):
        self.change_folder()
        self.check_files()

    def update_checked(self, res):
        if isinstance(res, Exception):
            self.r_files.set("WARN", "The update check did not run (%s). You can go on with this version." % res)
            return
        _code, _lines, events = res
        rec = next((e for e in events if e.get("ev") == "update"), None)
        self.update_rec = rec
        p = self.program
        cur = p.get("version") or (rec or {}).get("current") or "unknown version"
        if not rec or not rec.get("ok"):
            why = (rec or {}).get("error") or "no answer"
            self.r_files.set("WARN", "%s %s. Its update check did not work (%s)." % (W.redact(p["root"]), cur, why))
            if p["kind"] == "release":
                self.r_files.add_button("Replace with a fresh copy", self.fresh_copy,
                                        "Downloads the newest version; the old folder is kept as a backup.")
            return
        if rec.get("problem") and not rec.get("update"):
            self.r_files.set("WARN", "Version %s. Could not check for updates: %s" % (cur, rec["problem"]))
            return
        if not rec.get("update"):
            self.r_files.set("DONE", "Version %s in %s: up to date." % (cur, W.redact(p["root"])))
            return
        text = "Version %s → %s is available." % (cur, rec.get("available"))
        if rec.get("blocked"):
            self.r_files.set("BLOCKED", text + " It cannot be applied here: %s" % rec["blocked"])
            return
        if rec.get("motion"):
            text += " This update CHANGES PLATFORM MOVEMENT VALUES (you will be asked to confirm)."
        self.r_files.set("TODO", text + " You can also go on without updating.")
        self.r_files.add_button("Update now", self.apply_update)
        summary = [str(x) for x in (rec.get("summary") or [])] or [rec.get("changes") or ""]
        self.changes_box.setPlainText("What changes:\n" + "\n".join(summary))
        self.changes_box.show()

    def download(self):
        target = self.target

        def job():
            def prog(n, total):
                self.later(lambda: self.say("Downloading the motion bridge … %d MB%s" % (n >> 20, " of %d MB" % (total >> 20) if total else "")))
            m = W.download_program(self.channel, target, say=self.log.write, progress=prog)
            return m

        def done(res):
            if isinstance(res, Exception):
                self.r_files.set("FAIL", "The download did not work: %s" % res)
                self.r_files.clear_fixes()
                self.r_files.add_button("Try again", self.download)
                return
            self.program = W.describe_folder(target)
            W.save_config({"repo": target, "setup_channel": self.channel})
            self.r_files.clear_fixes()
            self.r_files.set("DONE", "Version %s downloaded into %s." % (res.get("version"), W.redact(target)))
        self.work("Downloading the motion bridge", job, done)

    def apply_update(self):
        if self.control_open():
            return
        rec = self.update_rec or {}
        yes = False
        if rec.get("motion"):
            files = ", ".join(rec.get("motion_files") or []) or "(release says so)"
            text, ok = QtWidgets.QInputDialog.getText(
                self, TITLE, "This update CHANGES PLATFORM MOVEMENT VALUES (%s).\n\nBefore your next flight, check "
                "the rig with low intensity first. Type YES to update:" % files) if not os.environ.get(
                "SC_SETUP_AUTO_ANSWER") else ("YES" if os.environ["SC_SETUP_AUTO_ANSWER"] == "yes" else "", True)
            if not ok or text.strip() != "YES":
                self.say("Update not applied (YES was not typed).")
                return
            yes = True
        argv = W.runner_argv(self.python, self.program["root"], "update-apply", "--channel", self.channel)
        if yes:
            argv.append("--yes-motion")
        self.r_files.clear_fixes()
        self.r_files.set("RUNNING", "updating …")

        def on_event(e):
            if e.get("ev") == "say":
                self.say(e.get("text", ""))
        self.work("Updating", lambda: self.run_engine(argv, on_event), self.update_applied)

    def update_applied(self, res):
        if isinstance(res, Exception):
            self.r_files.set("FAIL", "The update failed: %s" % res)
            return
        _code, lines, events = res
        e = next((x for x in events if x.get("ev") == "applied"), {})
        if e.get("ok"):
            self.program = W.describe_folder(self.program["root"])
            self.r_files.set("DONE", "Updated to %s. %s" % (e.get("version") or self.program.get("version"), e.get("text", "")))
            W.save_config({"setup_channel": self.channel})
            return
        self.r_files.set("FAIL", "Not updated: %s" % (e.get("text") or "see the details"), output=lines[-15:])
        self.r_files.add_button("Try again", self.check_files)
        if e.get("fallback") and self.program and self.program["kind"] == "release":
            self.r_files.add_button("Replace with a fresh copy", self.fresh_copy)

    def fresh_copy(self):
        if self.control_open():
            return
        old = self.program["root"]
        which = W.setup_release() if self.channel == "release" and W.setup_release() else "the newest version"
        if not self.ask("Download %s and replace %s?\n\nThe old folder is kept (renamed to "
                        "…old-<time>); your effects settings and logs are carried over." % (which, old)):
            return

        def done(res):
            if isinstance(res, Exception):
                self.r_files.set("FAIL", "The fresh copy did not work (nothing was changed): %s" % res)
                return
            m, backup = res
            self.program = W.describe_folder(old)
            self.r_files.clear_fixes()
            self.r_files.set("DONE", ("Version %s installed; the old folder is %s." % (m.get("version"), W.redact(backup)))
                             if backup else "Version %s installed in %s." % (m.get("version"), W.redact(old)))
            W.save_config({"repo": old, "setup_channel": self.channel})
        self.work("Downloading a fresh copy", lambda: W.fresh_copy(old, self.channel, say=self.log.write), done)

    # ------------------------------------------------------------------ page: checks
    def build_checks(self, lay):
        intro = QtWidgets.QLabel("Only what must be in place <b>before</b> the install. Every row must be "
                                 "<b>green</b>; an <b>amber</b> row needs you: use its button, then press "
                                 "<b>Check again</b>. Grey rows are notes. The install steps themselves come on the next page.")
        intro.setWordWrap(True)
        lay.addWidget(intro)
        top = QtWidgets.QHBoxLayout()
        top.addWidget(QtWidgets.QLabel("Motion hardware (optional):"))
        self.hw_combo = QtWidgets.QComboBox()
        for k, t in (("none", "none / set it up in SimHub myself"), ("thanos", "THANOS (example)"), ("other", "other")):
            self.hw_combo.addItem(t, k)
        self.hw_combo.setCurrentIndex(max(0, self.hw_combo.findData(self.choices.get("motion_hw"))))
        self.hw_combo.currentIndexChanged.connect(lambda _i: self.choices.update(motion_hw=self.hw_combo.currentData()))
        top.addWidget(self.hw_combo)
        top.addStretch(1)
        again = QtWidgets.QPushButton("Check again")
        again.clicked.connect(self.run_plan)
        top.addWidget(again)
        lay.addLayout(top)
        self.check_rows = RowList()
        lay.addWidget(self.check_rows, 1)

    def enter_checks(self):
        self.run_plan()

    def can_leave_checks(self):
        return W.checks_ready(self.plan_events)

    def run_plan(self):
        if not (self.python and self.program):
            return
        argv = W.installer_argv(self.python, self.program["root"], "plan", self.choices)
        self.check_rows.clear()
        self.check_rows.heading("Checking …")
        self.work("Checking what is needed", lambda: self.run_engine(argv), self.plan_done)

    def plan_done(self, res):
        self.check_rows.clear()
        if isinstance(res, Exception):
            self.check_rows.row("err", "The check did not run").set("FAIL", str(res))
            return
        code, lines, events = res
        self.plan_events = events
        rows = [e for e in events if e.get("ev") == "row"]
        if not rows:
            r = self.check_rows.row("err", "The check did not run")
            why = W.engine_problem(self.program["root"]) if self.program else None
            if why or any(x.lstrip("| ").startswith("RESULT:") for x in lines):
                r.set("FAIL", "The installer ran but sent nothing this setup program can read (exit %s): %s. "
                      "Go back and update the program folder or choose another one." % (
                          code, why or "it is from an older version or another branch"), output=lines[-20:])
            else:
                r.set("FAIL", "The installer gave no answer (exit %s)." % code, output=lines[-20:])
            return
        locs = [e for e in events if e.get("ev") == "location"]
        deps = [e for e in rows if e["group"] == "dep"]
        # install steps that cannot run yet (e.g. SimHub is open) belong here; the rest of the install
        # steps are the next page's business and are not listed
        stuck = [e for e in rows if W.step_needs_you(e)]
        need = [e for e in deps if e["state"] != "DONE"] + stuck + [l for l in locs if W.location_needs_you(l)]
        self.check_rows.heading("Needed before the install" + (" — %d need you" % len(need) if need else " — all ready"))
        for e in deps:
            r = self.check_rows.row("dep:" + e["id"], W.title_for(e))
            r.set(e["state"], e["detail"])
            self.add_fixes(r, e.get("fixes") or [], self.run_plan)
        for e in stuck:
            r = self.check_rows.row("step:" + e["id"], W.title_for(e))
            r.set(e["state"], e["detail"])
            self.add_fixes(r, e.get("fixes") or [], self.run_plan)
        if locs:
            self.check_rows.heading("Where things are")
            for loc in locs:
                self.location_row(loc)
        todo = len([e for e in rows if e["group"] == "step" and e["state"] == "TODO"])
        self.say(("Everything needed is ready. Press Install: %d step(s) will be set up." % todo) if not need else
                 "%d row(s) need you before the install can start (amber)." % len(need))

    def location_row(self, loc):
        kind = loc.get("kind")
        r = self.check_rows.row("loc:" + kind, loc.get("title") or kind)
        cands = loc.get("candidates") or []
        if kind == "live_dir":       # the game build: a note, never needed for the setup
            r.set("DONE" if loc.get("path") else "INFO", W.game_build_text(loc))
        elif loc.get("path"):
            r.set("DONE", "%s (%s)" % (loc["path"], loc.get("how") or ""))
        elif cands:
            r.set("BLOCKED", "Several found: choose one.")
        else:
            r.set("BLOCKED", loc.get("problem") or "not found")
        if kind == "simhub_dir" and not W.IS_WIN:
            return      # Linux: sc_start.py always uses ~/linux-simracing-utils (not a choice)
        if len(cands) > 1 or (cands and not loc.get("path")):
            for c in cands[:6]:
                if c["path"] == loc.get("path"):
                    continue
                r.add_button("Use %s" % shorten(c["path"]), lambda _=False, k=kind, p=c["path"]: self.choose(k, p),
                             ", ".join(c.get("sources") or []))
        r.add_button("Browse…", lambda _=False, k=kind: self.pick(k))

    def choose(self, kind, path):
        self.choices[kind] = path
        self.log.write("chosen %s = %s" % (kind, path))
        self.run_plan()

    def pick(self, kind):
        if kind == "rsi_launcher":
            p, _ = QtWidgets.QFileDialog.getOpenFileName(self, "RSI Launcher.exe", "", "RSI Launcher (RSI Launcher.exe);;Programs (*.exe)")
            if p and os.path.basename(p).lower() != "rsi launcher.exe":
                self.info("That is not RSI Launcher.exe.")
                return
        else:
            p = QtWidgets.QFileDialog.getExistingDirectory(self, {"simhub_dir": "SimHub folder (with SimHubWPF.exe)",
                                                                  "live_dir": "Star Citizen LIVE folder",
                                                                  "game_prefix": "Star Citizen Wine prefix"}.get(kind, kind))
            if p and kind == "simhub_dir" and not os.path.isfile(os.path.join(p, "SimHubWPF.exe")):
                self.info("SimHubWPF.exe is not in that folder. Choose the folder SimHub is installed in.")
                return
            if p and kind == "live_dir" and not os.path.isfile(os.path.join(p, "Bin64", "StarCitizen.exe")):
                self.info("That folder has no Bin64\\StarCitizen.exe. Choose the LIVE folder.")
                return
            if p and kind == "game_prefix" and not os.path.isdir(os.path.join(p, "drive_c")):
                self.info("That folder is not a Wine prefix (no drive_c inside). Choose the LUG-Helper prefix folder.")
                return
        if p:
            self.choose(kind, p)

    # ------------------------------------------------------------------ fixes
    def add_fixes(self, row, fixes, after):
        for fx in fixes:
            label = fx.get("label") or fx.get("action", "Fix")
            row.add_button(label, lambda _=False, f=fx: self.do_fix(f, after), W.fix_explain(fx))

    def do_fix(self, fx, after):
        a = fx.get("action")
        self.log.write("fix: %s" % json.dumps(fx))
        if a == "pick":
            self.pick(fx.get("kind"))
            return
        if a == "url":
            W.open_url(fx["url"])
            self.say("Opened %s. Install it, then press Check again." % fx["url"])
            return
        if a == "doc":
            p = os.path.join(self.program["root"], *fx.get("doc", "").split("/"))
            if not W.open_path(p):
                self.info("Open %s (section %s)." % (p, fx.get("section", "")))
            self.say("Opened %s — see the section \"%s\"." % (fx.get("doc"), fx.get("section", "")))
            return
        if a == "elevate":
            if self.ask("Restart the setup as administrator? Windows will ask for permission."):
                self.elevate()
            return
        if a == "guide":
            cmd = W.terminal_command(W.guide_argv(self.python, self.program["root"], fx.get("topic")))
            if not cmd:
                self.info("No terminal program found. Run in a terminal:\n\n%s" % " ".join(
                    W.guide_argv(self.python, self.program["root"], fx.get("topic"))))
                return
            W.start_detached(cmd, cwd=self.program["root"])
            self.say("The guided install runs in its own window. When it is finished, press Check again.")
            return
        if a == "close":
            name = "SimHub" if fx.get("program") == "simhub" else fx.get("program")
            if not self.ask("Close %s now? Unsaved changes in %s are lost." % (name, name)):
                return
            cmd = W.close_command(fx.get("program"))
            self.work("Closing %s" % name, lambda: (self.run_engine(cmd), time.sleep(2)), lambda _r: after())
            return
        if a == "winget" and W.winget_missing():
            url = W.WINGET_URLS.get(fx.get("id"))
            self.info("winget (Windows' package manager) is not installed on this PC. %s" % (
                "The download page opens instead: install it, then press Check again." if url else
                "Install %s by hand, then press Check again." % fx.get("id")))
            if url:
                W.open_url(url)
            return
        cmd = W.fix_command(fx, self.python)
        if not cmd:
            self.info("This needs you: %s" % W.fix_explain(fx))
            return
        if not self.ask("%s\n\n%s\n\nCommand: %s" % (fx.get("label") or "Fix", W.fix_explain(fx), " ".join(W.quote(x) for x in cmd))):
            return

        def done(res):
            if isinstance(res, Exception):
                self.info("That did not work: %s" % res)
            else:
                code, lines, _ev = res
                if code:
                    self.info("That did not work (exit %s). Last lines:\n\n%s" % (code, "\n".join(lines[-12:])))
            after()
        self.work(fx.get("label") or "Fixing", lambda: self.run_engine(cmd), done)

    # ------------------------------------------------------------------ page: install
    def build_install(self, lay):
        self.install_intro = QtWidgets.QLabel("Installing. Each step turns <b>green</b> when it is done. "
                                              "<b>Amber</b> needs you (use its button, then <b>Run the install again</b>); "
                                              "<b>red</b> means something broke: press its <b>Report a problem</b> button.")
        self.install_intro.setWordWrap(True)
        lay.addWidget(self.install_intro)
        top = QtWidgets.QHBoxLayout()
        top.addStretch(1)
        self.install_again = QtWidgets.QPushButton("Run the install again")
        self.install_again.clicked.connect(self.run_apply)
        top.addWidget(self.install_again)
        lay.addLayout(top)
        self.install_rows = RowList()
        lay.addWidget(self.install_rows, 1)
        self.installed_once = False

    def enter_install(self):
        if not self.installed_once:
            self.run_apply()

    def can_leave_install(self):
        return self.installed_once and not self.failed_summary

    def run_apply(self):
        holder = W.pipeline_holder()
        if holder:
            self.install_rows.clear()
            r = self.install_rows.row("refused", "Motion Bridge Control is open")
            r.set("BLOCKED", W.pipeline_holder_text(holder))
            r.add_button("Run the install again", self.run_apply)
            self.installed_once = True
            self.failed_summary = [("Motion Bridge Control", "open")]
            self.update_nav()
            return
        argv = W.installer_argv(self.python, self.program["root"], "apply", self.choices)
        self.install_rows.clear()
        self.failed_summary = []
        W.save_config({"setup_channel": self.channel})

        def on_event(e):
            if e.get("ev") == "apply":
                r = self.install_rows.row("step:" + e["id"], W.title_for(e))
                r.set(W.apply_state(e["result"]), e.get("detail", ""), output=e.get("output"))
                r.clear_fixes()
                if e["result"] == "failed":
                    self.add_fixes(r, e.get("fixes") or [], self.run_apply)
            elif e.get("ev") == "refused" and e.get("why") == "control":
                self.install_rows.row("refused", "Motion Bridge Control is open").set(
                    "BLOCKED", (e.get("detail") or "Close it first.") + " Then press Run the install again.")
            elif e.get("ev") == "refused":
                self.install_rows.row("refused", "Star Citizen is running").set("BLOCKED", "Quit the game, then press Run the install again.")
        self.work("Installing", lambda: self.run_engine(argv, on_event), self.apply_done)

    def apply_done(self, res):
        self.installed_once = True
        if isinstance(res, Exception):
            self.install_rows.row("err", "The install did not run").set("FAIL", str(res))
            return
        code, lines, events = res
        self.apply_events = events
        self.install_rows.clear()
        applied = {e["id"]: e for e in events if e.get("ev") == "apply" and e.get("result") != "running"}
        final = [e for e in events if e.get("ev") == "row" and e.get("group") == "step"]  # plan printed at the end
        open_rows, failed = [], 0
        rank = {"FAIL": 0, "BLOCKED": 1}          # broken first, then needs-you, then the rest in step order
        final.sort(key=lambda e: rank.get(W.install_row_state(e, applied.get(e["id"]))[0], 2))
        for e in final:
            ap = applied.get(e["id"])
            state, detail, out, fixes = W.install_row_state(e, ap)
            r = self.install_rows.row("step:" + e["id"], W.title_for(e))
            r.set(state, detail, output=out)
            r.clear_fixes()
            if state in ("BLOCKED", "FAIL"):
                self.add_fixes(r, fixes, self.run_apply)
                open_rows.append((W.title_for(e), detail))
                failed += state == "FAIL"
        deps_open = [e for e in events if e.get("ev") == "row" and e.get("group") == "dep" and e["state"] != "DONE"]
        for e in deps_open:     # something changed since Checks (e.g. a program was uninstalled)
            r = self.install_rows.row("dep:" + e["id"], W.title_for(e), top=True)
            r.set(e["state"], e["detail"])
            self.add_fixes(r, e.get("fixes") or [], self.run_apply)
            open_rows.append((W.title_for(e), e["detail"]))
        if not final:
            self.install_rows.row("err", "The install gave no result").set("FAIL", "exit %s" % code, output=lines[-20:])
            open_rows.append(("Install", "no result (exit %s)" % code))
            failed += 1
        self.failed_summary = open_rows
        if failed:
            r = self.install_rows.row("summary", "%d step(s) failed" % failed, top=True)
            r.set("FAIL", "Something did not work as it should. Press Report a problem: it collects every log. "
                  "You can also try Run the install again.")
            self.say("Install finished: %d step(s) failed." % failed)
        elif open_rows:
            r = self.install_rows.row("summary", "%d step(s) need you" % len(open_rows), top=True)
            r.set("BLOCKED", "Use the buttons next to the amber rows, then press Run the install again.")
            self.say("Install finished: %d step(s) need you." % len(open_rows))
        else:
            r = self.install_rows.row("summary", "Everything is installed", top=True)
            r.set("DONE", "Next: the verifier checks the whole setup.")
            self.say("Install finished.")

    # ------------------------------------------------------------------ page: verify
    def build_verify(self, lay):
        top = QtWidgets.QHBoxLayout()
        lab = QtWidgets.QLabel("A read-only check of the whole setup.")
        top.addWidget(lab)
        top.addStretch(1)
        again = QtWidgets.QPushButton("Check again")
        again.clicked.connect(self.run_verify)
        top.addWidget(again)
        lay.addLayout(top)
        self.verify_rows = RowList()
        lay.addWidget(self.verify_rows, 1)

    def enter_verify(self):
        self.run_verify()

    def can_leave_verify(self):
        return getattr(self, "verify_ok", False)

    def run_verify(self):
        argv = W.verifier_argv(self.python, self.program["root"])
        self.verify_ok = False
        self.verify_rows.clear()
        self.work("Verifying", lambda: self.run_engine(argv), self.verify_done)

    def verify_done(self, res):
        self.verify_rows.clear()
        if isinstance(res, Exception):
            self.verify_rows.row("err", "The verifier did not run").set("FAIL", str(res))
            return
        code, lines, events = res
        self.verify_events = events
        checks = [e for e in events if e.get("ev") == "check"]
        rep = next((e.get("path") for e in events if e.get("ev") == "report"), None)
        self.verify_report = rep
        verdict = next((e.get("verdict") for e in events if e.get("ev") == "verdict"), None)
        if not checks:
            self.verify_rows.row("err", "The verifier gave no answer").set("FAIL", "exit %s" % code, output=lines[-20:])
            return
        # PASS green; WARN = a note that does not stop anything (grey); FAIL red (+ Report a problem)
        # A connector that does not work with the bridge is amber (needs you, with buttons), not red:
        # the user can fix it here (Get connector from D-BOX…), and before there was no way forward.
        order = {"FAIL": 0, "PASS": 1, "WARN": 2}
        conn = [c for c in checks if W.is_connector_fail(c)]
        fails = [c for c in checks if c["status"] == "FAIL" and not W.is_connector_fail(c)]
        notes = [c for c in checks if c["status"] == "WARN"]
        r = self.verify_rows.row("verdict", "Problems found" if fails else
                                 "One thing needs you" if conn else "Everything checks out")
        r.set("FAIL" if fails else "BLOCKED" if conn else "DONE",
              "%d checks%s." % (len(checks), ", %d note(s)" % len(notes) if notes else "")
              + (" Report: %s" % W.redact(rep) if rep else ""))
        for i, e in enumerate(sorted(checks, key=lambda c: -1 if W.is_connector_fail(c) else order.get(c["status"], 3))):
            rr = self.verify_rows.row("c%d" % i, "%s — %s" % (e.get("area", ""), e.get("check", "")))
            if W.is_connector_fail(e):
                rr.set("BLOCKED", e.get("detail", "") + "\nThe game's D-BOX connector on this PC does not work with "
                       "the bridge. Press Get connector from D-BOX… (game closed), then the page checks again.")
                self.add_fixes(rr, W.connector_fixes(self.python, self.program["root"]), self.run_verify)
                continue
            st = {"WARN": "NOTE"}.get(e["status"], e["status"])
            rr.set(st, e.get("detail", "") + (("\n" + e["fix"]) if e.get("fix") and e["status"] in ("FAIL", "WARN") else ""))
        self.verify_ok = not fails and not conn and verdict is not None
        self.say("The verifier found %d problem(s): press Report a problem." % len(fails) if fails else
                 "The game's D-BOX connector needs replacing: press Get connector from D-BOX…" if conn else
                 "The setup is complete." + (" Grey rows are notes." if notes else ""))

    # ------------------------------------------------------------------ page: connection test
    def build_connect(self, lay):
        t = QtWidgets.QLabel(
            "<b>Without the game:</b> press <b>Open Motion Bridge Control</b>, start motion there, then press "
            "<b>Test the connection without the game</b>.<br>"
            "<b>With the game</b> (optional): <b>1.</b> start motion in Motion Bridge Control (or the Start menu "
            "entry \"Start StarCitizen - Motion Enabled\"), <b>2.</b> start Star Citizen, <b>3.</b> sit in a pilot "
            "seat. The list below turns green by itself. Nothing here moves your rig.")
        t.setWordWrap(True)
        t.setTextFormat(QtCore.Qt.RichText)
        lay.addWidget(t)
        b = QtWidgets.QHBoxLayout()
        self.cw_btn = QtWidgets.QPushButton("Open Motion Bridge Control")
        self.cw_btn.clicked.connect(self.open_control_window)
        b.addWidget(self.cw_btn)
        self.fake_btn = QtWidgets.QPushButton("Test the connection without the game")
        self.fake_btn.setToolTip("Connects to the running motion bridge the way the game does (certificate, "
                                 "handshake, telemetry). It never reports a pilot seat, so nothing moves.")
        self.fake_btn.clicked.connect(self.fake_game_test)
        b.addWidget(self.fake_btn)
        b.addStretch(1)
        lay.addLayout(b)
        self.live_rows = RowList()
        lay.addWidget(self.live_rows, 1)
        self.fake_rows = {}
        for key, title in (("capture", "Capture server running and listening on port 61666"),
                           ("bridge", "Motion bridge running"),
                           ("simhub", "SimHub running"),
                           ("game", "Star Citizen running"),
                           ("connected", "Game connected to the capture server"),
                           ("frames", "Motion frames arriving"),
                           ("dbox", "D-BOX programs")):
            self.live_rows.row(key, title).set("off", "waiting …")
        self.live_running = False

    def fake_game_test(self):
        """tools/sc_fake_game.py (safe mode) against the running bridge: one row per stage."""
        argv = W.fake_game_argv(self.python, self.program["root"], "--seconds", "5")
        if not argv:
            self.info("This program folder has no connection test yet (it comes with 0.3.0).")
            return
        r = self.live_rows.row("fake", "Connection test without the game", top=True)
        r.set("RUNNING", "connecting like the game does …")
        self.fake_result = None

        def done(res):
            if isinstance(res, Exception):
                r.set("FAIL", str(res))
                return
            code, lines, events = res
            st = [e for e in events if e.get("ev") == "game_stage"]
            self.fake_result = {"code": code, "stages": st}
            bad = next((e for e in st if e["status"] == "FAIL"), None)
            if code == 0:
                r.set("DONE", "Every stage passed: certificate, handshake and telemetry reach the bridge. If the game "
                      "still does not connect, the game side is the problem (D-BOX software, or start order).")
            elif bad:
                r.set("FAIL", "Stage \"%s\" failed: %s. %s" % (bad["stage"], bad["detail"], bad.get("why", "")))
            else:
                r.set("FAIL", "The test did not finish (exit %s)." % code, output=lines[-12:])
        self.work("Testing the connection without the game", lambda: self.run_engine(argv), done)

    def enter_connect(self):
        self.live_timer.start(LIVE_INTERVAL_MS)
        self.live_poll()

    def open_control_window(self):
        argv = W.control_window_argv(self.python, self.program["root"])
        ok = W.start_detached(argv, cwd=self.program["root"])
        self.say("Motion Bridge Control started." if ok else "Could not start Motion Bridge Control.")

    def live_poll(self):
        if self.live_running or not (self.python and self.program):
            return
        self.live_running = True
        argv = W.runner_argv(self.python, self.program["root"], "live")

        def job():
            return W.run_capture(argv, timeout=60)

        def done(res):
            self.live_running = False
            if isinstance(res, Exception) or not res:
                return
            e = next((x for x in res[2] if x.get("ev") == "live"), None)
            if e:
                self.show_live(e)
        threading.Thread(target=lambda: (lambda r: self.later(lambda: done(r)))(job()), daemon=True).start()

    def show_live(self, e):
        self.last_live = e
        rows = self.live_rows.rows
        cap = e.get("capture") or []
        rows["capture"].set("DONE" if cap and e.get("listening") else ("WARN" if cap else "off"),
                            "listening" if e.get("listening") else ("running but not listening yet" if cap else
                                                                    "not running: start motion in Motion Bridge Control first"))
        rows["bridge"].set("DONE" if e.get("bridge") else "off", "running" if e.get("bridge") else "not running")
        rows["simhub"].set("DONE" if e.get("simhub") else "off", "running" if e.get("simhub") else "not running")
        game = bool(e.get("game"))
        rows["game"].set("DONE" if game else "off", "running" if game else "not running")
        if e.get("connected"):
            rows["connected"].set("DONE", "%d connection(s) on port %s" % (e.get("connections", 0), e.get("port")))
        elif game and cap:
            rows["connected"].set("FAIL", "The game runs but has not connected. Usual causes: the game was started "
                                  "before the motion bridge (restart the game), D-BOX software replaced the connector "
                                  "or its certificate (see the D-BOX row), or the capture server was restarted after "
                                  "the game connected. Press Report a problem to send the evidence.")
        else:
            rows["connected"].set("off", "waits for the game and the capture server")
        rx = e.get("rx")
        if rx and rx.get("rx", 0) > 0 and rx.get("age", 999) < 30:
            rows["frames"].set("DONE", "%d frames (%s)" % (rx["rx"], rx.get("file")))
        elif e.get("connected"):
            rows["frames"].set("WARN", "connected, no frames yet: sit in a pilot seat")
        else:
            rows["frames"].set("off", "waits for the connection")
        state, text = W.dbox_row(e)
        rows["dbox"].set(state, text)

    # ------------------------------------------------------------------ page: done
    def build_done(self, lay):
        self.done_text = QtWidgets.QLabel()
        self.done_text.setWordWrap(True)
        self.done_text.setTextFormat(QtCore.Qt.RichText)
        lay.addWidget(self.done_text)
        b = QtWidgets.QHBoxLayout()
        cw = QtWidgets.QPushButton("Open Motion Bridge Control")
        cw.clicked.connect(self.open_control_window)
        b.addWidget(cw)
        b.addStretch(1)
        lay.addLayout(b)
        lay.addStretch(1)

    def enter_done(self):
        self.live_timer.stop()
        open_steps = self.failed_summary
        ver = next((e.get("verdict") for e in self.verify_events if e.get("ev") == "verdict"), None)
        start = ("Start menu: <b>Motion Bridge Control</b> (or <b>Start StarCitizen - Motion Enabled</b>)" if W.IS_WIN else
                 "app menu: <b>Motion Bridge Control</b> (or <b>Start StarCitizen - Motion Enabled</b>)")
        if not open_steps and ver in ("PASS", "WARN"):
            text = ("<b>The motion bridge is set up.</b><br><br>From now on start the game from the %s. "
                    "Run this setup again any time: it updates the bridge and repairs what is missing.<br><br>"
                    "In SimHub, select the game <b>Star Citizen</b> once." % start)
        else:
            items = "".join("<li>%s</li>" % W.redact(t) for t, _ in open_steps)
            text = ("<b>Not finished.</b> %s%s<br>Go back and use the buttons next to the problems, or press "
                    "<b>Report a problem</b>: it collects everything a helper needs." % (
                        ("Open steps:<ul>%s</ul>" % items) if items else "",
                        "" if ver in ("PASS", "WARN") else "The verifier did not pass."))
        self.done_text.setText(text)

    # ------------------------------------------------------------------ report
    def summary_text(self):
        L = ["SC Motion setup %s, %s" % (W.SETUP_VERSION, W.PLATFORM),
             "time: %s" % time.strftime("%Y-%m-%d %H:%M:%S"),
             "python: %s %s" % (" ".join(self.python or ["(none)"]), ".".join(map(str, self.pyver or ()))),
             "program: %s" % (json.dumps(self.program) if self.program else "(none)"),
             "channel: %s" % self.channel, "choices: %s" % json.dumps(self.choices),
             "admin: %s" % W.is_admin(), ""]
        L.append("== checks")
        for e in self.plan_events:
            if e.get("ev") in ("row", "location"):
                L.append("  " + json.dumps(e))
        L.append("== install")
        for e in self.apply_events:
            if e.get("ev") in ("apply", "row", "refused"):
                L.append("  " + json.dumps(e))
        L.append("== verify")
        for e in self.verify_events:
            if e.get("ev") in ("check", "verdict"):
                L.append("  " + json.dumps(e))
        L.append("== connection test (last)")
        L.append("  " + json.dumps(self.last_live))
        L.append("== connection test without the game")
        L.append("  " + json.dumps(getattr(self, "fake_result", None)))
        L.append("== not done")
        for t, d in self.failed_summary:
            L.append("  %s: %s" % (t, d))
        return "\n".join(L) + "\n"

    def report(self):
        if not self.ask("Report a problem\n\nThis collects every log of the motion bridge and of this setup into one zip "
                        "file, opens a new GitHub issue with the details filled in, and shows the zip so you can drag "
                        "it onto the issue.\n\nThe files can contain your Star Citizen handle and your PC's name; your "
                        "home folder is written as ~. Certificates and keys are never included. GitHub issues are "
                        "public. Continue?", yes="Collect"):
            return
        folder = os.path.join(W.state_dir(), "reports")

        def job():
            extra = []
            if self.python and self.program:
                code, _l, ev = W.run_capture(W.runner_argv(self.python, self.program["root"], "collect",
                                                           "--out", os.path.join(folder, "collect")), timeout=300, log=self.log)
                c = next((x for x in ev if x.get("ev") == "collected"), {})
                if c.get("zip"):
                    extra.append(c["zip"])
            items = [("setup/" + os.path.basename(self.log.path), self.log.path)]
            ed = W.errlog_dir()
            if os.path.isdir(ed):
                for n in sorted(os.listdir(ed))[-20:]:
                    items.append(("errors/" + n, os.path.join(ed, n)))
            if self.verify_report:
                items.append(("verify/" + os.path.basename(self.verify_report), self.verify_report))
            return W.build_report(folder, items, self.summary_text(), extra)

        def done(res):
            if isinstance(res, Exception):
                self.info("The report could not be built: %s" % res)
                return
            zpath, names = res
            self.collected_zip = zpath
            self.show_report(zpath, names)
        self.work("Collecting logs", job, done)

    def issue_fields(self):
        ver = (self.program or {}).get("version") or "unknown"
        first = self.failed_summary[0] if self.failed_summary else None
        verdict = next((e.get("verdict") for e in self.verify_events if e.get("ev") == "verdict"), "not run")
        what = ["Setup program %s on %s." % (W.SETUP_VERSION, W.PLATFORM),
                "Verifier: %s." % verdict]
        for t, d in self.failed_summary[:6]:
            what.append("- NOT DONE: %s: %s" % (t, W.redact(d)[:300]))
        fails = [e for e in self.verify_events if e.get("ev") == "check" and e.get("status") == "FAIL"]
        for e in fails[:6]:
            what.append("- verify FAIL: %s %s: %s" % (e.get("area"), e.get("check"), W.redact(e.get("detail", ""))[:200]))
        title = "Setup: %s" % (("%s not done" % first[0]) if first else ("verifier %s" % verdict))
        return title, {"version": ver, "os": "Windows" if W.IS_WIN else "Linux",
                       "install": {"git": "git clone", "release": "downloaded (setup program / zip)"}.get(
                           (self.program or {}).get("kind"), "not installed"),
                       "what_happened": "\n".join(what)}

    def show_report(self, zpath, names):
        d = QtWidgets.QDialog(self)
        d.setWindowTitle("Report a problem")
        lay = QtWidgets.QVBoxLayout(d)
        lab = QtWidgets.QLabel("The report is ready:<br><b>%s</b><br><br>It contains:" % W.redact(zpath))
        lab.setTextFormat(QtCore.Qt.RichText)
        lab.setWordWrap(True)
        lay.addWidget(lab)
        lst = QtWidgets.QPlainTextEdit("\n".join(names))
        lst.setReadOnly(True)
        lay.addWidget(lst, 1)
        steps = QtWidgets.QLabel("<b>1.</b> Open the GitHub issue (sign in to GitHub if asked). <b>2.</b> Drag the zip "
                                 "from the folder that opens onto the issue's text box. <b>3.</b> Press "
                                 "\"Submit new issue\". Please don't send screenshots of logs: the zip has them all.")
        steps.setWordWrap(True)
        steps.setTextFormat(QtCore.Qt.RichText)
        lay.addWidget(steps)
        row = QtWidgets.QHBoxLayout()
        gh = QtWidgets.QPushButton("Open the GitHub issue + show the zip")
        title, fields = self.issue_fields()
        url = W.issue_url(title, fields)

        def go():
            W.open_url(url)
            W.reveal(zpath)
            self.log.write("issue opened: %s" % url[:300])
        gh.clicked.connect(go)
        row.addWidget(gh)
        show = QtWidgets.QPushButton("Only show the zip")
        show.clicked.connect(lambda: W.reveal(zpath))
        row.addWidget(show)
        copy = QtWidgets.QPushButton("Copy the issue link")
        copy.clicked.connect(lambda: QtWidgets.QApplication.clipboard().setText(url))
        row.addWidget(copy)
        row.addStretch(1)
        close = QtWidgets.QPushButton("Close")
        close.clicked.connect(d.accept)
        row.addWidget(close)
        lay.addLayout(row)
        d.resize(640, 420)
        self.report_dialog = d
        if os.environ.get("SC_SETUP_AUTO_ANSWER"):
            d.show()
        else:
            d.exec()

    def closeEvent(self, ev):
        if self.busy and not self.ask("Something is still running. Close anyway?", yes="Close"):
            ev.ignore()
            return
        self.live_timer.stop()
        self.closed = True
        self.log.write("closed")
        ev.accept()


def shorten(p, n=48):
    p = W.redact(p)
    return p if len(p) <= n else "…" + p[-(n - 1):]


def run(argv):
    app = QtWidgets.QApplication(sys.argv[:1])
    app.setApplicationName("sc-motion-setup")
    w = Setup(argv)
    w.show()
    return app.exec()
