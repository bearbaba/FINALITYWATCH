#!/usr/bin/env python3
"""Build the 72s FINALITYWATCH demo video from the real 2026-12-09 dataset."""
import json
import os
import subprocess
import sys

from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.join(os.path.dirname(__file__), "..")
DATA = json.load(open(os.path.join(ROOT, "data/observation-2026-12-09.json")))
W, H = 1280, 720
BG = (11, 18, 32)
CARD = (18, 28, 48)
LINE = (36, 49, 79)
TEXT = (232, 238, 252)
MUTED = (159, 176, 208)
ACCENT = (77, 163, 255)
WARN = (255, 184, 77)
BAD = (255, 107, 107)
OK = (46, 204, 113)


def font(size, bold=False):
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold
        else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for c in candidates:
        if os.path.exists(c):
            return ImageFont.truetype(c, size)
    return ImageFont.load_default()


def base(kicker, title):
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.text((70, 60), kicker, font=font(26, True), fill=ACCENT)
    d.text((70, 105), title, font=font(52, True), fill=TEXT)
    return img, d


def lines(d, items, x=70, y=230, size=30, gap=52, color=TEXT):
    for it in items:
        d.text((x, y), it, font=font(size), fill=color)
        y += gap
    return y


def footer(d, text):
    d.text((70, H - 60), text, font=font(22), fill=MUTED)


blocks = DATA["blocks"]
intervals = [b["timestamp"] - a["timestamp"]
             for a, b in zip(blocks, blocks[1:])]
stalls = [(blocks[i + 1]["number"], g)
          for i, g in enumerate(intervals) if g > 15]
frames = []

# 1 title
img, d = base("GENLAYER VALIDATOR TRACK · CLARKE TESTNET", "FINALITYWATCH")
lines(d, ["Finality & block-production observability",
          "for Clarke validators — read-only, reproducible.",
          "", "Live observation: 2026-12-09 · 300 blocks · public RPC"], y=250, size=34, gap=58)
footer(d, "github.com/bearbaba/FINALITYWATCH")
frames.append(img)

# 2 problem
img, d = base("THE PROBLEM", "Validators fly blind on finality")
lines(d, ["How far behind is finality right now?",
          "Is block production stalling — or is it my node?",
          "Can I prove what the chain did in a given window?",
          "", "FINALITYWATCH answers all three from public RPC headers."], size=31, gap=56)
frames.append(img)

# 3 method
img, d = base("METHOD", "300 headers, zero keys, zero transactions")
lines(d, ["eth_getBlockByNumber over blocks 916000–916299",
          "plus 90 seconds of live head/finalized polling.",
          "Every number re-checks against the public RPC",
          "with the block numbers in the committed dataset."], size=31, gap=56)
frames.append(img)

# 4 finality lag chart
img, d = base("FINDING 1 · FINALITY LAG", "234 blocks behind (~31 minutes)")
latest, fin = DATA["latest_block"], DATA["finalized_block"]
x0, y0, bw = 120, 300, 900
d.rectangle([x0, y0, x0 + bw, y0 + 46], fill=ACCENT)
d.text((x0, y0 - 44), f"latest {latest}", font=font(28, True), fill=TEXT)
lagw = int(bw * (fin - (latest - 400)) / 400)
d.rectangle([x0, y0 + 110, x0 + lagw, y0 + 156], fill=WARN)
d.text((x0, y0 + 66), f"finalized {fin}", font=font(28, True), fill=TEXT)
lines(d, ["lag = 234 blocks ≈ 1873 seconds of chain time",
          "live polls: head frozen 90s, lag 236 → 240 on re-check"],
      y=540, size=29, gap=50)
frames.append(img)

# 5 interval chart
img, d = base("FINDING 2 · BURSTY PRODUCTION", "Median 1s, p95 25.1s, worst gap 180s")
x0, y0, cw, ch = 80, 560, 1120, 300
d.line([x0, y0, x0 + cw, y0], fill=LINE, width=2)
step = cw / len(intervals)
for i, g in enumerate(intervals):
    h = min(ch, g / 180.0 * ch)
    color = BAD if g > 15 else ACCENT
    d.rectangle([x0 + i * step, y0 - h, x0 + i * step + max(1, step - 1), y0],
                fill=color)
d.text((x0, y0 + 16), "block interval per block (red = stall > 15s)",
       font=font(24), fill=MUTED)
lines(d, [f"25 stall events in 300 blocks · mean 7.154s · 618 txs · 0 empty"],
      y=225, size=29)
frames.append(img)

# 6 stalls table
img, d = base("FINDING 2 · STALL EVENTS", "Every stall is re-checkable")
y = 230
d.text((70, y), "Block", font=font(26, True), fill=MUTED)
d.text((420, y), "Gap (s)", font=font(26, True), fill=MUTED)
y += 48
for num, gap in stalls[:8]:
    d.text((70, y), str(num), font=font(28), fill=TEXT)
    d.text((420, y), str(gap), font=font(28), fill=BAD)
    y += 46
lines(d, [f"… {len(stalls)} stalls total, full table in the report"],
      y=y + 10, size=27)
frames.append(img)

# 7 tests + scope
img, d = base("VERIFICATION", "28/28 tests · CI on Ubuntu + Windows")
lines(d, ["Deterministic unit tests: lag math, stall rules,",
          "percentiles, verdicts, report rendering.",
          "Dataset regenerates the report byte-for-byte.",
          "", "Scope: public-RPC headers only — no runtime or",
          "reward attestation. Thresholds are operator defaults."], size=29, gap=52)
frames.append(img)

# 8 closing
img, d = base("FINALITYWATCH", "See finality before it bites")
lines(d, ["One command turns public headers into a",
          "pass / warn / fail health gate for your validator.",
          "", "Repo: github.com/bearbaba/FINALITYWATCH",
          "Dataset + report committed for full re-checking."], size=31, gap=56)
frames.append(img)

outdir = os.path.join(os.path.dirname(__file__), "frames")
os.makedirs(outdir, exist_ok=True)
for i, fr in enumerate(frames):
    fr.save(os.path.join(outdir, f"frame-{i:02d}.png"))
list_path = os.path.join(outdir, "list.txt")
with open(list_path, "w") as fh:
    for i in range(len(frames)):
        fh.write(f"file 'frame-{i:02d}.png'\nduration 9\n")
    fh.write(f"file 'frame-{len(frames)-1:02d}.png'\n")
out = os.path.join(os.path.dirname(__file__),
                   "finalitywatch-demo-2026-12-09.mp4")
subprocess.run(
    ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", list_path,
     "-vf", "fps=30,format=yuv420p", "-c:v", "libx264", "-r", "30", out],
    check=True, capture_output=True)
print("wrote", out, os.path.getsize(out), "bytes")
