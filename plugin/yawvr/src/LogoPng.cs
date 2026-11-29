// LogoPng - the plugin's pictures for GameLink's game list, drawn in code as PNG files so the
// repository holds no binary image files. Plain shapes only (no fonts, no System.Drawing).
using System;
using System.IO;
using System.IO.Compression;

namespace StarCitizenHaptics
{
    static class LogoPng
    {
        /// w x h picture: dark blue background, a light ring (the seat) and an arrow (motion).
        public static Stream Make(int w, int h)
        {
            var px = new byte[w * h * 4];
            double cx = w / 2.0, cy = h / 2.0, r = Math.Min(w, h) * 0.34, t = Math.Max(2.0, Math.Min(w, h) * 0.05);
            for (int y = 0; y < h; y++)
                for (int x = 0; x < w; x++)
                {
                    int i = (y * w + x) * 4;
                    double k = (double)y / Math.Max(1, h - 1);
                    byte R = (byte)(12 + 10 * k), G = (byte)(24 + 20 * k), B = (byte)(48 + 40 * k);
                    double dx = x + 0.5 - cx, dy = y + 0.5 - cy, d = Math.Sqrt(dx * dx + dy * dy);
                    if (Math.Abs(d - r) < t) { R = 120; G = 190; B = 255; }
                    // arrow: a chevron pointing right, inside the ring
                    double ax = dx / r, ay = Math.Abs(dy / r);
                    if (ax > -0.45 && ax < 0.55 && Math.Abs(ax - (0.55 - ay * 1.1)) < t / r * 1.4 && ay < 0.5)
                    { R = 255; G = 170; B = 40; }
                    px[i] = R; px[i + 1] = G; px[i + 2] = B; px[i + 3] = 255;
                }
            return new MemoryStream(Encode(w, h, px), false);
        }

        static byte[] Encode(int w, int h, byte[] rgba)
        {
            var raw = new MemoryStream();
            for (int y = 0; y < h; y++)
            {
                raw.WriteByte(0);   // filter: none
                raw.Write(rgba, y * w * 4, w * 4);
            }
            byte[] z;
            using (var zs = new MemoryStream())
            {
                using (var zl = new ZLibStream(zs, CompressionLevel.Optimal, true)) raw.WriteTo(zl);
                z = zs.ToArray();
            }
            var o = new MemoryStream();
            o.Write(new byte[] { 137, 80, 78, 71, 13, 10, 26, 10 }, 0, 8);
            var ihdr = new byte[13];
            Be(ihdr, 0, (uint)w); Be(ihdr, 4, (uint)h);
            ihdr[8] = 8; ihdr[9] = 6; ihdr[10] = 0; ihdr[11] = 0; ihdr[12] = 0;   // 8-bit RGBA
            Chunk(o, "IHDR", ihdr);
            Chunk(o, "IDAT", z);
            Chunk(o, "IEND", new byte[0]);
            return o.ToArray();
        }

        static void Be(byte[] b, int at, uint v)
        {
            b[at] = (byte)(v >> 24); b[at + 1] = (byte)(v >> 16); b[at + 2] = (byte)(v >> 8); b[at + 3] = (byte)v;
        }

        static void Chunk(Stream o, string type, byte[] data)
        {
            var len = new byte[4];
            Be(len, 0, (uint)data.Length);
            o.Write(len, 0, 4);
            var td = new byte[4 + data.Length];
            for (int i = 0; i < 4; i++) td[i] = (byte)type[i];
            Buffer.BlockCopy(data, 0, td, 4, data.Length);
            o.Write(td, 0, td.Length);
            var crc = new byte[4];
            Be(crc, 0, Crc(td));
            o.Write(crc, 0, 4);
        }

        static uint[] table;

        static uint Crc(byte[] d)
        {
            if (table == null)
            {
                var t = new uint[256];
                for (uint n = 0; n < 256; n++)
                {
                    uint c = n;
                    for (int k = 0; k < 8; k++) c = (c & 1) != 0 ? 0xEDB88320u ^ (c >> 1) : c >> 1;
                    t[n] = c;
                }
                table = t;
            }
            uint x = 0xFFFFFFFFu;
            foreach (byte b in d) x = table[(x ^ b) & 0xFF] ^ (x >> 8);
            return x ^ 0xFFFFFFFFu;
        }
    }
}
