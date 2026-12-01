# Changelog

## 0.2.3-alpha.yawvr.3 (testing branch `yawvr-testing`, no release)

> **Not tested on a YawVR simulator yet.** Checked in YawVR GameLink on a clean Windows 11 PC (virtual machine) without a seat: the plugin loads, GameLink lists "Star Citizen (SC Motion Bridge)", and simulated Star Citizen telemetry moves the inputs in GameLink's Input Monitor in the expected directions. The first-run rules of 0.2.3-alpha.yawvr.1 still apply ([docs/YAWVR.md](docs/YAWVR.md)).

### GameLink starts again with the plugin installed (Windows tester)
- With yawvr.2's plugin in `Gameplugins`, YawVR GameLink closed itself right after starting (Windows log: "The input string '0.1.0' was not in a correct format", in GameLink's plugin manager). GameLink reads a plugin's version as a decimal number, so a version with two dots stops it. The plugin now gives GameLink `0.1`, like YawVR's own plugins; our own label is `0.1.1-untested`.
- To update: close GameLink, update this folder, then run the installer's `apply` again with the same `--outputs` (step 14 rebuilds the plugin). If you moved `ScMotionYawVR.dll` out of `Gameplugins` to get GameLink running, you can leave it out: `apply` puts the new one there.
- Reverse an axis if it moves the wrong way on your seat: **Inverse** on that line of the profile in GameLink's Motion & Vibration tab.
- **Known GameLink hiccup:** GameLink may now and then show "Main Dispatcher unhandled exception! log: crashlog.txt" while its window opens. Close it and start GameLink again. On the test PC it happened once in 33 starts with the plugin (0 in 33 without); the error is in GameLink's own plugin loading. If it happens often, please attach GameLink's `crashlog.txt` to an issue.

### Control window
- After another program stops part of the motion pipeline, the window stops its own bridge and add-ons too and says which program stopped them (same as the coming 0.2.3-alpha).

## 0.2.3-alpha.yawvr.2 (testing branch `yawvr-testing`, UNTESTED, no release)

> **Not tested on a YawVR simulator or the YawVR Emulator yet.** The same first-run rules as 0.2.3-alpha.yawvr.1 apply (below; [docs/YAWVR.md](docs/YAWVR.md)).

### YawVR GameLink plugin builds again (Windows tester)
- The installer's step 14 (yawvr-plugin) stopped with "dotnet build failed" on a real PC, so steps 15 (tap) and 16 (motion output) never ran. The plugin used `ConfigValidator.PortRange`, which is in YawVR's source code on GitHub but not in the `YawGLAPI.dll` that comes with Steam GameLink. The plugin now has its own port check. Checked by building against the Steam `YawGLAPI.dll`: 0 errors, 0 warnings.
- If you changed `plugin\yawvr\src\StarCitizenPlugin.cs` by hand to get past this, put it back before updating: `git checkout -- plugin\yawvr\src\StarCitizenPlugin.cs`. Then run the installer's `apply` again (same `--outputs` as before).

### Fixes from the coming 0.2.3-alpha
- One control window at a time; the terminal launcher and the window no longer stop each other's motion; motion kept when a bridge restart fails while the game runs; Linux terminal launcher **[k]eep** no longer stops the bridge after 5 s; the Windows terminal launcher asks keep / restart / quit too; no false "bridge is not answering" at start-up; **Collect logs** on the Logs card. Details in the 0.2.3-alpha section below.
- Control-window update of a git clone: a changed `config/effects.json` no longer blocks the update; your copy is kept. This works from the update after the one that installs it.

## 0.2.3-alpha.yawvr.1 (testing branch `yawvr-testing`, UNTESTED, no release)

> **Not tested on a YawVR simulator or the YawVR Emulator.** Tested on Linux with stand-ins only. **Motion path changed** (the tee decides which output gets motion): first run with nobody in the rig and motion power off, then nobody in the rig with power on, then a person. Read [docs/YAWVR.md](docs/YAWVR.md).

Everything in 0.2.3-alpha (below), plus the YawVR output. This testing version counts as newer than 0.2.3-alpha, so the update check does not offer the 0.2.3-alpha release over it.

### YawVR GameLink output (new, UNTESTED)
- `plugin/yawvr`: a YawVR GameLink plugin. It gets the telemetry from the bridge on add-on tap port UDP 61705, so the bridge needs no new port. It uses the bridge's motion rules (signs, landed gate, seat gate, stale ramp, glitch hold) and the SC Haptics effects (same `effects.json`) for vibration. The default profile has Yaw switched off.
- Installers: new choice **motion outputs** `simhub` (default, as before) / `yawvr` / `both` (`--outputs`, or the `outputs` command). With `yawvr` the installers:
  - find GameLink (Steam app 3376270, or `SC_GAMELINK_DIR`)
  - build and install the plugin
  - write the tap file `taps.d/motion/yawvr.json`
  - skip SimHub, its game definition and SC Haptics when SimHub is not chosen
- Verifiers: a YawVR section (plugin file against the install record, tap file and its location, active output) when YawVR is installed.

### One motion output at a time
- The tee sends motion either to the bridge (SimHub) or to the YawVR tap, never both. The choice lives in `motion_output.json`. Without that file and without YawVR, behaviour is exactly as before.
- Switch while running: `sc_output.py simhub|yawvr|off|toggle`, or the control window's new **Motion output** card (shown only when YawVR is installed). After a switch, neither output gets motion for 1.0 s (hand-over), then the new one fades in. The shakers and the MFD always get telemetry.
- Launchers: show the installed and active outputs. They don't start SimHub when it isn't an output, and they use the repository's game definition when SimHub's copy is missing.
- Launcher self-test (terminal launchers and the control window) tests the **active** output's path: SimHub active → the bridge's packets on UDP 30777, as before; YawVR active → the tee's byte-for-byte copy on the YawVR tap port (only while GameLink's plugin is not listening yet, so the test frames reach no simulator); off → skipped.

### Going back to an older version stays safe
- Motion taps live in `taps.d/motion/`. Versions without the YawVR output (0.2.3-alpha and older) read only `taps.d/*.json` and do not know `"motion"`, so a YawVR tap there would get motion next to SimHub after going back. In the subfolder they never see it.
- The YawVR testing tags (0.2.2-alpha.yawvr.1 / .2) wrote `taps.d/yawvr.json`. It still works, and it is moved to `taps.d/motion/` before every bridge start, by every update and rollback, and by the installer's `apply` (a second copy is renamed, never deleted).

## 0.2.3-alpha

Includes the certificate repair of 0.2.2-alpha.1. The motion values do not change; the bridge (4.3.3 / 4.3.4) only finds the ship name in more cases.

### Capture server guard
- With Star Citizen running and a capture server already up, **Start / Restart motion** no longer stop it: the bridge card asks **Keep capture server** (only the bridge and add-ons start again; the game stays connected) or **Restart everything…**. The game does not reconnect to a new capture server, so a restart there meant no motion until the game was restarted. **Stop motion** and closing the window while the game runs say so before they stop anything (closing defaults to No). An update check that cannot reach GitHub is a note in the window, no longer an error-log entry. The terminal launcher asks the same (`[k]eep / [r]estart / [q]uit`; no terminal: keep; `SC_START_CAPTURE_WITH_GAME`).

### One control window at a time; motion kept on failures
- Opening the control window a second time used to stop the first window's bridge and capture server as "leftovers"; the first window then reported "The bridge stopped during play" and the game lost its motion connection (found by a Windows tester). Now the window and the terminal launcher run the pipeline one at a time (`lm_capture/launch/pipeline.lock`): a second window does not open and brings the open one to the front, and the terminal launcher refuses while the window runs (and the other way round). If something else stops the window's bridge (`sc_start.py stop`), the window says which program stopped it instead of reporting a crash.
- A bridge start or restart that fails while Star Citizen runs now stops only the bridge and the add-ons; the capture server the game is connected to keeps running.
- Terminal launcher (Linux): after **[k]eep** the capture server, the launcher stopped the bridge about 5 s later with an error (the kept server was not watched correctly). Fixed.
- Terminal launcher (Windows): now asks the same keep / restart / quit question when Star Citizen is running and a capture server is up (it always restarted it).
- No more "note: the bridge is not answering (not running)" right after the start: the window gives a bridge that has just started a few seconds to answer before the RSI Launcher note.

### Collect logs
- **Collect logs** on the Logs card copies every log (bridge, capture server, add-ons, SimHub, error logs, verifier reports, the game's `LiveMotionConnector.log` and `Game.log`) and a status summary into `logs/` in the bridge folder, as a folder and a `.zip` to attach to a bug report, and opens the folder. Certificates and keys are never collected; the files can contain your user name and game handle.

### Bridge 4.3.3 / 4.3.4: the ship name when no enter-vehicle event came
- Spawning straight into a seat (Arena Commander) or starting the bridge after sitting down sends no enter-vehicle event, so the bridge sent `SC_UnknownVehicle` (SimHub picked its default profile) until you left the seat and sat down again. The bridge now takes the ship id from the game's local telemetry (`vehicle.state.class_name`, when it is readable) as soon as you are seated, records it like an enter-vehicle event (vehicles file, size / kind from the next vehicle frame) and keeps it until you leave the seat. Read in its own thread with `scripts/sclt.py`; never delays motion output. `LM_LT=0` turns it off. No motion values change.
- 4.3.4: the bridge log says when the game's local-telemetry stream opens and when an open stream is lost, and once when it cannot connect yet (game not started, or local telemetry off); retries are not logged.

### Local telemetry (Linux)
- The game card shows the game's local-telemetry switches (sc-launch.sh line for 4.10.3, user.cfg line for 5.0), and while the game runs whether port 2942 is open. A **Local telemetry** tick box keeps both switches in place (put back before every launcher start after a LUG-Helper update; dated backups, `bash -n` check) or removes them. Terminal: `scripts/sc_lt_setup.py status|on|off|check`; the launcher prints the same checks before the RSI Launcher starts.
- `scripts/sclt.py`: reads the stream with field names (our own schema `scripts/sc_lt.proto`), `probe | watch | decode | fields`.
- The local-telemetry switch in `user.cfg` now goes into the file the game already has, in any letter case (`USER.cfg` or `user.cfg`: two different files on Linux, and Wine may load either). Before, a second `user.cfg` could be written next to an existing `USER.cfg`.

### YawVR testers
- The YawVR output is tested separately on the `yawvr-testing` branch and is not part of this release. When you come from a YawVR testing version (0.2.2-alpha.yawvr.1 / .2), its tap file `taps.d/yawvr.json` is moved to `taps.d/motion/` before every bridge start and by every update and rollback, so this version never sends it motion next to SimHub (a second copy is renamed, never deleted).

## 0.2.2-alpha.1

Hotfix for 0.2.2-alpha: only the certificate change below; nothing on the motion path changed.

### Certificate repair on PCs without D-BOX's original certificate
- Newer HaptiSync installs contain no `livemotion.crt` at all. The certificate check then reported both copies missing, and **repair** refused with "livemotion.crt.orig missing or not the known D-BOX original", so motion could not start (found by a Windows tester). `sc_lmcert.py` 1.4: `repair`, `footprint all` and `vault save` no longer need a saved original; repair creates every copy from your `lm.crt`. When a copy in the prefix still is D-BOX's original, it is saved as `livemotion.crt.orig` first (it is only needed to go back to D-BOX's own Motion Engine). `footprint minimal` still needs it and says so.
- Installers (Linux step 3, Windows step 4) show `not needed` instead of BLOCKED when there is no original, so the footprint step runs and creates the copies; the verifiers show the `livemotion.crt.orig` line as INFO in that case. `status` names where the original is (saved / in the prefix / none).

## 0.2.2-alpha

### Control window: install and update the MFD add-on
- The **MFD add-on** card shows while the MFD is not installed and has an **Install MFD** button next to **MFD configurator**. It asks first, downloads the newest release of [SC-MFD-Motion-Addon](https://github.com/DMUSER15/SC-MFD-Motion-Addon), checks every file against its `release.json` and runs the MFD's own installer (the same as `addon install mfd`).
- When the update check finds a newer MFD release the button reads **UPDATE MFD** and opens the update dialog for the MFD only; otherwise **MFD up to date**.
- `addons/catalog.json` now ships with the release and points `mfd` at the public repository, so `addon install mfd` works on every install.
- README: link to the MFD repository and its dependencies.
- The install and update dialogs link to the repository and the release page, and show the new CHANGELOG sections (**What's new…**, **Show changes…**). Versions are shown without the tag's `v`.
- Failed, refused or partly checked installs and updates are added to the run's error log (Logs card), with the add-on installer's output; add-on hook output now appears in the window too.

- After an MFD install or update with motion running there is no Stop / Start any more: the window restarts the MFD (same port) or the bridge (new MFD; the capture server keeps running, so the game stays connected). With Star Citizen running the bridge restart waits for **Connect MFD** on the MFD card (motion pauses about two seconds).

### Control window: fixes
- Linux: the window has its logo in the taskbar again. It writes the menu entry `sc-control.desktop` (the taskbar takes the icon from it) when there is none; the logo `config/icons/sc-motion.svg` ships with the release.
- Updating a git clone on a platform other than Linux or Windows no longer asks for the Windows installer.

## 0.2.1-alpha

> **Windows: still untested on a real PC.** Tested on Linux with Windows stand-ins only (simulated user folders, stand-in SimHub and RSI Launcher). No motion file changed since 0.2.0-alpha; from 0.1.1-alpha the 0.2.0 motion warning applies.

### Control window on Windows (new)
- Start menu **Star Citizen Motion - Control window**: the same window as on Linux, driving the installed Windows launcher (`%USERPROFILE%\sc-motion\sc_start_win.py`) step by step. SimHub and the RSI Launcher are started directly; no Wine card.
- Installer step 13 installs PySide6 for your user (pip) and adds the Start menu entry. An install updated from 0.1.1 gets the entry from the terminal launcher at its next start; the window offers to install PySide6 when it is missing.
- Updates from the window also copy the runtime files into `%USERPROFILE%\sc-motion` and update SimHub's game definition / plugin, like the terminal launcher's update.
- `sc_start_win.py gui` opens the window from a terminal.

### Fixes
- Control window: no longer crashes right after opening on Windows (`signal.SIGHUP` does not exist there).
- Windows launcher: SimHub is detected on Windows (0.2.0 asked Linux's `/proc`, so the window would have seen "not running" and started a second SimHub).
- Update check: no crash when the window has no console (`pythonw.exe`) and a follow-up step needs you.
- Git clones of `main` update again: this release is built on top of `main` (0.2.0-alpha was not, so `git merge --ff-only` refused).
- `docs/CONTROL-WINDOW.md`: removed the stale "private for now" note.

## 0.2.0-alpha

> **Windows: largely untested — use at your own risk.** Everything below is included for Windows where it applies, but this release has not been run on a real Windows PC with a motion platform. The motion path (capture server, tee, bridge) has changed since 0.1.1-alpha and platform movement on Windows **MAY** have changed. Treat the first Windows start as a first run (nobody in the rig, motion power OFF, SimHub motion OFF) and start with low SimHub settings.
>
> **Motion warning:** this update changes files that shape platform movement (`lm_simhub4.py`, `lm_simhub3.py`, `lm_simhub4t.py`). The update check will ask you to type YES. Re-check your SimHub motion settings with the first-run procedure in the README.

### Control window (Linux, new)
- `gui/sc_control.py`: one window that runs the same start-up as the launcher, step by step: certificates, leftovers from an earlier run, capture server, TLS self-test, bridge, zero-motion self-test (only without SimHub), add-ons, SimHub, then the RSI Launcher.
- Cards for Updates, Motion bridge (live heartbeat, Start / Stop / Restart / Repair), SimHub (detects a second or orphaned SimHub and can end it after a rig checklist), RSI Launcher (opens only when the bridge answers, SimHub runs and the rig checklist is done; closes 30 s after the game exits, cancellable), add-ons and Logs.
- Update check when the window opens; refuses to update while the game runs, and while SimHub runs if the game definition or plugin would change.
- Closing with "clean up when this window closes" on asks once (Clean up and close / Close without clean-up / Cancel). Cancel keeps the window open and stops nothing.
- Needs PySide6. Linux only for now; Windows keeps the terminal launcher. No menu entry yet: start it with `python3 gui/sc_control.py`. Guide: `docs/CONTROL-WINDOW.md`.

### Bridge 4.3.2 (motion path)
- **Ship names into SimHub:** fills SimHub's standard fields Vehicle id / Vehicle name from the seat you enter (e.g. `AEGS_Gladius` / `AEGS Gladius`). Not seated → `SC_OnFoot` / "On Foot"; seated with no name after 1 s → `SC_UnknownVehicle` / "Unknown Vehicle" plus a log line. SimHub's Known Vehicles list fills itself and **motion profiles can switch automatically per ship** (tested on Linux).
  - Only when SimHub's Star Citizen game definition declares those two fields. The shipped game definition is unchanged (24 fields); add **Vehicle id (UTF8)** and **Vehicle name (UTF8)** in SimHub's Sim definition editor to use this.
  - With the 24-field definition, the packets sent to SimHub are byte-identical to bridge 4.2.3.
- Vehicles seen are kept in `~/.config/sc-motion/vehicles_seen.json` with size and kind (ship / gravlev / ground); `python3 ~/lm_simhub4.py vehicles` lists them.
- Standard SimHub fields that a game definition declares but the bridge cannot fill are sent as 0 / empty with a warning instead of stopping the bridge (`LM_STRICT_FIELDS=1` stops instead). A field of an unknown type still stops the bridge.
- **Malformed posts no longer stop the bridge** (4.2.3): bad frames are skipped and counted (`bridge: skipped malformed post #N`). Before, one bad frame could end the receive thread (motion frozen at its last value) or exit the bridge.

### Tee: add-on taps (motion path)
- The tee can send a receive-only copy of every post to up to 8 add-ons, on ports 61704–61708 and 61720–61739, **after** the bridge and plugin copies (those are byte-identical to before). Add-ons register with a small file in `~/.config/sc-motion/taps.d/` (Windows `%APPDATA%\sc-motion\taps.d`). `LM_TEE_TAPS=0` switches taps off.
- The launcher starts and stops each add-on's program with the pipeline; an add-on stopping by itself is reported once and never stops motion. `SC_START_NO_ADDONS=1` starts without add-ons.

### Field database (new)
- `telemetry/sc_fields.json`: every known telemetry event and field with name, unit, type and how sure we are. Add-ons read it at start. `tools/fields_db.py check` validates it.

### Add-on installer (new)
- `sc_motion_install.py addon …` / `sc_install_win.py addon …` (`list | install SOURCE | update | plan | rollback | remove`). Installs from an archive, a folder or a GitHub release; checks every file against the add-on's `release.json`, refuses links, outside paths, oversized packages and port clashes; asks before running the add-on's own installer; keeps the previous version for rollback.

### Updates
- **Rollback:** `python3 ~/sc_start.py rollback` (Windows `sc_start_win.py rollback`) undoes the newest update from its backup, with the motion warning when motion files are involved. Nothing is deleted; files that were new in the update are moved aside. Running it again redoes the update.
- `release.json` now carries a contract number for add-ons (`"contract": 1`).

### Certificates and error logs
- `sc_lmcert.py` 1.3: repair recreates missing certificate copies and keeps a vault of the originals; per-copy result lines; a clear message on permission errors. Installers' apply step uses repair.
- New error log (`scm_errlog.py`): launchers, installers and verifiers record program errors to a log you can attach to an issue. Normal stops (Ctrl-C) are no longer logged as errors.
- Launcher: the SimHub check no longer mistakes an orphaned SimHub (no Wine server) for a running one.

### SC Haptics plugin 0.4.1
- Effects file reader limits nesting depth (64), so a damaged `effects.json` cannot crash SimHub.

### Known limits
- **Windows largely untested** (see the top of this entry).
- Control window: Linux only, no menu entry yet.
- Ship-name fields need the two extra fields in SimHub's game definition (see above).
- SimHub's crash protection covers accelerations and angles, not rotation rates; a ship crash can send very large rotation rates. Keep SimHub limits conservative.
- SimHub's "Touch down" Motion haptic is still not available for Star Citizen; some ship weapons still produce no haptic event.

## 0.1.1-alpha

- README: optional Buy Me a Coffee link (badge and Support section); GitHub Sponsor button via `.github/FUNDING.yml`.
- **SC Haptics plugin 0.4.0:** intensity sliders (master and one per effect) on the plugin's SimHub page; they change only those numbers in your `effects.json` and keep a backup of the first change of each session.
- **New effect `turret_guns`:** shots from a remote turret station (no weapon event, only the shot flag) now reach the shakers while you sit at a turret. Added to `plugin/effects.default.json`; your own `effects.json` is never changed by an update (copy the entry from the default file if you want it).
- **New effect `missile_hit` (testing):** a strong 0.5 s pulse on all shakers when an incoming missile hits you. It is based on one confirmed missile hit so far and is marked for further live testing; other missile impacts may not trigger it. Added to `plugin/effects.default.json` only.
- **Capture server name:** it now identifies itself as `SC-Motion-Haptic-Bridge` to the game's connector (was "D-BOX Motion Engine"). Motion values are unchanged, but the file is part of the motion path, so the update shows the motion warning.

## 0.1.0-alpha

First public alpha.

- **Pipeline:** Star Citizen's motion output (through D-BOX's LiveMotion connector, unchanged) → capture server `SC_Motion_Server.py` → tee `lm_simhub4t.py` → bridge `lm_simhub4.py` (100 Hz, seat gate, ground detection) → SimHub game "Star Citizen" (24 fields: motion axes plus the fields SimHub's Motion haptics use: speed, engine, throttle, ground contact, suspension).
- **SC Haptics plugin 0.3.1** for SimHub: 21 effects from the game's events (guns, boost, atmospheric and hit rumble, landing gear, shocks, shield and hull hits, missiles, countermeasures, heartbeat, seat enter/exit, destroyed) on up to 8 shaker channels through ShakeIt; edit `effects.json`, reloaded within a second.
- **Installers** for Linux (CachyOS / Arch, Wine) and Windows: read-only plan, dependencies first, backups, SimHub game definition installed and registered, plugin built and installed, menu entries / Start menu shortcut. Guided installs for D-BOX HaptiSync Center and SimHub under Wine.
- **Launcher** with certificate check, self-tests, SimHub active-game warning, rig pause, clean-up after the game.
- **Update check** in the launcher: pauses only when a newer release exists; replaces only changed files; never touches your effects, SimHub's settings or your certificates; warns when platform movement values change ([docs/UPDATING.md](docs/UPDATING.md)).
- **Verifiers** (`--live`, `--last-session`) for both systems.

Known limits: Windows untested on real hardware; SimHub's "Touch down" Motion haptic is not available for Star Citizen yet; some ship weapons produce no haptic event.
