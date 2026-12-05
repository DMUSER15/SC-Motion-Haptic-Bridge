# SC Motion YawVR — YawVR GameLink plugin (UNTESTED testing branch)

Star Citizen telemetry from the SC Motion Haptic Bridge (tap port UDP 61705) as GameLink inputs:
motion values with the bridge's own rules (`src/MotionPath.cs`), per-class motion inputs (0.2:
`src/VehicleClass.cs` + `src/vehicle_classes.json`, kept equal to `tools/scm_vehicle_catalogue.json` by
`tests/test_yawvr_classes.py`; regenerate with `--regenerate`), vibration from the SC Haptics
effects engine (`../src/Effects.cs`, `../src/MiniJson.cs`, compiled in), and state values.

0.3.0: **one profile by default** (`src/default.yawglprofile` = plugin 0.1's rows on the plain inputs).
Multiple profiles (per-class rows, `src/multi.yawglprofile` as a starting point) are an untested **opt-in**:
the plugin reads `yawvr_profiles.json` next to `effects.json` (Motion Bridge Control → Motion output card, or
`setup/common/scm_yawvr.py profiles`). docs/YAWVR.md has the details, the rollback and the test report.

The installers build and install it (`setup/common/scm_yawvr.py`). By hand:

    dotnet build src/ScMotionYawVR.csproj -c Release -p:GameLinkLib=<GameLink folder with YawGLAPI.dll>
    copy src/bin/Release/net8.0/ScMotionYawVR.dll into GameLink's Gameplugins folder (GameLink closed)

GameLink's own DLLs are referenced and never copied (`Private=false`). The pictures for the game
list are drawn in code (`src/LogoPng.cs`), so the repository holds no image files.

Read **docs/YAWVR.md** before anyone sits in a seat.
