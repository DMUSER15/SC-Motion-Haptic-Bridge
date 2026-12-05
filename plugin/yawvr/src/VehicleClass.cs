// VehicleClass - which motion class the current vehicle belongs to (plugin 0.2, UNTESTED on a seat).
//
// 0.2.1: the SAME mapping as SimHub's per-class profiles (setup/common/scm_motion_profiles.py,
// user decision 2026-12-02: "match SimHub until further notice"; NEEDS TESTING):
//   1 Small   ship, size 1-2        2 Medium  ship, size 3-4        3 Large   ship, size 5 and up (also 10)
//   4 Gravlev hover bikes etc.      5 Ground  wheeled / tracked ground vehicles
//   6 OnFoot  not seated / no vehicle (SimHub's SC_OnFoot) and power suits (ATLS)
//   unknown   a vehicle the list and the telemetry cannot place -> Medium (SimHub's SC_UnknownVehicle)
//   0 None    only by a user override ("SHIP_ID=None"): that vehicle never moves the seat
//   7-9 Ship1..Ship3  own-ship slots, only by a user override ("SHIP_ID=Ship1"): SimHub's per-ship profile
//                (motion_classes.json "own_profile") for YawVR; each slot has its own inputs and profile rows
// On foot the bridge's seat gate already holds the motion at 0, so the OnFoot inputs carry values only in
// a seat the game counts as a pilot seat while on foot (power suits).
//
// ClassOf checks, in this order:
//   1. the user's overrides (plugin setting "Class overrides": "AEGS_Gladius=Medium; RSI_Zeus_CL=Large";
//      a ship can also be set to None to keep it still);
//   2. the ship id in vehicle_classes.json (the game's ship id from the enter-vehicle post, e.g. RSI_Zeus_CL;
//      generated from the scunpacked ship list, the same data as the SimHub profiles);
//   3. what the telemetry says about the vehicle when the id is not in the list (a ship newer than the
//      list) or no id is known (plugin started after you sat down): ground-vehicle frames (ev18) =
//      Ground, ev3 id44 = 1 = Gravlev, ev3 id43 = ship size.
// An id that IS in the list without a class (powersuit, size 10) stays None: it is not guessed again.
using System;
using System.Collections.Generic;

namespace StarCitizenHaptics
{
    static class VehicleClass
    {
        public const int None = 0, Small = 1, Medium = 2, Large = 3, Gravlev = 4, Ground = 5, OnFoot = 6,
            Ship1 = 7, Ship2 = 8, Ship3 = 9, Count = 10;
        public static readonly string[] Names = { "None", "Small", "Medium", "Large", "Gravlev", "Ground", "OnFoot", "Ship1", "Ship2", "Ship3" };
        public const int Unknown = Medium;   // SimHub: SC_UnknownVehicle -> the Medium profile

        /// telemetry kinds (what the frames say)
        public const int KindUnknown = 0, KindShip = 1, KindGravlev = 2, KindGround = 3;

        public static int Parse(string name)
        {
            if (string.IsNullOrWhiteSpace(name)) return -1;
            string n = name.Trim();
            for (int c = 0; c < Count; c++)
                if (string.Equals(Names[c], n, StringComparison.OrdinalIgnoreCase)) return c;
            int k;
            if (int.TryParse(n, out k) && k >= 0 && k < Count) return k;
            if (string.Equals(n, "On Foot", StringComparison.OrdinalIgnoreCase) || string.Equals(n, "Foot", StringComparison.OrdinalIgnoreCase)) return OnFoot;
            return -1;
        }

        /// kind + size (catalogue or telemetry) -> class; -1 when kind / size cannot place it (caller: Unknown)
        public static int FromKindSize(string kind, int size)
        {
            switch ((kind ?? "").ToLowerInvariant())
            {
                case "ground": return Ground;
                case "gravlev": return Gravlev;
                case "powersuit": return OnFoot;
                case "ship":
                    if (size >= 1 && size <= 2) return Small;
                    if (size >= 3 && size <= 4) return Medium;
                    if (size >= 5) return Large;
                    return -1;
                default: return -1;
            }
        }

        /// "ID=Class; ID=Class" (also , or new lines) -> map; bad entries are listed in errors
        public static Dictionary<string, int> ParseOverrides(string text, List<string> errors)
        {
            var d = new Dictionary<string, int>(StringComparer.OrdinalIgnoreCase);
            if (string.IsNullOrWhiteSpace(text)) return d;
            foreach (string part in text.Split(new[] { ';', ',', '\n', '\r' }, StringSplitOptions.RemoveEmptyEntries))
            {
                string p = part.Trim();
                if (p.Length == 0) continue;
                int eq = p.IndexOf('=');
                int c = eq > 0 ? Parse(p.Substring(eq + 1)) : -1;
                string id = eq > 0 ? p.Substring(0, eq).Trim() : "";
                if (id.Length == 0 || c < 0) { errors?.Add(p); continue; }
                if (d.ContainsKey(id)) errors?.Add(id + " is listed twice (the last one is used: " + p + ")");   // one class per vehicle
                d[id] = c;
            }
            return d;
        }

        /// vehicle_classes.json text -> id -> class (unknown kinds / sizes map to None, and stay in the table
        /// so a known no-class vehicle is not guessed from telemetry)
        public static Dictionary<string, int> ParseCatalogue(string json)
        {
            var d = new Dictionary<string, int>(StringComparer.OrdinalIgnoreCase);
            Dictionary<string, object> root;
            try { root = MiniJson.Parse(json) as Dictionary<string, object>; }
            catch (Exception) { return d; }
            object vo;
            if (root == null || !root.TryGetValue("vehicles", out vo)) return d;
            var v = vo as Dictionary<string, object>;
            if (v == null) return d;
            foreach (var kv in v)
            {
                var l = kv.Value as List<object>;
                if (l == null || l.Count < 2) continue;
                double size;
                if (!MiniJson.TryNumber(l[1], out size)) size = 0;
                int c = FromKindSize(l[0] as string, (int)size);
                d[kv.Key] = c < 0 ? Unknown : c;
            }
            return d;
        }

        /// The class of the vehicle: overrides, then the catalogue by id, then telemetry (id not listed or none);
        /// a vehicle nothing can place = Unknown (Medium); no vehicle at all = OnFoot.
        /// how: where the answer came from (for the status line).
        /// seated: as the bridge's VehicleId - a known ship id counts whether seated or not (seat-role blips
        /// never change the class); without an id, not seated = on foot.
        public static int ClassOf(string shipId, int kind, int size, Dictionary<string, int> overrides,
                                  Dictionary<string, int> catalogue, out string how, bool seated = true)
        {
            string id = (shipId ?? "").Trim();
            int c;
            if (id.Length > 0)
            {
                if (overrides != null && overrides.TryGetValue(id, out c)) { how = "override"; return c; }
                if (catalogue != null && catalogue.TryGetValue(id, out c)) { how = "ship list"; return c; }
            }
            else if (!seated) { how = "no vehicle (on foot)"; return OnFoot; }
            switch (kind)
            {
                case KindGround: how = "telemetry (ground frames)"; return Ground;
                case KindGravlev: how = "telemetry (gravlev flag)"; return Gravlev;
                case KindShip:
                    c = FromKindSize("ship", size);
                    if (c < 0) { how = "unknown vehicle (no size) -> Medium, as SimHub"; return Unknown; }
                    how = "telemetry (ship size " + size + ")";
                    return c;
            }
            if (id.Length > 0) { how = "unknown vehicle -> Medium, as SimHub"; return Unknown; }
            how = "no vehicle (on foot)";
            return OnFoot;
        }
    }
}
