# Vocal craft: setting a bayt, not a scale

The corpus tells you what a finished Arabic pop transcription looks like. It
cannot tell you whether the tune follows the words, because the corpus has no
lyrics. Range, tessitura, chord vocabulary, Ins density, melody ratios and pace
come from `assets/target_profile.json`, measured on the owner's four LoRA
transcriptions, not from the corpus. These notes cover the missing layer. They
are written in Blueprint language: scale degrees, beats, bar counts, and
lyric-line ids. Nothing here asks you to write ABC.

The failure this prevents has a name in both traditions:

| Arabic | English | What it sounds like |
|---|---|---|
| التصييم اللحني | prosodic text-setting | the melody is cut to the words |
| الصدر / العجز | sadr / ajuz (antecedent / consequent) | two halves that answer each other |
| الجملة الدورية | periodic phrasing | a question phrase, then a closed answer |
| القفلة المعلقة / التامة | half / authentic cadence | the first half hangs, the second settles |
| الموتيف | motif | a short cell the ear can follow |
| التسلسل اللحني | melodic sequence | the cell repeated a step higher or lower |
| التضاد الإيقاعي | rhythmic contrast | short notes with a rare held cadence |
| القوس الطبقي | register arc | the verse climbs before the chorus |
| التجوال السلمي | aimless scalar noodling | notes move, nothing arrives |

## The line plan (do this before the Blueprint)

Do not start with sections and fill bars. Start with the lyric lines. For each
line write one row:

| line | role | bars | cadence | motif | register |
|---|---|---:|---|---|---|
| `verse_1.L1` | sadr | 4 | the maqam's second (`b2` for Kurd) or `4` or `5`, never `1` | open with the cell | low |
| `verse_1.L2` | ajuz | 4 | `5` (or `1` at a section end) | same cell, varied ending | higher |

Then the section is the sum of its rows: one bayt is eight bars, two shatrs.
`intake_lyrics.py` infers `role`, `bayt`, and a four-bar budget from the
trailing `...` mark (or alternates when the mark is absent). That budget is the
default, not a law. A form plan may give the intro, bridge, or final chorus a
different budget; a short line may take two bars. Use the intake table as the
starting point and let the form plan override the section lengths.

A short passage that is not a whole bayt is not a `verse`. Mark it
`kind: interlude` or `kind: bridge` (or put it in a form plan): `bad_verse_bars`
only applies to `verse`, so this is the legal way to write a two-bar break.

Before filling bars, write a **harmony plan**: choose 6–9 chords from the target
vocabulary and a harmonic rhythm (the default is two bars per chord). The
skeleton's `ch` is that starting progression; change a bar's `ch` when the
melody or the words call for it. Two chords may share a bar with a `ch` list
(see `blueprint_schema.md`). For Kurd the default order is
`Dm Eb Gm C Bb F`; `--generic-progression` restores the older generic order,
and an explicit `--progression` always wins.

A chorus or outro may end on degree `1`. A verse sadr should not: if every
phrase lands on the tonic the ear stops hearing where the sentence is going.

## Five rules, with the reason

### 1. Cut the melody to the line

Four bars per shatr and eight per bayt is the default. A very short line may
take two bars, and a form plan may give a section a longer intro or a bridge.
Never squeeze a whole bayt into four. The listener needs a stable amount of
time per line to know which line is being sung; the plan, not a fixed rule,
sets that budget.

### 2. Close the sadr differently from the ajuz

The sadr is the question. End it on the maqam's second (`2`, or `b2` where the
maqam has it — Kurd, Hijaz, Bayati, Saba, Huzam), `4`, or `5` — an open degree. The
ajuz is the answer. End it on `5` (or `1` if this is the end of the section or
song). If both halves end on the same degree, the bayt sounds like one long
line repeated.

### 3. Breathe at the hemistich

End the sadr with half a bar of rest (`r:1` in 2/4; `r:1.5` in 4/4) and the
bayt with half a bar too (`r:1` in 2/4; `r:2` in 4/4). A breath rest is
not decoration: it tells the singer and the listener that a line ended. Put it
in the last bar of the line, not after the next line has already begun.

### 4. Build a cell, then develop it

Use a four-to-six-note motif with a clear rhythm. State it in the first sadr.
Bring it back in the ajuz or the next verse with one of the Blueprint
transforms, or with a changed ending:

```json
"motifs": {
  "V1": {"voc": "(1:.5 b2:.5) (1:.5 b2:.5) 1:2"},
  "V2": {"voc": "V1 vary:end-4"}
}
```

Literal repetition is the other failure: the same phrase opening in every line
sounds mechanical. Keep the cell recognisable, vary its tail or sequence it.

### 5. Make an arc, and contrast the rhythm

"Deep" is timbre, not an octave. A verse can sit high and narrow for tarab or
operatic delivery; starting low is a default for a low-target style, not a law.
The target's verse median is around D5 and its final chorus reaches D6. A
chorus can lift by median, by peak, or by density — the target's median is flat
and its lift is in the peak and the denser final chorus. The whole song should
still fit one singer; the target's observed span is 24 semitones.

Rhythm carries the same story. The target is mostly short notes, about 1 to
1.3 per syllable, so the words keep moving; a held note is rare and belongs at
a cadence, not on every key word or line ending. Short subdivision is the
normal motion, not an exception. A score made mostly of held notes drags
against the text.

## Worked bayt: eight bars

`verse_1.L1` is the sadr (16 syllables), `verse_1.L2` the ajuz (12). The cell
is `1 b2 1 b2`; the ajuz lifts the same intervals to `1+ b2+ 1+ b2+`.

```json
{"ch": "Dm", "syl": "@verse_1.L1:1-4",
 "voc": "(1:.25 b2:.25) (1:.25 b2:.25) 1:.5 b2:.5", "ins": "rest"}
{"ch": "Gm", "syl": "@verse_1.L1:5-8",
 "voc": "b3:.5 (1:.25 b7-:.25) b2:.5 1:.5", "ins": "1:2"}
{"ch": "Bb", "syl": "@verse_1.L1:9-12",
 "voc": "b7-:.5 (1:.25 b7-:.25) (b2:.25 1:.25) b7-:.5", "ins": "rest"}
{"ch": "A", "syl": "@verse_1.L1:13-16",
 "voc": "b2:.25 1:.25 b2:.25 b3:.25 r:1", "ins": "r:1 5:1"}
{"ch": "Dm", "syl": "@verse_1.L2:1-3",
 "voc": "(1+:.25 b2+:.25) (1+:.25 b2+:.25) 1+:1", "ins": "rest"}
{"ch": "Gm", "syl": "@verse_1.L2:4-6",
 "voc": "(b2+:.25 1+:.25) (b2+:.25 1+:.25) b2+:1", "ins": "1:2"}
{"ch": "Bb", "syl": "@verse_1.L2:7-9",
 "voc": "(b2+:.25 1+:.25) (b2+:.25 1+:.25) b2+:1", "ins": "rest"}
{"ch": "A", "syl": "@verse_1.L2:10-12",
 "voc": "b2+:.25 1+:.25 5:.5 r:1", "ins": "r:1 5:1"}
```

What the ear gets:

- a `pickup` bar is instrumental only; it is not a vocal anacrusis;
- bars 1–4: the cell low, a mid-phrase turn, a `b3` cadence, then `r:1`;
- bars 5–8: the same intervals an octave higher, a `b2+` sequence, and a `5`
  ajuz cadence with `r:1`;
- every bar sums to 2 beats (2/4), and every line ends on a half-bar breath.

The matching intro, chorus, and outro are in
`assets/example_blueprint.json`; the compiled result is
`assets/example_song.abc`.

## What the inspector measures

`validate_and_inspect.py` prints a `CRAFT` line and `CRAFT FLAGS`. The checks
are advisory unless a Blueprint declares `meta.targets.craft: true` and you
validate with `--strict`. The authoritative definition, formula, band and source
for every metric is `references/metrics.md`; this table is only a map from the
flag to the musical decision.

| Metric | Good sign | Flag |
|---|---|---|
| line/bayt length | each hemistich 2 or 4 bars, each bayt 8, unless a form plan says otherwise | a compressed or padded bayt |
| breath | a rest at every sadr/ajuz end | the line runs into the next one |
| cadence | sadr not on `1`; ajuz on `5`/`1`; halves differ | both halves close alike |
| long-notes | within the `long_note_share` band (LoRA files are lower) | too many held notes; the line drags |
| register | the verse's actual range reaches the target minimum | the verse is genuinely narrower than the target singer's range |
| chorus lift | median, peak, tessitura or density lifts the chorus | none of the four lifts it |
| Ins density | within the `ins_active` and `ins_under_vocal` bands | an ostinato under every vocal bar |
| melody motion | within the `repeat`, `step`, `leap` and `rest` bands | no motif returns, or the line is all steps/leaps |
| contour | within the `contour_overlap` band (n=1) | every line follows the same contour |
| rhythm variety | within the `rhythm_variety` band; pitch-blind | copying a few bar templates; varying how each bar is split raises it |
| chords | 6–9 distinct target chords, about two bars per chord | a four-chord loop or one chord per bar forever |

The target profile, not the corpus, sets tessitura, chord, Ins and melody
bands. A high, narrow-median verse and a flat-median chorus with a D6 peak are
valid target traits, not defects. Thresholds live in
`assets/target_profile.json` and `assets/craft_thresholds.json`. They are
**provisional**: the structural checks were calibrated on one singable
reference score and three scores with the reported defect, and the target bands
come from the four LoRA transcriptions. The rhythm-variety band was measured
on pitch-blind `(type, duration)` tuples over those four files: with fixed group
counts the ceiling is *not* ~0.2 — varying how each bar is split raises it, while
copying a few templates lowers it. Section-derived values are one-file
evidence (`n=1`). Treat a flag as a question, not a syntax error.

## Sanctioned overrides

The Blueprint, not `song.abc`, is the editable file. These are the legal
overrides inside it:

- `syl` (a literal token list or an `@line` range) when the skeleton's split
  does not match the words;
- `meta.allow_1_32` when a sub-1/16 value falls outside a melisma;
- the form plan (or `--recompose <section>`) for a different section budget or
  a varied repeat;
- `meta.flag_exceptions` for a style flag the owner accepts, with a reason.

Everything else is a normal fill or skeleton edit. A hard error is never
accepted away.

## Patch rounds (0.2.12)

The written recommendation is **two rounds of chasing style metrics**, then
report what remains. Gate data from the six uploaded scores backs this: step
and repeat flags fired in all six and their values barely moved across rounds,
so a third patch round would spend calls without changing a reviewer-verdict
flag. A new reviewer requirement or a hard-gate failure starts a new round;
those are not metric-chasing rounds. Since 0.2.12, CRAFT, target deltas,
variety and PACE are printed as info — never as fix-me flags — while
`TARGET edited` (provenance tampering) and `DURATION` (the lyric budget) remain
fix-me. The new `line ends not held`, `section ends not held` and `very short
notes` counts are measurements only: no threshold, no flag, no effect on
`ok` or `--strict`.

## Taste parameters (0.2.11)

All four are unset by default and leave 0.2.8 output untouched.

- `meta.breath_beats` replaces the compiler's role defaults (sadr
  `min(1.5, beats/2)`, ajuz `min(2.0, beats/2)`) with one number for both.
  It is clamped to `[0.5, beats/2]`; a clamped value prints a warning and the
  inspector names the active value. Use `0.75` in 2/4 when the usual whole-beat
  breath crowds a line, and never below `0.5` — the compiler's CRAFT check
  still needs a real rest. `breath_space` is unchanged: the shorter value only
  makes room easier, never waives the gate.
- `meta.hold_band: melismatic` selects
  `craft_thresholds.thresholds.long_note_share_max_melismatic` (shipped equal
  to the default `0.10`). The long-note flag names the active ceiling; a
  reviewer-requested 6-8% hold share needs no edit to either number.
- `--cadence-reserve N` (0-2, default 0) moves N syllables from the last bar of
  each lyric line into the earlier bars, middle-weighted. The last bar never
  drops below one syllable and single-bar lines are unchanged. Use `1` when
  the final word keeps colliding with the breath.
- `--ins-under-vocal X` (clamped 0.05-0.5) sets the vocal-forward instrumental
  cap. Intake writes X to both `meta.targets` and `meta.intake_targets`, so the
  inspector does not report `TARGET edited`.

## Patching map

| Flag | Blueprint change |
|---|---|
| line/bayt length | use the skeleton's `syl` ranges; a form plan can set another budget |
| no breath | leave half a bar (`r:1` in 2/4); the compiler inserts it if absent |
| sadr on `1` or same cadence | end the sadr on the maqam's second (`2`/`b2`), `4`, or `5`; vary the ajuz |
| long-notes high | shorten `:1`/`:2` notes to `:.5` or `:.25`; keep one hold for a cadence |
| register flat | widen the verse's actual range; the target's minimum is 12 st, not a 12-st median gap |
| chorus not above | lift the median, the peak, or the density; a final-chorus tag can do it |
| Ins under every vocal bar | drop the ostinato in some vocal bars; answer the gaps instead |
| repeat too low | bring the motif back with `vary:end-`, `+oct`, or `shift:<n>` |
| rhythm variety low | split bars differently line by line; do not copy one rhythm template |
| contour overlap high | change the opening interval or the cadence of one section's lines |
| chords too few | choose 6–9 chords from the target vocabulary; two bars per chord |
| accepted style flag | declare it in `meta.flag_exceptions` with a reason, not by hiding an error |
