# SC Motion YawVR — YawVR GameLink plugin (UNTESTED testing branch)

Star Citizen telemetry from the SC Motion Haptic Bridge (tap port UDP 61705) as GameLink inputs:
motion values with the bridge's own rules (`src/MotionPath.cs`), vibration from the SC Haptics
effects engine (`../src/Effects.cs`, `../src/MiniJson.cs`, compiled in), and state values.

The installers build and install it (`setup/common/scm_yawvr.py`). By hand:

    dotnet build src/ScMotionYawVR.csproj -c Release -p:GameLinkLib=<GameLink folder with YawGLAPI.dll>
    copy src/bin/Release/net8.0/ScMotionYawVR.dll into GameLink's Gameplugins folder (GameLink closed)

GameLink's own DLLs are referenced and never copied (`Private=false`). The pictures for the game
list are drawn in code (`src/LogoPng.cs`), so the repository holds no image files.

Read **docs/YAWVR.md** before anyone sits in a seat.
