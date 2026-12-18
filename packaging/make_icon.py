"""Draw the SwimDL icon and write icon.png, icon.icns, icon.ico."""
import io, struct, sys, os
from PIL import Image, ImageDraw

out_dir = sys.argv[1]
N = 1024
SS = 4  # supersample
W = N * SS
img = Image.new("RGBA", (W, W), (0, 0, 0, 0))
d = ImageDraw.Draw(img)
pad = int(W * 0.09)              # macOS-style margin around the tile
r = int(W * 0.2)
# tile with a vertical gradient
tile = Image.new("RGBA", (W - 2 * pad, W - 2 * pad))
td = ImageDraw.Draw(tile)
top, bot = (36, 170, 226), (10, 110, 170)
for y in range(tile.height):
    t = y / tile.height
    td.line([(0, y), (tile.width, y)], fill=tuple(int(a + (b - a) * t) for a, b in zip(top, bot)) + (255,))
mask = Image.new("L", tile.size, 0)
ImageDraw.Draw(mask).rounded_rectangle([0, 0, tile.width - 1, tile.height - 1], r, fill=255)
img.paste(tile, (pad, pad), mask)

def P(x, y):  # coordinates in a 32x32 design grid inside the tile
    s = (W - 2 * pad) / 32
    return (pad + x * s, pad + y * s)

white = (255, 255, 255, 255)
s = (W - 2 * pad) / 32
# music note: two stems joined by a beam, two heads
d.polygon([P(12.2, 6.3), P(22.6, 4.0), P(22.6, 6.8), P(12.2, 9.1)], fill=white)
d.rectangle([P(12.2, 6.6), P(14.0, 17.2)], fill=white)
d.rectangle([P(20.8, 4.6), P(22.6, 15.2)], fill=white)
for cx, cy in ((10.6, 17.4), (19.2, 15.4)):
    x0, y0 = P(cx - 3.0, cy - 2.3); x1, y1 = P(cx + 3.0, cy + 2.3)
    d.ellipse([x0, y0, x1, y1], fill=white)
# two waves: smooth strokes drawn as overlapping discs on their own layer
import math
for base, alpha in ((23.0, 255), (27.6, 140)):
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    rr = s * 0.85
    for i in range(1201):
        x, y = P(4.5 + i * 23 / 1200, base + 1.3 * math.sin(i / 1200 * 2 * math.pi * 2))
        ld.ellipse([x - rr, y - rr, x + rr, y + rr], fill=(255, 255, 255, 255))
    if alpha < 255:
        a = layer.getchannel("A").point(lambda v: v * alpha // 255)
        layer.putalpha(a)
    img = Image.alpha_composite(img, layer)

icon = img.resize((N, N), Image.LANCZOS)
icon.save(os.path.join(out_dir, "icon.png"))

# .icns: PNG-compressed entries
entries = [(b"ic07", 128), (b"ic08", 256), (b"ic09", 512), (b"ic10", 1024), (b"ic11", 32), (b"ic12", 64), (b"ic13", 256), (b"ic14", 512)]
chunks = b""
for tag, size in entries:
    buf = io.BytesIO(); icon.resize((size, size), Image.LANCZOS).save(buf, "PNG")
    data = buf.getvalue(); chunks += tag + struct.pack(">I", len(data) + 8) + data
open(os.path.join(out_dir, "icon.icns"), "wb").write(b"icns" + struct.pack(">I", len(chunks) + 8) + chunks)
icon.save(os.path.join(out_dir, "icon.ico"), sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
print("ok")
