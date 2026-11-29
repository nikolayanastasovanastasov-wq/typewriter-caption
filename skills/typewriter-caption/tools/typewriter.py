#!/usr/bin/env python3
"""Typewriter caption burn-in for vertical clips (1080x1920, TikTok / Reels / Shorts).

Letters appear one by one with uneven, human timing and a block cursor, while
synthesized key clicks (different for letter / space / carriage return) and a
small bell play in sync. Frames are drawn with Pillow, sound is generated with
NumPy, and ffmpeg composites everything. No samples, no external assets.

Single caption:
  python3 typewriter.py --src clip.mp4 --ss 3 --dur 10 --out out.mp4 \
      --line "VARANASI, INDIA" --line "ON THE GANGES · 25.3° N" --style film

Several captions in sequence (--beats-json), see examples/beats.example.json:
  [{"start":0,"end":3.75,"lines":["LOOKS LIKE AN","EXPENSIVE HOTEL."],"pretyped":[13,0]},
   {"start":3.75,"end":6.4,"lines":["IT'S NOT A HOTEL.","IT'S AN APARTMENT."],"cps":28}]
  pretyped = per-line count of characters already on screen at `start` (no click).
  Use it for a hook that must be readable at frame 0. Optional per-beat "y"
  overrides --y. A last beat whose "end" >= --dur is held to the end without fading.

Requires: Python 3.9+, Pillow, NumPy, ffmpeg + ffprobe on PATH.
MIT License.
"""
import argparse, json, os, random, shutil, subprocess, sys, tempfile, wave
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

ap = argparse.ArgumentParser(description='Burn a typewriter-style caption with key-click sound into a vertical video.')
ap.add_argument('--src', required=True, help='source video')
ap.add_argument('--out', required=True, help='output .mp4')
ap.add_argument('--line', action='append', help='single-caption mode; repeat once per line; CAPS read best')
ap.add_argument('--beats-json', help='JSON file with a list of captions in sequence (see docstring)')
ap.add_argument('--ss', type=float, default=0.0, help='start offset in the source, seconds')
ap.add_argument('--dur', type=float, default=10.0, help='output duration, seconds')
ap.add_argument('--style', choices=['film', 'plaque'], default='film',
                help='film = no box, soft shadow + thin outline; plaque = translucent dark rounded box')
ap.add_argument('--layout', choices=['fit', 'fit-classic', 'vertical'], default='fit',
                help='fit = horizontal source, full frame over a blurred, darkened fill; '
                     'fit-classic = same idea, lighter blur, stretched fill; '
                     'vertical = source is already 9:16 (scale + crop)')
ap.add_argument('--font', help='path to a monospace .ttf/.otf (default: auto-detect Courier New Bold, '
                               'Liberation Mono Bold or DejaVu Sans Mono Bold)')
ap.add_argument('--font-size', type=int, default=76)
ap.add_argument('--y', type=int, default=240, help='top of the first line, px on 1080x1920')
ap.add_argument('--x', type=int, default=90, help='left margin (only with --align left)')
ap.add_argument('--align', choices=['center', 'left'], default='center',
                help='center = each line centered by its FULL width, so letters never shift while typing')
ap.add_argument('--cps', type=float, default=22.0, help='typing speed, characters per second')
ap.add_argument('--line-pause', type=float, default=0.45, help='pause before a new line (carriage return)')
ap.add_argument('--start', type=float, default=0.4, help='single-caption mode: seconds before typing starts')
ap.add_argument('--hold-fade', type=float, default=1.2, help='single-caption mode: fade-out begins this long before the end')
ap.add_argument('--ambient', help='audio file used INSTEAD of the source audio (room tone, nature sound)')
ap.add_argument('--clicks-only', action='store_true', help='audio track = only the typewriter sounds (add music later)')
ap.add_argument('--ambient-lufs', type=float, default=-20.0, help='loudness target for the ambient/source audio')
ap.add_argument('--no-sound', action='store_true', help='no key clicks, keep the source/ambient audio')
ap.add_argument('--click-vol', type=float, default=0.9)
ap.add_argument('--seed', type=int, default=7, help='random seed for the typing rhythm (same seed = same render)')
a = ap.parse_args()

for tool in ('ffmpeg', 'ffprobe'):
    if not shutil.which(tool):
        raise SystemExit(f'{tool} not found on PATH. Install ffmpeg first (macOS: brew install ffmpeg).')
if not os.path.exists(a.src):
    raise SystemExit(f'Source not found: {a.src}')

W, H, FPS, DUR = 1080, 1920, 30, a.dur

# ---- font: monospace, bold, with Latin + Cyrillic + Greek coverage
FONT_CANDIDATES = [
    '/System/Library/Fonts/Supplemental/Courier New Bold.ttf',                 # macOS
    'C:/Windows/Fonts/courbd.ttf',                                             # Windows
    '/usr/share/fonts/truetype/liberation/LiberationMono-Bold.ttf',            # Debian / Ubuntu
    '/usr/share/fonts/liberation-mono/LiberationMono-Bold.ttf',                # Fedora
    '/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf',
    '/usr/share/fonts/dejavu-sans-mono-fonts/DejaVuSansMono-Bold.ttf',
]
font_path = a.font or next((p for p in FONT_CANDIDATES if os.path.exists(p)), None)
if not font_path or not os.path.exists(font_path):
    raise SystemExit('No monospace font found. Pass one with --font /path/to/font.ttf')
font = ImageFont.truetype(font_path, a.font_size)
cw = font.getlength('M'); LH = int(a.font_size * 1.45)

# ---- beats
if a.beats_json:
    with open(a.beats_json, encoding='utf-8') as fh:
        beats = json.load(fh)
    for b in beats:
        b.setdefault('cps', a.cps); b.setdefault('pretyped', [0] * len(b['lines']))
    single = False
else:
    if not a.line: raise SystemExit('Give --line (repeat per line) or --beats-json')
    beats = [{'start': a.start, 'end': DUR, 'lines': a.line, 'cps': a.cps, 'pretyped': [0] * len(a.line)}]
    single = True
maxlen_all = max(len(l) for b in beats for l in b['lines'])
too_wide = (cw * maxlen_all + 72 > W - 40) if a.align == 'center' else (a.x + cw * maxlen_all + a.font_size > W - 20)
if too_wide:
    fit = int((W - 112) / (cw / a.font_size * maxlen_all))
    raise SystemExit(f'Text too wide: {maxlen_all} chars at {a.font_size}px. Shorten the line '
                     f'(better) or use --font-size {fit} or less.')
MAXLINES = max(len(b['lines']) for b in beats)

# ---- keystroke timeline per beat
random.seed(a.seed)
events = []  # (time, beat, line, col, char)
for bi, b in enumerate(beats):
    t = b['start']
    for li, line in enumerate(b['lines']):
        pre = b['pretyped'][li]
        if li > 0 and pre < len(line): t += a.line_pause
        for ci, ch in enumerate(line):
            if ci < pre: continue
            events.append((t, bi, li, ci, ch))
            t += 1 / b['cps'] * random.uniform(0.6, 1.5) + (0.16 if ch in ',·' else 0)
    b['end_type'] = t
END_TYPE_LAST = beats[-1]['end_type']

def state(tt):
    """-> (beat index or None, shown lines, cursor (line, col) or None)"""
    for bi, b in enumerate(beats):
        if b['start'] <= tt < b['end']:
            shown = [l[:b['pretyped'][i]] for i, l in enumerate(b['lines'])]
            cur = None
            last_pre = max((i for i, p in enumerate(b['pretyped']) if p), default=None)
            if last_pre is not None: cur = (last_pre, b['pretyped'][last_pre])
            for te, ebi, li, ci, ch in events:
                if ebi == bi and te <= tt: shown[li] = b['lines'][li][:ci + 1]; cur = (li, ci + 1)
            if cur is None: cur = (0, 0)
            return bi, shown, cur
    return None, None, None

def lx(line):
    return (W - cw * len(line)) / 2 if a.align == 'center' else a.x

# overlay is rendered only for the text region, which keeps the PNG frames small
_ys = [b.get('y', a.y) for b in beats]
RY = max(0, min(_ys) - 28 - 40); RH = min(H - RY, max(_ys) + LH * MAXLINES + 56 + 40 - RY)

def render(outdir):
    os.makedirs(outdir, exist_ok=True); cache = {}
    for f in range(int(DUR * FPS)):
        tt = f / FPS; bi, shown, cur = state(tt)
        if bi is None: key = ('empty',)
        else:
            b = beats[bi]
            blink = tt < b['end_type'] + 0.05 or int((tt - b['end_type']) * 2.6) % 2 == 0
            alpha = 1.0
            if single and tt >= DUR - a.hold_fade: alpha = max(0.0, 1 - (tt - (DUR - a.hold_fade)) / 0.5)
            key = (bi, tuple(shown), cur if blink else None, round(alpha, 2))
        if key not in cache:
            lay = Image.new('RGBA', (W, H), (0, 0, 0, 0))
            if key != ('empty',):
                b = beats[bi]; ml = max(len(l) for l in b['lines']); by = b.get('y', a.y)
                d = ImageDraw.Draw(lay)
                if a.style == 'plaque':
                    bx0 = (W - (cw * ml + 72)) / 2 if a.align == 'center' else a.x - 36
                    d.rounded_rectangle([bx0, by - 28, bx0 + cw * ml + 72, by - 28 + LH * len(b['lines']) + 56],
                                        radius=26, fill=(0, 0, 0, 150))
                sh = Image.new('RGBA', (W, H), (0, 0, 0, 0)); ds = ImageDraw.Draw(sh)
                for li, txt in enumerate(shown):
                    ds.text((lx(b['lines'][li]) + 3, by + li * LH + 4), txt, font=font, fill=(0, 0, 0, 255))
                if a.style == 'film': sh = sh.filter(ImageFilter.GaussianBlur(5))
                lay = Image.alpha_composite(lay, sh); d = ImageDraw.Draw(lay)
                for li, txt in enumerate(shown):
                    d.text((lx(b['lines'][li]), by + li * LH), txt, font=font, fill=(255, 255, 255, 255),
                           stroke_width=3 if a.style == 'plaque' else 2, stroke_fill=(0, 0, 0, 255))
                if cur and key[2]:
                    li, col = cur; x = lx(b['lines'][li]) + col * cw + 4; y = by + li * LH
                    d.rectangle([x, y + 6, x + cw * 0.6, y + a.font_size + 2], fill=(255, 255, 255, 235))
                if key[3] < 1: lay.putalpha(lay.getchannel('A').point(lambda v: int(v * key[3])))
            cache[key] = lay.crop((0, RY, W, RY + RH))
        cache[key].save(f'{outdir}/f_{f:04d}.png')

SR = 48000
def click(kind):
    """One synthesized keystroke: filtered noise burst + a short low thump."""
    n = int(SR * 0.09); x = np.arange(n) / SR
    noise = np.random.randn(n) * np.exp(-x * 220)
    noise = np.convolve(noise, [1, -0.6], 'same'); noise = np.convolve(noise, np.ones(3) / 3, 'same')
    f0 = {'key': 170, 'space': 110, 'ret': 90}[kind]
    amp = {'key': 1.0, 'space': 1.15, 'ret': 1.5}[kind]
    return (noise * 0.9 + np.sin(2 * np.pi * f0 * x) * np.exp(-x * 70) * 0.9) * amp

def build_clicks(path):
    np.random.seed(3); buf = np.zeros(int(SR * DUR)); last = {}
    for te, bi, li, ci, ch in events:
        if li != last.get(bi, 0) or (li > 0 and ci == 0 and bi not in last):
            i = int(SR * max(0, te - 0.25)); c = click('ret'); buf[i:i + len(c)] += c[:len(buf) - i] * 0.9
        last[bi] = li
        c = click('space' if ch == ' ' else 'key') * random.uniform(0.75, 1.1)
        i = int(SR * te)
        if i < len(buf): buf[i:i + len(c)] += c[:len(buf) - i]
    x = np.arange(int(SR * 1.2)) / SR
    ding = (np.sin(2 * np.pi * 2350 * x) + 0.4 * np.sin(2 * np.pi * 4700 * x)) * np.exp(-x * 5) * 0.5
    i = int(SR * (END_TYPE_LAST + 0.25))
    if i < len(buf): buf[i:i + len(ding)] += ding[:len(buf) - i]
    buf /= max(1e-9, np.abs(buf).max()); buf *= 0.55
    with wave.open(path, 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((buf * 32767).astype(np.int16).tobytes())

def has_audio(path):
    r = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'a', '-show_entries', 'stream=index',
                        '-of', 'csv=p=0', path], capture_output=True, text=True)
    return bool(r.stdout.strip())

clicks_only = a.clicks_only
if not clicks_only and not a.ambient and not has_audio(a.src):
    if a.no_sound:
        raise SystemExit('Source has no audio and --no-sound was given: nothing to put on the audio track. '
                         'Drop --no-sound or pass --ambient.')
    print('Note: source has no audio track, using the typewriter sounds only.', file=sys.stderr)
    clicks_only = True

tmp = tempfile.mkdtemp(prefix='tw_')
try:
    render(f'{tmp}/frames')
    inputs = ['-ss', str(a.ss), '-t', str(DUR), '-i', a.src, '-framerate', str(FPS), '-i', f'{tmp}/frames/f_%04d.png']
    if a.layout == 'fit':
        base = ('[0:v]fps=30,split[a][b];[a]scale=-2:1920,crop=1080:1920,gblur=sigma=25,eq=brightness=-0.15[bg];'
                '[b]scale=1080:-2[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1[base]')
    elif a.layout == 'fit-classic':
        base = ('[0:v]fps=30,split[a][b];[a]scale=1080:1920,gblur=sigma=18,eq=brightness=-0.05:saturation=0.9[bg];'
                '[b]scale=1080:-2[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1[base]')
    else:
        base = '[0:v]fps=30,scale=-2:1920,crop=1080:1920,setsar=1[base]'
    vf = f'{base};[base][1:v]overlay=0:{RY}:format=auto,setsar=1,format=yuv420p[v]'
    if clicks_only:
        build_clicks(f'{tmp}/clicks.wav'); inputs += ['-i', f'{tmp}/clicks.wav']
        af = f'[2:a]volume={a.click_vol},aformat=sample_rates=48000:channel_layouts=stereo,apad[a]'
    else:
        if a.ambient: inputs += ['-i', a.ambient]; amb = '[2:a]'
        else: amb = '[0:a]'
        nxt = 3 if a.ambient else 2
        af = f'{amb}loudnorm=I={a.ambient_lufs}:TP=-1.5:LRA=11,aformat=sample_rates=48000:channel_layouts=stereo[amb]'
        if a.no_sound: af += ';[amb]apad[a]'
        else:
            build_clicks(f'{tmp}/clicks.wav'); inputs += ['-i', f'{tmp}/clicks.wav']
            af += (f';[{nxt}:a]volume={a.click_vol},aformat=sample_rates=48000:channel_layouts=stereo[clk];'
                   '[amb][clk]amix=inputs=2:duration=longest:normalize=0,apad[a]')
    # Threads are capped at 2 by default so a laptop stays usable during a render.
    # TW_THREADS=0 removes the cap.
    _th = os.environ.get('TW_THREADS', '2')
    _thr = ['-threads', _th, '-filter_complex_threads', _th] if _th != '0' else []
    # Audio is rendered in a SEPARATE pass. With ffmpeg 8.x, loudnorm inside the same
    # filter_complex as the video can drop video frames (multi-second freezes).
    subprocess.run(['ffmpeg', '-v', 'error', '-y', *_thr, *inputs, '-filter_complex', af, '-map', '[a]',
                    '-t', str(DUR), '-c:a', 'pcm_s16le', f'{tmp}/audio.wav'], check=True)
    cmd = ['ffmpeg', '-v', 'error', '-y', *_thr, *inputs[:inputs.index('-framerate') + 4], '-i', f'{tmp}/audio.wav',
           '-filter_complex', vf, '-map', '[v]', '-map', '2:a',
           '-t', str(DUR), '-c:v', 'libx264', '-crf', '18', '-preset', 'medium',
           *(['-x264-params', f'threads={_th}'] if _th != '0' else []), '-c:a', 'aac', '-b:a', '192k',
           '-movflags', '+faststart', a.out]
    subprocess.run(cmd, check=True)
    print(f'OK -> {a.out}')
finally:
    shutil.rmtree(tmp, ignore_errors=True)
