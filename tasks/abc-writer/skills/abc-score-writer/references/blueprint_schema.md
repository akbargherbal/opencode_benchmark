# Blueprint schema and error codes

The Blueprint is the only file the model composes. The compiler turns it into
SheetSage2-style ABC. Durations are **quarter-note beats**, pitches are
**scale degrees**. Only `meta.key` and `sections` are required.

## Top level

```json
{"meta": {...}, "motifs": {...}, "sections": [...]}
```

### `meta`

| Field | Meaning |
|---|---|
| `key` | Plain major/minor key: `Dm`, `Gm`, `F#`, `Bb`; sets `K:` and degree spelling. |
| `maqam`, `meter`, `tempo` | Report label; default meter `4/4`, tempo 90 BPM. |
| `vocal_octave`, `instrument_octave` | Integer octave shifts. |
| `vocal_range` | `[low, high]` MIDI. Intake writes the target profile's widened `[60, 88]`; observed target `[62, 86]`; external default `[48, 84]`. |
| `instrument_range` | `[low, high]` MIDI, default `[36, 96]`. |
| `title` | Optional `notes.md` label; `T:` stays empty in the ABC. |
| `targets` | Skeleton defaults (below). Do not edit; an edited/added target prints `TARGET edited`. `craft: true` makes craft flags hard under `--strict`. |
| `flag_exceptions` | Accepted style flags: `[{"flag":"chorus_lift","reason":"lift is in peak/density"}]`. Prints `ACCEPTED`; never hides a hard error. |
| `allow_1_32` | Opt in to `L:1/32` for sub-1/16 values outside a melisma. |
| `breath_beats` | Explicit breath, clamped to `[0.5, half a bar]`; unset keeps the role defaults. |

Targets (cap = stay at or under; goal = reach or exceed). Bands: `references/metrics.md`.

| Target | Kind | Default | Source |
|---|---|---|---|
| `vocal_span` | cap | 24 | target observed maximum |
| `max_phrase_seconds` | cap | 12 | heuristic |
| `chorus_lift` | goal | 0 | n=1 section evidence: flat median OK when peak/density lifts |
| `call_response` | goal | 0.69 | four-file minimum −10% |
| `ins_under_vocal` | cap | vocal-forward default (`metrics.md`) | share of sung bars where Ins also plays |
| `maqam_fit` | goal | 0.8 | heuristic |
| `melisma`, `dominant_duration` | none unset | shown, not flagged unless set |

### Section and bar

```json
{"id":"v1","kind":"verse","meter":"4/4","bars":[
  {"ch":"Dm","voc":"1:.5 b2:.5 1:2","syl":"a b c","ins":"rest"}]}
```

- Section `id` is unique; `kind` is `intro`, `verse`, `chorus`, `interlude`,
  `bridge`, `pre-chorus`, `outro`, `silence` (writes `% <kind>`;
  `bad_verse_bars` applies only to `verse`). Section `meter` emits `M:` at the
  boundary.
- Bar `ch` is a chord symbol **or a list** of `{"beat":0,"symbol":"Dm"}` /
  `[beat, symbol]` pairs for mid-bar changes. Every symbol is validated; each
  chord is emitted before the event at its beat. A string is byte-identical to
  the old one-chord-per-bar output.
- `voc` / `ins`: note line or `rest` (whole-bar rest). `syl`: one token per sung
  group, required by `--strict` on vocal bars. `meter`: per-bar override, e.g.
  `"1/4"` in a 2/4 bridge; emits `[M:...]` there and back.
- `voc_shift` / `ins_shift`: semitone transposition. `from` / `take`: copy one
  bar (or a section's bars) from another id.

## Note grammar

`degree:beats`. Degrees `1,b2,2,b3,3,4,b5,5,b6,6,b7,7` (also `#4`, repeated
accidentals). Trailing `+`/`-` shift octaves. `1` is tonic in octave 4;
`b7` is the flat seventh **above** the tonic (C5 in Dm), `b7-` below. Durations
are beats (`0.25`, `0.5`, `1`, `1.5`, `2`, `3`, `4`; fractions also accepted);
trailing `~` ties. `r:<beats>` is a timed rest; `rest` fills a bar and consumes
no syllable.

Parentheses group notes sung on one syllable: `(b2:.25 1:.25 b2:.5)` is one
syllable, three notes; groups cannot nest or be empty.

## Motifs and reuse

```json
"motifs": {"R1":{"ins":"1:.5 b2:.5 1:.5 b7-:.5 1:2"},
           "R2":{"ins":"R1 +oct"},
           "R3":{"ins":"R1 vary:end-b2"}}
```

Transforms after the name: `+oct`/`-oct` (±12 semitones), `shift:<n>`,
`vary:end-<degree>`. A `voc` field can only use a motif with a `voc` line, an
`ins` field one with `ins`.

```json
{"id":"c2","kind":"chorus","same_as":"c1","take":[0,1,2,3],
 "voc_shift":0,"syl":["@chorus_2.L1:1-4","@chorus_2.L1:5-8"]}
```

`same_as` copies a whole section; `take` selects source bar indexes. A bar-level
`{"from":"v1","take":[0]}` must resolve to one bar. Explicit fields override
copied ones. `voc_shift` changes the key — do not use it as a chorus lift.

**To vary a repeated chorus**, do not hand-edit the skeleton: pass
`--recompose chorus_2` to intake (or `"recompose": true` on that section of a
form plan). Intake then emits an ordinary section with `bars` + `syl`, and the
normal fill rows apply. A fill row for an untouched `same_as` section is an
error.

## Lyric references

`syl` accepts literal tokens or `@` references into `intake.json`:
`@verse_1.L1`, `@verse_1.L1:1-4`, `@verse_1.L1:1-4 @verse_1.L2:1-3`
(inclusive, 1-based). The compiler checks the resolved count against vocal
groups (`syl_mismatch`) and reports unused lines. A mismatch names the section,
bar and first syllables.

`intake_lyrics.py` marks each line `sadr`/`ajuz` (trailing `...` or
alternation), numbers its bayt and budgets four bars per hemistich by default;
short lines and form plans may change that budget.

## Skeleton

`intake_lyrics.py --skeleton sk.json` writes `meta`, sections, bars, `ch` and
one `syl` reference per bar. A repeated section named exactly the same gets
`same_as` with a new `syl` list. Fill `voc`/`ins`; `ch` and `syl` are defaults
the Fill may override. `vocal_range` is `[60, 88]`, `vocal_span` 24 and
`call_response` 0.69; a vocal-forward brief also lowers `ins_under_vocal`.

### Form plan (`--form-plan plan.json`)

```json
{"schema":"form_plan/1","sections":[
 {"id":"intro","kind":"intro","source":"intro","bars":17,
  "instrumental_before":4,"pickup":0,"vocal_bars":8,"instrumental_after":5},
 {"id":"verse_1","kind":"verse","source":"verse_1","bars":40},
 {"id":"chorus","kind":"chorus","source":"chorus","bars":24},
 {"id":"bridge","kind":"bridge","source":"verse_2","bars":9,
  "metric_break":{"bar":5,"meter":"1/4"}},
 {"id":"chorus_2","kind":"chorus","source":"chorus_2","bars":42,
  "copy_from":"chorus","tag_from_bar":41}]}
```

- `source` names an intake lyric section; `kind` can override it (`[Verse 2]`
  as `bridge`). `id` becomes the Blueprint section id.
- `instrumental_before`, `instrumental_after`, `pickup` carry no `syl`/vocal
  notes. `pickup` is a leading instrumental bar, not a vocal anacrusis.
  `vocal_bars` is used when `bars` is omitted; otherwise the vocal span is
  `bars - before - after`. Syllables are spread by share, not four per line.
- `copy_from` copies earlier bars with `from`/`take`; at `tag_from_bar` the
  copied bars wrap the source and are rewritten explicitly.
- `meter_changes` is a list of `{bar, meter}`; `metric_break` does the same for
  one bar. `cues` is copied into the section for the report.
- The plan and source-line mapping are stored in the intake JSON for the report.

### Progression

`--progression "Dm C Bb Gm Am F A"` sets the starting chord order;
`--harmonic-rhythm 2` sets bars per chord. With neither, the skeleton uses
`target_profile.json`'s `defaults.progression` (first-appearance order in the
goldfish file) at `harmonic_rhythm_bars: 2`. A missing profile falls back to the
old four-chord loop with a `fallback loop` line. Explicit progressions are
literal; target progressions transpose to the brief's key.

### Fill

`compile_abc.py --skeleton sk.json --fill fill.json` reads `fill[section]` as
one `[voc, ins]` row per skeleton bar. A row may be a dict with `voc`, `ins`,
`ch`, `syl` (or `[voc, ins, ch, syl]`): `ch`/`syl` override skeleton defaults.
`same_as` sections must not appear. `meta`/`motifs` are optional.
`compile_abc.py --check` needs no `-o`: it reports all bar errors and
craft/variety, writes nothing.

## Report line map

`report.line_map` has one entry per lyric occurrence: `line`, `section`,
`kind`, `role`, `bayt`, `start_bar`, `end_bar`, `bars`, `lyric_count`, `notes`,
`melisma`, `median`, `cadence_pc`, `cadence_degree`, `lead_rest`, `end_rest`.
It adds no `w:` lines. `cadence_pc` is the last note's semitone distance above
the tonic; the inspector uses it to check open sadr / settled ajuz cadences.
`auto_breath` lists bars where the compiler shortened notes for a breath.

## Error codes

| Code | Meaning | Fix |
|---|---|---|
| `bar_sum` | voice does not fill the bar | add/remove note or `r:<beats>` |
| `syl_mismatch` | syllable count ≠ sung groups | split `@` range or change notes |
| `no_syl` | `--strict` and a vocal bar lacks `syl` | add `syl` |
| `bad_chord` | chord outside the grammar | use an accepted quality |
| `range` | pitch outside vocal/instrument range | move octave or widen range |
| `grid` | duration finer than 1/32 or off-grid | use ≥0.25 beats or `allow_1_32` |
| `bad_motif` | unknown/cyclic motif or wrong field | fix the reference |
| `bad_repeat` | bad `take` index or non-single-bar copy | fix indexes |
| `bad_group`, `bad_tie` | malformed melisma / unresolved tie | fix parentheses / pitch |
| `bad_meter` | malformed meter | use `N/D` |
| `bad_section` | missing/duplicate/unknown id or cycle | fix ids |
| `bad_verse_bars` | verse not whole bayts with intake | 8/16/24… bars, or `kind: interlude`/`bridge` for a short passage |
| `breath_space` | no room for the breath rest | shorten a note |

## Inspector card

Compact: `FORM`, `VOCAL`, `MOTION`, `REGISTER`, `INS`, `MELISMA`, `PHRASE`,
`CHORDS`, `SECTIONS`, `TARGET` (top three actionable deltas or
`TARGET matches profile`), `TARGET FLAGS` (`TARGET edited`), `ACCEPTED`,
`FLAGS`, `DIAGS`, `CRAFT`, `CRAFT FLAGS`, `ERRORS`, `WARNINGS`.
`--verbose` adds the full target comparison and `BAND (info)` corpus context;
`--json` exposes `target_compare` and `target_deltas`. On success the default
card is one line; on failure only failing flags print.
