# Install on Windows

From download to "connected in SimHub", in order. Every program runs natively on Windows; the Python scripts are the same files as on Linux.

> **Alpha, Windows untested on real hardware.** The Windows package has been tested on stand-ins of a Windows layout, not yet on a real Windows PC. Please report anything that differs from this guide.

**Safety first.** This drives a powered motion platform. Keep the E-stop within reach, and follow the first-run procedure in section 10 before anyone sits in the rig.

What you will end up with:

```
Star Citizen ─ D-BOX connector (unchanged) ─► capture server (127.0.0.1:61666)
   ─► bridge ─► SimHub "Star Citizen" game ─► your motion platform (Motion tab, Motion haptics)
   └► SC Haptics plugin ─► ShakeIt "SC Low" / "SC High" ─► bass shakers
```

This package does not include the Star Citizen, SimHub or D-BOX installers; each section says where to get them.

## Recommended: SC-Motion-Setup.exe

1. Install the three programs this needs, if you have not yet: **Star Citizen** (RSI Launcher; start the game once), **D-BOX HaptiSync Center** (free, no D-BOX hardware needed) and **SimHub** (sections 3–5 say where to get them; the setup program also opens their download pages for you).
2. On the repository's **Releases** page on GitHub, open the newest **X.Y.0** release (for example **v0.3.0**) and download **SC-Motion-Setup.exe**. Patch releases (0.3.1, 0.3.2 …) have no setup program: you get them in step 6.
3. Double-click it and allow it to make changes (it writes into the D-BOX and SimHub folders). Windows SmartScreen may say "Windows protected your PC" because the program is not code-signed: **More info → Run anyway**. The release page lists its SHA256.
4. Press **Next** through the pages. Where something is missing, the row turns amber and has a button that fixes it (installs Python, OpenSSL or the .NET SDK with winget, closes SimHub, or lets you pick a folder). You never type a command or a path.
5. At the end it checks everything. On the **Connection test** page press **Open Motion Bridge Control**, start motion there, then **Test the connection without the game**.
6. Open **Motion Bridge Control** (Start menu). Its **Updates** card shows a newer patch of your release (for example 0.3.0 → 0.3.1); press **Show updates… → Update selected**.

Run the same setup program again any time to repair the install (your effects settings are kept). Close Motion Bridge Control first: the setup program waits until it is closed before it installs, updates or replaces files. If something fails, press **Report a problem**: it puts every log into one zip and opens a GitHub issue with the details filled in; drag the zip onto the issue. Please don't send screenshots of logs.

**Uninstall:** Settings → Apps → **Motion Bridge Control** → Uninstall, or the Start menu entry **Uninstall Motion Bridge Control** (details: section 12).

The rest of this guide is the same install done by hand (and what the setup program does for you). Read section 10 (first run with the platform) either way.

---

## 1. Python, OpenSSL and (optional) Git

Open **PowerShell** (not as administrator) and run:

```powershell
winget install -e --id Python.Python.3.13
winget install -e --id ShiningLight.OpenSSL.Light
```
Only if your PC has no working D-BOX connector (HaptiSync's 3.x does not work with the bridge; the installer's step 7
and the control window say so): also `winget install -e --id 7zip.7zip`. 7-Zip takes the connector out of D-BOX's
own Motion Core 11.6.0 download (`connector fetch`, below); nothing else needs it.

Close PowerShell and open a **new** one, so the new programs are on PATH. Check:

```powershell
py -3 --version
```

The installer (section 6) installs the Python modules `grpcio` and `protobuf` for your user. `openssl.exe` is found on PATH, in `C:\Program Files\OpenSSL-Win64\bin`, or in Git for Windows.

Optional:

- **Git** (`winget install -e --id Git.Git`) if you want to install with `git clone` (section 2).
- **.NET SDK** (`winget install Microsoft.DotNet.SDK.8`) to build the SC Haptics plugin (installer step 9). Without it, motion works and the shakers stay silent until you install the SDK and run the installer again.

## 2. Get SC-Motion-Haptic-Bridge

Pick a folder you will **keep**: the launcher updates this folder when a new release comes out ([UPDATING.md](UPDATING.md)).

**Download (simplest):**

1. Open the repository's **Releases** page on GitHub and download the newest release's **Source code (zip)**.
2. Unpack it to `%USERPROFILE%\SC-Motion-Haptic-Bridge` (for example `C:\Users\<you>\SC-Motion-Haptic-Bridge`). Inside it you should see `README.md`, `release.json`, `setup`, `scripts`.

> **Not the green "Code" button.** On the repository's front page it downloads the `main` branch, which is not always the release you meant (testers were once sent a different line this way). Take the zip from **Releases**, or the link you were given for a testing branch. Check which version you have before installing: `findstr version release.json` in the unpacked folder.

**Or with git:**

```powershell
git clone https://github.com/DMUSER15/SC-Motion-Haptic-Bridge $env:USERPROFILE\SC-Motion-Haptic-Bridge
```

## 3. Star Citizen

Install the **RSI Launcher** from robertsspaceindustries.com, install **LIVE**, start the game once, and quit.

You do not need to tell the installer where they are. It looks in Windows' installed-programs list and in the usual folders on every fixed drive. If it finds more than one, it asks (section 6). The LIVE folder is only used for checks; the game is started from the RSI Launcher.

## 4. D-BOX HaptiSync Center (provides the game's motion output)

Star Citizen sends motion telemetry only through D-BOX's LiveMotion connector. You need D-BOX's free software for that connector; **no D-BOX hardware is needed**.

1. Download **D-BOX HaptiSync Center** from [d-box.com/en/software-downloads](https://www.d-box.com/en/software-downloads) and install it normally.
2. It must create `C:\ProgramData\D-BOX\Gaming\LiveMotion\LiveMotionConnector\`.

> **NOTE: connector version (no motion although everything PASSes).** The game loads D-BOX's connector from `C:\ProgramData\D-BOX\Gaming\LiveMotion\StarCitizen\dbxLive64.dll`. Version **2.0.0.20040** works with this bridge. On one Windows PC an old D-BOX game pack for Star Citizen had left version **1.1** there, and the game never connected (no motion, no shaker effects, no `LiveMotionConnector.log`); HaptiSync's own **3.0** copy (3.0.0.20045, what a new HaptiSync install puts there) does not connect either: it failed on that PC and on a Linux rig where 2.0.0.20040 works (only the DLL swapped, 2026-12-02), so the tools report it as FAIL. **Connector 1.0.0.20036** (inside D-BOX's still-public Motion Core 11.6.0) works with the bridge (capture server 2026-12-03 or newer): `py -3 $env:USERPROFILE\sc-motion\sc_cert_win.py lmcert connector fetch` (or the control window's **Get connector from D-BOX…**) downloads it from d-box.com (504 MB), checks its checksum, takes the connector out with 7-Zip and puts it in place. We never host D-BOX's files. The verifier's `connector version` line, the installer (step 7) and the control window's start-up steps name the version. To fix it (game closed, administrator PowerShell):
>
> ```powershell
> py -3 $env:USERPROFILE\sc-motion\sc_cert_win.py lmcert connector                                  # read-only: which version
> py -3 $env:USERPROFILE\sc-motion\sc_cert_win.py lmcert repair                                     # uses a 2.x copy already on this PC
> py -3 $env:USERPROFILE\sc-motion\sc_cert_win.py lmcert connector install "C:\path\to\dbxLive64.dll"   # a 2.x file you were given
> ```
>
> Both keep a backup of the old file in `%USERPROFILE%\sc_certswap_backup`, and keep the working one in `%LOCALAPPDATA%\sc-motion\connector-good`, so a later `repair` can put it back if a D-BOX update replaces it. They also add the connector's log settings, so it writes `LiveMotionConnector.log` next to the game (Collect logs picks it up). Do not uninstall HaptiSync for this: that can remove the whole `LiveMotion` folder.

> **NOTE: Port 61666.** The capture server must own `127.0.0.1:61666`. If the capture server reports an error or says the port is in use, open `services.msc` and look for the **D-BOX Motion Engine** service. If it is running, it is holding the port: set its startup type to **Manual**, click **Stop**, then run the installer or the launcher again. This pipeline does not need that service. The installer (step 3) and the verifier name the program that holds the port.

## 5. SimHub and your motion hardware

1. Install **SimHub** from [simhubdash.com](https://www.simhubdash.com). Any folder works; the installer finds it.
2. Connect your motion platform and set it up in SimHub as its maker describes. **Any platform SimHub supports works**; this package never requires a particular one.
3. In SimHub's Arduino settings, keep "scan all COM ports" **off** and enable only the ports you use. The scan can take a motion controller's port.
4. Follow your hardware's power and start order. Many platforms want motion power OFF while SimHub starts and connects to the controller, then ON.
5. **Close SimHub** before section 6: the installer puts SimHub's game definition in place, and SimHub must not be running for that.

## 6. Run the installer

Open PowerShell **as administrator** (right-click → *Run as administrator*) with your **normal Windows account**: steps 1 and 7 write under `C:\ProgramData\D-BOX`, step 9 into the SimHub folder. The certificate files go into that account's user folder, so use the same account you play with.

```powershell
cd $env:USERPROFILE\SC-Motion-Haptic-Bridge
powershell -ExecutionPolicy Bypass -File .\setup\windows\Install-SCMotion.ps1
```

This first run is **read-only**. It shows every RSI Launcher, LIVE folder and SimHub it found, the dependencies D1–D5 and the steps 1–13. When it looks right:

> **NOTE: TODO and BLOCKED lines are normal on this first run.** Steps that depend on an earlier step show **BLOCKED**, and steps that have not been done yet show **TODO**. They will not clear until you run the next command with `-Apply` in an **administrator** PowerShell.

```powershell
powershell -ExecutionPolicy Bypass -File .\setup\windows\Install-SCMotion.ps1 -Apply
```

`-Apply` changes nothing until all five dependencies are DONE:

| | Dependency | What has to be there |
|---|---|---|
| D1 | prereqs | Python modules `grpcio` + `protobuf` (`-Apply` installs them with pip), `openssl.exe` |
| D2 | star-citizen | the RSI Launcher (section 3) |
| D3 | dbox | HaptiSync Center installed (section 4) |
| D4 | simhub | SimHub installed (section 5) |
| D5 | descriptor | `scripts\motion_desc.bin` in this folder (it is part of the release) |

Then it runs the steps that are TODO:

| # | Step | What happens |
|---|---|---|
| 1 | dbox-folder | LiveMotionConnector → StarCitizen (copies missing files only; elevated) |
| 2 | dbox-config | connector points at 127.0.0.1:61666 / LiveMotionComm (check only) |
| 3 | port-61666 | nothing else holds the port (section 4) |
| 4 | dbox-original | keeps D-BOX's original certificate as `%USERPROFILE%\livemotion.crt.orig`. Newer HaptiSync installs ship no `livemotion.crt` at all: then the step says `DONE not needed` and step 7 creates both copies from your `lm.crt` |
| 5 | cert-pair | creates `%USERPROFILE%\lm.crt` + `lm.key`, only if both are missing |
| 6 | files | copies the runtime scripts to `%USERPROFILE%\sc-motion` |
| 7 | footprint | your certificate in every copy of `livemotion.crt` in D-BOX's folders, backups first (elevated) |
| 8 | simdef | installs SimHub's game definition **"Star Citizen"** and registers it in `%LOCALAPPDATA%\SimHub\ExternalSims\Registrations` (SimHub closed). A usable one that is already registered is kept |
| 9 | plugin | builds the **SC Haptics** plugin (`dotnet`) and copies `SCHaptics.dll` into SimHub |
| 10 | effects | `%USERPROFILE%\sc_haptics\effects.json`, your effects (never overwritten later) |
| 11 | shortcut | the terminal launcher `%USERPROFILE%\sc-motion\Start-SCMotion.cmd`. 0.3.1: no Start menu entry of its own when the control window is installed (the old **Start StarCitizen - Motion Enabled** entry is moved to `%USERPROFILE%\sc-motion\legacy`) |
| 12 | motion-hw | **optional**: `none` (default), `thanos` (example) or `other`; information only, never blocks |
| 13 | control-window | installs PySide6 for your user (pip, about 200 MB) if missing, then the Start menu entry **Motion Bridge Control** |

### Optional: YawVR GameLink as the motion output (testing)

SimHub stays the default. To drive a **YawVR** seat through **YawVR GameLink** instead of (or next to) SimHub, close GameLink and run:

```powershell
py -3 setup\windows\sc_install_win.py apply --outputs both
```

That adds steps **15–17**: build the GameLink plugin (needs the **.NET 8 SDK**: `winget install Microsoft.DotNet.SDK.8`) and copy it into GameLink's `Gameplugins` folder, write the tap file `taps.d\motion\yawvr.json` (UDP 61705; if that port is taken it uses the first free port from 61720 and says so: set the same port in GameLink's plugin settings), and the active motion output. **A FAILED step 15 means the plugin did not build** (most often: no .NET 8 SDK, or GameLink running); steps 16 and 17 then wait for it. Fix the cause and run `apply` again. Already installed with SimHub only? The control window's **Motion output** card has **Install YawVR GameLink** (early alpha: it shows the warning and the outstanding issues first). The card's routing then chooses motion, haptics only or off per program. Details, first runs and the GameLink profile: [YAWVR.md](YAWVR.md).

If a step says "permission denied", PowerShell was not elevated: run the `-Apply` line again **as administrator** with the same account.

**More than one RSI Launcher, LIVE folder or SimHub?** `-Apply` shows a numbered menu (Enter = the one marked `*`, `q` = cancel). The choice is saved in `%APPDATA%\sc-motion\config.json`, together with this folder's location (for updates); the launcher and the verifier use it. To choose again: add `-Select`. To name a folder directly: `-SimHubDir 'D:\SimHub'`, `-RsiLauncher '…\RSI Launcher.exe'`, `-LiveDir '…\LIVE'`.

## 7. SimHub: select the game, then tune it for your platform

1. Start SimHub.
2. In SimHub's game list, **select "Star Citizen"** once. With another game selected, SimHub shows "Waiting for data" and the platform gets nothing (the launcher warns about this).
3. **Motion tab.** Set up your motion profile for Star Citizen: which axes drive the platform, intensity, smoothing, limits and crash protection. **These values are yours to choose for your platform**: the bridge sends the game's values unshaped and never scales them for you. Start low.
4. **Motion haptics** (Motion tab): Engine vibration, Traction loss and Suspensions are available for Star Citizen. Set their gain and smoothing yourself. (Touch down is shown as not available; known open item.)
5. **Bass shakers (optional).** In ShakeIt Bass Shakers, add two **Custom Effects**, mode Front/Rear, formula type NCalc:
   - **"SC Low"** (~30 Hz): front left/right `[SCHaptics.Shaker1.Low]`, rear left/right `[SCHaptics.Shaker2.Low]`;
   - **"SC High"** (~50 Hz): front `[SCHaptics.Shaker1.High]`, rear `[SCHaptics.Shaker2.High]`;
   - both: high frequency off, gamma 1, threshold 0, minimum force 0.

   ShakeIt only runs while SimHub shows the game as connected. The plugin's own page in SimHub (left menu, **SC Haptics**) shows which `effects.json` it loaded.

## 8. Verify

With the game, SimHub and the pipeline closed:

```powershell
py -3 $env:USERPROFILE\sc-motion\sc_verify_win.py
py -3 $env:USERPROFILE\sc-motion\sc_verify_win.py --live
```

`--live` starts the capture server and bridge briefly without the game and checks the certificate the game will see, the packets SimHub will receive (against the registered game definition) and the copy for the haptics plugin. SimHub must be closed, so nothing can reach the platform. [VERIFY.md](VERIFY.md) explains every line.

**What a good result looks like.** Each run ends with `RESULT: PASS` and `0 warn, 0 fail`, followed by the path of a report file in `%USERPROFILE%\lm_capture\verify`. The number of `pass` and `info` lines can differ from machine to machine.

- **INFO lines are normal.** With nothing running you will see `game no, SimHub no, pipeline no`, and `motion hardware none` if you did not choose a platform in installer step 12.
- **`--live` adds these checks, all PASS:** capture server listening on `127.0.0.1:61666`; TLS self-test (the server validates against the game's certificate); bridge listening on UDP 61700; bridge → SimHub packet answered (with the bundled game definition, 522-byte packets, motion values all zero because no game is running); and the copy for the plugin received byte for byte.
- **YawVR GameLink installed:** three more rows (GameLink plugin, YawVR tap, active output). With YawVR only, the SimHub rows become one INFO line.
- Any `WARN` or `FAIL`: see [VERIFY.md](VERIFY.md), fix it, and run again. If it will not clear, open an Issue and paste the full output.

## 9. Start

Start the pipeline **from the Start menu: Motion Bridge Control** (installer step 13): a window with a card for each part (updates, motion bridge, SimHub, RSI Launcher, logs) and buttons instead of prompts. It runs the same steps as below; the rig check is a checklist instead of the Enter key. Guide: [CONTROL-WINDOW.md](CONTROL-WINDOW.md). Keep it open while you play; closing it stops the bridge.

That is the **only** Start menu entry (0.3.1). The older entry **Start StarCitizen - Motion Enabled** is moved out of the Start menu (to `%USERPROFILE%\sc-motion\legacy`, not deleted) by the installer, by an update and when Motion Bridge Control opens, because starting both made them fight over the bridge. Without Motion Bridge Control (no PySide6) the installer still makes the old entry. The terminal launcher stays available as `%USERPROFILE%\sc-motion\Start-SCMotion.cmd` (described below); never run it while Motion Bridge Control is open.

The terminal launcher opens its own PowerShell window. Do not start it from another window, and leave that window open while you play.

**Steps 1 to 6 below are the stages you will see running in that window**, in this order:

1. update check ([UPDATING.md](UPDATING.md)): one line when you are up to date; a pause only when a newer release exists;
2. certificate check, capture server, TLS self-test, bridge, zero-frame self-test;
3. SimHub starts; the launcher warns if its game is not Star Citizen;
4. **rig pause**: bring up your platform in its start order, check SimHub shows the controller connected, then press Enter in that window;
5. the RSI Launcher opens; start the game from it;
6. thirty seconds after the game exits, the pipeline stops. The RSI Launcher and SimHub stay open.

**Star Citizen already running when you start or stop?** The game connects to the capture server only once per game session. So with the game running, the launcher asks `[k]eep / [r]estart / [q]uit` (the control window asks the same with buttons): **keep** (the default) leaves the running capture server alone and starts only what is missing; **restart** gives a fresh capture server, but the game will not send motion again until you restart the game.

**Bug report:** the control window's Logs card → **Collect logs** puts every log into one folder and a zip (no certificates or keys). Attach the zip to a GitHub issue instead of pasting single files.

> **NOTE: If the plugin or pipeline crashes** and leaves processes running, clear them with: `py -3 $env:USERPROFILE\sc-motion\sc_start_win.py stop`

## 10. First run with the platform

Follow this for the first run, and again after any update that warns that platform movement values have changed. E-stop within reach, one change at a time:

1. **Nobody in the rig, motion power OFF, SimHub motion OFF.** Start the launcher, fly briefly, and watch SimHub's telemetry for the "Star Citizen" game move.
2. **Motion power ON, still nobody in the rig.** Fly again; watch the platform.
3. **Only then a person.**

**After the first session**, run this command in PowerShell and compare the output with the lines below to confirm the plugin is working. If the output does not match, submit an Issue report and paste in the PowerShell output.

```powershell
py -3 $env:USERPROFILE\sc-motion\sc_verify_win.py --last-session
```

Expected PASS lines: `game connected`, `telemetry arriving`, `vehicle frames (ev3)` with a large count (connector 2.0; with 1.0.0.20036 "stream end" says the connector sent Stop), `bridge saw you seated with motion`.

## 11. Later

- **Updates:** the launcher offers them ([UPDATING.md](UPDATING.md)). Keep the folder from section 2.
- **After a Star Citizen or D-BOX update (certificate):** a game or D-BOX update can replace your certificate with D-BOX's original in one or more copies of `livemotion.crt`. The launcher checks the certificate at every start (the "certificate check" line) and, on a FAIL, asks whether to abort or continue without motion. Repairing the certificate writes under `C:\ProgramData\D-BOX`, so it needs an administrator PowerShell; the launcher's normal window is not elevated. To repair it, close the game and run these in a PowerShell **as administrator** with your normal Windows account:

  ```powershell
  py -3 $env:USERPROFILE\sc-motion\sc_cert_win.py lmcert check
  py -3 $env:USERPROFILE\sc-motion\sc_cert_win.py lmcert repair
  ```

  `repair` puts your certificate back into every copy, with backups. It also creates a copy the update deleted (the connector folder is still there but its `livemotion.crt` is gone). Then run the verifier with `--live` (section 8). The SC Haptics plugin does not touch certificates. If the launcher offers **[r]epair** in a normal (not elevated) window, it answers "no permission" and prints the command to run as administrator.
- **`lmcert check` says `copy missing` for both copies on a fresh install, and the verifier showed `livemotion.crt.orig` FAIL:** newer HaptiSync installs contain no `livemotion.crt` at all, so there is no D-BOX original to keep. From this version on, step 4 says `not needed`, `lmcert repair` (administrator PowerShell, as above) creates both copies from your `lm.crt`, and the verifier shows that line as INFO. Going back to D-BOX's own Motion Engine on such a PC means reinstalling HaptiSync.
- **Installer shows `7 footprint TODO` after an update:** the plan line names each copy the connector reads, for example `LiveMotionConnector missing, StarCitizen custom`. Run the installer's apply in an administrator PowerShell (or `lmcert repair` as above); it creates the missing copy, and the plan shows `7 footprint DONE`. A D-BOX update may also add new folders under `LiveMotion` (for example with empty `dbxLive*.dll` files). Leave them alone; the bridge does not use them.
- **Error logs:** a run that had an error or a crash leaves a plain-English log in `%LOCALAPPDATA%\sc-motion\logs` (the 5 newest). `py -3 $env:USERPROFILE\sc-motion\scm_errlog.py list`, then `... show 1`. Your user folder is written as `~`, so a log can be shared as it is.
- **Certificate tools:** `py -3 $env:USERPROFILE\sc-motion\sc_cert_win.py lmcert status`. All commands work: `check`, `selftest`, `repair`, `footprint all`, `new`, `activate`, `rollback` (run the writing ones elevated).
- **Your effects:** `%USERPROFILE%\sc_haptics\effects.json`; the plugin reloads it within a second. To use another file, set the user environment variable `SC_HAPTICS_CONFIG` to its full path and restart SimHub.

## How the Windows package differs from Linux

| Linux | Windows |
|---|---|
| process list from `/proc` | `winproc.py` (PowerShell `Get-CimInstance`) |
| ports from `/proc/net` | `winproc.py` (`netstat -ano`) |
| Wine launch | native `.exe` |
| `sc_start.py` | `sc_start_win.py` (same order and checks, reusing `sc_start.py`'s helpers) |
| `python3 ~/sc_lmcert.py …` | `py -3 sc_cert_win.py lmcert …` |
| Wine prefix search and menu | `winlocate.py`: finds every RSI Launcher, LIVE folder and SimHub |

## 12. Uninstall

Settings → Apps → **Motion Bridge Control** → Uninstall, or the Start menu entry **Uninstall Motion Bridge Control** (by hand: `py -3 %USERPROFILE%\sc-motion\sc_uninstall_win.py`). It first lists everything it will do and asks; nothing changes before you confirm. Quit Star Citizen and close SimHub, Motion Bridge Control and the MFD (window and configurator) first: the uninstaller refuses while one of them runs and says which.

**Only the MFD:** Motion Bridge Control's MFD card → **Remove MFD2…** (or **Remove MFD…** for the old MFD 0.4). Its settings are kept.

| Part | What the uninstaller does |
|---|---|
| D-BOX's `livemotion.crt` copies | every copy that holds your certificate gets D-BOX's original back (`%USERPROFILE%\livemotion.crt.orig`); a copy that D-BOX never had (newer HaptiSync ships none) is moved to the backup folder. D-BOX's connector folders stay |
| SimHub | the SC Haptics plugin (`SCHaptics.dll`), the "Star Citizen" game definition and its registration are moved to the backup folder. SimHub's own settings, profiles and ShakeIt effects are not touched |
| Start menu | "Motion Bridge Control", "Start StarCitizen - Motion Enabled" and "Uninstall Motion Bridge Control" are removed |
| add-ons | each installed add-on's own remove step runs (for the MFD: its "Start StarCitizen - Motion + MFD" and other entries), then `%LOCALAPPDATA%\sc-motion\addons` is deleted |
| program files | `%USERPROFILE%\sc-motion` and the program folder (`%USERPROFILE%\SC-Motion-Haptic-Bridge`) are deleted; the entry in Settings → Apps is removed |
| your settings (only if you choose it) | `effects.json` (`%USERPROFILE%\sc_haptics`), saved choices and add-on settings (`%APPDATA%\sc-motion`), the connector vault and download cache (`%LOCALAPPDATA%\sc-motion`), your certificate pair (`lm.crt`, `lm.key`, `lm_certs`), update backups |
| your logs (kept unless you answer **y** to "Also delete your logs?", or `--remove-logs`) | error logs (`%LOCALAPPDATA%\sc-motion\logs`), Collect-logs zips (`%LOCALAPPDATA%\sc-motion\collected-logs`), setup logs and reports (`%LOCALAPPDATA%\sc-motion\setup`), run logs (`%USERPROFILE%\lm_capture`). Collect-logs zips that an older version kept in the program folder's `logs` are moved to `collected-logs` first |
| never | Python, PySide6 and the other Python modules, the .NET SDK, OpenSSL, SimHub, D-BOX HaptiSync Center, Star Citizen |

The backup folder `%USERPROFILE%\sc_motion_uninstall_backup\<time>\` keeps what was moved out of D-BOX's and SimHub's folders (with `manifest.json`); delete it when you no longer need it. If you set D-BOX's Motion Engine service to Manual (section "Port 61666"), set it back to Automatic if you want to use D-BOX's own motion again.
