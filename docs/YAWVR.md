# YawVR GameLink output (testing branch, not tested on a seat)

> **Nobody has run this on a YawVR simulator, or on the YawVR Emulator, yet.** Checked in YawVR
> GameLink 2.0 (Steam) on a clean Windows 11 PC without a seat (0.2.3-alpha.yawvr.3): GameLink
> loads the plugin and lists "Star Citizen (SC Motion Bridge)", the plugin receives telemetry on its
> port, and simulated Star Citizen telemetry moves the inputs in GameLink's Input Monitor in the
> expected directions. How a seat moves from that is still untested. A YawVR seat rotates a person.
> Treat every first run as a test, follow [First runs](#first-runs) and keep the E-stop within
> reach. Report what you see (issues welcome).

## What it adds
- A **YawVR GameLink plugin** (`plugin/yawvr`, a .NET 8 DLL) that gets Star Citizen telemetry from
  the bridge on a **free add-on tap port (UDP 61705)**. The bridge does not need a new port.
- An installer choice: motion outputs **simhub** (as before), **yawvr** or **both**.
- **One motion output at a time**: SimHub *or* YawVR, switched while everything runs, by command
  (`sc_output.py`) or with the control window's **Motion output** card.

```
capture server -> UDP 61700 -> tee ---> 61702 bridge -> 30777 SimHub motion   (only while SimHub is active)
                                  |---> 61705 YawVR GameLink plugin           (only while YawVR is active)
                                  |---> 61701 SC Haptics shakers              (always)
                                  '---> 61704 MFD and other add-ons           (always)
```

## Requirements
- **YawVR GameLink** (Steam app 3376270). On Linux it has to run under Proton or Wine.
  **Whether GameLink runs on Linux at all is unknown.** One Wine user could not start it, even after
  installing the .NET 8 Desktop Runtime. Try GameLink with the YawVR Emulator before anything else.
- **dotnet SDK 8**, used to build the plugin against your GameLink's own `YawGLAPI.dll`.
  Linux: `sudo pacman -S --needed dotnet-sdk`. Windows: `winget install Microsoft.DotNet.SDK.8`.
- A YawVR simulator, or the **YawVR Emulator** (Windows build, or the Android app) for testing.
- **yawvr only:** SimHub is not needed. The bridge then uses the repository's copy of the game
  definition. Without SimHub there are no SC Haptics shaker effects.

## Install
Close GameLink and SimHub, then run the installer's apply. It asks for the motion outputs once.

| | Linux | Windows |
|---|---|---|
| choose and install | `python3 setup/linux/sc_motion_install.py apply --outputs both` | `py -3 setup\windows\sc_install_win.py apply --outputs both` |
| change the choice later | `... outputs simhub\|yawvr\|both`, then `apply` | same |
| ask again | `apply --select` | `apply --select` |

The YawVR steps (Linux 11–13, Windows 14–16) do three things:
- They find GameLink. The installer looks at env `SC_GAMELINK_DIR`, then the saved folder, then every Steam library. GameLink's folder must hold `YawGLAPI.dll`.
- They build the plugin and copy `ScMotionYawVR.dll` into GameLink's `Gameplugins` folder. An older copy goes to `~/sc_yawvr/backup`.
- They write the tap file `taps.d/motion/yawvr.json` (`{"name": "yawvr", "port": 61705, "motion": true}`) and the active output (`motion_output.json`). Motion taps sit in the `motion` subfolder because versions without the YawVR output (the releases, 0.2.3-alpha and older) read only `taps.d/*.json` and do not know `"motion"`: going back to such a version would otherwise send motion to YawVR **and** SimHub. 0.2.2-alpha.yawvr.1 / .2 wrote the file to `taps.d/yawvr.json`; it still works there, and the launcher (before every bridge start), every update / rollback and the installer's `apply` move it.

Removing YawVR from the choice and running apply renames the tap file aside. The DLL stays in GameLink, but it gets no telemetry.

The tee reads the tap files when it starts, so restart the bridge after installing.

## Switch the motion output
```
python3 ~/sc_output.py            # what is installed and what is active
python3 ~/sc_output.py yawvr      # motion to YawVR only (SimHub ramps to rest)
python3 ~/sc_output.py simhub     # motion to SimHub only (the YawVR plugin ramps to 0)
python3 ~/sc_output.py off        # no motion output at all
python3 ~/sc_output.py toggle     # simhub <-> yawvr
```
On Windows use `py -3 %USERPROFILE%\sc-motion\sc_output.py ...`. The control window has the same switch on its **Motion output** card, and it asks first while Star Citizen runs.

What happens after a switch:
- The running bridge reads the setting within 0.25 s.
- It then sends motion to **neither** output for 1.0 s, so the old platform has ramped to rest.
- Then it sends to the new output, which fades in over 0.5 s once you are in a pilot seat.

The launcher's self-test checks the path of the output that is active when it starts. If SimHub is active, it checks the bridge's packets on UDP 30777, as before. If YawVR is active, it checks the tee's copy on the YawVR tap port. That test runs only while GameLink's plugin is not listening yet, so the test frames reach no simulator: start the plugin after the launcher says the self-test passed. If the output is off, the self-test is skipped.

The shakers and the MFD keep getting telemetry in every mode. Switching to an output that is not installed is refused. A broken settings file means **off**: the bridge never guesses which platform to move.

## In GameLink
1. Start GameLink and pick **Star Citizen (SC Motion Bridge)**.
2. In the plugin settings, the port is 61705 (the installer's tap port). Change it there only if the
   installer said it used another one.
3. Start the bridge launcher (it starts the game). Press **Start Plugin** after the launcher's self-test has passed (while the plugin listens, the launcher skips its YawVR test).
4. Open the **Input Monitor**:
   - `Connected` is 1 while telemetry arrives. That happens only while YawVR is the active output.
   - `Active` is 1 only in a pilot seat.
   - `VibAmp` jumps when you fire.

The plugin starts nothing itself: it has no Steam id and no process name.

### Inputs (fixed order; new ones are only ever added at the end)
| # | Input | Unit / meaning |
|---|---|---|
| 0–2 | YawRate, PitchRate, RollRate | deg/s. Yaw right +, pitch **nose down** +, roll right + (the bridge's verified signs) |
| 3 | YawDelta | deg = yaw rate × 20 ms. Meant for a yaw component of type *Incremental* |
| 4 | Heading | deg −180..180, the integrated yaw rate (drifts; reset with the RecenterYaw feature) |
| 5–7 | Surge, Sway, Heave | m/s², not scaled, 0 when landed (the bridge's landed gate) |
| 8–11 | VelForward, VelLateral, VelUp, Speed | m/s |
| 12–18 | Active, Gain, Landed, Gear, EnginesOn, Vtol, Connected | state values (0..1) |
| 19–20 | VibAmp, VibFreq | 0..100 and Hz: the strongest SC Haptics effect right now |
| 21… | fx_guns, fx_boost, … | each SC Haptics effect, 0..100 (from effects.json) |

The motion values follow the bridge's rules:
- The seat gate: only in a pilot seat, with a 0.5 s fade in and out.
- The stale ramp: no frames for 0.3 s, then a 0.5 s ramp to 0.
- The glitch hold: |a| > 300 m/s².

Vibration uses the same effects engine and `effects.json` as the SC Haptics SimHub plugin. The YawVR plugin reloads that file when it changes.

### Default profile (a starting point, untested)
| Output | From | Settings |
|---|---|---|
| Yaw | YawDelta, Incremental | **off**: turn it on after checking direction and scale |
| Pitch | PitchRate × 0.25 + Surge × 0.5 | limits 15° / 10°, smoothing 0.3 |
| Roll | RollRate × 0.25 + Sway × 0.5 | limits 15° / 10°, smoothing 0.3 |
| Vibration (output 3) | VibAmp × 1 | |
| Vibration frequency (output 4) | VibFreq × 1 | |

Directions on a YawVR seat are not known yet. Use **Inverse** on a component when it moves the wrong way. Output 3 = vibration amplitude and 4 = vibration frequency is *Probable*, based on YawVR's own game profiles. Tuning is yours: change the profile in **Motion & Vibration**.

## First runs
1. **Emulator first.** Use the YawVR Emulator instead of the seat and check the following in the Input Monitor and on the emulator's model:
   - inputs move only while you are seated in a pilot seat
   - the directions are right
   - nothing moves while SimHub is the active output
   - a switch hands over cleanly
2. **Simulator, nobody in the seat.** E-stop in reach, then repeat the checks.
3. **Then a person.** Start with low multipliers and limits.
4. Turn Yaw on only after steps 1–3. Check one 90° turn in game against the seat.

## Known gaps (testing branch)
- **GameLink may show "Main Dispatcher unhandled exception! log: crashlog.txt" while its window
  opens.** Close it and start GameLink again. It is rare: on the test PC once in 33 starts with
  this plugin installed (0 in 33 without; too few to tell whether the plugin makes it more likely).
  The error is inside GameLink's own plugin loading (`crashlog.txt` shows `System.InvalidOperationException:
  Collection was modified` in `GameLink_WPF.ProcessWatcher`); no plugin code is in it. If it happens
  often for you, please attach GameLink's `crashlog.txt` to an issue.
- Untested on YawVR hardware and the Emulator. Proton/Wine support for GameLink is unknown.
- `YawGLAPI.dll` is assumed to be in GameLink's folder (or up to 3 levels below). If the installer
  cannot find it, set `SC_GAMELINK_DIR`, or build by hand:
  `dotnet build plugin/yawvr/src/ScMotionYawVR.csproj -c Release -p:GameLinkLib=<folder with YawGLAPI.dll>`.
- How GameLink's *Incremental* type adds up `YawDelta` (per GameLink tick or per update) is not
  documented. Scale it with the multiplier.
- The verifiers (`sc_motion_verify.py`, `sc_verify_win.py`) check the YawVR plugin, the tap file and the
  active output, but on a yawvr-only install they may still warn about SimHub.
- The tee reads the tap files only when it starts.
- An update does not rebuild the YawVR plugin. After an update that changes `plugin/yawvr` or `plugin/src/Effects.cs`, close GameLink and run the installer's `apply` again (step yawvr-plugin shows TODO).
- GameLink loads plugins with MEF and reads the plugin's `Version` metadata as a decimal number (one dot only); `tests/test_yawvr_metadata.py` guards it.
