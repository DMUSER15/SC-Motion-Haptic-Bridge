// SC Motion YawVR - YawVR GameLink plugin for Star Citizen, fed by the SC Motion Haptic Bridge.
//
// UNTESTED ON A YAWVR RIG OR THE YAWVR EMULATOR (testing branch). Read docs/YAWVR.md first.
//
// Data: the bridge's tee sends every telemetry post (one JSON object per UDP datagram, the same
// posts the SC Haptics SimHub plugin gets) to the tap port of this plugin (default
// 127.0.0.1:61705, tap file taps.d/yawvr.json with "motion": true) - but only while YawVR is the
// active motion output (sc_output.py / control window). This plugin turns them into GameLink
// inputs: motion values (MotionPath.cs, the bridge's own rules), the vibration of the SC Haptics
// effects (Effects.cs, the same engine and effects.json as the SimHub plugin) and state values.
// GameLink's profile (Motion & Vibration tab) decides what moves the seat; edit it there.
//
// Input order is fixed and only ever appended to (GameLink profiles store input numbers).
//
// 0.2.0: motion classes (VehicleClass.cs). Every class (Small / Medium / Large ships, Gravlev, Ground,
// 0.2.1 On Foot) has its own set of motion inputs (Small_PitchRate, Ground_Surge, ...): only the class of
// the vehicle you sit in carries values, the others are 0, so each class gets its own rows in GameLink's
// profile and is tuned there with GameLink's normal multipliers, smoothing and limits (the Elite Dangerous
// plugin does the same for the SRV: SRV_* inputs beside the ship's). 0.2.1: the class mapping is SimHub's
// (unknown vehicle -> Medium, power suit -> On Foot, size 10 -> Large; NEEDS TESTING); only a user override
// "SHIP_ID=None" keeps a vehicle still. A class change fades the old class out and the new one in (no jump). The class comes from the ship id (ClassOf: your overrides, then the
// ship list vehicle_classes.json, then telemetry). Plugin settings: one gain per class (0-200 %) and
// the overrides. The older inputs 0-20 are unchanged (profiles made for 0.1 keep working; they are not
// class-gated). Ground vehicles: ev18 frames, field mapping not yet checked on a drive -> the Ground
// rows of the default profile are switched OFF.
//
// 0.3.0 (yawvr.4): MULTIPLE PROFILES ARE OPT-IN. By default (single profile) only the plain motion inputs
// (YawRate, PitchRate, RollRate, YawDelta, Heading, Surge, Sway, Heave) carry motion, exactly as plugin 0.1, and
// every class input (Small_*, ..., Ship3_*) is 0; the default GameLink profile is 0.1's single profile again.
// Multiple profiles (one set of rows per class) only after an explicit opt-in: the file yawvr_profiles.json
// next to effects.json (sc_haptics folder) with "multiple_profiles": true and "accepted": "YES", written by
// Motion Bridge Control after a typed YES (or setup/common/scm_yawvr.py profiles multiple). Then the class
// inputs carry motion and the plain motion inputs are 0, so one profile never moves the seat twice; a profile
// that does not match the mode keeps the seat still. The file is read every second; a change fades over 0.5 s.
// Back to a single profile: the same file with false (control window "Back to a single profile"), or delete it.
// The input "Class" always shows the class (also in single-profile mode) for checks in the Input Monitor.
using System;
using System.Collections.Generic;
using System.ComponentModel.Composition;
using System.Diagnostics;
using System.IO;
using System.Net;
using System.Net.Sockets;
using System.Reflection;
using System.Text;
using System.Threading;
using YawGLAPI;

namespace StarCitizenHaptics
{
    public struct Config
    {
        // Our own port pattern (1-65535 and 0): Steam GameLink's YawGLAPI.dll has no ConfigValidator.PortRange
        // (only YawVR's GitHub source does; YG-1, build error CS0117 on a tester's PC).
        const string PortRegex = @"^([0-9]{1,4}|[1-5][0-9]{4}|6[0-4][0-9]{3}|65[0-4][0-9]{2}|655[0-2][0-9]|6553[0-5])$";

        [Info(Name = "UDP port", Description = "Tap port the SC Motion bridge sends to. The installer writes taps.d/yawvr.json with the same port (default 61705).",
              RegexValidator = PortRegex)]
        public int Port = 61705;

        [Info(Name = "Effects file", Description = "effects.json for the vibration. Empty = the SC Haptics effects.json (sc_haptics folder of your home), else the built-in defaults.")]
        public string EffectsFile = "";

        // 0.2.0: per-class gain in percent (0 = that class never moves the seat). Applies to the class inputs
        // (Small_*, Medium_*, ...) on top of GameLink's own multipliers. Read when the plugin starts.
        // Text, not numbers: a settings file saved by plugin 0.1 has no such field, and a missing number
        // could come back as 0 (= no motion). Empty / missing / unreadable = 100.
        const string PercentRegex = @"^$|^([0-9]|[1-9][0-9]|1[0-9]{2}|200)$";

        [Info(Name = "Small ships gain %", Description = "Motion of ships of size 1-2 (Gladius, Arrow, Aurora...). 0-200, default 100.", RegexValidator = PercentRegex)]
        public string GainSmall = "100";

        [Info(Name = "Medium ships gain %", Description = "Motion of ships of size 3-4 (Cutlass, Freelancer, Vulture...). 0-200, default 100.", RegexValidator = PercentRegex)]
        public string GainMedium = "100";

        [Info(Name = "Large ships gain %", Description = "Motion of ships of size 5-6 (Constellation, Carrack, Reclaimer...). 0-200, default 100.", RegexValidator = PercentRegex)]
        public string GainLarge = "100";

        [Info(Name = "Gravlev gain %", Description = "Motion of gravlev vehicles (Dragonfly, Nox...). 0-200, default 100.", RegexValidator = PercentRegex)]
        public string GainGravlev = "100";

        [Info(Name = "Ground vehicles gain %", Description = "Motion of ground vehicles (Ursa, Cyclone, ROC...). Their default profile rows are OFF until a drive confirms the data. 0-200, default 100.", RegexValidator = PercentRegex)]
        public string GainGround = "100";

        [Info(Name = "On foot gain %", Description = "On foot and power suits (ATLS), as SimHub's On Foot profile. On foot the bridge's seat gate keeps motion at 0 anyway. 0-200, default 100.", RegexValidator = PercentRegex)]
        public string GainOnFoot = "100";

        [Info(Name = "Own ships gain %", Description = "Ships you gave their own rows (Class overrides SHIP_ID=Ship1, Ship2 or Ship3; the control window's Motion profiles card writes that text). 0-200, default 100.", RegexValidator = PercentRegex)]
        public string GainOwnShips = "100";

        [Info(Name = "Class overrides", Description = "Put a ship in another class, or keep it still: SHIP_ID=Class separated by ; (classes: Small, Medium, Large, Gravlev, Ground, OnFoot, Ship1, Ship2, Ship3 (own rows), None). Example: RSI_Zeus_CL=Large; ANVL_Hornet_F7A_Mk2=None. Ship ids as in vehicles_seen.json / SimHub's vehicle list.")]
        public string ClassOverrides = "";

        public Config() { }
    }

    [Export(typeof(Game))]
    [ExportMetadata("Name", "Star Citizen (SC Motion Bridge)")]
    // GameLink reads this with float.Parse (PluginManager.Update): ONE dot only, like YawVR's own
    // plugins ("1.0", "1.1"). "0.1.0" made GameLink crash at start (YG-3). Our own version: Version below.
    [ExportMetadata("Version", "0.4")]
    public class StarCitizenPlugin : Game
    {
        public const string Version = "0.4.0-alpha";   // 0.4.0: route message (vibration only); 0.3.0: multiple profiles opt-in only
        public const string SelfTestName = "sc_start_selftest";   // the launcher's self-test posts
        const double TickSeconds = 0.01;                          // output loop, 100 Hz
        const double YawDeltaRef = 0.02;                          // YawDelta = yaw rate x 20 ms

        static readonly string[] MotionInputs =
        {
            "YawRate", "PitchRate", "RollRate", "YawDelta", "Heading",
            "Surge", "Sway", "Heave", "VelForward", "VelLateral", "VelUp", "Speed",
            "Active", "Gain", "Landed", "Gear", "EnginesOn", "Vtol", "Connected",
            "VibAmp", "VibFreq",
            // 0.2.0: motion class (21, 22), then one set per class (23 + 7 x (class - 1) + slot)
            "Class", "ClassGain",
            "Small_YawRate", "Small_YawDelta", "Small_PitchRate", "Small_RollRate", "Small_Surge", "Small_Sway", "Small_Heave",
            "Medium_YawRate", "Medium_YawDelta", "Medium_PitchRate", "Medium_RollRate", "Medium_Surge", "Medium_Sway", "Medium_Heave",
            "Large_YawRate", "Large_YawDelta", "Large_PitchRate", "Large_RollRate", "Large_Surge", "Large_Sway", "Large_Heave",
            "Gravlev_YawRate", "Gravlev_YawDelta", "Gravlev_PitchRate", "Gravlev_RollRate", "Gravlev_Surge", "Gravlev_Sway", "Gravlev_Heave",
            "Ground_YawRate", "Ground_YawDelta", "Ground_PitchRate", "Ground_RollRate", "Ground_Surge", "Ground_Sway", "Ground_Heave",
            // 0.2.1 (SimHub's On Foot profile: no vehicle, power suits)
            "OnFoot_YawRate", "OnFoot_YawDelta", "OnFoot_PitchRate", "OnFoot_RollRate", "OnFoot_Surge", "OnFoot_Sway", "OnFoot_Heave",
            // 0.2.2 own-ship slots (override SHIP_ID=Ship1..Ship3; SimHub's per-ship profiles)
            "Ship1_YawRate", "Ship1_YawDelta", "Ship1_PitchRate", "Ship1_RollRate", "Ship1_Surge", "Ship1_Sway", "Ship1_Heave",
            "Ship2_YawRate", "Ship2_YawDelta", "Ship2_PitchRate", "Ship2_RollRate", "Ship2_Surge", "Ship2_Sway", "Ship2_Heave",
            "Ship3_YawRate", "Ship3_YawDelta", "Ship3_PitchRate", "Ship3_RollRate", "Ship3_Surge", "Ship3_Sway", "Ship3_Heave",
        };
        const int I_YawRate = 0, I_PitchRate = 1, I_RollRate = 2, I_YawDelta = 3, I_Heading = 4,
            I_Surge = 5, I_Sway = 6, I_Heave = 7, I_VelF = 8, I_VelL = 9, I_VelU = 10, I_Speed = 11,
            I_Active = 12, I_Gain = 13, I_Landed = 14, I_Gear = 15, I_Engines = 16, I_Vtol = 17,
            I_Connected = 18, I_VibAmp = 19, I_VibFreq = 20, I_Class = 21, I_ClassGain = 22, I_ClassBase = 23;
        public const int ClassSlots = 7;   // YawRate, YawDelta, PitchRate, RollRate, Surge, Sway, Heave

        IProfileManager controller;
        IMainFormDispatcher dispatcher;

        readonly object lk = new object();
        readonly MotionPath motion = new MotionPath();
        readonly FxEngine engine = new FxEngine();
        readonly Stopwatch clock = Stopwatch.StartNew();
        string[] inputs;
        string[] fxNames = new string[0];      // effect slot names, input = MotionInputs.Length + slot
        int[] fxIndex = new int[0];            // slot -> engine index (-1 = not in the loaded config)
        string effectsPath = "", effectsHow = "";
        DateTime effectsTime = DateTime.MinValue;
        double heading;
        double lastRx = -1e9;
        long packets, parseErrors, selfTests;
        // 0.2.0 motion classes
        string shipId = "";                                        // ev1 id30 until ev2
        int classNow = VehicleClass.None;
        string classHow = "no vehicle";
        readonly double[] classFade = new double[VehicleClass.Count];
        readonly double[] classGain = { 0, 1, 1, 1, 1, 1, 1, 1, 1, 1 };   // plugin settings / 100
        Dictionary<string, int> catalogue, overrides = new Dictionary<string, int>();
        // 0.3.0 profiles mode: false = single profile (default), true = multiple profiles (opt-in file)
        public const string ProfilesFileName = "yawvr_profiles.json";
        bool multiProfiles;
        double modeFade;                       // 0 = plain inputs carry motion, 1 = class inputs
        string modePath = "", modeHow = "single profile (default: no opt-in file)";
        DateTime modeTime = DateTime.MinValue;
        string modeNotice;                     // shown by the output loop outside the lock
        // 0.4.0 route (Motion Bridge 0.3.1 routing matrix): the tee sends {"name":"sc_route","motion":0|1} before
        // posts. motion 0 = vibration only: every motion input fades to 0 (0.5 s), VibAmp / VibFreq / fx_ stay.
        // No route message yet (older bridge) = motion, as before.
        public const string RouteName = "sc_route";
        bool routeMotion = true;
        bool routeSeen;
        double routeFade = 1.0;                // 1 = motion inputs live, 0 = held at 0
        long routeMessages;

        volatile bool running;
        Thread rxThread, outThread;
        UdpClient udp;
        int port = 61705;
        string effectsSetting = "";             // Config.EffectsFile, read once at Init

        // ---- Game: identity
        public int STEAM_ID => 0;                 // GameLink must not start anything: the bridge launcher starts the game
        public string PROCESS_NAME => string.Empty;
        public bool PATCH_AVAILABLE => false;
        public string AUTHOR => "SC Motion Haptic Bridge (unofficial)";
        public Stream Logo => LogoPng.Make(512, 256);
        public Stream SmallLogo => LogoPng.Make(128, 128);
        public Stream Background => LogoPng.Make(1280, 720);
        public string Description =>
            "<h2>Star Citizen - SC Motion Haptic Bridge</h2>" +
            "<p><b>UNTESTED testing plugin (" + Version + "). Nobody has run it on a YawVR simulator yet.</b> " +
            "Try it with the YawVR Emulator first. E-stop within reach; first run with nobody in the seat.</p>" +
            "<ol><li>Install the bridge with the YawVR option (installer: motion outputs yawvr or both).</li>" +
            "<li>Make YawVR the active motion output: <code>sc_output.py yawvr</code> or the control window's Motion output card.</li>" +
            "<li>Start the bridge launcher (it starts the game), then Start Plugin here.</li>" +
            "<li>Check the Input Monitor: Connected = 1 while the game sends; Active = 1 only in a pilot seat.</li></ol>" +
            "<p>Default profile: pitch / roll from rotation rates and G, vibration from the SC Haptics effects. " +
            "<b>Yaw is switched off</b> in the default profile: turn it on in Motion &amp; Vibration once you have checked " +
            "its direction and scale (input YawDelta, type Incremental). Signs: rates as SimHub (yaw right +, pitch nose-down +, " +
            "roll right +); flip with Inverse.</p>" +
            "<p><b>One profile by default (0.3).</b> The plain inputs (YawRate, PitchRate, RollRate, YawDelta, Surge, Sway, Heave) " +
            "carry the motion for every vehicle, as plugin 0.1; the default profile uses them. The input <i>Class</i> shows the " +
            "vehicle class (1 Small, 2 Medium, 3 Large, 4 Gravlev, 5 Ground, 6 On Foot, 7-9 own ships) without moving anything.</p>" +
            "<p><b>Multiple profiles (one set of rows per vehicle class) are an UNTESTED OPT-IN</b>: Motion Bridge Control, " +
            "Motion output card, <i>Use multiple profiles...</i> (it warns and asks for a typed YES). Then only the class inputs " +
            "(Small_PitchRate, Ground_Surge, ...) carry motion and the plain inputs are 0. <b>Rows made for one class can give " +
            "unexpected, possibly intense motion in another</b>: test every class with the Emulator or an empty seat first. " +
            "<i>Back to a single profile</i> on the same card rolls back at any time (0.5 s fade). Per-class gains and overrides " +
            "are in the plugin settings (SHIP_ID=None keeps a vehicle still). <b>Ground vehicle rows are OFF</b> until a drive " +
            "has confirmed the data.</p>" +
            "<p>Report what did and did not work: Motion output card, <i>YawVR test report...</i></p>" +
            "<p>Port: plugin settings (default 61705, the same as the installer's tap file).</p>";

        // ---- Game: lifecycle
        public void SetReferences(IProfileManager controller, IMainFormDispatcher dispatcher)
        {
            this.controller = controller;
            this.dispatcher = dispatcher;
        }

        public Type GetConfigBody() => typeof(Config);

        public void PatchGame() { }

        public string[] GetInputData()
        {
            lock (lk)
            {
                if (inputs == null) BuildInputs();
                return (string[])inputs.Clone();
            }
        }

        public List<Profile_Component> DefaultProfile()
        {
            return dispatcher.JsonToComponents(Resource("ScMotionYawVR.default.yawglprofile"));
        }

        public LedEffect DefaultLED()
        {
            return dispatcher.JsonToLED(Resource("ScMotionYawVR.default.yawglprofile"));
        }

        public Dictionary<string, ParameterInfo[]> GetFeatures()
        {
            var d = new Dictionary<string, ParameterInfo[]>();
            d.Add(nameof(RecenterYaw), GetType().GetMethod(nameof(RecenterYaw)).GetParameters());
            return d;
        }

        /// Feature (arcade button / event): heading 0 and GameLink's yaw offset reset.
        public void RecenterYaw()
        {
            lock (lk) heading = 0;
            try { controller?.ResetYawOffset(); } catch (Exception) { }
        }

        public void Init()
        {
            Exit();
            Config cfg = new Config();
            try { cfg = dispatcher.GetConfigObject<Config>(); } catch (Exception) { cfg = new Config(); }
            if (cfg.Port <= 0 || cfg.Port > 65535) cfg.Port = 61705;
            port = cfg.Port;
            effectsSetting = cfg.EffectsFile ?? "";
            var badOverrides = new List<string>();
            lock (lk)
            {
                motion.Reset();
                heading = 0;
                lastRx = -1e9;
                if (inputs == null) BuildInputs();
                LoadEffects(effectsSetting, true);
                LoadClasses(cfg, badOverrides);
                LoadProfilesMode(true);
                modeFade = multiProfiles ? 1.0 : 0.0;
                modeNotice = null;
            }
            if (badOverrides.Count > 0)
                Notify(NotificationType.WARNING, "Star Citizen: class overrides - check these (use SHIP_ID=Class; classes Small, Medium, " +
                       "Large, Gravlev, Ground, OnFoot, Ship1-Ship3, None): " + string.Join("; ", badOverrides));
            try
            {
                udp = new UdpClient(new IPEndPoint(IPAddress.Loopback, port));
                udp.Client.ReceiveTimeout = 250;
            }
            catch (Exception e)
            {
                udp = null;
                Notify(NotificationType.ERROR, "Star Citizen: cannot listen on UDP 127.0.0.1:" + port + " (" + e.Message +
                       "). Another program holds the port, or the port in the plugin settings is wrong.");
                return;
            }
            running = true;
            rxThread = new Thread(ReceiveLoop) { IsBackground = true, Name = "SC YawVR receive" };
            outThread = new Thread(OutputLoop) { IsBackground = true, Name = "SC YawVR output" };
            rxThread.Start();
            outThread.Start();
            Notify(NotificationType.INFO, "Star Citizen: listening on UDP 127.0.0.1:" + port + "; vibration effects from " +
                   effectsHow + "; " + ModeText() + ". UNTESTED plugin: first run with nobody in the seat.");
            if (multiProfiles)
                Notify(NotificationType.WARNING, MultiWarning);
        }

        public void Exit()
        {
            running = false;
            try { udp?.Close(); } catch (Exception) { }
            try { if (rxThread != null && rxThread != Thread.CurrentThread) rxThread.Join(1000); } catch (Exception) { }
            try { if (outThread != null && outThread != Thread.CurrentThread) outThread.Join(1000); } catch (Exception) { }
            rxThread = outThread = null;
            udp = null;
            if (controller != null && inputs != null)
                for (int i = 0; i < inputs.Length; i++)
                    try { controller.SetInput(i, 0f); } catch (Exception) { }
        }

        // ---- motion classes (0.2.0)
        internal static double Percent(string text)
        {
            int p;
            if (string.IsNullOrWhiteSpace(text) || !int.TryParse(text.Trim(), out p)) return 1.0;   // missing = 100 %
            return Math.Max(0, Math.Min(200, p)) / 100.0;
        }

        internal void LoadClasses(Config cfg, List<string> bad)   // under lk
        {
            if (catalogue == null) catalogue = VehicleClass.ParseCatalogue(Resource("ScMotionYawVR.vehicle_classes.json"));
            overrides = VehicleClass.ParseOverrides(cfg.ClassOverrides, bad);
            classGain[VehicleClass.Small] = Percent(cfg.GainSmall);
            classGain[VehicleClass.Medium] = Percent(cfg.GainMedium);
            classGain[VehicleClass.Large] = Percent(cfg.GainLarge);
            classGain[VehicleClass.Gravlev] = Percent(cfg.GainGravlev);
            classGain[VehicleClass.Ground] = Percent(cfg.GainGround);
            classGain[VehicleClass.OnFoot] = Percent(cfg.GainOnFoot);
            classGain[VehicleClass.Ship1] = classGain[VehicleClass.Ship2] = classGain[VehicleClass.Ship3] = Percent(cfg.GainOwnShips);
            shipId = "";
            classNow = VehicleClass.OnFoot;
            classHow = "no vehicle (on foot)";
            Array.Clear(classFade, 0, classFade.Length);
        }

        // ---- 0.3.0 profiles mode (opt-in file)
        public const string MultiWarning =
            "Star Citizen: MULTIPLE PROFILES ARE ON (opt-in, untested). Each vehicle class moves the seat with its own rows; " +
            "rows copied or tuned for one class may not suit another and can give unexpected, possibly intense motion. " +
            "E-stop within reach. Back to one profile: Motion Bridge Control -> Back to a single profile.";

        internal string ModeText()   // under lk or single-threaded
        {
            return (multiProfiles ? "MULTIPLE PROFILES (opt-in)" : "single profile") + " - " + modeHow;
        }

        /// The opt-in file: SC_YAWVR_PROFILES, else yawvr_profiles.json in the folder of the SC Haptics effects.json.
        static string FindProfilesFile()
        {
            string env = Environment.GetEnvironmentVariable("SC_YAWVR_PROFILES");
            if (!string.IsNullOrWhiteSpace(env)) return env.Trim();
            foreach (string c in HomeCandidates(ProfilesFileName))
                try { if (File.Exists(c)) return c; } catch (Exception) { }
            var all = HomeCandidates(ProfilesFileName);
            return all.Count > 0 ? all[0] : ProfilesFileName;
        }

        /// Reads the opt-in file (force: always; else only when it changed). Multiple profiles only with
        /// "multiple_profiles": true AND "accepted": "YES"; anything else (no file, unreadable, false) = single.
        internal void LoadProfilesMode(bool force)   // under lk
        {
            string path = FindProfilesFile();
            DateTime t = DateTime.MinValue;
            bool exists = false;
            try { exists = File.Exists(path); if (exists) t = File.GetLastWriteTimeUtc(path); } catch (Exception) { exists = false; }
            if (!force && path == modePath && t == modeTime) return;
            bool multi = false;
            string how;
            if (!exists) how = "default: no opt-in file";
            else
            {
                Dictionary<string, object> d = null;
                try { d = MiniJson.Parse(File.ReadAllText(path, Encoding.UTF8)) as Dictionary<string, object>; } catch (Exception) { d = null; }
                object on, acc;
                if (d == null) how = "opt-in file unreadable: " + path;
                else if (d.TryGetValue("multiple_profiles", out on) && on is bool && (bool)on)
                {
                    if (d.TryGetValue("accepted", out acc) && acc is string && (string)acc == "YES") { multi = true; how = "opted in: " + path; }
                    else how = "opt-in file without the typed YES: " + path;
                }
                else how = "single profile chosen: " + path;
            }
            bool changed = multi != multiProfiles;
            multiProfiles = multi;
            modePath = path;
            modeTime = t;
            modeHow = how;
            if (changed && !force)
                modeNotice = multi ? MultiWarning : "Star Citizen: back to a SINGLE PROFILE (" + how + "): the plain inputs " +
                    "(YawRate, PitchRate, RollRate, ...) carry motion again, every class input is 0. Use a single-profile GameLink profile.";
        }

        static List<string> HomeCandidates(string file)
        {
            var cands = new List<string>();
            foreach (string v in new[] { "WINEHOMEDIR", "HOME" })
            {
                string h = Environment.GetEnvironmentVariable(v);
                if (string.IsNullOrWhiteSpace(h)) continue;
                h = h.Trim();
                if (h.StartsWith(@"\??\", StringComparison.Ordinal)) h = h.Substring(4);
                else if (h.StartsWith("/", StringComparison.Ordinal)) h = "Z:" + h.Replace('/', '\\');
                if (h.Length >= 3 && h[1] == ':') cands.Add(h.TrimEnd('\\') + @"\sc_haptics\" + file);
            }
            string profile = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
            if (!string.IsNullOrEmpty(profile)) cands.Add(Path.Combine(profile, "sc_haptics", file));
            return cands;
        }

        // ---- inputs and effects
        void BuildInputs()   // under lk
        {
            var names = new List<string>();
            var def = FxConfig.Parse(Resource("ScMotionYawVR.effects.default.json"));
            foreach (FxDef d in def.Effects) names.Add(d.Name);
            string how;
            string path = FindEffects("", out how);
            try
            {
                if (File.Exists(path))
                {
                    var user = FxConfig.Parse(File.ReadAllText(path, Encoding.UTF8));
                    var extra = new List<string>();
                    foreach (FxDef d in user.Effects) if (!names.Contains(d.Name)) extra.Add(d.Name);
                    extra.Sort(StringComparer.Ordinal);
                    names.AddRange(extra);
                }
            }
            catch (Exception) { }
            fxNames = names.ToArray();
            fxIndex = new int[fxNames.Length];
            var all = new List<string>(MotionInputs);
            foreach (string n in fxNames) all.Add("fx_" + n);
            inputs = all.ToArray();
        }

        void LoadEffects(string configured, bool force)   // under lk
        {
            string how;
            string path = FindEffects(configured, out how);
            string text = null;
            DateTime t = DateTime.MinValue;
            try
            {
                if (File.Exists(path))
                {
                    t = File.GetLastWriteTimeUtc(path);
                    if (!force && path == effectsPath && t == effectsTime) return;
                    text = File.ReadAllText(path, Encoding.UTF8);
                }
            }
            catch (Exception) { text = null; }
            FxConfig c = text != null ? FxConfig.Parse(text) : null;
            if (c == null || c.Fatal)
            {
                if (!force && effectsHow.StartsWith("built-in")) return;
                c = FxConfig.Parse(Resource("ScMotionYawVR.effects.default.json"));
                how = "built-in defaults" + (text != null ? " (" + path + " has errors)" : "");
                path = "";
            }
            engine.SetConfig(c);
            effectsPath = path;
            effectsTime = t;
            effectsHow = how + (path != "" ? " " + path : "");
            for (int s = 0; s < fxNames.Length; s++) fxIndex[s] = engine.IndexOf(fxNames[s]);
        }

        /// effects.json: the plugin setting, else SC_HAPTICS_CONFIG, else (under Wine) the Linux
        /// home's sc_haptics\effects.json, else %USERPROFILE%\sc_haptics\effects.json (Windows).
        static string FindEffects(string configured, out string how)
        {
            if (!string.IsNullOrWhiteSpace(configured)) { how = "plugin setting"; return configured.Trim(); }
            string env = Environment.GetEnvironmentVariable("SC_HAPTICS_CONFIG");
            if (!string.IsNullOrWhiteSpace(env)) { how = "SC_HAPTICS_CONFIG"; return env.Trim(); }
            var cands = new List<string>();
            foreach (string v in new[] { "WINEHOMEDIR", "HOME" })
            {
                string h = Environment.GetEnvironmentVariable(v);
                if (string.IsNullOrWhiteSpace(h)) continue;
                h = h.Trim();
                if (h.StartsWith(@"\??\", StringComparison.Ordinal)) h = h.Substring(4);
                else if (h.StartsWith("/", StringComparison.Ordinal)) h = "Z:" + h.Replace('/', '\\');
                if (h.Length >= 3 && h[1] == ':') cands.Add(h.TrimEnd('\\') + @"\sc_haptics\effects.json");
            }
            string profile = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
            if (!string.IsNullOrEmpty(profile)) cands.Add(Path.Combine(profile, "sc_haptics", "effects.json"));
            foreach (string c in cands)
                try { if (File.Exists(c)) { how = "SC Haptics effects.json"; return c; } } catch (Exception) { }
            how = "built-in defaults (no effects.json found)";
            return cands.Count > 0 ? cands[0] : "effects.json";
        }

        // ---- telemetry in
        void ReceiveLoop()
        {
            var ep = new IPEndPoint(IPAddress.Any, 0);
            while (running)
            {
                byte[] data;
                try { data = udp.Receive(ref ep); }
                catch (SocketException) { continue; }          // timeout: check `running` again
                catch (ObjectDisposedException) { break; }
                catch (Exception) { continue; }
                if (data == null || data.Length == 0 || data.Length > 65000) continue;
                Handle(Encoding.UTF8.GetString(data));
            }
        }

        internal void Handle(string text)
        {
            double now = clock.Elapsed.TotalSeconds;
            Dictionary<string, object> pkt;
            try { pkt = MiniJson.Parse(text) as Dictionary<string, object>; }
            catch (Exception) { pkt = null; }
            lock (lk)
            {
                packets++;
                if (pkt == null) { parseErrors++; return; }
                object nm;
                if (pkt.TryGetValue("name", out nm) && nm is string && (string)nm == SelfTestName) { selfTests++; return; }
                if (nm is string && (string)nm == RouteName)
                {
                    object mo;
                    double md;
                    routeMessages++;
                    if (pkt.TryGetValue("motion", out mo) && MiniJson.TryNumber(mo, out md))
                    {
                        bool on = md >= 0.5;
                        if (routeSeen && on != routeMotion)
                            modeNotice = on ? "Star Citizen: Motion Bridge switched GameLink to MOTION + vibration: the seat moves again."
                                            : "Star Citizen: Motion Bridge switched GameLink to VIBRATION ONLY: motion inputs go to 0.";
                        routeMotion = on;
                        routeSeen = true;
                    }
                    else parseErrors++;
                    return;
                }
                object evo;
                double evd;
                if (!pkt.TryGetValue("ev", out evo) || !MiniJson.TryNumber(evo, out evd)) { parseErrors++; return; }
                int ev = (int)evd;
                lastRx = now;
                try { engine.OnPacket(ev, pkt, now); } catch (Exception) { parseErrors++; }
                try
                {
                    if (ev == 3) motion.OnEv3(pkt, now);
                    else if (ev == 18) motion.OnEv18(pkt, now);
                    else if (ev == 10) motion.OnEv10(pkt, now);
                    else if (ev == 1)
                    {
                        string id = MiniJson.Field(pkt, 30) as string;
                        if (!string.IsNullOrWhiteSpace(id)) shipId = id.Trim();
                    }
                    else if (ev == 2) { motion.OnEv2(); shipId = ""; }
                }
                catch (Exception) { parseErrors++; }
            }
        }

        // ---- inputs out
        void OutputLoop()
        {
            var vals = new double[MotionPath.N];
            double last = clock.Elapsed.TotalSeconds, nextCfg = last + 1.0;
            float[] buf = null;
            string notice;
            while (running)
            {
                Thread.Sleep(10);
                double now = clock.Elapsed.TotalSeconds;
                double dt = Math.Min(0.1, Math.Max(0.0, now - last));
                last = now;
                lock (lk)
                {
                    if (buf == null || buf.Length != inputs.Length) buf = new float[inputs.Length];
                    if (now >= nextCfg)
                    {
                        nextCfg = now + 1.0;
                        try { LoadEffects(effectsSetting, false); } catch (Exception) { }
                        try { LoadProfilesMode(false); } catch (Exception) { }
                    }
                    Compute(now, dt, vals, buf);
                    notice = modeNotice;
                    modeNotice = null;
                }
                if (notice != null) Notify(notice.Contains("MULTIPLE") ? NotificationType.WARNING : NotificationType.INFO, notice);
                if (controller == null) continue;
                for (int i = 0; i < buf.Length; i++)
                {
                    try { controller.SetInput(i, buf[i]); } catch (Exception) { }
                }
            }
        }

        internal void Compute(double now, double dt, double[] vals, float[] buf)   // under lk
        {
            bool live = motion.Tick(now, dt, vals);
            bool seated = motion.Seated(now);
            heading += vals[MotionPath.YawRate] * dt;
            while (heading > 180) heading -= 360;
            while (heading < -180) heading += 360;
            // 0.3.0: single profile -> plain motion inputs (p = 1), multiple profiles -> class inputs (m = 1); a mode
            // change fades over 0.5 s, so the seat never gets both and never jumps
            double modeStep = dt / MotionPath.Fade;
            modeFade = multiProfiles ? Math.Min(1.0, modeFade + modeStep) : Math.Max(0.0, modeFade - modeStep);
            routeFade = routeMotion ? Math.Min(1.0, routeFade + modeStep) : Math.Max(0.0, routeFade - modeStep);
            double p = (1.0 - modeFade) * routeFade, m = modeFade * routeFade;
            buf[I_YawRate] = (float)(vals[MotionPath.YawRate] * p);
            buf[I_PitchRate] = (float)(vals[MotionPath.PitchRate] * p);
            buf[I_RollRate] = (float)(vals[MotionPath.RollRate] * p);
            buf[I_YawDelta] = (float)(vals[MotionPath.YawRate] * YawDeltaRef * p);
            buf[I_Heading] = (float)(heading * p);
            buf[I_Surge] = (float)(vals[MotionPath.Surge] * p);
            buf[I_Sway] = (float)(vals[MotionPath.Sway] * p);
            buf[I_Heave] = (float)(vals[MotionPath.Heave] * p);
            buf[I_VelF] = (float)vals[MotionPath.VelForward];
            buf[I_VelL] = (float)vals[MotionPath.VelLateral];
            buf[I_VelU] = (float)vals[MotionPath.VelUp];
            buf[I_Speed] = (float)vals[MotionPath.Speed];
            buf[I_Active] = live ? 1f : 0f;
            buf[I_Gain] = (float)motion.Gain;
            buf[I_Landed] = motion.Landed ? 1f : 0f;
            buf[I_Gear] = (float)motion.Gear;
            buf[I_Engines] = (float)motion.Engines;
            buf[I_Vtol] = (float)motion.Vtol;
            buf[I_Connected] = now - lastRx < 1.0 ? 1f : 0f;
            double amp = 0, freq = 0;
            for (int n = 1; n <= 4; n++)
            {
                double a, f;
                engine.Shaker(n, -1, now, seated, out a, out f);
                if (a > amp) { amp = a; freq = f; }
            }
            if (now - lastRx > MotionPath.Stale + MotionPath.Ramp) amp = 0;   // no telemetry (other output active): silent
            buf[I_VibAmp] = (float)amp;
            buf[I_VibFreq] = (float)(amp > 0 ? freq : 0);
            // 0.2.0 motion classes: the class of the vehicle fades in, every other class fades out (0.5 s)
            classNow = VehicleClass.ClassOf(shipId, motion.Kind, motion.Size, overrides, catalogue, out classHow, seated);
            double step = dt / MotionPath.Fade;
            for (int c = 1; c < VehicleClass.Count; c++)
            {
                classFade[c] = c == classNow ? Math.Min(1.0, classFade[c] + step) : Math.Max(0.0, classFade[c] - step);
                double k = classFade[c] * classGain[c] * m;
                int b = I_ClassBase + ClassSlots * (c - 1);
                buf[b + 0] = (float)(vals[MotionPath.YawRate] * k);
                buf[b + 1] = (float)(vals[MotionPath.YawRate] * YawDeltaRef * k);
                buf[b + 2] = (float)(vals[MotionPath.PitchRate] * k);
                buf[b + 3] = (float)(vals[MotionPath.RollRate] * k);
                buf[b + 4] = (float)(vals[MotionPath.Surge] * k);
                buf[b + 5] = (float)(vals[MotionPath.Sway] * k);
                buf[b + 6] = (float)(vals[MotionPath.Heave] * k);
            }
            buf[I_Class] = classNow;
            buf[I_ClassGain] = classNow == VehicleClass.None ? 0f : (float)(classFade[classNow] * m);   // m includes the route
            for (int s = 0; s < fxNames.Length; s++)
            {
                int k = MotionInputs.Length + s;
                if (k >= buf.Length) break;
                buf[k] = fxIndex[s] >= 0 ? (float)engine.Value(fxIndex[s], now, seated) : 0f;
            }
        }

        // ---- helpers
        void Notify(NotificationType t, string text)
        {
            try { dispatcher?.ShowNotification(t, text); } catch (Exception) { }
        }

        string Resource(string name)
        {
            try
            {
                using (Stream s = GetType().Assembly.GetManifestResourceStream(name))
                {
                    if (s == null) return "";
                    using (var r = new StreamReader(s, Encoding.UTF8)) return r.ReadToEnd();
                }
            }
            catch (Exception) { return ""; }
        }

        /// For the status line of tests and the Input Monitor notes.
        internal string Status()
        {
            lock (lk)
                return string.Format(System.Globalization.CultureInfo.InvariantCulture,
                    "port {0}, packets {1}, parse errors {2}, self-test posts ignored {3}, frames {4} (ground {7}), glitches {5}, effects {6}, " +
                    "vehicle {8}, class {9} ({10}), profiles: {11}, route: {12}",
                    port, packets, parseErrors, selfTests, motion.Frames, motion.Glitches, effectsHow, motion.GroundFrames,
                    shipId == "" ? "-" : shipId, VehicleClass.Names[classNow], classHow, ModeText(),
                    !routeSeen ? "motion (no route message)" : (routeMotion ? "motion + vibration" : "VIBRATION ONLY") +
                    " (" + routeMessages + " messages)");
        }
    }
}
