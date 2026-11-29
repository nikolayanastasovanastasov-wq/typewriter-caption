# typewriter-caption

A Claude skill (and standalone Python script) that burns a **typewriter-style
caption with sound** into vertical video for TikTok, Reels and Shorts.

Letters appear one by one with a human, uneven rhythm and a block cursor. Every
keystroke has a synthesized click, there is a carriage return between lines and
a small bell at the end. The classic film location title:

```
VARANASI, INDIA
ON THE GANGES · 25.3° N▌
```

<p align="center">
  <img src="assets/demo.gif" width="300" alt="Typewriter caption VARANASI, INDIA typed over a boat ride on the Ganges at sunset">
</p>
<p align="center">
  <a href="assets/demo.mp4">▶ Watch with sound</a> · Varanasi, India · <code>--style film --layout fit --font-size 64</code>
</p>

- Works with **Latin, Cyrillic and Greek**
- **No samples, no assets**: the sound is generated in code
- Two looks: `film` (shadow and outline) and `plaque` (dark rounded box)
- Horizontal footage is placed over a blurred fill; vertical footage is cropped
- Several captions in sequence, with per-caption speed and position
- Video and audio come out exactly the requested length, 30 fps

## Install

### As a Claude Code plugin

```
/plugin marketplace add nikolayanastasovanastasov-wq/typewriter-caption
/plugin install typewriter-caption@typewriter-caption
```

### As a plain skill

Copy `skills/typewriter-caption/` into `~/.claude/skills/` (all projects) or
`.claude/skills/` in one project.

### Requirements

```bash
pip install -r requirements.txt     # pillow, numpy
brew install ffmpeg                 # or apt install ffmpeg / winget install ffmpeg
```

## Use it with Claude

Ask in plain words, for example:

> Put a typewriter title "LISBON, PORTUGAL / 38.7° N" over the first 8 seconds of trip.mp4

Claude reads the skill, picks the layout and style, and runs the script.

## Use it without Claude

```bash
python3 skills/typewriter-caption/tools/typewriter.py \
  --src clip.mp4 --ss 3 --dur 10 --out out.mp4 \
  --line "VARANASI, INDIA" --line "ON THE GANGES · 25.3° N" \
  --style film --layout fit
```

Several captions in a row:

```bash
python3 skills/typewriter-caption/tools/typewriter.py \
  --src clip.mp4 --dur 6.4 --out out.mp4 \
  --beats-json examples/beats.example.json --style plaque --clicks-only
```

All options are in [`skills/typewriter-caption/SKILL.md`](skills/typewriter-caption/SKILL.md)
and `python3 typewriter.py --help`.

## Tips

- Write in CAPITALS. Shorten the text instead of shrinking the font: about 18
  characters per line at the default size, two lines at most.
- Use it for a place title or a second beat, not for a hook: typing from zero
  takes about 3 seconds. For a hook, use `pretyped` so the first words are
  visible at frame 0.
- On silent footage, add `--ambient room-tone.mp3`, or `--clicks-only` and put
  music on later.

## License

MIT. See [LICENSE](LICENSE).
