# YawVR GameLink output (EARLY ALPHA, not tested on a seat)

> **0.3.1:** install it from Motion Bridge Control → Motion output → **Install YawVR GameLink**. The button shows
> the early-alpha warning and the [outstanding issues](#known-issues) and installs only after you tick that you
> have read them. Then the [routing switch](#routing-which-program-gets-motion-and-haptics) chooses, per program,
> motion, haptics only, or nothing.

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
- **Routing per program** (0.3.1): SimHub gets *motion + shakers*, *shakers only* or *off*; GameLink gets *motion +
  vibration*, *vibration only* or *off*. Switched while everything runs, by command (`sc_output.py`) or with the
  control window's **Motion output** card. **Motion goes to one program at a time**; haptics (shakers and GameLink
  vibration) can be on for both.

```
capture server -> UDP 61700 -> tee ---> 61702 bridge -> 30777 SimHub motion   (SimHub: motion)
                                  |---> 61701 SC Haptics shakers              (SimHub: motion or shakers only)
                                  |---> 61705 YawVR GameLink plugin           (GameLink: motion or vibration only)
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
| **0.3.1: after an update, no setup program** | control window → Motion output → **Install YawVR GameLink** | same |

The button (0.3.1) first shows the **early-alpha warning** and the **outstanding issues** (the same list as
[Known issues](#known-issues)); **Install** is enabled only after you tick that you have read them. It then runs the
same three steps for an install that has only SimHub and adds YawVR next to it (plugin **0.4.0-alpha**). SimHub keeps
motion until you change the routing. With an older plugin installed (0.3.x) the button reads **Update YawVR GameLink
plugin** (rebuild only; GameLink closed). Tick "Start with the bridge: YawVR GameLink" on the Motion bridge card
to have GameLink start after the bridge self-test (through Steam).

The YawVR steps (Linux 11–13, Windows 15–17) do three things:
- They find GameLink. The installer looks at env `SC_GAMELINK_DIR`, then the saved folder, then every Steam library. GameLink's folder must hold `YawGLAPI.dll`.
- They build the plugin and copy `ScMotionYawVR.dll` into GameLink's `Gameplugins` folder. An older copy goes to `~/sc_yawvr/backup`.
- They write the tap file `taps.d/motion/yawvr.json` (`{"name": "yawvr", "port": 61705, "motion": true}`; if 61705 is taken, the first free port from 61720, which you then set in GameLink's plugin settings too) and the active output (`motion_output.json`). Motion taps sit in the `motion` subfolder because versions without the YawVR output (the releases, 0.2.3-alpha and older) read only `taps.d/*.json` and do not know `"motion"`: going back to such a version would otherwise send motion to YawVR **and** SimHub. 0.2.2-alpha.yawvr.1 / .2 wrote the file to `taps.d/yawvr.json`; it still works there, and the launcher (before every bridge start), every update / rollback and the installer's `apply` move it.

Removing YawVR from the choice and running apply renames the tap file aside. The DLL stays in GameLink, but it gets no telemetry.

The tee reads the tap files when it starts, so restart the bridge after installing.

## Routing: which program gets motion and haptics
0.3.1 (early alpha). Each program has its own choice:

**Motion goes to one program at a time**: choosing Motion for one moves the other to its haptics (shakers only /
vibration only). Haptics can be on for both.

| Program | Motion | Haptics only | Off |
|---|---|---|---|
| SimHub | **Motion + shakers**: bridge → SimHub motion, SC Haptics shakers | **Shakers only**: SimHub motion ramps to rest | nothing (no shakers either) |
| YawVR GameLink | **Motion + vibration**: the plugin moves the seat | **Vibration only**: the plugin gets telemetry but holds every motion input at 0 (plugin 0.4+) | nothing |

Quick buttons on the card: **SimHub** (SimHub motion, GameLink off), **GameLink** (GameLink motion, SimHub shakers
only), **Off** (no motion, shakers only). The two drop-downs and **Apply** set the rest, for example SimHub motion +
GameLink vibration only, or shakers and vibration with no motion at all.

```
python3 ~/sc_output.py set simhub=motion yawvr=haptics    # SimHub moves the rig, GameLink vibration only
python3 ~/sc_output.py set yawvr=motion                   # GameLink moves the seat; SimHub drops to shakers only
python3 ~/sc_output.py set simhub=haptics yawvr=haptics  # no motion; shakers + GameLink vibration
```

- **Motion on both is refused** (card, `sc_output.py`, `write_routes`). A settings file that asks for it anyway (hand
  edited) is read as SimHub motion + GameLink vibration only, and the verifier warns.
- **Hand-over:** a program whose motion turns **on** waits 1.0 s (shakers / vibration only meanwhile), then fades in;
  a program whose motion turns **off** stops at once; a program whose choice does not change is never interrupted.
- **Vibration only** works by a small `{"name": "sc_route", "motion": 0|1}` message the bridge sends the plugin
  before its posts. Plugin 0.3.x does not know it and would move the seat, so with an older plugin the bridge sends
  GameLink nothing in that mode, and the card and `sc_output.py` refuse it with the reason.
- Settings: `motion_output.json` holds `"routes"` plus `"active"` (the program with motion, or `off`) for older
  versions. The verifier shows a **motion routing** row; Collect logs writes the routing in `summary.txt`.

### The quick names (as before 0.3.1)
```
python3 ~/sc_output.py            # what is installed, what is active, and the routing
python3 ~/sc_output.py yawvr      # GameLink motion + vibration, SimHub shakers only
python3 ~/sc_output.py simhub     # SimHub motion + shakers, GameLink off
python3 ~/sc_output.py off        # no motion anywhere, SimHub shakers only
python3 ~/sc_output.py toggle     # simhub <-> yawvr
```
On Windows use `py -3 %USERPROFILE%\sc-motion\sc_output.py ...`. The card asks first while Star Citizen runs when a
program's motion turns on.

The launcher's self-test checks the path of the program with motion when it starts (SimHub when both have motion).
If SimHub has motion, it checks the bridge's packets on UDP 30777, as before. If only GameLink has motion, it checks
the tee's copy on the YawVR tap port. That test runs only while GameLink's plugin is not listening yet, so the test
frames reach no simulator: start the plugin after the launcher says the self-test passed. With no motion anywhere the
self-test is skipped.

The MFD keeps getting telemetry in every mode. Choosing a program that is not installed is refused. A broken settings
file means **no motion anywhere** (shakers kept): the bridge never guesses which platform to move.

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
| 21 | Class | plugin 0.2: motion class: 1 Small, 2 Medium, 3 Large, 4 Gravlev, 5 Ground, 6 OnFoot (0.2.1), 7–9 Ship1–Ship3 (0.2.2, overrides only); 0 only for a vehicle you set to None |
| 22 | ClassGain | 0..1, how far the current class has faded in |
| 23–29 | Small_YawRate, Small_YawDelta, Small_PitchRate, Small_RollRate, Small_Surge, Small_Sway, Small_Heave | the motion values while in a **small ship** (size 1–2), else 0 |
| 30–36 | Medium_… (same seven) | **medium ships** (size 3–4) |
| 37–43 | Large_… | **large ships** (size 5–6) |
| 44–50 | Gravlev_… | **gravlev** vehicles (Dragonfly, Nox, …) |
| 51–57 | Ground_… | **ground vehicles** (Ursa, Cyclone, ROC, …): data mapping not checked on a drive yet |
| 58–64 | OnFoot_… | 0.2.1: **on foot and power suits** (SimHub's On Foot profile); on foot the seat gate keeps them at 0 |
| 65–85 | Ship1_…, Ship2_…, Ship3_… | 0.2.2: **own-ship slots** (SimHub's per-ship profiles): only a ship you put in a slot with an override (`AEGS_Gladius=Ship1`) uses them; gain "Own ships gain %" |
| 86… | fx_guns, fx_boost, … | each SC Haptics effect, 0..100 (from effects.json). **Plugin 0.1 had these from 21, 0.2.1 from 65**: a profile row you made on an fx_ input needs its input picked again |

The motion values follow the bridge's rules:
- The seat gate: only in a pilot seat, with a 0.5 s fade in and out.
- The stale ramp: no frames for 0.3 s, then a 0.5 s ramp to 0.
- The glitch hold: |a| > 300 m/s².

Vibration uses the same effects engine and `effects.json` as the SC Haptics SimHub plugin. The YawVR plugin reloads that file when it changes.

### Single profile (default) and multiple profiles (opt-in), plugin 0.3.0
**One profile is the default.** The plain inputs (YawRate, PitchRate, RollRate, YawDelta, Heading, Surge, Sway, Heave)
carry the motion for every vehicle, exactly as plugin 0.1, and GameLink's default profile uses them (0.1's rows,
table below). Every class input (`Small_…` to `Ship3_…`) is 0. The input **Class** still shows the vehicle's class
(1 Small, 2 Medium, 3 Large, 4 Gravlev, 5 Ground, 6 On Foot, 7–9 own ships), so the class mapping can be checked in
the Input Monitor without anything moving differently.

**Multiple profiles (one set of rows per class) are an UNTESTED opt-in.** Motion Bridge Control → Motion output card →
**Use multiple profiles…**: it shows this warning and needs a typed `YES`:
> Each class moves the seat with its **own** rows. Settings copied or tuned for one class may not suit another: a
> class can give **unexpected motion that may be quite intense** (a large ship's rows on a small, agile ship, a
> crash, a gravlev vehicle). Test every class first with the Emulator or an empty seat, gains low, E-stop in reach.

Then the class inputs carry the motion and the plain inputs are **0**, so one profile never moves the seat twice: a
single-profile GameLink profile keeps the seat still, and you need a per-class profile (Motion profiles card →
Create GameLink profile from your own, or the starting per-class profile the opt-in writes to
`~/sc-motion-profiles/gamelink/`). The plugin reads the choice every second; a switch fades over 0.5 s.

**Back to a single profile** (same card) rolls back at any time: the plain inputs carry motion again, every class
input is 0, and the single starting profile is written to `~/sc-motion-profiles/gamelink/` for GameLink's import
(GameLink's own reset-to-default gives the same rows). Your profiles in GameLink are not touched.

The choice is the file `yawvr_profiles.json` in the `sc_haptics` folder of your home (next to `effects.json`).
Multiple profiles only with `"multiple_profiles": true` **and** `"accepted": "YES"`; no file, an unreadable file
or anything else = single profile. Command line:
`python3 setup/common/scm_yawvr.py profiles status|single|multiple` (Windows: `py -3 setup\common\scm_yawvr.py …`
in the bridge folder).

### Test report (what did and did not work)
Motion output card → **YawVR test report…**: twelve checks (Y01–Y12: plugin loads, Connected / Active, single-profile
directions, vibration, yaw, the Class input, multiple profiles, fades, own-ship slot, back to a single profile,
GameLink stability, output switch), each *worked / did not work / not tried* with a note, plus your simulator,
system and GameLink version. It writes `yawvr-test-report_<time>.zip` (answers, the YawVR files, GameLink's logs and
a Collect-logs zip) next to the Collect-logs output and offers the GitHub issue page: drag the zip into the issue.
Nothing is sent by the program. Without the window: `python3 setup/common/scm_yawvr_report.py` asks the same in a
terminal (`--list` prints the checklist).

### Motion classes (plugin 0.2; class inputs carry motion only with multiple profiles)
Each class has its own inputs (23–64, own ships 65–85), so each class gets its **own rows** in Motion & Vibration and you tune
it with GameLink's normal multipliers, smoothing and limits (the Elite Dangerous plugin does the same for the
SRV). Only the class of the vehicle you sit in carries values:
- a class change (new ship) fades the old class out and the new one in over 0.5 s (no jump);
- **0.2.1: the classes are SimHub's** (user decision 2026-12-02, "match SimHub until further notice"; **needs testing**):
  power suits → On Foot, size-10 ships → Large, a vehicle the plugin cannot place → Medium (SimHub's
  `SC_UnknownVehicle`), on foot → On Foot (the seat gate holds it at 0). Only an override `SHIP_ID=None` keeps a
  vehicle still;
- the older inputs 0–20 are unchanged and **not** class-gated, so a profile made for plugin 0.1 keeps working
  as before (single profile). With multiple profiles (opt-in) the plain motion inputs are 0 instead.

Which class: the plugin checks the ship id the game sends when you sit down (`RSI_Zeus_CL`, `AEGS_Gladius`…):
1. your **Class overrides** (plugin settings), e.g. `RSI_Zeus_CL=Large; ANVL_Hornet_F7A_Mk2=None`
   (classes Small, Medium, Large, Gravlev, Ground, OnFoot, Ship1, Ship2, Ship3, None; a ship listed twice: the last one wins, with a
   warning);
2. the built-in ship list (`plugin/yawvr/src/vehicle_classes.json`, 332 ids, the same list SimHub's per-class
   profiles use);
3. what the telemetry says, for a ship newer than the list or when the plugin started after you sat down
   (ground-vehicle frames = Ground, the gravlev flag = Gravlev, the ship's size).

Plugin settings (GameLink → plugin settings), read when the plugin starts:
| Setting | Default | |
|---|---|---|
| Small / Medium / Large ships gain %, Gravlev gain %, Ground vehicles gain %, On foot gain % | 100 | 0–200, on top of the profile's multipliers; 0 = that class never moves the seat. Empty = 100 |
| Class overrides | empty | `SHIP_ID=Class; …` (bad entries are named in a warning) |

**Ground vehicles** send their own frames (`ev18`) instead of the ship frames. The plugin reads them as:
angular velocity `id35`, velocity `id9`, acceleration `id8`. This is **Inferred** from the ship frame's layout:
the fields have only been seen in a parked vehicle so far. So the Ground rows of the default profile are
**off**. Before turning them on: drive a ground vehicle with the Input Monitor open (or record a drive) and check
that `Ground_Surge` follows accelerating / braking, `Ground_Sway` the turns, `Ground_PitchRate` / `Ground_RollRate`
the body movement, all with sensible signs.

### Your own profile per class (control window)
After switching the Motion output card to YawVR: **Motion profiles card → Create GameLink profile…**, pick your
exported GameLink profile (rows on the plain inputs, e.g. the one you tuned with plugin 0.1). It writes one
profile with every motion row copied for each class onto that class's inputs, same settings, Ground copies off.
Import it in GameLink and tune each class's rows by hand. **Check a GameLink profile…** warns when plain-input
motion rows and class rows are both on (two motion paths). Details: docs/CONTROL-WINDOW.md.

### Own ships (plugin 0.2.2, needs testing)
SimHub lets you keep a profile for one ship. The YawVR twin: three slots, Ship1–Ship3, each with its own inputs
(65–85) and so its own rows. Put a ship in a slot with an override (`AEGS_Gladius=Ship1`); every other ship keeps
its class. Every slot has its own rows (copies of your base rows) in the default profile (plugin 0.2.3) and in a
profile from the Motion profiles card, so a slot moves the seat as soon as a ship is put in it; the card prints the
override text for the ships in your class overrides (up to three; a fourth stays on its class rows, with a note).

### Default profile (a starting point, untested)
Plugin 0.3.0: **plugin 0.1's single profile** again (multiple profiles are opt-in):
| Output | From | Settings |
|---|---|---|
| Yaw | `YawDelta`, Incremental | **off**: turn it on after checking direction and scale |
| Pitch | `PitchRate` × 0.25 + `Surge` × 0.5 | limits 15° / 10°, smoothing 0.3 |
| Roll | `RollRate` × 0.25 + `Sway` × 0.5 | limits 15° / 10°, smoothing 0.3 |
| Vibration (output 3) | VibAmp × 1 | |
| Vibration frequency (output 4) | VibFreq × 1 | |

The starting **per-class** profile (`plugin/yawvr/src/multi.yawglprofile`, written to `~/sc-motion-profiles/gamelink/`
by the opt-in) has the same rows once per class (Small, Medium, Large, Gravlev, Ground, OnFoot, Ship1–3) on the class
inputs; its **Ground** block is **off**. GameLink keeps a profile you already have; a default applies to a new
profile (or after resetting to the default). **A profile made for plugin 0.2.x (class rows) keeps the seat still on
0.3.0 until you opt in to multiple profiles**: opt in, or reset to the single default.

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

## Known issues

Outstanding issues shown by **Install YawVR GameLink** (built into the release; `scm_yawvr.ALPHA_ISSUES`):

- **Untested on hardware**: No tester has reported a ride on a YawVR seat or the Emulator yet; directions and scaling on a seat are unknown.
- **Linux**: Whether YawVR GameLink runs under Wine / Proton is unknown (one Wine user could not start it).
- **GameLink start-up crash**: GameLink sometimes shows "Main Dispatcher unhandled exception" while it opens (about 1 in 33 starts with this plugin). Close it and start GameLink again.
- **Frozen profile copies**: GameLink freezes a duplicated profile: plugin updates that add inputs do not reach it. Re-import or rebuild your profile after a plugin update.
- **Profile storage unknown**: Where GameLink keeps duplicated profiles is unknown, so profiles made by Motion profiles are imported by hand.
- **Ground vehicles**: Ground rows are off: the ground-vehicle field mapping is only inferred (drive recording pending).
- **Multiple profiles**: One profile per vehicle class is an untested opt-in and can give unexpected, possibly intense motion.
- **Vibration outputs**: GameLink outputs 3 / 4 = vibration amplitude / frequency is probable, not confirmed.
- **Routing (new)**: Motion goes to one program at a time (SimHub or GameLink). Shakers and GameLink vibration together is untested; a switch of motion between the programs is untested on a seat.
- **Vibration only**: Needs GameLink plugin 0.4 (installed by this button). With an older plugin that mode sends it nothing.
- **Restart motion**: Needed once after installing (the bridge reads the YawVR tap at start). It can show a false "The bridge stopped during play" message (B-1); motion comes back normally.

### More detail (testing notes)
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
  active output; on a yawvr-only install the SimHub rows are one INFO line.
- The tee reads the tap files only when it starts.
- An update rebuilds and reinstalls the YawVR plugin when it changed `plugin/yawvr`, `plugin/src/Effects.cs` or `MiniJson.cs` (session 67; the same build as the installer's step). **Close GameLink before updating**: while it runs, the update leaves the plugin as it was and says so; then run the installer's `apply` (step yawvr-plugin shows TODO).
- GameLink loads plugins with MEF and reads the plugin's `Version` metadata as a decimal number (one dot only); `tests/test_yawvr_metadata.py` guards it.
- Ground vehicles (plugin 0.2): field mapping Inferred, Ground rows off (see Motion classes). The SimHub bridge
  does not read ground-vehicle frames at all yet (no ground motion in SimHub either).
- Plugin 0.2.1 moved the `fx_…` inputs from 21 to 65, 0.2.2 to 86 (new class inputs before them). Re-pick the
  input of any row you made on an `fx_` input.
- 0.2.2 own-ship slots (Ship1–Ship3, = SimHub's per-ship profiles, up to three ships): **needs testing**.
- 0.2.1 class mapping = SimHub's (unknown → Medium, power suits → On Foot, size 10 → Large): **needs testing** on the
  Emulator and a seat.
