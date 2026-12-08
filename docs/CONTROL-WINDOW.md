# Motion Bridge Control (`gui/`)

Called "control window" before 0.3.0; the file name stays CONTROL-WINDOW.md so old links keep working.

A window that does what the terminal launcher (`scripts/sc_start.py`) does, with buttons instead
of prompts, and shows the state of every part. The terminal launcher stays as it is; both use the
same code (`gui/scm_control.py` imports `sc_start.py` and calls its functions step by step).

```
python3 ~/SC-Motion-Haptic-Bridge/gui/sc_control.py           # the window
python3 ~/SC-Motion-Haptic-Bridge/gui/sc_control.py --check   # no window: print the status of every part
```

Needs PySide6 (`sudo pacman -S --needed pyside6`). Settings (menu **Settings**):
`~/.config/sc-motion/control.json`: check for updates when it opens, start the bridge when it
opens, start SimHub after the bridge self-test. Nothing is spoken: every message is in the window.

## Windows

Start menu: **Motion Bridge Control** (installer step 13, or created by the terminal
launcher after an update brings `gui\`). By hand: `py -3 <repository folder>\gui\sc_control.py`,
or `py -3 %USERPROFILE%\sc-motion\sc_start_win.py gui`.

- The window runs from the **repository folder** the installer saved (the one updates keep
  current) and drives the installed launcher `%USERPROFILE%\sc-motion\sc_start_win.py`: same
  steps and checks as the Start menu's terminal launcher. Install with `Install-SCMotion.ps1 -Apply`
  first; without that installed launcher the window says so and closes.
- SimHub and the RSI Launcher are started directly (no Wine). There is no Wine clean-up card and
  no "orphan SimHub" state; "Show RSI Launcher" brings an open launcher to the front.
- Needs PySide6. Installer step 13 installs it for your user with pip; if it is missing when the
  window starts, the window offers to install it (a console shows pip's progress).
- Updates from the window replace the changed files in the repository folder, copy the runtime
  files into `%USERPROFILE%\sc-motion` again and update SimHub's game definition / plugin, like the
  terminal launcher's update. The window restarts itself afterwards.
- Settings: `%APPDATA%\sc-motion\control.json`. Logs: `%USERPROFILE%\lm_capture\launch\` and the
  error log in `%LOCALAPPDATA%\sc-motion\logs`.

## Cards

| Card | Shows | Buttons |
|---|---|---|
| Updates | each installed app: current version, update available, problems | Check now; Show updates |
| Motion bridge | pipeline state, **heartbeat** (the light flashes with each status line of the bridge: green telemetry flowing, blue running without game data, red not responding), **certificates** (installed correctly / WARN / FAIL, TLS self-test), the start-up steps; **Start with the bridge** check boxes: SimHub (when SimHub is installed), YawVR GameLink (when the GameLink plugin is added; off by default), RSI Launcher — the same settings as the Settings menu | Start / Restart motion; Stop motion; Repair; Continue anyway (after a failed certificate check) |
| SimHub | running, more than one, or **orphan** (listed, but its Wine server is gone: no window, does nothing) | Start SimHub; End orphan and restart (after a rig check) |
| Motion output | the routing (0.3.1): SimHub motion + shakers / shakers only / off, GameLink motion + vibration / vibration only / off. With SimHub only: **Install YawVR GameLink** (early alpha, below). With YawVR: GameLink profiles single (default) or multiple (opt-in) | quick buttons SimHub, GameLink, Off (motion to one program at a time); two drop-downs + **Apply**; **Use multiple profiles…** (warning + typed YES), **Back to a single profile**, **YawVR test report…**, **Update YawVR GameLink plugin** (plugin older than 0.4) (docs/YAWVR.md) |
| Motion profiles | **which motion path the profiles are for** (SimHub, or YawVR GameLink when YawVR is the active output; nothing while the output is off) | SimHub: **Create SimHub profiles…**, **Check SimHub profiles**; YawVR: **Create GameLink profile…**, **Check a GameLink profile…**; Open folder (below) |
| RSI Launcher / Star Citizen | launcher / game running; what is still missing before a launch | Start RSI Launcher; Restart RSI Launcher… (when one is already open, perhaps without a window) |
| Wine clean-up | the last clean-up; the option to clean up when the window closes | Clean up Wine… (lists what is left in the game prefix — RSI Launcher, Gamescope, Wine helpers — and in SimHub's prefix; untick what stays; SimHub only after the rig check) |
| MFD add-on | installed: running / stopped; which surfaces start (tick boxes). Not installed: shown when it can be installed (catalog entry or a clone at `mfd_source`) | Restart MFD (surfaces restart in place, or the MFD starts again if it stopped; motion, SimHub and the bridge are not touched), MFD configurator, **Install MFD** / **UPDATE MFD** (below) |
| Logs | the newest log; a mark when a new error log was saved | Open latest log (your text editor); Log viewer; **Collect logs** (below) |

### Install YawVR GameLink (0.3.1, early alpha)
Shown on the Motion output card when only SimHub is installed. It opens a dialog with:
- the **EARLY ALPHA** warning (nobody has ridden it on a YawVR seat yet; Emulator or empty seat first, E-stop),
- the **outstanding issues** (built into the release, the same list as docs/YAWVR.md → Known issues) and a link to
  that page,
- what Install does (plugin 0.4.0-alpha built with dotnet against GameLink's own YawGLAPI.dll and copied into its
  Gameplugins folder, the YawVR tap file, YawVR recorded next to SimHub),
- a tick box **I have read the warning and the outstanding issues…**; **Install** stays disabled until it is ticked.

Install runs as a task (GameLink must be closed; a failure goes to the error log with the reason). SimHub keeps
motion: nothing moves on the YawVR side until you change the routing. Then **Restart motion** once. With plugin 0.3.x
already installed the button reads **Update YawVR GameLink plugin**.

### Routing (0.3.1, early alpha)
Two drop-downs, one per program, and **Apply**; quick buttons **SimHub**, **GameLink**, **Off**. Motion goes to one
program at a time: choosing Motion for one moves the other to shakers only / vibration only. Haptics can be on for
both. While Star Citizen runs the card asks first when a program's motion turns on. Details: docs/YAWVR.md → Routing.

### Start with the bridge
SimHub and YawVR GameLink start after the bridge self-test (each only when installed, and never a second copy);
GameLink through Steam (`steam://rungameid/3376270`; a non-Steam GameLink folder: its .exe on Windows, by hand on
Linux). The RSI Launcher starts once the start-up has finished (once per window). GameLink is off by default.

### Motion profiles (per class, from your own profile)

YawVR GameLink: a per-class profile moves the seat only after the opt-in **Use multiple profiles…** on the Motion output
card (plugin 0.3.0; single profile by default, docs/YAWVR.md).
Classes: Small / Medium / Large ships (size 1–2 / 3–4 / 5 and up), Gravlev, Ground, On Foot (also power suits);
a vehicle that cannot be placed counts as Medium. The same classes for SimHub and for the YawVR plugin.
- **SimHub** (also for a YawVR seat driven by SimHub): export your Star Citizen motion profile from SimHub
  (Motion → Profiles → Export) and pick it. The card writes one profile per class to `~/sc-motion-profiles/simhub/`
  (in SimHub's Import dialog under Wine: `Z:\home\<you>\sc-motion-profiles\simhub\`),
  each an **exact copy of yours** with its own vehicle list; every known vehicle is in exactly one. Import them in
  SimHub (it asks to overwrite profiles of the same name), set profile switching to Automatic, then tune each class
  by hand for your platform.
- **YawVR GameLink** (only while YawVR is the active output; the Motion output card points here after the switch):
  export your GameLink profile for *Star Citizen (SC Motion Bridge)* and pick it. The card writes one GameLink
  profile to `~/sc-motion-profiles/gamelink/` with **your motion rows copied for every class** onto that class's
  inputs (`Small_PitchRate`, …; plugin 0.2.1 or newer), the Ground copies off until ground data is confirmed.
  Plugin 0.2.2: ships you gave their own SimHub profile (your class overrides) also get rows on an own-ship slot
  (Ship1–Ship3, up to three); the card's report gives the `Class overrides` text to paste into the plugin settings.
  Import it in GameLink, make it active, tune each class's rows by hand.
- **One motion path at a time.** SimHub's choice when a vehicle is in two profiles is not documented, so
  *Check SimHub profiles* reads SimHub's profile store `PluginsData/Common/MotionPlugin.GeneralSettingsV2.json` in
  SimHub's folder (every motion profile is in that one file; the copies in `_Backups/` are ignored; nothing is
  changed) and lists every vehicle in more than one
  profile and every vehicle in none (SimHub then keeps the last profile). *Check a GameLink profile* warns when
  motion rows on the plain inputs and on class inputs are both on (both would move the seat). SimHub and YawVR
  are never active together (Motion output card).
- Nothing is written into SimHub's or GameLink's folders.

### Collect logs (for a bug report)
**Collect logs** on the Logs card copies every log into a collection folder (Linux: the bridge folder's
`logs/`, e.g. `~/SC-Motion-Haptic-Bridge/logs/`; Windows: `%LOCALAPPDATA%\sc-motion\collected-logs`, outside the program
folder so the zips survive an uninstall), as
`sc-motion-logs_<date>_<time>/` and a `.zip` of it next to it, then opens the folder: attach the zip.
It holds the launch logs (bridge, capture server, add-ons, SimHub on Linux; rotated copies), the error
logs (newest 20), the newest 5 verifier reports, SimHub's `SimHub.txt`, the game's
`LiveMotionConnector.log` and `Game.log` for each game channel (LIVE, PTU, ...), `sc-launch.log`
(Linux), the window's messages (`window.txt`) and `summary.txt` (version, what every card showed, the
start-up steps, where each file came from). Logs over 10 MB are copied from their end; certificates and
keys are never collected. Motion is not touched, and it works while another action runs. The newest 10
collections are kept. `logs/` is ignored by git and by updates. The files can contain your user name
(paths), your Star Citizen handle (`Game.log`) and your PC's name: look before you post them publicly.

## One window at a time
The control window and the terminal launcher (`sc_start.py`, `sc_start_win.py`) run the motion
pipeline one at a time: whichever starts first holds `lm_capture/launch/pipeline.lock` until it exits.
Opening the window a second time does not open a second one: it says which window is open and asks
that one to come to the front (on Wayland it may only flash in the taskbar). The terminal launcher
refuses while the window runs, and the window refuses while a terminal launcher runs; neither stops
the other's bridge or capture server. If something else does stop them (`sc_start.py stop`, an older
version), the window says "stopped by another program" with its name and pid instead of reporting a
crash.

## Order and safety (same as the terminal launcher)

1. Update check (asks first; a change to platform movement values needs YES typed, and the
   launcher is then not started by itself: the warning is shown again before you start it).
2. Blockers (recorders, replay tools, old bridges) stop the start; with Star Citizen running and a
   capture server up, the capture server guard asks first (below); the certificate check (a FAIL
   waits for Repair or Continue anyway, nothing is started before that); leftovers stopped.
3. Capture server, TLS self-test, bridge.
4. Bridge self-test with zero motion, **only while SimHub is not running** (nothing reaches the rig).
5. Add-ons; then SimHub (never a second one; an orphan is ended only after you confirm); then YawVR GameLink
   when it is installed and "Start with the bridge: YawVR GameLink" is ticked.
6. The RSI Launcher starts by itself after a good start-up (setting "Start the RSI Launcher after
   the start-up", on by default; once per window). Opening the launcher is always safe for the
   rig: the game sends no motion before you are spawned, so there is no rig check here. The
   Start button works any time the game is not running; missing bridge or SimHub are shown as
   notes. A launcher left open (also one without a window) is restarted: sc-launch.sh closes
   the old one first.
7. After the game the launcher stays open; close it yourself.
8. Closing the window stops the bridge, the capture server and the add-ons; SimHub stays. While Star
   Citizen runs it asks first (default No): the game does not reconnect to a new capture server, so motion
   stays off for the rest of that game session. Close the game first. A start or restart that fails
   while Star Citizen runs stops only the bridge and the add-ons: the capture server stays up for the
   game (use Restart motion → Keep capture server once the problem is fixed).
9. Nothing closes Wine by itself. Wine clean-up happens on the button, or when the window closes if
   that option is on (off by default; settings menu or the card). The game prefix is never cleaned
   while Star Citizen runs; SimHub is closed only after you confirm: the rig checklist (motion
   power OFF, nobody in the rig) or, with "Rig checklist before SimHub is closed" switched off
   (a THANOS rig parks by itself after its standby time), a Yes/No question. Declined = SimHub
   stays. The same choice applies to "End orphan and restart". Order: SimHub asked to close (wine taskkill), the prefix's
   `wineserver -k`, then whatever is left is ended. Shells with that WINEPREFIX are kept. Same code
   as `python3 ~/sc_start.py cleanup [game|simhub|all]`.

**Capture server guard (2026-11-23).** The game's motion connector does not reconnect to a new
capture server: restarting the capture server while Star Citizen runs means no motion and no shaker
effects for the rest of that game session (seen on 21 Nov). So when the game runs and a capture server
is already up, **Start motion** / **Restart motion** stop nothing and ask (bridge card):
**Keep capture server** (recommended: only the bridge and the add-ons start again; the game stays
connected; the TLS self-test is skipped because that server already serves the game) or
**Restart everything…** (asks again; then restart the game too). **Stop motion** while the game runs says
the same before it stops. With the game closed nothing changed. The terminal launcher asks the same in
step 2 (`[k]eep / [r]estart / [q]uit`; without a terminal: keep; `SC_START_CAPTURE_WITH_GAME=keep|restart|quit`).

**Local telemetry (Linux, game card).** The game's own telemetry stream (gRPC `127.0.0.1:2942`), read by
the MFD (0.5.0+) and the LT recorder. The card shows its state: the 4.10.3 switch (`export
GRPC_CLIENT_SERVER_ENABLED=true` as line 2 of LUG-Helper's `sc-launch.sh`), the 5.0 switch
(`server.game.telemetry.enabled=1` in `user.cfg` of each game channel folder) and, while the game runs,
whether port 2942 is open and what Game.log says. The **Local telemetry** tick box (setting
`local_telemetry`: `ask` (default, nothing changed), `on`, `off`): on writes both switches now and checks /
puts them back before every RSI Launcher start (a LUG-Helper update rewrites `sc-launch.sh`); off removes
our lines. Every edit makes a dated backup first (`sc-launch.sh.bak.YYYYmmdd-HHMM`,
`user.cfg.bak.…`) and `sc-launch.sh` is checked with `bash -n` (the original goes back on a failure).
Changes apply at the next game start. Same code as `python3 ~/SC-Motion-Haptic-Bridge/scripts/sc_lt_setup.py
status|on|off|check`; the terminal launcher prints the same checks before it starts the launcher.

Problems go to the error log (`scm_errlog`, program `sc-control`): a child's traceback, a child
that stops, a failed step, a crash of the window.

**Repair** stops the bridge, runs `sc_lmcert.py repair` (your saved connector / certificate copies
back, backups of the current ones first), checks again, and starts the bridge again if it was
running. The game must be closed.

**Get connector from D-BOX…** (0.3.1, shown only when the connector check says FAIL and no working copy
fixed it): downloads D-BOX's own Motion Core 11.6.0 (504 MB, d-box.com), checks it is exactly the file the
bridge was tested with, takes its connector 1.0.0.20036 out with 7-Zip and puts it in place (backup first);
nothing of D-BOX's is installed. Without 7-Zip it asks to install it (Windows: winget) or shows the command
(Linux: `sudo pacman -S --needed 7zip`). On Windows writing the connector folder may need the window to run
as administrator (the log says so).

**Updates**: the motion bridge from its public releases (release folder or public git clone,
the same files, checks and backups as the launcher) or, for any other git checkout, from its own
remote; the THANOS connection tool (Linux, if installed) from its remote; the MFD add-on (if
installed) from a clone of its repository or its newest release. The prompt shows current →
new version and the new CHANGELOG sections. An update is refused when it would mix work (local
changes or commits not on the remote), while the game runs, or with SimHub running when the
game definition or the plugin changes.

**Install MFD / UPDATE MFD** (MFD card, next to MFD configurator): while the MFD add-on is not
installed the button reads **Install MFD**. It asks first, then downloads the newest release of
[SC-MFD-Motion-Addon](https://github.com/DMUSER15/SC-MFD-Motion-Addon) (the repository in
`addons/catalog.json`), checks every file against that release's `release.json` (sha256) and runs the
MFD's own installer, the same as `sc_motion_install.py addon install mfd`. A git clone at the
`mfd_source` setting (default `~/SC-Motion-MFD`, the developer's clone) is installed instead when it
exists; set `"mfd_source": "release"` in the settings file to always use the release. When the update
check finds a newer MFD release the button reads **UPDATE MFD** and opens the update dialog for the MFD
only (the version before stays for `addon rollback mfd`). Otherwise it reads **MFD up to date**. Motion,
SimHub and the bridge are never changed by it. With motion running, the window brings the new MFD up by
itself: after an update on the same port it restarts only the MFD; after an install (or a new port) it
restarts the bridge so it reads the tap files again. The capture server is never restarted (the game does
not reconnect to it). While Star Citizen runs that bridge restart would pause motion for about two seconds,
so it waits: the card shows **Connect MFD** (bold) in place of Restart MFD until you press it, or until the
next Start.

**Remove MFD2… / Remove MFD…** (MFD card, shown while an MFD is installed): uninstalls the MFD add-on
after you confirm. The MFD is stopped, its own remove step runs (it takes away its Start menu entries), its
program files are deleted; its settings folder is kept, so a later **Install MFD** brings your layouts back.
Motion, SimHub and the bridge are not touched. It is refused while an MFD runs that this window did not start
(close it first). Removing MFD2 while the old MFD 0.4 is still installed brings MFD 0.4 back at the next
motion start (remove it too from its card if you do not want it). Same as
`sc_motion_install.py addon remove mfd2` (Windows: `py -3 setup\common\scm_addons.py remove mfd2`).

The install dialog and the update dialog link to the repository and the release page (click to open them
in the browser). **What's new…** (install) and **Show changes…** (update, for every app) show the new
CHANGELOG sections in full. A failed install or update, a refused one, and an update check that could not
check something are added to this run's error log (Logs card), with the add-on installer's and its
hooks' output as the details.

**Taskbar icon (Linux):** a Wayland desktop takes a window's icon from the menu entry named like the
window (`sc-control.desktop`). The window writes `~/.local/share/applications/sc-control.desktop` (menu
entry "Motion Bridge Control", with this copy's logo) the first time it starts when there is
none; it never replaces one. Delete it to have it written again (for example after moving the repository).

## Adding, removing, moving cards

The window is built from a list, so parts can move between the private and the public build
without code changes elsewhere:

- `gui/panels.json`: the public cards, top to bottom (`id`, `module`, `tier: public`).
- A profile (developer mode: `tools/dev/gui_profile.py`) adds its own cards with `PANELS`
  (`tier: dev`, placed after the card named in `after`), may change the launcher (developer tee)
  and may add log sources. Without the profile file the window is the public one.
- A card is one file: `PANEL = {"id", "title"}` and `class Panel(ui_base.Panel)` with `build()`
  and `refresh(snap)` (optional `visible_for(snap)`, `on_close()`); see `gui/ui_base.py`.
- A missing card file is skipped; a card that raises is reported once in the activity log and
  the rest of the window keeps working.
- `"platforms": ["linux"]` (optional) shows a card only on those platforms (the Wine card).

To make a developer card public: move its file into `gui/panels/`, move its entry from the
profile's `PANELS` to `gui/panels.json` with `tier: public`, and make sure it uses nothing from
`tools/dev/`. Windows: `scm_control.load_launcher()` imports the installed `sc_start_win.py`
and calls its `for_control_window()` (its `patch()` plus Windows SimHub detection, the RSI Launcher
as launch target, no Wine, and one shared process list per second, because each Windows process
list costs a PowerShell call).
