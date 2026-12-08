# SC-Motion-Haptic-Bridge

[![Buy Me a Coffee](https://img.shields.io/badge/Buy%20me%20a%20coffee-support-FFDD00?logo=buymeacoffee&logoColor=black)](https://www.buymeacoffee.com/dmuser15)

Star Citizen motion telemetry → SimHub → your motion platform and bass shakers, on **Linux** (CachyOS / Arch, Wine) and **Windows**.

> **0.3.0, early release.** Linux is in daily use with a motion platform and bass shakers and is the version this release was tested on in game.
>
> **Windows: tested less — use at your own risk.** The setup program, Motion Bridge Control, the uninstaller and the MFD were tested on a clean Windows 11 PC (virtual machine) and by Windows testers, but not yet with a motion platform in game on Windows. **This release changes platform movement values (SimHub now gets a yaw heading).** Follow the first-run safety procedure below, start with very low SimHub motion settings, and please report problems.

The pipeline ends at SimHub, so **any motion platform SimHub supports works**; you connect and tune it in SimHub as usual. Nothing here depends on one manufacturer.

## What's new in 0.3.0

- **A setup program** for Windows and Linux (**SC-Motion-Setup**): download, start, press Next. It installs what is missing, downloads and installs the bridge, verifies it and tests the connection without the game. Run it again to repair or update.
- **Motion Bridge Control** (the window, formerly "control window") on Windows and Linux, with an **uninstaller** on Windows (Settings → Apps).
- **A working D-BOX connector for new users**: HaptiSync's 3.x connector does not work with the bridge; **Get connector from D-BOX…** fetches a working one from D-BOX's own download.
- **Yaw for SimHub**: the bridge sends the ship's heading, so platforms with yaw can use it (map Yaw in your SimHub profile).
- **MFD2**, the new multi-function display add-on (touch screen, Stream Deck, monitor; buttons send the game's keys): **Install MFD** on the MFD card, **Remove MFD2…** to take it off again.
- Logs survive an uninstall unless you ask, and **Report a problem** collects every log in one zip.

Full list: [CHANGELOG.md](CHANGELOG.md).

## How it works

Star Citizen sends motion telemetry through D-BOX's LiveMotion connector, a DLL the game loads from D-BOX's free HaptiSync Center software. The connector speaks gRPC over TLS to `127.0.0.1:61666`.

This project puts a small receiver on that port and forwards the data to SimHub. The game and D-BOX's software are not modified. **The only file changed is D-BOX's trust certificate data file** (`livemotion.crt`, in D-BOX's folders), so that the connector accepts the local receiver. Uninstalling puts D-BOX's originals back: Windows **Settings → Apps → Motion Bridge Control → Uninstall** (or the Start menu entry **Uninstall Motion Bridge Control**); Linux: the menu entry **Star Citizen - Remove Motion Setup**.

```
Star Citizen ── D-BOX connector (unchanged)
      │  gRPC + TLS, 127.0.0.1:61666
      ▼
SC_Motion_Server.py  capture server: decodes events, sends JSON per event
      │  UDP 61700
      ▼
lm_simhub4t.py tee ──► lm_simhub4.py bridge (100 Hz, seat gate, vehicle name) ──► SimHub game "Star Citizen" ──► Motion tab + Motion haptics ──► your platform
                   ├─► SimHub plugin "SC Haptics" ──► ShakeIt "SC Low" / "SC High" ──► bass shakers
                   └─► optional add-on taps (UDP 61704–61708, 61720–61739), receive-only copies
```

Two ways to start it, both running the same steps in the same order (update check, certificate check, capture server and TLS self-test, tee and bridge with a zero-frame self-test, add-ons, SimHub with an active-game warning, a rig pause while you bring the platform up, then the game; clean-up after the game exits):

- **Motion Bridge Control** (the window; called "control window" before 0.3.0): Windows Start menu **Motion Bridge Control**; Linux app menu **Motion Bridge Control** (or `python3 gui/sc_control.py` from your copy of this repository). Guide: [docs/CONTROL-WINDOW.md](docs/CONTROL-WINDOW.md).
- **Start StarCitizen - Motion Enabled** (Linux menu) / the Start menu shortcut (Windows): the terminal launcher, as before.

## Install

**Recommended: the setup program.** Download **SC-Motion-Setup.exe** (Windows) or **SC-Motion-Setup** (Linux) from the release page of **[v0.3.0](https://github.com/DMUSER15/SC-Motion-Haptic-Bridge/releases/tag/v0.3.0)** and start it. It checks what you have, offers a button for everything that is missing, downloads the bridge, installs it, verifies it and tests the connection without the game. Nothing to type. Run it again to repair.

Windows may say "Windows protected your PC" because the program is not code-signed: press **More info → Run anyway**. The release page lists the program's SHA256 if you want to check the download.

**Coming from 0.2.x?** Run the 0.3.0 setup program: it offers **Upgrade** (a fresh copy; your effects, settings and logs are kept). **Testing builds** (`…-alpha.installer.N`, `…-alpha.yawvr.N`) stay on their testing line: to move to the release, uninstall first, then install a clean copy with the 0.3.0 setup program. If anything looks wrong after an upgrade, do the same.

Close **Motion Bridge Control** before you install, update or uninstall: the setup program and the uninstaller wait until it is closed, because they replace the files it runs from.

**Which setup program?** Only X.Y.0 releases (0.3.0, 0.4.0, 1.0.0 …) come with a setup program. Smaller updates (0.3.1, 0.3.2 …) have none: install with the setup program of their X.Y.0 release, then open **Motion Bridge Control** and update there (Updates card). See [Updates](#updates-and-rollback).

Install by hand, step by step (advanced):

- **Linux (CachyOS / Arch):** [docs/INSTALL-LINUX.md](docs/INSTALL-LINUX.md)
- **Windows (tested less, see above):** [docs/INSTALL-WINDOWS.md](docs/INSTALL-WINDOWS.md)

Both installers start with a read-only plan, change nothing until every dependency is met, keep backups of everything they replace, and never overwrite your certificate pair or your effects.

**You need:** Star Citizen (RSI Launcher; on Linux via LUG-Helper), D-BOX HaptiSync Center (free; no D-BOX hardware needed), SimHub, Python 3 with `grpcio` and `protobuf`, OpenSSL, and optionally the .NET SDK to build the SC Haptics plugin. Motion Bridge Control also needs PySide6 (`sudo pacman -S --needed pyside6`; the Windows setup program installs it for you).

## Ship names and per-ship profiles

The bridge fills SimHub's **Vehicle id** and **Vehicle name** fields from the seat you enter, so SimHub's *Known Vehicles* list fills itself as you fly and motion profiles can be tied to ships:

| You are… | Vehicle id sent | Vehicle name sent |
|---|---|---|
| in a pilot or crew seat | the game's ship id, e.g. `AEGS_Gladius` | `AEGS Gladius` |
| not seated (on foot, EVA) | `SC_OnFoot` | `On Foot` |
| seated, but the game gave no name within 1 s | `SC_UnknownVehicle` | `Unknown Vehicle` |

The game definition installed with 0.3.0 declares both fields (and **Yaw**), so SimHub's *Known Vehicles* list fills itself from the first flight. The bridge keeps a list of vehicles it has seen (with size and kind) in `~/.config/sc-motion/vehicles_seen.json`; `python3 ~/lm_simhub4.py vehicles` prints it.

A seat with no profile of its own uses your default Star Citizen profile.

## Updates and rollback

Motion Bridge Control and the terminal launcher check GitHub for a newer release each time they start.

- **Patch releases (0.3.1, 0.3.2 …)** are installed in place, from the Updates card of Motion Bridge Control (or the launcher's prompt).
- **A new X.Y.0 release (0.4.0, 1.0.0 …)** may need new install steps, so it is not installed in place: Motion Bridge Control shows "needs the new setup program" with a link to its release page. Download that setup program and run it; it keeps your effects, settings and logs.

 When you are up to date they print one line and carry on; they pause only when an update exists, show exactly which files would change, and replace only those. They never touch your effects, SimHub's settings and profiles, or your certificates. If an update changes anything that shapes platform movement, they say so clearly and ask you to type YES and re-check your SimHub motion settings.

**This release changes the motion path, so you will see that warning.**

New: `python3 ~/sc_start.py rollback` (Windows: `sc_start_win.py rollback`) undoes the newest update from its backup. Details: [docs/UPDATING.md](docs/UPDATING.md).

## YawVR (testing branch, untested)

This branch (`yawvr-testing`) adds a YawVR GameLink output (not tested on a seat) to 0.3.0: install SimHub, YawVR or both, and switch between them while running (one at a time). Read [docs/YAWVR.md](docs/YAWVR.md) first. **One GameLink profile by default; one profile per vehicle class is an opt-in with a warning** (it can give unexpected, possibly intense motion), with **Back to a single profile** to roll back. Checked in YawVR GameLink and an emulated GameLink (no seat); nobody has run it on a YawVR seat yet. Please send what did and did not work with **YawVR test report…** (Motion output card). Releases do not contain it.

## Add-ons

**[SC-MFD-Motion-Addon](https://github.com/DMUSER15/SC-MFD-Motion-Addon)** is the first add-on: **MFD2**, a multi-function display on a touch screen, a Stream Deck or a second monitor (flight, systems, combat pages; buttons send the game's keys). Install it from Motion Bridge Control's MFD card (**Install MFD**), then press **Restart motion** so it starts; the card has the **MFD2 configurator** and **Remove MFD2…** to uninstall it (its settings are kept). The older Python MFD 0.4 stays available for a rollback: `addon install mfd`.

Optional add-ons (for example a cockpit display) receive a read-only copy of the telemetry on their own UDP port ("taps") and read the field database in `telemetry/sc_fields.json` to know what each value means. Install, update, roll back or remove them with `python3 setup/linux/sc_motion_install.py addon …` (Windows: `setup\windows\sc_install_win.py addon …`); every file is checked against the add-on's `release.json` first. An add-on never changes what the bridge sends to SimHub. Set `SC_START_NO_ADDONS=1` to start without them, or `LM_TEE_TAPS=0` to switch taps off in the tee.

## Tuning is yours

The bridge sends the game's values **unshaped**. Every value that reaches your platform (axes, intensity, smoothing, limits, motion scaling, crash protection, Motion haptics gains) is set by you in SimHub, for your platform. Start low.

Vibration effects have per-effect sliders as well as an overall Master slider for gain on all effects.

## Safety

This drives a powered motion platform, which can injure.

- Keep the E-stop within reach.
- First run, after this update, and after any update that warns that platform movement values have changed:
  1. Nobody in the rig, motion power OFF, SimHub motion OFF; check the numbers in SimHub.
  2. Motion power ON, still nobody in the rig.
  3. Only then a person.
- SimHub's crash protection is an acceleration threshold; it may not cover every channel (rotation rates in particular). Set limits conservatively.
- **Windows users:** motion on Windows has been tested less than on Linux. Treat your first Windows starts as first runs.

You use this software at your own risk (see the licence: no warranty).

## Disclaimer

- **Not affiliated** with, endorsed by or supported by Cloud Imperium Games / Roberts Space Industries (Star Citizen), D-BOX Technologies, or SimHub. All trademarks belong to their owners.
- **It changes a D-BOX data file.** Each copy of D-BOX's `livemotion.crt` in the game prefix (Linux) or in `C:\ProgramData\D-BOX` (Windows) is replaced by your own certificate, with backups. Nothing else of D-BOX's or the game's is modified, patched or injected into, and neither D-BOX's private keys nor the game's credentials are used.
- **Terms of service and anti-cheat: unknown.** Whether replacing that certificate file is acceptable under RSI's or D-BOX's terms, or to Easy Anti-Cheat, is **unknown**. The project uses only the game's own motion output and touches no game file or memory, but no one can promise how a third party will judge it. Decide for yourself.
- The capture server implements the message schema it needs to talk to the connector (written by hand in `tools/motion_schema.py`). Whether publishing this description is acceptable to D-BOX or RSI is also unknown.

## Repository layout

| Folder | Contents |
|---|---|
| `scripts/` | Runtime scripts: launcher, capture server and its schema, tee and bridge, effects engine, certificate tools, plugin installer, clean-up, add-on taps. On Linux they are linked into your home folder; Windows copies them to `%USERPROFILE%\sc-motion`. |
| `gui/` | Motion Bridge Control, the window (Linux and Windows; PySide6). |
| `plugin/` | SC Haptics SimHub plugin source and `effects.default.json`. |
| `config/` | `effects.json` (your effects; never overwritten by updates) and `simhub/Star Citizen.simdef` (SimHub's game definition, installed by the installers). |
| `telemetry/` | `sc_fields.json`, the field database (what each telemetry value is, its unit and how sure we are). |
| `setup/` | Installers and verifiers for Linux and Windows, shared helpers, the update check and rollback, the add-on installer, and the D-BOX installer workarounds for Wine. |
| `tools/` | The link map and helpers used by the installers, the schema generator and the field-database checker. |
| `docs/` | Install guides, Motion Bridge Control, updates, verification, architecture. |
| `release.json` | This release's version and the sha256 of every file (used by the update check). |

## Uninstall

- **Windows:** Settings → Apps → **Motion Bridge Control** → Uninstall (or the Start menu entry **Uninstall Motion Bridge Control**). Close Motion Bridge Control, SimHub and the MFD first. It puts D-BOX's certificate files back, removes the SC Haptics plugin and the Star Citizen game definition from SimHub, installed add-ons (MFD), the Start menu entries and the program folders. You choose whether your settings (effects, saved choices, your certificate, logs) are removed too. Python, the .NET SDK, OpenSSL, SimHub and D-BOX HaptiSync Center stay installed (other programs may use them). What it moved out of D-BOX's and SimHub's folders is kept in `%USERPROFILE%\sc_motion_uninstall_backup\`.
- **Linux:** the menu entry **Star Citizen - Remove Motion Setup** (`python3 ~/sc_motion_clean.py apply`).

## Reporting a bug

In the setup program (any page) or Motion Bridge Control (Logs card), use **Report a problem** / **Collect logs**: one zip with every log (bridge, capture server, SimHub, the game's connector log, installer and verifier). The setup program also opens a new GitHub issue with your version and the failed step filled in; drag the zip onto it. Please don't send screenshots of logs. The zip can contain your Star Citizen handle and your PC's name; your home folder is written as `~`, and certificates and keys are never included. GitHub issues are public.

## Support

This is a free, unofficial hobby project. If it is useful to you and you want to say thanks, you can [buy me a coffee](https://www.buymeacoffee.com/dmuser15). Entirely optional: everything here stays free and GPL-3.0, and support buys no warranty or priority.

## Licence

GPL-3.0 ([LICENSE](LICENSE)).
