---
name: abc-score-writer
version: "0.2.14"
description: >-
  Compose a complete SheetSage2-style two-voice ABC score from Arabic lyrics
  and a style prompt (Arabic maqam, tarab, symphonic metal, etc.). The model
  writes a compact musical Blueprint; deterministic Python tools handle
  notation math, bar sums, voice alignment, maqam spelling, and abc2midi
  validation. Use whenever the user asks to write, compose, generate, or
  design a score, melody, song, or .abc file from lyrics and a style, even if
  they do not say "ABC" or "Blueprint". Do NOT use for editing an existing
  SheetSage2 transcription or for audio rendering.
---

# ABC Score Writer

Compose a **sung bayt**, not a scale walked up and down. You write the
Blueprint; Python does the notation math and validation. Never hand-write ABC
or edit `song.abc`; sanctioned overrides are `syl`, `meta.allow_1_32`, the form
plan/`--recompose` and `meta.flag_exceptions` (`references/vocal_craft.md`).

**Loop:** `intake -> Blueprint -> compile -> inspect -> patch Blueprint -> release`.
After the first clean compile, fix `TARGET edited` and `DURATION`; the other
style flags are advisory info and their measured values stay in the JSON. Edit
**only the flagged lines or bars**. A round is one patch, one recompile, one
inspect: after **two** rounds stop and report the remaining style flags instead
of hunting for a passing variant. Chasing a number with random variants fits the
metric, not the music. A new reviewer request or a hard-gate failure starts a
new round; the two-round stop is only for chasing style metrics. Hard gates still
must be clean.

## 1. Intake

```bash
python3 <skill>/scripts/intake_lyrics.py --in prompt.txt -o intake.json \
  --skeleton blueprint_skeleton.json
```

Read the table: each line gets an id (`verse_1.L1`), role (`sadr`/`ajuz`),
bayt number and bar budget. Roles come from a trailing `...`, else alternate.
Tashkeel is counted; unvocalized lines are `estimated`.

The skeleton's sections, bars, `ch`, `syl` and `meta.targets` are **defaults**;
`ch` is a starting progression, not a fixed loop.

**Lyric duration cap.** Intake counts Arabic letters (`Lo`, U+0600–U+06FF;
tashkeel/digits excluded) and caps the skeleton at `0.371 × N` seconds at the
score's meter/tempo (four-bar rounding) — arabmaqamrock's natural sung pace.
This is a **maximum, not an exact length**: a shorter form is left untouched,
an overlong one is trimmed in instrumental bars or short intro/outro lines.
The four-bar shatr and eight-bar bayt stay intact. The printed `p95`
(`111.1 + 0.3126 × N` s) is a looser bound. A form plan wins (cap reported, not
enforced); `--no-fit-duration` keeps the header-derived form.

**Form plan.** Lyric headers are the default. For a bridge, a longer intro, a
metric break or a recomposed final chorus, pass `--form-plan plan.json`
(`form_plan/1`; full example in `tests/fixtures/form/goldfish_form.json`):

```json
{"schema":"form_plan/1","sections":[
 {"id":"intro","kind":"intro","source":"intro","bars":17,
  "instrumental_before":4,"vocal_bars":8,"instrumental_after":5},
 {"id":"verse_1","kind":"verse","source":"verse_1","bars":40},
 {"id":"chorus","kind":"chorus","source":"chorus","bars":24},
 {"id":"bridge","kind":"bridge","source":"verse_2","bars":9,
  "metric_break":{"bar":5,"meter":"1/4"}},
 {"id":"chorus_2","kind":"chorus","source":"chorus_2","bars":42,
  "copy_from":"chorus","tag_from_bar":41}]}
```

`instrumental_before`, `instrumental_after` and `pickup` carry no lyric;
syllables spread over `vocal_bars`. `copy_from` copies bars with `from`/`take`;
tag bars are rewritten explicitly. Set `"recompose": true` instead of
`copy_from` to give a repeated chorus its own bars and `syl`. `target form` is
one-file evidence (`n=1`).

**Harmony plan.** Choose 6–9 chords from the target vocabulary and a harmonic
rhythm; override the default when the melody calls:

```bash
python3 <skill>/scripts/intake_lyrics.py --in prompt.txt -o intake.json \
  --skeleton blueprint_skeleton.json \
  --progression "Dm Eb Gm C Bb F" --harmonic-rhythm 2
```

Opt-in taste knobs are `meta.breath_beats`, `meta.hold_band`,
`--cadence-reserve` and `--ins-under-vocal`; see `references/vocal_craft.md`.

## 2. Write `fill.json`

One compact file, not a full Blueprint:

```json
{"meta":{},"motifs":{"R1":{"ins":"1:.5 b2:.5 1:2"}},
 "fill":{"verse_1":[["1:1 b2:1 1:2","rest"],["4:1 b3:1 4:2","1:4"]]}}
```

One `[voc, ins]` row per skeleton bar in section order, or a dict with `voc`,
`ins`, `ch`, `syl`. Fill `voc`/`ins`; override `ch`/`syl` when the harmony,
words or cadence call for it. To vary a repeated chorus, pass
`--recompose chorus_2` to intake (repeatable or comma-separated); a form-plan
section may set `"recompose": true`. That writes a normal section with `bars` +
`syl`, so the usual fill rows apply. Do not fill an untouched `same_as` section.
`rest` fills a bar; `r:<beats>` is a timed rest. Write each line's own rhythm and
contour; do not loop one template over lines or sections.

**Grammar:** `degree:beats`. Degrees `1,b2,2,b3,3,4,b5,5,b6,6,b7,7` (also `#4`);
trailing `+`/`-` shift octaves. Durations are beats (`0.25`, `0.5`, `1`, `2`);
`~` ties. Full schema, `ch` lists, per-bar `meter`, errors:
`references/blueprint_schema.md`. Worked examples: `assets/example_fill.json`,
`assets/example_blueprint_skeleton.json`, `assets/phrase_bank.json`.
`scripts/author_fill.py` turns `{line: degrees}` into rows (`--merge`).

## 3. Compile and inspect

```bash
python3 <skill>/scripts/compile_abc.py \
  --skeleton blueprint_skeleton.json --fill fill.json -o song.abc \
  --intake intake.json --report song.report.json \
  --validation-out song.validation.abc --strict
python3 <skill>/scripts/validate_and_inspect.py song.abc \
  --report song.report.json --validation song.validation.abc
```

**Dry run.** `--check` reports every bar error plus craft/variety; compile for the final check.

A verse that is not whole bayts fails with `bad_verse_bars`; the compiler
inserts the missing breath. The grid is `L:1/16`
unless a sub-1/16 value is inside a melisma or `meta.allow_1_32` is set.

**Reading the ABC surface:** a whole-bar rest is `Z4|`/`Z2|`; a 1.25-beat note
is written as a tie. Step/repeat/interval counts cross bar and section
boundaries, so they can differ from a per-bar hand count.

- **Hard gates:** `bar_sum`, `syl_mismatch`/`no_syl`, `range`, `grid`,
  `bad_chord`, `bad_motif`, `bad_repeat`, `bad_group`, `bad_tie`, `bad_meter`,
  `bad_section`, `bad_verse_bars` (verses), `breath_space`, any `abc2midi`
  error/warning, `DURATION unrepresentable` (not the lyric budget).
- **Style checks:** CRAFT, target deltas, Ins/melody/contour, variety, PACE,
  lyric `DURATION` (over the `0.371 × N` cap only, 10% tolerance). Style
  flags invite a look, not a patch: fix only a hard gate, `TARGET edited` or
  `DURATION`. Lower the tempo only when the brief does not fix it.
  `--verbose` lists all; fail only if `meta.targets.craft` is true with
  `--strict`. `TARGET` prints the top three deltas or `TARGET matches profile`;
  `--verbose` adds full comparison and `BAND (info)` corpus context; corpus
  bands are context, the form plan and lyric structure decide sections.
- `ACCEPTED` marks a style flag declared in `meta.flag_exceptions`; `--strict`
  does not fail it. Hard errors cannot be accepted away.
- **Flag order and bands:** `references/metrics.md`.

## 4. Patch the Blueprint, not the ABC

Change the smallest unit — one bar, motif or section reference — then recompile.
Style flags are info, not a patch order; fixes: `references/vocal_craft.md`.

## 5. Release

Deliver (section 6) when every hard gate above is clean and `syl` covers the vocal bars.
Style flags invite a look, not an order; a declared trait or accepted
exception may stay. `TARGET edited` means `meta.targets` no longer
matches what intake wrote: change a target only when the owner asked. No `w:`
lines.

## 6. Deliver `out.zip`

Last step of every run: zip the final artifacts as `out.zip` and present that
file, not the loose files. Fixed order prefixes (a skipped optional file leaves
a gap, never a renumbering):

`00_form_plan.json` (only if used), `01_intake.json`,
`02_blueprint_skeleton.json`, `03_fill.json`, `04_song.abc`,
`05_song.report.json`, `06_song.validation.abc`.

```bash
python3 <skill>/scripts/package_out.py --intake intake.json \
  --skeleton blueprint_skeleton.json --fill fill.json --abc song.abc \
  --report song.report.json --validation song.validation.abc \
  [--form-plan plan.json] -o out.zip
```

Run it after the last recompile; it refuses to write if a required file is
missing. Save `out.zip` in the shared outputs folder, present it, and add one
short note on remaining style flags.

## Five rules

1. **Line shape:** 4 bars per shatr / 8 per bayt is the default, not a law;
   short lines may take 2, and a form plan may set another budget.
2. **Cadence:** sadr on the maqam's second (`2`, or `b2` for Kurd, Hijaz,
   Bayati, Saba, Huzam), `4` or `5`; ajuz on `5`, or `1` at a section end;
   do not end both halves alike.
3. **Breath:** half a bar (`r:1` in 2/4; `r:1.5`/`r:2` in 4/4).
4. **Motif:** state a 4–6 note cell, vary it with `vary:end-`, `+oct` or
   `shift:<n>`; avoid literal copies.
5. **Arc/rhythm:** "deep" is timbre, not octave; a high-tessitura verse is
   valid for tarab/operatic styles, starting low is a low-target default. A
   chorus can lift by median, peak or density. Save one climax. Use mostly
   short notes (1–1.3 per syllable); hold only a cadence word.

**Maqam:** Kurd on D uses `b2`, `b3`, `b6`, `b7`, cadencing on `1`, `4`, `5`;
a sadr may rest on the maqam's second (`b2` here), never on `1`. MAQAM fit
below 80% suggests a natural `2`/`3` replaced `b2`/`b3`
(`references/maqam.md`). `assets/target_profile.json` (`target_profile/2`) sets
meter/tempo, range, tessitura, chords, Ins and melody bands from the four LoRA
transcriptions; `assets/corpus_profile.json` is verbose-only context.

## Rules

- The model composes; tools measure.
- Stdlib only, plus `abc2midi`.
- If `abc2midi` is missing: `apt-get update && apt-get install abcmidi`,
  `brew install abcMIDI`, or set `ABC2MIDI=/path/to/abc2midi`.
