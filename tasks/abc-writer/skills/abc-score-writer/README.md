# abc-score-writer

A lean, deterministic skill for composing SheetSage2-style two-voice ABC
scores from Arabic lyrics and a style prompt.

The model writes a **Blueprint** (scale degrees, beats, syllables, chords,
motifs). Python does the notation math and validation. No third-party packages.

This is a clean-room replacement for the legacy `02_maqam-score`
patch-by-patch workflow. The old architecture mixed composition with notation
repair; this one separates them: the model composes, the compiler and
inspector measure, and the model patches the Blueprint rather than the ABC.

Version 0.2.x adds the missing **vocal craft** layer. The corpus can measure a
transcription, but it has no lyrics, so it cannot tell whether a tune follows
the words. `CRAFT` checks shatr/bayt length, breath, sadr/ajuz cadence, register,
and a long-note **ceiling**; its structural thresholds were calibrated on one
singable score and three with the aimless-scalar defect. Since 0.2.6 the target
profile (`assets/target_profile.json`, schema `target_profile/2`) sets range,
tessitura, chord vocabulary, Ins density, melody ratios, pace and rhythm
variety from the owner's four LoRA transcriptions, not from the corpus. The
inspector prints the top target deltas on the default card. Since 0.2.7 the
score length is also capped by the Arabic letter count in the lyrics. Form
plans, per-bar meter, intra-bar chords and accepted style flags are optional
Blueprint features. Since 0.2.8 a `compile_abc.py --check` dry run reports all
fill problems at once, flags name the bars responsible, and
`references/metrics.md` is the single source of truth for every band and
definition. The rules, terminology, and a worked eight-bar bayt are in
`references/vocal_craft.md`; profile provenance is in `references/corpus.md`.
All bands are provisional and advisory.

## Quick start

```bash
python3 scripts/intake_lyrics.py --in prompt.txt -o intake.json \
  --skeleton blueprint_skeleton.json

# optional: a target form and a chosen harmony
python3 scripts/intake_lyrics.py --in prompt.txt -o intake.json \
  --skeleton blueprint_skeleton.json \
  --form-plan form.json \
  --progression "Dm C Bb Gm Am F A" --harmonic-rhythm 2

python3 scripts/compile_abc.py \
  --skeleton blueprint_skeleton.json --fill fill.json -o song.abc \
  --intake intake.json --report song.report.json \
  --validation-out song.validation.abc --strict

python3 scripts/validate_and_inspect.py song.abc \
  --report song.report.json --validation song.validation.abc \
  --abc2midi /path/to/abc2midi
```

Write `voc`/`ins` rows in `fill.json`; `ch` and `syl` default to the skeleton
but may be overridden per bar. The default `ch` is the target profile's chord
vocabulary at a two-bar harmonic rhythm, not a fixed loop. The inspector prints
one line on success; add `--verbose` for the full card and the target
comparison.

The delivered `song.abc` mirrors the corpus: `V: Vocal` + `V: Ins`, no `w:`
lyrics, 4-bar voice blocks, chord symbols on the vocal, `Z` for silent bars.

### Lyric duration cap

Intake derives a **maximum** score length from the words, following the
arabmaqamrock method: `N` Arabic letters (Unicode `Lo` in U+0600–U+06FF, so
tashkeel, punctuation and Latin text do not count) at a natural sung pace of
`0.371 s/letter`. At the score's meter and tempo that becomes a bar ceiling
rounded to a four-bar phrase. This is a cap, not an exact length: a shorter
form is left alone, and an overlong one is trimmed in instrumental bars or
short intro/outro lines so the four-bar shatr and eight-bar bayt stay intact.
The `DURATION` line prints the cap, the looser p95 bound `111.1 + 0.3126 × N`
seconds, and the skeleton bar count. An explicit `--form-plan` is authoritative
(the cap is reported, not enforced), and `--no-fit-duration` keeps the
header-derived form. The compiled score's report carries the cap, and the
inspector's `DURATION` line flags only an overrun beyond a 10% tolerance.

## Install

Copy this directory into your skills folder, or package it as a zip:

```bash
# OpenCode
cp -r abc-score-writer ~/.config/opencode/skills/
# Claude Code
cp -r abc-score-writer ~/.claude/skills/

# or package
cd ..
zip -r abc-score-writer.zip abc-score-writer
```

`abc2midi` is required for validation. Install it with your package manager
(`apt-get install abcmidi`, `brew install abcMIDI`) or set `ABC2MIDI`.

## Corpus profile

`assets/corpus_profile.json` is mined from the 670-file SheetSage2 corpus.
`references/corpus.md` is the readable summary. Rerun the miner with:

```bash
python3 scripts/mine_corpus.py --corpus /path/to/670_arabic_songs_abc_scores \
  --out assets/corpus_profile.json
```

## Target profile (0.2.6)

`assets/target_profile.json` (schema `target_profile/2`) is measured on the
owner's four LoRA transcriptions of the same 28-line poem. It sets the default
meter/tempo, vocal range and span, tessitura, chord vocabulary and progression,
Ins density, melody ratios, and pace. Section-dependent metrics are one-file
evidence (`n=1`) from `goldfish_sectioned.abc`; the four-file bands are marked
provisional. The corpus stays for structural statistics only. Regenerate from a
folder of ABC files, the words, and a labelled file:

```bash
python3 scripts/measure_targets.py --abc-dir /path/to/transcriptions \
  --lyrics words.txt --sectioned labelled.abc \
  -o assets/target_profile.json
```

Every band is wide, provisional, and named with its source in the JSON. The
The owner's real Style-block brief (`wolf_lyrics_style.txt`) was not in the fix
pack, so intake was checked on the lyrics-only file.

## Optional abcsim assets (0.2.3)

Three assets from `akbargherbal/abcsim` are shipped, all optional and read by
scripts rather than by the model. Their provenance (tag, commit, SHA-256, and
the AI-generated source corpus) is in `assets/PROVENANCE.md`.

- **Phrase seeds.** `assets/phrase_bank.json` holds 48 real vocal phrases in
  the Blueprint `degree:beats` grammar. Intake prints up to three matching
  8-beat seeds with `--seeds N` (default `0`, off; cap 3):

  ```bash
  python3 scripts/intake_lyrics.py --in prompt.txt -o intake.json \
    --skeleton blueprint_skeleton.json --seeds 3
  ```

  Seeds are stdout-only: `intake.json` and the skeleton are unchanged. They
  are offered only for 8-beat lines; a 16-beat shatr gets no seed rather than a
  mismatched one. `mode=any` marks a fallback when the maqam has no matching
  phrase. The whole block is capped at 400 bytes and carries no source key.
- **Novelty advisory.** `scripts/novelty_check.py` compares a compiled melody
  with `assets/corpus_fingerprints.bin` (a 630 KB bottom-256 sketch of 596
  deduped songs, stamped threshold `0.08`). The inspector prints a `NOVELTY`
  line in the compact card only when `status=close` (at most ~120 bytes) and
  always in `--verbose`. It never fails a build or rewrites a melody.
- **Dedup profile candidate.** `assets/corpus_profile.dedup.candidate.json` is
  for inspection only; `assets/corpus_profile.json` is unchanged.

Coverage is uneven: the bank has 8 Kurd, 8 hijaz, 8 rast, 15 nahawand, and
**1 bayati** phrase, and only 3 of 48 phrases are 16-beat. Bayati and 16-beat
lines usually fall back or get no seed. The corpus is AI-generated (Suno,
transcribed with SheetSage2), so a seed is a starting contour, not a quality
guarantee. Phase 6 (does seeding help?) was not run in this environment; seeds
therefore stay off by default.

## Tests

```bash
ABC2MIDI=/path/to/abc2midi python3 -m unittest discover -s tests -p 'test_*.py'
```

The tests cover Arabic syllabification and sadr/ajuz roles, the unvocalized
fallback, a full compile/validate round trip, the report `line_map`,
bar-sum/chord/syllable rejection, craft separation, the LoRA flags matrix and
profile regeneration, form plans and per-bar meter, intra-bar chords, target
comparison, accepted style flags, the intake `SCORE` stop, a miner smoke test,
novelty controls, and the seed budget, schema guard, and 16-beat rule. The
0.2.8 suite is 125 tests, 2 skipped.

## Files

- `SKILL.md` — the workflow the model follows.
- `references/blueprint_schema.md` — full Blueprint schema, `line_map`, form plans, and error codes.
- `references/metrics.md` — the one authoritative table of metric definitions, formulas, bands, sources and flag priority.
- `references/vocal_craft.md` — prosody, phrase, cadence, motif, register, harmony, and form.
- `references/corpus.md` — corpus percentiles, forms, chord loops, riffs, dedup note.
- `assets/craft_thresholds.json` — provisional craft thresholds and calibration.
- `assets/target_profile.json` — `target_profile/2`: LoRA range, tessitura, harmony, Ins/melody bands, defaults, and source.
- `assets/example_*` — a working 30-bar example (prompt, intake, skeleton, Blueprint, ABC).
- `assets/phrase_bank.json` — 48 optional 8/16-beat vocal phrases (`phrase_bank/2`).
- `assets/corpus_fingerprints.bin` — bottom-256 novelty sketch (630 KB, threshold 0.08).
- `assets/corpus_profile.dedup.candidate.json` — deduped profile candidate, inspection only.
- `assets/PROVENANCE.md` — abcsim tag/commit, source corpus, SHA-256 for every asset.
- `scripts/novelty_check.py` — stdlib-only advisory novelty check.
- `tests/fixtures/` — the reference scores, the form-plan fixture, the target/sectioned fixtures, and the novelty control.
