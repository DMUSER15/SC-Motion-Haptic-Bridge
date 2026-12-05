// MotionPath - Star Citizen vehicle frames -> motion values for YawVR GameLink.
// UNTESTED ON A YAWVR RIG (testing branch). See docs/YAWVR.md.
//
// The same rules as the bridge (scripts/lm_simhub3.py, verified on a 6DOF rig with SimHub),
// in native units, NOT scaled (GameLink's own multipliers do the scaling):
//   rates  : yaw = -w[2]*DEG, pitch = -w[0]*DEG, roll = +w[1]*DEG   (w = ev3 id35, rad/s)
//            yaw > 0 turning right, pitch > 0 nose DOWN, roll > 0 rolling right
//   linear : surge = a[1], sway = a[0], heave = a[2]                (a = ev3 id40, m/s2)
//   vel    : forward v[1], lateral v[0], up v[2]                     (v = ev3 id9, m/s)
//   landed gate : id92 >= 0.99 and |v| < 0.5 -> linear = 0
//   glitch hold : any |a| > 300 m/s2 or a non-finite value -> keep the last good frame
//   seat gate   : seated = latest ev10 id38 == 1, no older than 0.25 s, no ev2 since;
//                 gain g fades 0 -> 1 in 0.5 s while seated; not seated: live frames are
//                 ignored, the last seated values are held and faded to 0 in 0.5 s
//   stale ramp  : no ev3 for 0.3 s -> values ramp linearly to 0 in 0.5 s
// 0.2 (plugin 0.2.0): ground vehicles. They send ev18 frames INSTEAD of ev3 (seen only parked so far,
//   session 33). Mapping by analogy with ev3, NOT yet checked on a drive (Inferred):
//   id35 angular velocity (rad/s, same axes / signs as ev3), id9 velocity (m/s), id8 linear
//   acceleration (m/s2). No gear field -> no landed gate. Same glitch hold, seat gate and stale ramp.
//   Kind / Size: what the frames say about the vehicle (ev18 = ground; ev3 id44 = 1 gravlev, else a
//   ship of size ev3 id43), used for the motion class only when the ship id is not known.
// Not thread-safe by itself: the plugin calls it under its lock.
using System;
using System.Collections.Generic;

namespace StarCitizenHaptics
{
    sealed class MotionPath
    {
        public const double Deg = 180.0 / Math.PI;
        public const double Stale = 0.3, Ramp = 0.5, Fade = 0.5, SeatWindow = 0.25, GroundV = 0.5, Glitch = 300.0;
        public const int SeatValue = 1;

        // value slots
        public const int YawRate = 0, PitchRate = 1, RollRate = 2, Surge = 3, Sway = 4, Heave = 5,
            VelForward = 6, VelLateral = 7, VelUp = 8, Speed = 9, N = 10;

        readonly double[] live = new double[N];
        readonly double[] held = new double[N];
        bool haveGood;
        double lastEv3 = -1e9, roleTime = -1e9;
        int role = -1;
        bool left;
        double gain;

        public double Gear, Engines, Vtol;
        public bool Landed;
        public long Frames, Glitches, GroundFrames;
        public int Kind = VehicleClass.KindUnknown, Size;

        static double[] Vec(object o)
        {
            var l = o as List<object>;
            if (l == null || l.Count != 3) return null;
            var r = new double[3];
            for (int k = 0; k < 3; k++)
            {
                double x;
                if (!MiniJson.TryNumber(l[k], out x)) return null;
                r[k] = x;
            }
            return r;
        }

        static bool Finite(double[] v)
        {
            foreach (double x in v) if (double.IsNaN(x) || double.IsInfinity(x)) return false;
            return true;
        }

        public void OnEv3(Dictionary<string, object> pkt, double now)
        {
            Frames++;
            lastEv3 = now;
            double x;
            if (MiniJson.TryNumber(MiniJson.Field(pkt, 92), out x)) Gear = x;
            if (MiniJson.TryNumber(MiniJson.Field(pkt, 4), out x)) Engines = x;
            if (MiniJson.TryNumber(MiniJson.Field(pkt, 42), out x)) Vtol = x;
            object ao = MiniJson.Field(pkt, 40), wo = MiniJson.Field(pkt, 35), vo = MiniJson.Field(pkt, 9);
            double gl;
            Kind = MiniJson.TryNumber(MiniJson.Field(pkt, 44), out gl) && gl == 1 ? VehicleClass.KindGravlev : VehicleClass.KindShip;
            double sz;
            Size = MiniJson.TryNumber(MiniJson.Field(pkt, 43), out sz) ? (int)sz : 0;
            Frame(ao, wo, vo, true);
        }

        /// 0.2: ground-vehicle frame (ev18): id35 angular velocity, id9 velocity, id8 acceleration (Inferred)
        public void OnEv18(Dictionary<string, object> pkt, double now)
        {
            Frames++;
            GroundFrames++;
            lastEv3 = now;
            Kind = VehicleClass.KindGround;
            Size = 0;
            Gear = 0;
            Frame(MiniJson.Field(pkt, 8), MiniJson.Field(pkt, 35), MiniJson.Field(pkt, 9), false);
        }

        void Frame(object ao, object wo, object vo, bool landedGate)
        {
            double[] a = ao == null ? new double[3] : Vec(ao);
            double[] w = wo == null ? new double[3] : Vec(wo);
            double[] v = vo == null ? new double[3] : Vec(vo);
            if (a == null || w == null || v == null || !Finite(a) || !Finite(w) || !Finite(v)
                || Math.Abs(a[0]) > Glitch || Math.Abs(a[1]) > Glitch || Math.Abs(a[2]) > Glitch)
            {
                Glitches++;
                return;   // keep the last good frame (haveGood) as it is
            }
            double spd = Math.Sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2]);
            Landed = landedGate && Gear >= 0.99 && spd < GroundV;
            live[YawRate] = -w[2] * Deg;
            live[PitchRate] = -w[0] * Deg;
            live[RollRate] = w[1] * Deg;
            live[Surge] = Landed ? 0 : a[1];
            live[Sway] = Landed ? 0 : a[0];
            live[Heave] = Landed ? 0 : a[2];
            live[VelForward] = v[1];
            live[VelLateral] = v[0];
            live[VelUp] = v[2];
            live[Speed] = spd;
            haveGood = true;
        }

        public void OnEv10(Dictionary<string, object> pkt, double now)
        {
            double r;
            if (!MiniJson.TryNumber(MiniJson.Field(pkt, 38), out r)) return;
            role = (int)r;
            roleTime = now;
            if (role == SeatValue) left = false;
        }

        public void OnEv2() { left = true; Kind = VehicleClass.KindUnknown; Size = 0; }   // 0.2: on foot = no vehicle

        public bool Seated(double now)
        {
            return !left && role == SeatValue && now - roleTime <= SeatWindow;
        }

        public bool Fresh(double now) { return now - lastEv3 <= Stale; }

        public double Gain { get { return gain; } }

        /// Advance by dt and write the gated values into outv (length N). Returns true while
        /// motion is live (seated, fresh frames, gain > 0).
        public bool Tick(double now, double dt, double[] outv)
        {
            bool seated = Seated(now);
            if (seated && haveGood) Array.Copy(live, held, N);
            gain = seated ? Math.Min(1.0, gain + dt / Fade) : Math.Max(0.0, gain - dt / Fade);
            double age = now - lastEv3;
            double stale = age <= Stale ? 1.0 : Math.Max(0.0, 1.0 - (age - Stale) / Ramp);
            double f = gain * stale;
            for (int i = 0; i < N; i++) outv[i] = held[i] * f;
            return f > 0 && seated;
        }

        /// Forget everything (plugin start / stop).
        public void Reset()
        {
            Array.Clear(live, 0, N);
            Array.Clear(held, 0, N);
            haveGood = false;
            lastEv3 = roleTime = -1e9;
            role = -1;
            left = false;
            gain = 0;
            Gear = Engines = Vtol = 0;
            Landed = false;
            Kind = VehicleClass.KindUnknown;
            Size = 0;
        }
    }
}
