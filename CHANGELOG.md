# Changelog

## 0.3.1

> **PLATFORM MOVEMENT VALUES HAVE CHANGED** (the bridge, the tee and the motion-output settings changed): the update
> asks for a typed YES. Quit Star Citizen first; first run with nobody in the rig.

### Fix: motion could stop for good after a quantum jump (bridge 4.4.2)
- A huge ship velocity (a "no value" marker) could overflow a SimHub packet field and end the bridge; motion stayed
  off until the next start while the shakers kept working. Packet values are now kept in range, and a single bad
  output step is skipped (one line in bridge.log) instead of stopping the bridge.
- The heading (YawDegrees) no longer drifts while the bridge holds an old frame during a telemetry glitch.
- Existed since 0.2.0; tested live with several quantum jumps.

### Install YawVR GameLink (early alpha)
- Motion Bridge Control → Motion output → **Install YawVR GameLink**. A dialog shows the **early-alpha warning**, the
  **outstanding issues** (also in docs/YAWVR.md → Known issues) and what the install does; **Install** works only
  after you tick that you have read them. GameLink must be closed. SimHub keeps motion until you change the routing;
  then press **Restart motion** once.
- GameLink plugin **0.4.0-alpha**: the single profile is the default, multiple profiles per vehicle class stay an
  untested opt-in (typed YES), test report on the card (see 0.3.1-alpha.yawvr.4 below). With plugin 0.3.x installed
  the button reads **Update YawVR GameLink plugin**.

### Routing: motion or haptics per program
- The Motion output card chooses for each program: **SimHub** motion + shakers / shakers only / off, **YawVR
  GameLink** motion + vibration / vibration only / off. Quick buttons **SimHub**, **GameLink**, **Off**; two
  drop-downs and **Apply** for the rest (for example SimHub moves the rig and GameLink only vibrates).
- **Motion goes to one program at a time**: choosing Motion for one moves the other to its shakers / vibration.
  Haptics can be on for both.
- A program whose motion turns on waits 1.0 s (hand-over); one that turns off stops at once; one that does not change
  is never interrupted. The MFD gets telemetry in every mode.
- Command line: `sc_output.py set simhub=motion yawvr=haptics`, `sc_output.py set yawvr=motion`, and the old
  `simhub | yawvr | off | toggle`. The verifier shows a **motion routing** row; Collect logs writes the routing.
- Older versions read the same file (`active` = the program with motion).

### Also from the YawVR testing line
- Everything in 0.3.1-alpha.yawvr.4 below, now on top of 0.3.0's setup program fixes (setup waits for the window,
  Remove MFD, uninstall removes add-ons).

## 0.3.1-alpha.yawvr.4 (testing branch `yawvr-testing`, no release)

> **Not tested on a YawVR simulator yet.** Everything below was checked in an emulated GameLink (a stand-in host that
> loads the plugin like GameLink and feeds it test frames for every vehicle class), not on a seat. Emulator first,
> then nobody in the seat, E-stop within reach.

Everything in 0.3.0 (below: setup program, Motion Bridge Control, uninstaller, connector 1.0.0.20036 support), plus
the YawVR GameLink output.

### One GameLink profile by default; multiple profiles only as an opt-in
- GameLink plugin **0.3.0-untested**: the plain inputs (YawRate, PitchRate, RollRate, YawDelta, Heading, Surge, Sway,
  Heave) carry the motion for every vehicle, as in yawvr.1–3, and GameLink's default profile is that single profile
  again. Every class input (`Small_…` to `Ship3_…`) is 0. The input **Class** shows the vehicle's class
  (1 Small, 2 Medium, 3 Large, 4 Gravlev, 5 Ground, 6 On Foot, 7–9 own ships) so you can check it in the Input Monitor.
- **Multiple profiles (one set of rows per vehicle class) are an untested opt-in**: Motion Bridge Control → Motion
  output card → **Use multiple profiles…**. It warns first and needs a typed `YES`: **rows made for one class may not
  suit another and can give unexpected motion that may be quite intense.** Then only the class inputs carry motion
  and the plain inputs are 0, so one profile never moves the seat twice. A starting per-class profile is written to
  `sc-motion-profiles/gamelink/`, or make one from your own (Motion profiles → Create GameLink profile).
- **Back to a single profile** on the same card rolls back at any time (the plugin follows within a second, with a
  0.5 s fade); the single profile is written for GameLink's import. Command line:
  `python3 setup/common/scm_yawvr.py profiles status|single|multiple`.
- A profile made for the class inputs (plugin 0.2.x) keeps the seat still until you opt in: opt in, or reset the
  profile to the default.

### Test report
- Motion output card → **YawVR test report…**: twelve checks (plugin loads, Connected / Active, directions,
  vibration, yaw, the Class input, multiple profiles, fades, own-ship slot, back to a single profile, GameLink
  stability, output switch), each *worked / did not work / not tried* with a note. It writes a zip with your
  answers, the YawVR files, GameLink's logs and a Collect-logs zip, and opens the GitHub issue page: drag the zip in.
  Nothing is sent by the program. Without the window: `python3 setup/common/scm_yawvr_report.py`.

### Also
- Verifier `--last-session` with D-BOX connector 1.0.0.20036 no longer says FAIL for a session that worked; an old
  error line in the connector's log is shown as old; new row "game started its D-BOX side".
- **Windows installer steps renumbered:** step 14 is the uninstaller entry (as 0.3.0); the YawVR steps are now 15–17.

## 0.3.0

0.2.3-alpha was never released on its own: its changes are part of this version, together with the new setup program. Includes the certificate repair of 0.2.2-alpha.1. **The platform movement values change** (installer.8): SimHub now gets a yaw heading (below). The version has no "-alpha" any more.

### Close Motion Bridge Control first; Remove MFD (installer.13)
- **The setup program no longer installs or updates under an open Motion Bridge Control.** It could update the program files while the window was running from them. Now Get ready says "Motion Bridge Control is open. Close it first" (with **Check again**), and Update now, Upgrade / Replace with a fresh copy, Install and Uninstall… wait until it is closed. The installers (`sc_install_win.py apply`, `sc_motion_install.py apply`) refuse the same way, and so does the terminal launcher's case (`sc_start.py` running motion).
- **Remove MFD2… on the MFD card** (and **Remove MFD…** for the old MFD 0.4): uninstalls the MFD after you confirm. It stops the MFD, runs its own remove step (Start menu entries), deletes its program files and keeps its settings. Refused while an MFD runs that the window did not start; files that cannot be deleted are reported instead of "removed".
- **The uninstaller waits for the MFD too**: with MFD2 or its configurator running (Windows cannot delete a running program) it refuses before changing anything and says what to close. It also names the terminal launcher when that runs motion.
- README: what's new in 0.3.0, Windows status, how to move from 0.2.x or a testing build, the MFD2 add-on.

### Installed message for the MFD (installer.12)
- **After Install MFD a window says it is installed**, tells you to press **Restart motion** (or Start motion) on the Motion bridge card so the MFD display starts, and links to the MFD2 configurator tutorial (on GitHub, or the copy that came with the install).

### MFD card back (installer.11)
- **The MFD card is back in Motion Bridge Control**: installer.10 put a copy of the add-on installer next to the uninstaller, and the window used that copy, which could not find the add-on list, so the MFD card disappeared. That copy is no longer installed; running the setup program (Install) removes the one installer.10 left.

### Setup and uninstall fixes (installer.10)
- **Uninstall removes add-ons again** (MFD, MFD2): the uninstaller in Settings → Apps could not load the add-on installer, so add-ons stayed after an uninstall. It now loads it from the program folder (which is removed after the add-ons).
- **Install MFD really installs MFD2**: the add-on catalog dropped MFD2's release-tag prefix when it was read, so installer.9's Install MFD picked the old MFD's release for MFD2 and refused it. The old MFD's updates still only ever offer MFD 0.4 releases.
- Hardening: an add-on's own program is only started for a tap with a valid add-on name, and a path on another drive no longer stops the launcher with an error.
- **Setup program after an uninstall**: "Replace with a fresh copy" failed with "[WinError 2] The system cannot find the file specified" when the old program folder had just been removed. The download now simply becomes the program folder, and **Check again** looks at the folder again instead of the one it saw when the window opened.

### MFD2 is the MFD (installer.9)
- **Install MFD installs MFD2** (the new MFD: touch screen / Stream Deck / monitor pages, buttons send the game's keys, Linux and Windows). It comes from the same public repository as the old MFD, release tags `mfd2-v…`.
- The old MFD 0.4 stays installable for a rollback or small devices: `sc_motion_install.py addon install mfd` (Windows: `py -3 setup\common\scm_addons.py install mfd`). Existing MFD 0.4 installs are not changed; their Update MFD only offers MFD 0.4 releases.

### SimHub yaw heading and the MFD2 card (installer.8)
- **Yaw for SimHub**: the bridge (4.4.1) fills a new `YawDegrees` field with the ship's heading (0–360°, wraps without spinning the platform back), and the Star Citizen game definition gains VehicleName, VehicleId and Yaw. Tested in game: yaw follows turns and the 0 / 360 wrap does not spin back. `LM_YAW_WRAP=0` turns the wrap handling off. A SimHub profile only moves in yaw once you map Yaw in it.
- **MFD2 support in Motion Bridge Control**: when the new MFD2 add-on is installed, the MFD card is MFD2's (status, MFD2 configurator, Restart MFD2, Remove old MFD) and the launcher starts MFD2 instead of the old MFD. Without MFD2 nothing changes; **Install MFD** still installs the old MFD until MFD2 has its own public release.
- The launcher can start an add-on's own program from its install folder (needed by MFD2), never anything outside it.

### Setup program: Get connector from D-BOX on the Verify page (installer.6)
- With a connector that does not work with the bridge (for example HaptiSync's 3.x), the Verify page showed a red row and Next stayed off, with no way to fix it there: the **Get connector from D-BOX…** button only existed in Motion Bridge Control, which you reach after the setup. The row is now amber ("needs you") with **Install 7-Zip** (when missing) and **Get connector from D-BOX…**; the page checks again afterwards. Linux: new `sc_motion_install.py connector-fetch` (runs `sc_lmcert.py connector fetch` for the chosen prefix).
- The verifiers' fix text for the connector names `connector fetch` and the button.
- `connector fetch` downloads again when d-box.com refuses Python's downloader (HTTP 403, seen on a fresh Windows): it then uses PowerShell (Windows) or curl.
- Installing an add-on (for example the MFD from Motion Bridge Control) now also installs the Python modules it **requires** when they are missing (Windows: `pip install --user`, after the same confirmation; Linux: prints the package line). Before, the MFD installed but crashed at every start with "No module named PIL".

### Uninstall, logs and verifier (installer.7)
- **Logs survive an uninstall** unless you ask: the uninstaller asks "Also delete your logs?" (Enter = keep; `--remove-logs` for scripts). "Remove my settings" no longer deletes logs. On Windows, Collect logs now saves to `%LOCALAPPDATA%\sc-motion\collected-logs` (outside the program folder); zips an older version left in the program folder are moved there during uninstall.
- Verifier `--last-session` with D-BOX connector 1.0.0.20036: "game connected" and "telemetry arriving" now PASS for its call style (they said FAIL although motion worked); an old error line in the connector's log no longer gives a WARN forever; new row "game started its D-BOX side" from Game.log.
- Setup program: a program folder whose installer cannot report to the setup program (an older version, or a git copy on another branch) is now named on the Get ready page with **Use another folder…** (and **Replace with a fresh copy** for a downloaded copy), instead of the Checks page saying only "The installer gave no answer".
- Uninstall now runs each installed add-on's own remove step before deleting the add-ons folder, so the MFD's Start menu entry "Start StarCitizen - Motion + MFD" (and its other entries) go too; the uninstaller also checks the all-users Start menu.

### A working D-BOX connector for new users (installer.5)
- HaptiSync's 3.x connector does not connect to the bridge (tested on Windows and on a Linux rig), so the tools now report 3.x as **FAIL**; `repair` keeps it as it is and says how to get a working version.
- **Connector 1.0.0.20036** works with the bridge: the capture server now also answers this connector's call style. It is inside D-BOX's own still-public **Motion Core 11.6.0** download. New: `sc_lmcert.py connector fetch` (Windows: `sc_cert_win.py lmcert connector fetch`) and the button **Get connector from D-BOX…** in Motion Bridge Control (shown only when the connector check fails) download it from d-box.com, check its checksum, take the connector out with **7-Zip** and put it in place with a backup. We never host D-BOX's files. 7-Zip is needed only for this, not for the install.
- **Collect logs** also takes the connector's own logs from D-BOX's LiveMotion folders and writes `dbox.txt`: the files there with size, date and a short checksum (certificates listed, never their content), the connector version, and on Windows D-BOX's registry entry for Star Citizen and the state of the three D-BOX services. Useful when the game never connects.
- `tools/sc_fake_game.py --unary` tests the connection the way connector 1.0.0.20036 talks.
- Docs: with the game running, the launcher asks keep / restart / quit (keep is the default: the game connects only once per session); use Collect logs for bug reports; download the zip from **Releases**, not the green Code button.
- Build: GitHub Actions moved to their current versions.

### No motion on Windows although every check passed: the D-BOX connector version (Windows tester)
- The game loads D-BOX's connector `C:\ProgramData\D-BOX\Gaming\LiveMotion\StarCitizen\dbxLive64.dll`. On the tester's PC an old D-BOX game pack for Star Citizen had left version 1.1 there: the game never connected to the bridge (no motion, no shaker effects, no connector log), while the certificate, the capture server and the bridge all passed. Version 2.0.0.20040 in that place fixed it. HaptiSync's own 3.0 copy did not connect on that PC either.
- New: `sc_lmcert.py connector` (Windows: `sc_cert_win.py lmcert connector`) names the version: PASS for 2.x, FAIL for 1.x, WARN for 3.x and unknown versions. Shown by the verifiers (`connector version`), the installers' footprint step, the terminal launcher and Motion Bridge Control's start-up steps (a note, never blocking), and in Collect logs' `summary.txt`.
- `repair` replaces a 1.x connector with a 2.x copy found on the PC (a saved working copy, or HaptiSync's copy when that is 2.x), backup first. `connector install FILE` puts a 2.x file you were given in place. The working copy is kept in `sc-motion/connector-good` next to the vault, so `repair` can put it back after a D-BOX update.
- `repair` and `connector install` also add the connector's log settings when they are missing (never overwritten), so the connector writes `LiveMotionConnector.log` next to the game.
- Do not uninstall D-BOX HaptiSync for this: it can remove the whole `LiveMotion` folder.

### Motion Bridge Control, uninstaller, release lines (installer.4)
- **Motion Bridge Control** is the new name of the control window: Start menu entry, window title, Linux menu entry, setup program and messages. The old Start menu entry "Star Citizen Motion - Control window" (and the old Linux menu name) is replaced the first time the installer, the launcher or the window runs.
- **Uninstaller (Windows)**: Settings → Apps → **Motion Bridge Control** → Uninstall, the Start menu entry **Uninstall Motion Bridge Control**, or **Uninstall…** on the setup program's first page. It lists what it will do and asks first; puts D-BOX's original certificate back in every copy that holds yours (a copy D-BOX never had is moved out), moves the SC Haptics plugin and the Star Citizen game definition out of SimHub (into `sc_motion_uninstall_backup`), removes the Start menu entries, the Apps entry and the program folders, and removes your settings only if you choose it. If D-BOX's or SimHub's part fails, the program stays so you can run it again. A git clone is never deleted. Installer step 14 writes the Apps entry; updates keep its version current.
- **Release lines**: only X.Y.0 releases (0.3.0, 0.4.0 …) come with a setup program. Patch releases (0.3.1 …) are installed in place by Motion Bridge Control (Updates card) and the launcher. A newer X.Y.0 is not installed in place: the Updates card shows "needs its new setup program" with a button to its release page. The setup program installs exactly its own release (0.3.0's installs 0.3.0); run over an older line's install it offers **Upgrade** (fresh copy; effects, settings and logs kept). Testing builds (`…-alpha.installer.N`) are never offered to an install that follows the releases.
- Connection test: the D-BOX row is now **D-BOX programs** and a grey note while the bridge listens (HaptiSync's programs normally run); amber only when the capture server cannot listen on port 61666. Edge, WebView2 and the RSI Launcher are no longer listed as D-BOX programs (only the program's name and path count, not its arguments).
- Setup program: **Open Motion Bridge Control** on the Connection test and Done pages; the Connection test page says how to test without the game.
- Motion Bridge Control, SimHub card: while SimHub's active game is not Star Citizen, it is checked again every 5 s (and with **Check SimHub's game again**), so the warning clears once you select Star Citizen (a fresh SimHub starts with its last game).

### Setup program (Windows and Linux)
- **SC-Motion-Setup.exe** (Windows) and **SC-Motion-Setup** (Linux) are attached to every X.Y.0 release from now on: download, double-click, press Next. No commands, no flags, no paths to type. They do not need Python to start; they install it if it is missing (Windows: winget) because the bridge runs on it.
- **Get ready**: finds your install (the folder the installer saved, or `SC-Motion-Haptic-Bridge` in your home folder). Not installed: downloads the newest release, checks every file against its `release.json` and unpacks it. Installed: checks for an update and applies it with the same backups, platform-movement warning (type YES) and protected files as the control window (your `config/effects.json` is kept; git clones and downloaded folders both work). A downloaded folder whose own update code is too old can be replaced with a fresh copy (the old folder is kept). Testing-line installs stay on their testing branch.
- **Checks**: Star Citizen, D-BOX HaptiSync Center, SimHub and the helper programs, each with a plain sentence and a button when something is missing: install the Python modules (pip), OpenSSL or the .NET SDK (Windows: winget; Linux: pacman, asks for your password), choose the RSI Launcher / SimHub folder / Star Citizen prefix from what was found or with a folder picker, open a download page, start the guided D-BOX or SimHub install (Linux), close SimHub, restart as administrator (Windows).
- **Install**: runs the installer and shows every step live. A step that fails no longer hides the steps after it: they still run unless they need the failed one (then they say "not run, because step N failed"), and the failed steps are listed first with their fix button and the compiler's error lines (for the plugin build).
- **Verify** runs the verifier and lists problems first. **Connection test**: a checklist that turns green by itself while you start the bridge and the game: capture server listening, bridge and SimHub running, game connected on port 61666, motion frames arriving, and whether D-BOX's own programs are running (they can restore their connector settings or certificate).
- **Connection test without the game**: `tools/sc_fake_game.py` (also a button on the Connection test page) connects to the running bridge exactly like the game's connector: reads D-BOX's connector settings and the certificate it trusts, then TCP, TLS handshake, identification and a few seconds of telemetry, each stage PASS / FAIL with the likely cause (no capture server, certificate copies that differ from yours, another program on the port). It never reports a pilot seat, so nothing moves; `--motion` / `--replay FILE` send a moving pilot for bench tests with the rig off.
- **Clearer pages** (installer.3): every page lists only its own steps, and every required row must be green before Next. **Amber** = needs you (a button fixes it), **grey** = a note that never blocks, **blue** = working, **red** only when something broke (each red row has its own Report a problem button). Checks no longer lists the install steps; Install lists only those, broken ones first.
- **Downloads on a fresh Windows** (installer.3): the setup program failed with "CERTIFICATE_VERIFY_FAILED … unable to get local issuer certificate" on a Windows that had never opened GitHub in a browser, and visiting GitHub did not help (Python's own reading of the certificate store misses the roots Windows adds later). It now checks certificates through Windows itself, with a bundled certificate list as a fallback; the bridge's update check does the same.
- **.NET SDK** is a check of its own (installer.3), with an "Install the .NET 8 SDK" button. The .NET runtime that comes with SimHub brings a `dotnet.exe` without an SDK; that no longer counts, so the plugin build no longer fails later with "No .NET SDKs were found".
- **Any Star Citizen channel** (installer.3): LIVE, PTU, EPTU, Tech-Preview or Hotfix all count as the installed game; the game build is only a note and never required. Someone with only PTU is no longer told to install LIVE.
- **Report a problem** (every page): one zip with the setup log, the error logs, the newest verifier report and Motion Bridge Control's Collect logs zip, a summary of every check and step, then a new GitHub issue with version, system, install type and the failed steps filled in; the zip is shown so you can drag it onto the issue. Nothing is sent by the program itself. Home folder written as `~`, certificates and keys never included.
- The installers themselves (`sc_install_win.py`, `sc_motion_install.py`): `apply` keeps going after a failed step as above and ends with a "NOT DONE" list (before, it stopped at the first failure and the plan printed later steps as TODO without saying why). New issue form (`bug.yml`) with the same fields.

### Terminal launcher: a refused start is a notice
- When the control window (or another launcher) already runs the motion pipeline, the terminal launcher says "NOT STARTED" and why, without the "Unexpected error" box, an error log or a misleading "bridge and capture server stopped" line.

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
