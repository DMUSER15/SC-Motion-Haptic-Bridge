"""scm_ltcheck.py - the control window's Local telemetry setting (Linux). No GUI code; used by
scm_control.Control and the game card.

LT = the game's own telemetry stream (gRPC 127.0.0.1:2942), read by the MFD and the LT recorder. The switches
are written by setup/common/scm_lt.py (dated backups, only our own lines):
  4.10.3   `export GRPC_CLIENT_SERVER_ENABLED=true` as line 2 of LUG-Helper's sc-launch.sh
  5.0      `server.game.telemetry.enabled=1` in user.cfg of each game channel folder

control.json "local_telemetry":
  "on"     both switches are kept in place: checked and put back before every RSI Launcher start (a
           LUG-Helper update rewrites sc-launch.sh and drops the line)
  "off"    turning it off from the card removes our lines; nothing is changed after that
  "ask"    (default) nothing is changed; the card shows the state and offers the setting
"""
import os
import sys
import time

HERE = os.path.dirname(os.path.realpath(__file__))
COMMON = os.path.join(os.path.dirname(HERE), "setup", "common")
if COMMON not in sys.path:
    sys.path.insert(0, COMMON)
import scm_lt  # noqa: E402

CHECK_EVERY_S = 5.0


class LtState:
    """Cached pre-flight for the game card (refreshed at most every CHECK_EVERY_S; the checks read two small
    files, the end of Game.log and try one local TCP connection)."""

    def __init__(self, sc, clock=time.monotonic):
        self.sc, self.clock = sc, clock
        self.checks, self.stamp = [], None

    def paths(self):
        return self.sc.SC_LAUNCH, self.sc.GAME_PREFIX

    def refresh(self, game_running, want, force=False):
        now = self.clock()
        if not force and self.stamp is not None and now - self.stamp < CHECK_EVERY_S:
            return self.checks
        script, prefix = self.paths()
        try:
            self.checks = scm_lt.preflight(script, prefix, game_running=game_running, want=want)
        except Exception as exc:  # noqa: BLE001  an optional check never stops the window
            self.checks = [{"name": "LT", "light": "info", "text": "check failed: %s" % exc}]
        self.stamp = now
        return self.checks

    def summary(self, want):
        """-> (light, one line) for the card."""
        by = {c["name"]: c for c in self.checks}
        port = by.get("LT port")
        script = by.get("LT launch script", {})
        cfg = by.get("LT user.cfg", {})
        if port is not None:
            if port["light"] == "ok":
                return "green", "Local telemetry: on, port 2942 open (the MFD and the LT recorder read it)"
            return ("amber" if script.get("light") == "ok" or cfg.get("light") == "ok" else "off"), \
                "Local telemetry: " + port["text"]
        on = [n for n, c in (("4.10.3 switch", script), ("5.0 switch", cfg)) if c.get("light") == "ok"]
        if on:
            missing = [n for n, c in (("4.10.3 switch", script), ("5.0 switch", cfg)) if c.get("light") == "warn"]
            return ("amber" if missing else "green"), "Local telemetry: %s on%s" % (
                " and ".join(on), ("; %s missing (put back at the next launch)" % ", ".join(missing)) if missing else "")
        if script.get("light") == "fail":
            return "red", "Local telemetry: " + script.get("text", "")
        if want is None:
            return "off", "Local telemetry: off (tick it for the MFD's game states and the LT recorder)"
        return ("amber" if want else "off"), "Local telemetry: off" + (" (put back at the next launch)" if want else "")

    def before_launch(self, want, say):
        """Just before sc-launch.sh starts. want True: put the switches back (dated backups first).
        -> notes for the log (problems only)."""
        script, prefix = self.paths()
        if want:
            scm_lt.keep_enabled(script, prefix, say=say)
        self.refresh(False, want, force=True)
        if not want:
            return []
        return ["local telemetry: " + c["text"] for c in self.checks if c["light"] in ("warn", "fail")]

    def set(self, on, say):
        script, prefix = self.paths()
        done = scm_lt.keep_enabled(script, prefix, say=say) if on else scm_lt.turn_off(script, prefix, say=say)
        self.refresh(False, on, force=True)
        return done
