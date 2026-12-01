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

        public Config() { }
    }

    [Export(typeof(Game))]
    [ExportMetadata("Name", "Star Citizen (SC Motion Bridge)")]
    // GameLink reads this with float.Parse (PluginManager.Update): ONE dot only, like YawVR's own
    // plugins ("1.0", "1.1"). "0.1.0" made GameLink crash at start (YG-3). Our own version: Version below.
    [ExportMetadata("Version", "0.1")]
    public class StarCitizenPlugin : Game
    {
        public const string Version = "0.1.1-untested";
        public const string SelfTestName = "sc_start_selftest";   // the launcher's self-test posts
        const double TickSeconds = 0.01;                          // output loop, 100 Hz
        const double YawDeltaRef = 0.02;                          // YawDelta = yaw rate x 20 ms

        static readonly string[] MotionInputs =
        {
            "YawRate", "PitchRate", "RollRate", "YawDelta", "Heading",
            "Surge", "Sway", "Heave", "VelForward", "VelLateral", "VelUp", "Speed",
            "Active", "Gain", "Landed", "Gear", "EnginesOn", "Vtol", "Connected",
            "VibAmp", "VibFreq",
        };
        const int I_YawRate = 0, I_PitchRate = 1, I_RollRate = 2, I_YawDelta = 3, I_Heading = 4,
            I_Surge = 5, I_Sway = 6, I_Heave = 7, I_VelF = 8, I_VelL = 9, I_VelU = 10, I_Speed = 11,
            I_Active = 12, I_Gain = 13, I_Landed = 14, I_Gear = 15, I_Engines = 16, I_Vtol = 17,
            I_Connected = 18, I_VibAmp = 19, I_VibFreq = 20;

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
            lock (lk)
            {
                motion.Reset();
                heading = 0;
                lastRx = -1e9;
                if (inputs == null) BuildInputs();
                LoadEffects(effectsSetting, true);
            }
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
                   effectsHow + ". UNTESTED plugin: first run with nobody in the seat.");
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
                object evo;
                double evd;
                if (!pkt.TryGetValue("ev", out evo) || !MiniJson.TryNumber(evo, out evd)) { parseErrors++; return; }
                int ev = (int)evd;
                lastRx = now;
                try { engine.OnPacket(ev, pkt, now); } catch (Exception) { parseErrors++; }
                try
                {
                    if (ev == 3) motion.OnEv3(pkt, now);
                    else if (ev == 10) motion.OnEv10(pkt, now);
                    else if (ev == 2) motion.OnEv2();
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
            while (running)
            {
                Thread.Sleep(10);
                double now = clock.Elapsed.TotalSeconds;
                double dt = Math.Min(0.1, Math.Max(0.0, now - last));
                last = now;
                lock (lk)
                {
                    if (buf == null || buf.Length != inputs.Length) buf = new float[inputs.Length];
                    if (now >= nextCfg) { nextCfg = now + 1.0; try { LoadEffects(effectsSetting, false); } catch (Exception) { } }
                    Compute(now, dt, vals, buf);
                }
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
            buf[I_YawRate] = (float)vals[MotionPath.YawRate];
            buf[I_PitchRate] = (float)vals[MotionPath.PitchRate];
            buf[I_RollRate] = (float)vals[MotionPath.RollRate];
            buf[I_YawDelta] = (float)(vals[MotionPath.YawRate] * YawDeltaRef);
            buf[I_Heading] = (float)heading;
            buf[I_Surge] = (float)vals[MotionPath.Surge];
            buf[I_Sway] = (float)vals[MotionPath.Sway];
            buf[I_Heave] = (float)vals[MotionPath.Heave];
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
                    "port {0}, packets {1}, parse errors {2}, self-test posts ignored {3}, frames {4}, glitches {5}, effects {6}",
                    port, packets, parseErrors, selfTests, motion.Frames, motion.Glitches, effectsHow);
        }
    }
}
