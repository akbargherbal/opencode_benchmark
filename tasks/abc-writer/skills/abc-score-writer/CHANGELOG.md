# Changelog

## 0.2.14

Every run now ends by writing an ordered `out.zip` instead of handing over
loose files. No compiler, inspector or hard-gate behaviour changed.

### Added

- **`out.zip` delivery.** New final step (SKILL.md section 6) and
  `scripts/package_out.py`: the run's artifacts are zipped into `out.zip` with
  order prefixes (`01_intake.json`, `02_blueprint_skeleton.json`,
  `03_fill.json`, `04_song.abc`, `05_song.report.json`,
  `06_song.validation.abc`, and optional `00_form_plan.json`). Slots are fixed;
  the script refuses to write the archive if a required file is missing.

### Fixed

- **SKILL.md frontmatter version.** It said `0.2.12` in the 0.2.13 release;
  it now follows `VERSION`.

### Test changes

- `tests/test_package_out.py` (new): ordered slots, the optional form-plan
  slot, and the no-archive-on-missing-required rule.
- `tests/test_release_versions.py` (new): `SKILL.md` frontmatter must equal
  `VERSION`.

## 0.2.13

False alarms on user-rated scores are gone, and the check that separates good
from weak scores now measures the defect the user named: too much stepwise
motion and too few repeated notes. No hard gate changed.

### Fixed

- **Long notes measured in seconds (`long_note_seconds`).** A "beat" is set by
  each file's tempo, so an ordinary 0.5 s note is one beat at 120 BPM but half
  a beat at 80 BPM. Ten 4/4 files therefore counted 17-27% of their notes as
  "held for a beat or more". The cutoff is now 1.0 s
  (`dur_beats x 60 / tempo`, the conversion the short-note count already used),
  and all sixteen good scores are at or below 4.6%. The ceiling
  (`long_note_share_max`, 0.10) is unchanged.
- **Line lengths judged only with a compiler report.** In a bare ABC the line
  breaks are the transcriber's wrapping, not a bar budget; all 29 odd lengths
  in the good set sat next to a meter change, a short bar or a section label.
  The measured `line_lengths` stay in the JSON.
- **Verse bars off the 4-bar grid recorded, not flagged.** A meter break can
  add one bar to a source-line chunk (the recurring "41 bars" is 40 + 1). With
  a compiler report the flag still fires; without one the count is JSON only
  (`verse_bars_off_grid`).
- **One-poem bands are advisory (`actionable`).** Range, leap,
  instrument-under-vocal, chord count and contour came from four takes of one
  poem (effective n = 1 song). They are still measured in `target_compare` and
  printed under `--verbose`, but no longer appear on the default card. A
  `syl/s` pace value based on estimated syllables is advisory for the same
  reason. No threshold value changed.
- **SKILL.md says a style flag is a prompt to look, not an order.** Only a hard
  gate, `TARGET edited` or `DURATION` must be fixed; the `--strict` behaviour
  is unchanged.

### Changed

- **`step_ratio_max` 0.55 to 0.69.** "Stepwise" means the melody moves by a
  whole step or less, like walking a scale. The old bound came from four takes
  of one poem and flagged two good scores. 0.69 is the midpoint between the 16
  good fixtures (max 0.560) and the six weak v0.2.8 scores (min 0.817):
  (0.560 + 0.817) / 2 = 0.685, rounded to two decimals. `repeat_ratio_min`
  stays 0.25; it already sits inside its gap (weak max 0.061 < 0.25 < good
  min 0.315).

### Test changes

| Test | Change | Reason |
|---|---|---|
| `test_roundtrip.py::test_craft_separates_good_from_bad_fixtures` | removed; replaced by `test_separation.py` | retired fixtures; depended on the verse-bar flag |
| `test_target_fixtures.py` (long-note assertions) | flag text and unit updated; the agent fixture no longer raises it | 1.0 s cutoff |
| `test_target_fixtures.py::test_profile_regenerates_from_fixtures` | compared as `..._except_step_band`; the shipped band must name its fixtures | S2.1 is fixture-derived, not LoRA-derived |
| `test_roundtrip.py` compiled example (`long_note_share <= 0.10`) | unchanged; still passes | measures 1.0 s now |
| `test_check.py::HoldBandTests` (both) | synthetic report uses tempo 60 so one beat is 1 s | unit change |
| `test_check.py::InfoCountTests::test_held_and_unheld_line_ends_are_counted` | same tempo 60 | unit change |
| `test_flag_locations.py::test_rhythm_and_long_note_flags_name_bars` | asserts the flag is gone and its bars stay in `flag_locations` | 1-beat notes are under 1 s |
| `test_flag_locations.py::test_no_info_line_when_there_are_no_hits` | the held fixture uses 2-beat notes | 1 beat at 74 BPM is 0.81 s |
| `test_target_compare.py` (two tests) | chords and estimated pace asserted in JSON/`--verbose`, not on the card | S1.4 |

### Known limitations

- The six weak scores are v0.2.8 agent output. The bands are provisional until
  fresh 0.2.13 output exists.
- Chord count, range and the other one-poem bands stay advisory: measured, but
  not gates.
- `scripts/measure_targets.py` rebuilds `assets/target_profile.json` from the
  four LoRA takes and would overwrite the fixture-derived `step_ratio_max`. Do
  not re-run it without re-applying 0.69 and its `why` text.

## 0.2.12

Inspector rebalancing. The ABC is unchanged from 0.2.11; only the card's print
class changes. Hard gates, metrics, bands and exit codes are untouched.

### Added

- **I1/I2 `line_ends_not_held` / `section_end_not_held`:** counts of lines and
  sections whose last vocal note is shorter than `long_note_beats` (1.0).
  Printed only when nonzero, with no threshold and no flag.
- **I3 `very_short_notes`:** count of notes under 0.15 s at the score tempo
  (`dur_beats × 60 / tempo`), with a `craft_thresholds.thresholds.very_short_note_seconds`
  key and a matching `references/metrics.md` row. Bar numbers are in
  `flag_locations.very_short_notes`; external ABCs use the `Q:` header tempo.
  A one-line note on `allow_1_32` is in the metrics doc.
- The frozen 0.2.9 prompt is unchanged; the 0.2.11 addendum still applies.

### Rules removed or loosened

- **I4:** step, repeat and variety flags are demoted from fix-me to info. Their
  measured values, bands and `meta.flag_exceptions` stay in the JSON, and
  `ok`/`--strict` results are unchanged on every fixture. Reason: all six
  uploaded scores raised them and patch rounds did not move the numbers while
  reviewers rejected other things. Only `TARGET edited` (provenance tampering)
  and `DURATION` (lyric budget) remain fix-me flags.
- The two-round patch cap is now a written recommendation from gate data, with
  no code change; a new reviewer request or a hard-gate failure still starts a
  new round. Recorded in `references/vocal_craft.md`.

### Card word counts

- The example card grows from 70 to 89 words and the fail card from 47 to 66:
  the example has 4 unheld line ends, 3 unheld section ends and 2 very short
  notes, so the new info lines fire. `test_integration.test_card_words` was
  updated to the new expected counts; the mandatory reading is 30,944 B, still
  under the 31,005 B cap.

### Tests

- 170 passing, 2 skipped (with `abc2midi` installed). New tests for held-end
  counts, the tempo-dependent short-note count, info-only locations, and the
  print-class demotion with unchanged exit codes.

## 0.2.11

Taste parameters. Every parameter is unset by default: default skeleton, ABC,
report and inspection card are byte-identical to 0.2.10 (guarded by
`test_defaults_golden.py`).

### Added

- **P1 `meta.breath_beats`:** one explicit breath value for sadr and ajuz,
  clamped to `[0.5, beats/2]` with a warning on clamping. Unset keeps the
  v0.2.8 role defaults (`min(1.5, beats/2)` / `min(2.0, beats/2)`). The active
  value is in the report meta and printed only when set, in both the compiler
  and inspector cards. The `breath_space` gate is unchanged.
- **P2 `--cadence-reserve N` (0-2, default 0):** moves N syllables off each
  line's last bar into the earlier bars, middle-weighted; the last bar never
  drops below one syllable. `N=0` is exactly the old splitter for every count
  1-30 and bars 1-8.
- **P3 `meta.hold_band: melismatic`:** selects
  `long_note_share_max_melismatic`, shipped equal to the default 0.10. The
  long-note flag now names the active ceiling and says a cadence hold is fine.
- **P4 `--ins-under-vocal X` (clamped 0.05-0.5):** writes X to both
  `meta.targets` and `meta.intake_targets`, so intake's own cap is not reported
  as `TARGET edited`.
- The frozen 0.2.9 prompt has a tracked addendum in
  `docs/agent_prompt_0.2.11_addendum.md` (outside the package) for the new
  knobs; arms using it are labelled `B1+P11`.

### Rules removed or loosened

None. New flags are opt-in, and the long-note ceiling is unchanged by default.

### Tests

- 161 passing, 2 skipped (with `abc2midi` installed). New coverage for clamped
  and explicit breaths, the reserve property test, the hold band and the
  target-in provenance flag. Mandatory reading 30,843 B, under the 31,005 B cap.

## 0.2.10

Capability release. Default output is unchanged except for the Kurd default
progression, which both regression runs asked for; `--generic-progression`
restores 0.2.8.

### Added

- **T1 `scripts/author_fill.py`:** turns `{line id: degree string}` into Fill
  rows by cutting the string at the skeleton bars that own the line. `--merge`
  keeps `ins`/`ch`/`syl` and meta, `--breath` reserves the compiler's trailing
  breath, a note that crosses a bar line errors with the bar, and a bar with
  two lyric lines points to hand-written rows. The example `verse_1` round-trips
  to the original rows and the output passes `compile_abc.py --check`.
- **T2 line-length outliers:** intake prints one `INFO outlier <line> N syl vs
  median M` per line four or more syllables from the median (capped at six) and
  writes an optional `outliers` key. A uniform fixture is silent.
- **T3 `REUSE HINT`:** intake names an exact tashkeel-stripped repeat across
  different headers (`REUSE HINT chorus_2.L1 repeats verse_1.L1`), capped at six.
  It does not alias sections automatically.
- **T4 Kurd progression:** `target_profile.json` gains
  `progression_by_maqam.kurd` (`Dm Eb Gm C Bb F`, source: the six uploaded
  scores). `resolve_progression` selects it for Kurd; `--progression` still
  wins and the new `--generic-progression` restores the 0.2.8 order.

### Defaults changed

- Kurd skeletons use the maqam progression above instead of the generic order
  ending in `Am7, A`. Reason: both regression runs rejected the major A, and the
  old order was one-file evidence. `--generic-progression` restores it.

### Rules removed or loosened

None.

### Tests

- 145 passing, 2 skipped (with `abc2midi` installed). New
  `test_author_fill.py` and `test_defaults_golden.py`; the goldens were
  generated from the untouched 0.2.8 tree before the 0.2.9 edits.

## 0.2.9

Docs and agent-prompt release. No code path, schema, default output or hard gate
changed: the compiled example is byte-identical to 0.2.8.

### Changed

- **D1:** the never-edit rule now names the sanctioned overrides (`syl`,
  `meta.allow_1_32`, the form plan/`--recompose`, `meta.flag_exceptions`), with
  the recipes in `references/vocal_craft.md`. The duplicate rule at the end of
  `SKILL.md` is gone and the mandatory reading shrank by 25 B.
- **D2:** `bad_verse_bars` names the legal escape: a short non-bayt passage uses
  `kind: interlude` or `bridge`, or a form plan. The code still raises for a
  `verse`, and a six-bar `interlude` with `syl` compiles.
- **D3:** the two-round stop is now explicitly about chasing style metrics; a
  new reviewer request or a hard-gate failure starts a new round.
- **D4:** `pickup` is documented as a leading instrumental bar, not a vocal
  anacrusis. True vocal pickups remain out of scope.
- **D5:** the repeated-section notice now says `--recompose X` gives the copy
  its own bars and `syl`, then the composer writes different `voc`/`ins` rows.
- **D6:** `SKILL.md` says patch the form first; lower the tempo only when the
  brief does not fix the pace. `pace_fix` and its tests are unchanged.
- **D7:** the agent prompt block is recorded in `docs/agent_prompt_0.2.9.md`
  (outside the package) for the B1 regression arm.

### Rules removed or loosened

None.

### Tests

- 129 passing, 2 skipped (with `abc2midi` installed). New coverage for the
  six-bar verse message and the six-bar interlude compile.

## 0.2.8

Friction release: the defaults no longer trip the skill's own checks, the docs
agree with the code, and every flag says where to fix it. No Blueprint schema
break and no band was loosened just to turn a flag green.

### Decisions

- **D1 PACE:** keep the data-backed band; intake forecasts the pace and prints
  the exact bar/tempo fix. Changing the default bars-per-line skeleton is
  deferred to 0.2.9.
- **D2 Ins under vocal:** a vocal-forward brief writes the reference-file
  median `0.167` (band maximum stays `0.23`).
- **D3 rhythm variety:** stays pitch-blind; the band and formula are documented
  rather than re-mined with pitch.
- **D4 final chorus:** `--recompose <section_id>` / form-plan `"recompose": true`
  writes an ordinary section; per-bar overrides on `same_as` stay deferred.
- **D5 flag priority:** hard gates → form flags → `TARGET edited` →
  `rhythm_variety` → Ins density vs rest (brief decides conflicts).

### Fixed

- **WP1:** `intake_lyrics.py` records `meta.intake_targets`; the compiler copies
  the snapshot into the report, and `targets_edited()` compares against it plus
  the defaults. The skill's own vocal-forward cap no longer raises
  `TARGET edited`; a changed, added or deleted target still does.
- **WP2:** PACE below `6.52 s/line` prints a concrete fix (`add N bars per lyric
  line … or set tempo <= T`) in intake and in the inspector flag.
- **WP3:** `bar_syllable_ranges()` gives the extra syllable to a middle bar, so
  the last bar keeps room for the breath (18 syllables over 4 bars →
  `4/5/5/4`). `breath_space` now names the section, bar and group count with
  the two real fixes, and every bar shortened by `auto_breath` prints an INFO
  line. The breath rule in `vocal_craft.md` now matches the compiler: half a
  bar (`r:1` in 2/4; `r:1.5`/`r:2` in 4/4).
- **WP9:** equal two-decimal target comparisons print extra decimals, so
  `rest 0.23 < 0.23` cannot appear. Pass/fail still uses the full floats.
- **WP10:** cadence wording reconciled across `SKILL.md` rule 2, the Maqam
  paragraph and `vocal_craft.md`: the sadr ends on the maqam's second (`2` or
  `b2` where the maqam has it), `4` or `5`.

### Added

- **WP4/WP5:** `rhythm_variety` and `ins_under_vocal` are defined where they
  appear. Rhythm variety is explicitly pitch-blind
  (`distinct (type, duration) bar patterns / sung bars`), with the band's
  four-file origin; Ins under vocal is the share of sung bars where the
  instrument also plays.
- **WP6:** `--recompose <section_id>` (repeatable/comma-separated) and form-plan
  `"recompose": true` emit an ordinary section with `bars` + `syl`, so the
  normal fill rows apply. The verbatim-repeat INFO now names section ids from
  the compile report instead of saying "chorus is identical to chorus".
- **WP7:** `compile_abc.py --check` is a dry run. It collects every per-bar fill
  error in one pass and prints the craft/variety card without writing ABC or
  running abc2midi. It reuses the compiler's existing error collection; the
  remaining pre-bar errors still stop at the first one.
- **WP8:** compact flags carry a capped `bars=3,7,11,+4` location; `--verbose`
  prints the full lists under `LOCATIONS (full)` and `--json` exposes
  `flag_locations`. Long-note, step, leap, repeat, rest and rhythm-variety
  flags all name bars.
- **WP11/WP14:** `references/metrics.md` is the single source of truth for
  metric definitions, formulas, bands, sources and flag priority. Other docs
  link to it instead of repeating numbers, and `tests/test_metrics_doc.py`
  fails if the prose drifts from `target_profile.json` or
  `craft_thresholds.json`.
- **WP13:** `apt-get update` before `apt-get install abcmidi`, notes on `Z4|`
  rests and tied 1.25-beat notes, and a note that interval counts cross bar and
  section boundaries.
- New tests: `test_targets.py`, `test_pace.py`, `test_breath.py`,
  `test_recompose.py`, `test_target_compare.py`, `test_check.py`,
  `test_flag_locations.py`, `test_metrics_doc.py`.

### Changed

- **WP12:** "two rounds" now defines a round (patch → recompile → inspect) and
  says why to stop: random variants fit the metric, not the music. Hard gates
  still must be clean; the budget was not raised.
- The compact inspector card grows by two tokens for bar locations; the
  footprint guard moves from 4300 B to 4400 B.
- Phase 0 tagged `v0.2.7-baseline` and `phase-1-done`; work continued on
  `fix/friction-0.2.8` with a resumable `PROGRESS.md`.

### Tests

- 125 passing, 2 skipped (with `abc2midi` installed). The packaged
  `dist/abc-score-writer-0.2.8.{zip,skill}` contains the same skill files.

## 0.2.7

The score length is now bounded by the words. No Blueprint schema break:
existing Blueprints compile unchanged. All new checks are advisory.

### Added

- Lyric-driven duration cap: intake counts Arabic letters (`Lo`, U+0600–
  U+06FF) and caps the skeleton at `0.371 s/letter` at the score's meter and
  tempo (nearest four bars). It is a **maximum, not an exact length**: a short
  form is untouched, an overlong one is trimmed in instrumental bars or short
  intro/outro lines. The p95 fit `111.1 + 0.3126 × N` is a looser bound.
  Verse/chorus lines, whole bayts and repeated sections stay intact;
  `--form-plan` remains authoritative and `--no-fit-duration` opts out. The
  compile report carries the cap, and the inspector's `DURATION` line flags
  only an overrun beyond a 10% advisory tolerance.
- `tests/test_lyric_duration.py`: 12 tests for letter counting, cap math,
  trim/under-cap/small-overshoot cases, and the compile/inspect flag path.
- `dist/abc-score-writer-0.2.7.{zip,skill}`: the extracted zip passes the same
  99-test suite.

## 0.2.6

Calibrated to the four LoRA transcriptions, not to the all-style corpus. No
Blueprint schema break: new fields are optional and existing Blueprints compile
unchanged. All checks are offline and advisory unless a hard gate fails. No
claim is made about Suno ratings.

### Added

- `target_profile/2`: range, tessitura, chord vocabulary/progression, Ins
  density, melody ratios, contour and section metrics, each with `min`, `max`,
  `median`, `values`, `n` and a `why` string. Section metrics are one-file
  evidence (`n=1`) from `goldfish_sectioned.abc`; unmeasurable metrics are
  `null`/`unlabelled`, never a corpus substitute.
- `target_compare` in the inspector. The default card prints `TARGET` with the
  top three actionable deltas (or `TARGET matches profile`); `--verbose` prints
  the full comparison and keeps corpus `BAND (info)` notes as context.
- `seconds_per_lyric_line` is gated when the line count comes from the compiler
  report or a `w:` line. A bare-ABC estimate prints the band as context only.
- `intake_lyrics.py --form-plan`: `form_plan/1` section order, bar budgets,
  instrumental lead-in/out, pickup, per-bar meter, and a copied/tagged final
  chorus. Syllables spread over the plan's vocal bars; a `[Verse 2]` can be a
  `bridge`. The intake prints the target `reference_form` (one-file, labelled).
- `intake_lyrics.py --progression` and `--harmonic-rhythm`. The default skeleton
  now uses the target profile's first-appearance chord order at a two-bar
  rhythm instead of the old four-chord loop; a missing profile falls back to
  the old loop with a labelled `fallback loop` line.
- Intra-bar chords: a bar's `ch` may be a string or a list of `{beat, symbol}`
  dicts / `[beat, symbol]` pairs. Every symbol is validated; each chord is
  emitted before the event at its beat.
- Per-bar `meter` on a bar object, with `[M:...]` at the bar and back. The line
  map uses the bar's actual beats.
- Target-relative Ins, melody and contour gates: active Ins bars, under-vocal
  doubling, call-response, repeat/step/leap/rest/onset ratios and section-line
  contour overlap. They are actionable on the default card, not verbose-only.
- `meta.flag_exceptions`: an accepted style flag prints `ACCEPTED` and does not
  fail `--strict`. Hard errors cannot be accepted away.
- `tests/test_chord_profile.py`, `test_form_plan.py` pickup/vocal-bars case,
  and the 0.2.6 target/compare/craft/meter/grid/intake-stop tests. The suite is
  87 tests, 2 skipped.
- `dist/abc-score-writer-0.2.6.{zip,skill}`: the extracted zip passes the same
  87-test suite.

### Changed

- `meta.vocal_range` from intake is the target profile's widened range
  (`[60, 88]`; observed target `[62, 86]`). `DEFAULT_TARGETS["vocal_span"]` is
  24 (target observed maximum), `call_response` is 0.69, and `chorus_lift`
  defaults to 0 (a flat median is valid when peak or density lifts).
- Craft register is target-relative: it flags a verse whose actual range is
  below the target's minimum, not a high narrow-median verse. The chorus-lift
  check accepts a median, peak or density lift.
- `--strict` fails only the hard list (bar sums, alignment, range, syllables,
  grid, `bad_*`, `bad_verse_bars`, abc2midi, unrepresentable durations) plus
  declared targets; CRAFT and style flags stay advisory unless
  `meta.targets.craft` is true.
- `L:1/16` is the preferred grid. A sub-1/16 value outside a melisma warns and
  fails `--strict` with `grid` unless the Blueprint sets `meta.allow_1_32`;
  melisma groups may use `L:1/32` without downgrading the whole file.
- `intake_lyrics.py` stops at a trailing `SCORE` block or ABC header, matching
  `measure_targets.count_lyrics`. The 28-line/399-syllable fixture no longer
  reports 193 lines.
- The shipped example uses the target progression; `example_intake.json`,
  `example_blueprint_skeleton.json`, `example_blueprint.json` and
  `example_song.abc` were regenerated. Recompiles are byte-identical.

### Not changed

- `corpus_profile.json`, the phrase bank, drums, quarter tones,
  `max_phrase_seconds`, the 2-round patch limit, the no-LLM-judge rule, and the
  Blueprint field meanings. No rating improvement is claimed.

## 0.2.5

Calibrated to the four LoRA transcriptions, not to the all-style corpus. No
Blueprint schema change; all checks are offline and advisory. No claim is made
about Suno ratings.

### Added

- `scripts/measure_targets.py` and `assets/target_profile.json`: a stdlib
  harness that measures a folder of ABC files plus the lyrics and writes a
  provisional profile (meter, tempo, sung seconds per line, syllables/second,
  notes/second, notes/syllable, long-note share, whole-song rhythm variety,
  longest run, minutes) with `source`, `status: provisional`, and `why`.
- Intake and the inspector print PACE (sung seconds per line, syllables/second,
  total minutes) and add an advisory PACE flag when syllables/second fall
  outside the provisional band. Treat it like `DURATION`: fix the flagged line.
- Whole-song `rhythm_variety` ratio (repeated sections counted once) alongside
  the per-kind ratios, and an `INFO` line when a section is bar-for-bar
  identical to another, pointing to the bar-level `from`/`take` override.
- `tests/test_target_fixtures.py` pins the flags matrix and profile regeneration.

### Changed

- Default meter/tempo now come from the target profile (2/4, ~74 BPM when the
  brief gives no tempo), not the corpus p50 (4/4, 93 BPM). `est_bars_for` still
  budgets 4 bars per shatr / 8 per bayt; the meter and tempo set the pace. A
  tempo in the brief still wins. Breath is capped at half a bar (1 beat in 2/4).
- `long_note_share_min: 0.17` became a **ceiling** (`long_note_share_max:
  0.10`, from `target_profile.json`). The low-share advice ("let the important
  words ring"; "turn `:.5` into `:1`/`:2`") was removed from `SKILL.md` and
  `references/vocal_craft.md`. The old floor could not tell the aimless-scalar
  defect scores (3–9%) from the LoRA files (0–3%); their structural flags still
  separate them.
- `rhythm_variety_min` is 0.28 (LoRA 0.33–0.53, agent 0.155), whole-song as
  well as per kind. The denominator is sung bars, so 2/4 and 4/4 compare.
- Corpus p10–p90 band notes changed status from fix-list flags to informational
  notes printed only under `--verbose`; they are never a reason to add or
  remove a section.
- The shipped example was re-authored in 2/4 with short notes (~1.35 notes per
  syllable, 8% held) and its dependent golden files were regenerated. The
  `test_roundtrip.py` assertions that pinned the 0.17 floor and the 07-score
  "held for a beat" flag were updated deliberately; `test_intake_kinds.py`,
  `test_representable.py`, and `test_roundtrip.py` fill overrides were adapted
  to the 2/4 meter.

### Not changed

- Register/octave, `max_phrase_seconds` 12, drums, quarter tones, Ins content,
  `%%MIDI`, corpus fingerprints and phrase bank, the 2-round patch limit, the
  LLM judge, and the `chord_loop`. W6 (maqam label / chord loop) is left for
  owner approval.

## 0.2.4

### Fixed

- `[End]`, `[Fin]`, and other lyric-less unknown sections become `outro` (last
  section) or `interlude`, not `verse`; the skeleton ends on the tonic.
- Durations abcjs cannot draw (5, 9, 10, 11, 13 units at `L:1/16`) are emitted
  as tied notes or consecutive rests. The parser merges them back, so onsets,
  melisma, long-note share, and rhythm patterns are unchanged. The inspector
  adds a `DURATION unrepresentable: <token>` guard.

### Changed

- `DEFAULT_TARGETS` is the single source of truth. `melisma` is no longer a
  default target; an edited or added target prints `TARGET edited: ...` and
  appears as `targets_edited` in `--json`. The schema now records cap/goal and
  provenance for each target.
- The skeleton's `ch`, `syl`, and `meta.targets` are defaults. A fill row may
  be `[voc, ins]`, `[voc, ins, ch, syl]`, or a dict, so `ch`/`syl` can be
  overridden per bar. Targets must not be edited.
- The patch loop is bounded by flags: at most two rounds that touch only
  flagged lines or bars. This limit is provisional.

### Added

- Variety instrumentation: `rhythm_variety` and `contour_overlap` produce
  advisory flags; `cadence_variety`, `ins_variety`, and `chord_variety` are
  `--json` information only. Thresholds are provisional and uncalibrated; they
  never gate a build.
- Authoring-cost instrumentation: `fill_bytes`, `abc_bytes`, and
  `fill_to_abc_ratio` in the report, a `--verbose` cost line, a footprint row,
  and a note that NOVELTY sees the Vocal voice only.

### Monitored, not changed

- The 4/3/3/4 syllable split, `chord_loop()` content, CRAFT thresholds,
  `vocal_span`/`chorus_lift`/`call_response`/`max_phrase_seconds`/`maqam_fit`
  values, corpus medians, tempo 93, drums/choir/percussion, `%%MIDI`,
  `--no-chords`, and quarter tones.

## 0.2.3

### Added (all optional; no mandatory reading added)

- `assets/phrase_bank.json`: 48 real vocal phrases (`schema: "phrase_bank/2"`,
  34,788 B) from the deduped 599-song SheetSage2 corpus, in the Blueprint
  tonic-relative `degree:beats` grammar. All 48 fit `phrase_bytes <= 130`
  (45 x 8-beat, 3 x 16-beat). `intake_lyrics.py --seeds N` (default `0`, cap 3)
  prints at most three matching 8-beat seeds in a <= 400 B block, with no source
  key and no change to `intake.json` or the skeleton. Read by a script, not by
  the agent.
- `scripts/novelty_check.py`: stdlib-only advisory check for how close a
  compiled melody is to the deduped corpus. `validate_and_inspect.py` calls it
  in-process inside `try/except`; a missing asset, corrupt bank, or any
  exception is skipped silently with `novelty: null`. The compact card prints
  `NOVELTY` only when `status=close` (66 B in the example); `--verbose` always
  prints it; `--json` gains a `novelty` key. Advisory only: it never changes
  `ok` and never triggers a rewrite.
- `assets/corpus_fingerprints.bin`: 8-token novelty hashes for 596 deduped
  representatives (`bottom-256` sketch, 150,037 hashes, 630,382 B, stamped
  threshold `0.08`).
- `assets/PROVENANCE.md`: abcsim tag/commit (`handoff-0.2.3-r3`,
  `91a999f`), the AI-generated Suno/SheetSage2 source corpus, and SHA-256 for
  every imported file.
- `tests/test_integration.py` and `tests/prompts/`: novelty
  positive/negative/missing/corrupt controls, seed budget/schema/16-beat
  tests, asset-size checks, and card-word parity.

### Changed

- `intake_lyrics.py` gains `--seeds N` and `--phrase-bank PATH`. With the flag
  absent or `0`, output is byte-identical to 0.2.2.
- `validate_and_inspect.py` prints the advisory novelty line after the CRAFT
  lines. `--novelty-bank` overrides the bank path for tests.
- Version 0.2.3 in `VERSION`, `SKILL.md`, and
  `assets/craft_thresholds.json`. `SKILL.md` grows 5,824 -> 5,945 B (+121 B,
  one `NOVELTY` line; the +150 B cap holds). The seed flag is **not**
  documented in `SKILL.md` because Phase 6 was not run.

### Candidate, not adopted

- `assets/corpus_profile.dedup.candidate.json` is the profile mined from the
  deduped corpus. The largest percentile shift is 3.6% of the full-corpus IQR
  (adoption threshold 10%), so `assets/corpus_profile.json` stays unchanged.
  The candidate is included only for inspection.

### Coverage and known limits

- Seeds are practical for 8-beat lines only. Only 3 of 48 phrases are 16-beat,
  so a 16-beat shatr gets no seed rather than a mismatched one.
- Mode coverage is uneven: nahawand 15, kurd 8, hijaz 8, rast 8, minor-like 6,
  major 2, **bayati 1**. Bayati lines usually fall back to `mode=any`.
- `role_hint` is inferred; selection filters on `cadence_class`. Degrees are
  tonic-relative and no source key is printed.
- Novelty controls: exact corpus copy `1.000` close; one vocal bar changed
  `0.981` close; all notes +2 semitones `0.630` close; `example_song.abc`
  `0.000` ok. The check is advisory, not a plagiarism verdict. abcsim reports
  45 of 47 duplicate pairs caught and an unrelated whole-bank maximum of
  `0.064` against the `0.08` threshold, so the margin is thin.
- Phase 6 (does seeding improve generation?) was not run in this environment.
  Per the pre-registered rule, seeds stay off by default and the flag is not in
  `SKILL.md`. See `docs/seed_eval_0.2.3.md`.

### Footprint (measured 2026-11-27)

- `SKILL.md`: 5,945 B (from 5,824 B, +121 B).
- Mandatory reading: 26,605 B (from 26,484 B; the only growth is the SKILL.md
  line). The new assets are script-read and not in `mandatory_files()`.
- Example: 1,352 B skeleton + 1,241 B fill; 30 bars; 27.2 B/bar.
- Compact card: 13 words on success, 32 on failure (unchanged).
- Largest seed block: 343 B across `tests/sample_prompt.txt`,
  `assets/example_prompt.txt`, and `tests/prompts/*.txt` (cap 400 B).
- Novelty line: 66 B in verbose; zero words on a compact `ok` card.
- Package: `dist/abc-score-writer-0.2.3.zip` and `.skill` are identical at
  about 715 KB (from 80,391 B, about 8.9x; the 630 KB fingerprint bank does not
  compress). `measure_footprint.py`'s `package_zip_B` reports about 712.6 KB
  because it builds the zip without directory entries. Exact build sizes are
  in `docs/footprint_0.2.3.txt`.
- Tests: 32 pass, 0 skipped with abc2midi and the corpus present; 31 pass,
  1 skipped (the miner smoke test) in a bare checkout.

## 0.2.2

- The agent now writes only `fill.json`: a compact `meta`/`motifs` plus one
  `[voc, ins]` row per skeleton bar. `compile_abc.py --skeleton sk --fill fill`
  merges it and rejects unknown, missing, wrong-length, or `same_as` sections.
- `intake_lyrics.py` writes the skeleton compactly: 2,853 B → 1,352 B for the
  example (47%). `agent_write_B` drops from 3,444 B (full Blueprint) to
  1,241 B (fill) and is now measured by `scripts/measure_footprint.py`.
- CRAFT adds one metric: verse phrase-median range must be at least 12
  semitones. The example is 12; the fixtures are 18 (excellent) and 6/10/3
  (07/11/16), so only the defective scores get `register flat`.
- SKILL.md gains a one-line maqam identity note: Kurd `b2/b3/b6/b7`, cadences
  on `1/4/5`, and natural `2/3` when MAQAM fit falls below 80%.
- The compact card prints abc2midi errors first, then ERRORS/WARNINGS, then
  CRAFT flags, so a failed render cannot hide a prosody flag.
- Correction: the earlier full-prompt token estimate counted only `voc/ins`,
  not the whole agent output. `agent_write_B` is the reproducible metric.
- Footprint: SKILL 5,808 B; mandatory reading 26,468 B; example 1,352 B
  skeleton + 1,241 B fill; success card 13 words; failure card 32 words.
- Tests: 14 pass with abc2midi; 0 skipped.

## 0.2.1

- Leaner footprint without dropping a prosody rule.
  - `SKILL.md` 13,921 B → 6,062 B; mandatory pre-Blueprint reading 34,028 B
    → 24,961 B; success card 223 → 13 words; failure card 248 → 27 words.
  - Example Blueprint 3,733 B → 3,444 B for the same 30 bars; agent payload
    stays 27.2 B/bar.
- `intake_lyrics.py` writes `blueprint_skeleton.json`: sections, bars, `ch`,
  and `syl` ranges (4 bars per shatr, 2/4 for short lines, `same_as` repeats).
  The agent fills only `voc` and `ins`.
- `compile_abc.py` inserts a missing breath rest (`r:1.5` sadr, `r:2` ajuz)
  and rejects a verse that is not whole bayts with `bad_verse_bars`.
- CRAFT is now four checks: line/bayt length, breath, sadr/ajuz cadence, and
  long-note share. Motif, fast-note, register-spread, range, and end-long
  metrics are gone; the patch advice remains in `references/vocal_craft.md`.
- The default inspector card is one line on success and only failing flags on
  failure; `--verbose` restores the full card and corpus bands.
- One musical patch round after the first clean compile; CRAFT flags are
  reported but not chased.
- Tests: added skeleton-to-ABC equality and verse-bar-count rejection; all 13
  tests pass with abc2midi.
- Correction: the earlier full-prompt token estimate counted only `voc/ins`,
  not the whole agent output. The reproducible metric is `agent_write_B` from
  `scripts/measure_footprint.py` (1,241 B for the example in 0.2.2).
## 0.2.0

- New prosodic layer: `references/vocal_craft.md` defines the line plan
  (sadr/ajuz, 4 bars per shatr, 8 per bayt), cadence rules, breath rests, motif
  development, rhythmic contrast, and the verse register arc.
- `intake_lyrics.py` now infers `role` (sadr/ajuz) from the trailing `...` or
  by alternation, numbers each bayt, and budgets four bars per hemistich
  instead of estimating from syllable density.
- `compile_abc.py` emits a `line_map` in the report: bars, role, median,
  cadence pitch class, and boundary rests for every lyric line. The ABC output
  is unchanged.
- `validate_and_inspect.py` gains a `CRAFT` section and `CRAFT FLAGS`:
  phrase length, bayt budget, breath, sadr/ajuz cadence, long-note share,
  fast-note share, verse register spread, and motif reuse. Advisory by default;
  `meta.targets.craft: true` plus `--strict` makes it a gate.
- New `assets/craft_thresholds.json`, calibrated on one good and three
  defective reference scores; thresholds are marked provisional.
- Rewritten 30-bar example with two hemistichs per section, repeated-with-
  variation motif, distinct cadences, breath rests, and a verse register arc.
- New tests: role inference, `line_map`, a craft-clean example, and craft
  separation on the four reference fixtures.

## 0.1.0

- Clean-room replacement for the legacy `02_maqam-score` architecture. The old
  workflow patched ABC directly and mixed composition with notation repair;
  this version separates the Blueprint (model) from the compiler/inspector
  (deterministic Python).

- Blueprint -> ABC compiler with bar-sum, voice-alignment, chord, range,
  tie, and syllable checks.
- `intake_lyrics.py` with a tashkeel-aware Arabic syllabifier (the sample's
  first two lines count 16 and 12) and an unvocalized fallback.
- `mine_corpus.py` over the 670-file SheetSage2 corpus, with empty-vocal
  filtering, isolated meter-slip logging, percentiles, chord loops, and Ins
  riff shapes.
- `validate_and_inspect.py` with abc2midi stdout/stderr parsing, corpus band
  flags, maqam fit, melisma, chorus lift, call-response, and phrase length.
- Lean `SKILL.md`, `references/blueprint_schema.md`,
  `references/corpus.md`, `references/maqam.md`.
- 18-bar working example and 9 deterministic tests.
- End-to-end full-prompt run: 129 bars, 366/366 syllables, 0 abc2midi
  errors/warnings, maqam fit 100%, melisma 1.44, chorus lift +4, call-response
  0.92, no validator flags.
