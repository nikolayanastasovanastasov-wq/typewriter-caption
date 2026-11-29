---
name: typewriter-caption
description: Burns a typewriter-style caption into a vertical 9:16 video (TikTok, Reels, Shorts) — letters appear one by one with a block cursor and synthesized key clicks, a carriage return between lines and a small bell at the end, the classic film "location title" (e.g. "VARANASI, INDIA / 25.3° N"). Works with Latin, Cyrillic and Greek. Use when the user wants text that types itself on screen, a typewriter or typing effect with sound, a film-style location or coordinates title, an establishing-shot caption, or several typed captions in sequence over a clip.
---

# Typewriter caption

One script does it all: `tools/typewriter.py`. It draws every frame with Pillow,
synthesizes the key sounds with NumPy (no samples) and composites with ffmpeg.
Output is 1080x1920, 30 fps, H.264 + AAC, video and audio exactly `--dur` long.

Requirements: Python 3.9+, `pip install pillow numpy`, ffmpeg + ffprobe on PATH.

## Usage

Paths below are relative to this skill's folder.

```bash
python3 tools/typewriter.py \
  --src clip.mp4 --ss 3 --dur 10 --out out.mp4 \
  --line "VARANASI, INDIA" --line "ON THE GANGES · 25.3° N" \
  --style film --layout fit
```

Several captions one after another: put them in a JSON file and pass
`--beats-json beats.json` (see `examples/beats.example.json` in the repo):

```json
[{"start": 0,   "end": 3.75, "lines": ["LOOKS LIKE AN", "EXPENSIVE HOTEL."], "pretyped": [13, 0]},
 {"start": 3.75, "end": 6.4, "lines": ["IT'S NOT A HOTEL."], "cps": 28, "y": 1300}]
```

- `pretyped`: per line, how many characters are already on screen at `start`.
  Use it when the first words must be readable from frame 0.
- `cps`, `y`: per-caption speed and vertical position.
- A last caption whose `end` reaches `--dur` stays on screen to the end.

## Options

| option | default | what it does |
| --- | --- | --- |
| `--style` | `film` | `film`: no box, soft shadow and thin outline. `plaque`: translucent dark rounded box, best on bright or busy footage |
| `--layout` | `fit` | `fit`: horizontal footage, full frame over a blurred, darkened copy. `fit-classic`: lighter blur. `vertical`: footage is already 9:16 |
| `--font-size` | `76` | px on 1080x1920 |
| `--y` | `240` | top of the first line, px |
| `--align` | `center` | each line is centered by its full width, so letters never shift while typing. `left` uses `--x` |
| `--cps` | `22` | characters per second |
| `--line-pause` | `0.45` | pause before a new line |
| `--start` | `0.4` | single caption: seconds before typing starts |
| `--hold-fade` | `1.2` | single caption: fade-out starts this long before the end |
| `--ambient` | | audio file used instead of the clip's own sound |
| `--clicks-only` | | audio track is only the typewriter, add music later in an editor |
| `--no-sound` | | no clicks, keep the clip's sound |
| `--click-vol` | `0.9` | |
| `--ambient-lufs` | `-20` | loudness of the clip or ambient sound; `-16` for quiet footage |
| `--font` | auto | any monospace .ttf. Auto-detects Courier New Bold, Liberation Mono Bold, DejaVu Sans Mono Bold |
| `--seed` | `7` | typing rhythm; same seed gives the same render |

A source with no audio track falls back to typewriter sounds only. Set
`TW_THREADS=0` to let ffmpeg use every core (the default caps it at 2 so the
machine stays usable). A 10 s clip renders in about 30 s on a laptop.

## Defaults that work (tested on real travel footage)

- **CAPITALS.** Lowercase Courier is small and reads poorly on a phone. Capitals
  read well and look like a film title.
- **Size:** 76 px centered fits about 18 characters per line; 64 px fits about
  26. **Shorten the text rather than shrinking the font.** Two lines at most.
  The script refuses a line that does not fit and tells you the largest size
  that would.
- **Rhythm:** 22 characters per second with uneven gaps (x0.6 to x1.5), a short
  pause after `,` and `·`, a carriage return between lines. The cursor is solid
  while typing, blinks after, and the caption fades out at the end.
- **Sound:** keys, space and return each sound different, plus a bell after the
  last line. It is a sound effect in the scene, not music.
- **Style:** `film` for a cinematic look on calm footage, `plaque` when the
  background is bright or busy.

## How to use it well

1. **Use it for the place or the second beat, not for a hook.** Typing from
   zero takes about 3 s, and a hook has to be readable at frame 0. If the hook
   must type, use `pretyped` (first words already there) and `cps` of 40 or more.
2. **Check the clip's own sound first** (`ffmpeg -i clip.mp4 -af volumedetect -f null -`).
   If it is near silent, pass `--ambient` with a room tone or nature sound, or
   use `--clicks-only` and add music later.
3. **Layout:** `fit` for horizontal footage (the text sits on the blurred band,
   always readable); `vertical` for 9:16 footage. With `vertical`, look where
   faces are in the frame before choosing `--y` or a per-caption `y`
   (for example `1250` to put text low when heads are at the top).
4. **Facts in a location title must be right.** Never invent coordinates or
   place names. Ask, or look them up.
5. **After rendering, check the frame count**:
   `ffprobe -v error -count_frames -select_streams v -show_entries stream=nb_read_frames -of csv=p=0 out.mp4`
   should be `--dur` x 30.

## Known limits

- Output is always 1080x1920 at 30 fps.
- Not tested with 3 or more lines per caption.
- Right-to-left scripts (Arabic, Hebrew) and CJK are not supported by the
  default fonts; pass a suitable monospace font with `--font` and test.
