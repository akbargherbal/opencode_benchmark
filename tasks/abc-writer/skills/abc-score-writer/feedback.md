# Feedback for `abc-score-writer` 0.2.5

**Context:** one composition run on `wolf_lyrics_style.txt` (28-line Arabic poem,
Maqam Hijaz, tarab/symphonic-metal brief). The owner rated the skill output
**6/10** and a reference transcription **8/10**. This document records the
measurable causes, with reproduction commands, so the maintainer can fix the
skill rather than the symptom.

**Artifacts**

| file | role |
|---|---|
| `out/song.abc` | candidate produced by the skill (116 bars, 3.14 min ≈ 3:08) |
| `hilarious-goldfish.abc` | reference rated 8/10 (132 bars, 3.55 min ≈ 3:33) |
| `assets/target_profile.json` | skill's LoRA target profile |
| `out/song.report.json` | compiler report for the candidate |

**Environment:** abc2midi 4.88, Python 3, 2/4, 74 BPM, Dm.

---

## 0. TL;DR

1. **The 8/10 reference is one of the skill's own LoRA targets.** It matches
   `goldfish_lora_2-4_74bpm.abc` on every measured field. The skill's own
   inspector nevertheless prints `CRAFT FLAGS` and `DIAGS` against it, telling
   the author to change the very traits that make it good.
2. **The release gate is a mix of two references.** Pace, long-note share and
   rhythm variety were calibrated to the four LoRA files in 0.2.5. Range, span,
   chorus lift, form, harmony and instrumentation are still corpus-derived or
   schema-fixed. The reference violates exactly those leftover defaults.
3. **The skeleton decides the dramaturgy before the model writes a note.**
   Intro length, Verse 2 vs bridge, the repeated chorus, and the fixed
   `Dm–Gm–Bb–A` loop all come from `intake_lyrics.py`, not from the target.
4. **The useful diagnostics are hidden and marked non-actionable.** The corpus
   bands correctly showed the candidate was an outlier on Ins density, chord
   rhythm, repeat ratio and step ratio, but they print only under `--verbose`,
   labelled `(info)`, and `SKILL.md` says they are "never a reason to add or
   remove sections." The default card said `CRAFT OK`.
5. **Part of the gap is the model's choices** (chorus ostinato, scalar lines,
   no chord overrides, conservative tessitura). The skill should still make the
   target-matching choice the easy one. Both causes are listed below.

---

## 1. Evidence: the reference is the skill's target

`hilarious-goldfish.abc` matches the `goldfish_lora_2-4_74bpm.abc` entry in
`assets/target_profile.json` on every field the profile measures:

| field | profile (`goldfish_lora`) | inspector on `hilarious-goldfish.abc` |
|---|---:|---:|
| bars | 132 | 132 |
| total minutes | 3.55 | 3.55 |
| notes | 519 | 519 (27+190+95+39+168) |
| notes / syllable | 1.301 | 1.301 (from profile) |
| syllables / second | 1.972 | 1.97 |
| longest run | 11.96 s | 11.96 s |
| rhythm variety | 0.454 | 0.454 (from profile) |
| meter / tempo | 2/4 / 74 | 2/4 / 74 |

The README states the profile is measured on "the owner's four LoRA
transcriptions of the same 28-line poem." The reference is therefore not an
outside style: it is the skill's own target, for the same lyrics and style.

**Repro**

```bash
python3 skills/abc-score-writer/scripts/validate_and_inspect.py \
  hilarious-goldfish.abc --verbose
```

**Observed (trimmed):**

```text
FORM 132 bars 2/4 Dm 74 BPM | intro 17 verse 40 chorus 24 bridge 9 chorus 42
VOCAL range D4-D6 (24 st; p50 14.0, p90 20.0) onsets 1.97/beat rest 0.29
REGISTER verse 74.0 chorus 74 lift +0 st (p50 1.0, p90 5.0)
INS active 32/132 bars under-vocal 0.18 call-response 0.77
PHRASE longest 11.96s | CHORDS 0.43/bar m, maj, m7
CRAFT long-notes 0.03 register-range 4 line-lengths [...] breath-misses 0 cadence-misses 0
CRAFT FLAGS register flat: verse line medians span 4 st; lift the ajuz 4-7 semitones;
  bayt 1 in bridge spans 5 bars; sadr 4 + ajuz 1 should be 8;
  bayt 2 in bridge spans 4 bars; sadr 1 + ajuz 3 should be 8
VARIETY rhythm verse 0.62 chorus 0.51 contour-overlap verse 0.33 chorus 0.32
  chords {'distinct': 8, 'changes_per_bar': 0.432}
DIAGS chorus is not above the verse; lift the chorus register
BAND (info) vocal_span 24 is above the corpus band; ...
  chord_changes_per_bar 0.43 is below the corpus p10-p90 band
```

This is the core contradiction: the candidate got `CRAFT OK`; the target gets
`CRAFT FLAGS` and a diagnostic to raise the chorus. A maintainer following the
release checklist would "fix" the 8/10 file into something closer to the 6/10
one.

---

## 2. Evidence: intake shows the target form, then the skeleton ignores it

The intake run printed the corpus section medians:

```text
REFERENCE tempo p50=93.0 bars p50=149.0 span p50=14.0 onsets/beat p50=1.1731 lift p50=1.0
  section p50: intro 17.0, verse 16.0, chorus 16.0, interlude 16.0, bridge 9.0, outro 11.0
```

The same run generated a skeleton with:

```text
[Intro] 8 bars
[Verse 1] 40 bars
[Chorus] 24 bars
[Verse 2] 8 bars
[Chorus] 24 bars (same_as chorus)
[Outro] 8 bars
[End] 4 bars
```

So the skill **showed** the target's intro (17) and bridge (9), then produced
an 8-bar intro and no bridge, and `SKILL.md` says corpus bands are "never a
reason to add or remove sections." The reference follows the p50 intro/bridge;
the candidate cannot.

---

## 3. Measured gap

| dimension | candidate | reference | skill's judgment |
|---|---|---|---|
| bars / minutes | 116 / 3.14 (≈3:08) | 132 / 3.55 (≈3:33) | form outside skeleton |
| pace | 6.46 s/line, 2.21 syl/s | 7.22 s/line, 1.97 syl/s | `seconds/line` band exists but only syl/s gates |
| form | intro 8, verse 40, chorus 24, verse 8, chorus 24, outro 12 | intro 17, verse 40, chorus 24, **bridge 9**, **chorus 42** | bridge bayt flags; no bridge in skeleton |
| range | A3–Eb5 (18 st) | D4–D6 (24 st) | span 24 > cap 20; D6 outside default `[48,84]` |
| verse / chorus median | 66 / 69 (+3) | 74 / 74 (+0) | `register flat`; `chorus not above verse` |
| chords | 4 (`Dm Gm Bb A`), 0.98/bar | 9 symbols / 8 distinct (`Dm C Bb Gm Am F A Gm7 Am7`), 0.43/bar | one `ch` per bar; fixed loop |
| Ins active | 88/116 (76%) | 32/132 (24%) | corpus p50 32%, p90 45%; candidate above p90 (info) |
| under-vocal | 0.75 | 0.18 | not gated |
| call-response | 1.00 | 0.77 | goal 0.6; both pass |
| rhythm variety | 0.38 / 0.50 | 0.62 / 0.51 | min 0.28; both pass |
| contour overlap | 0.54 / 0.66 | 0.33 / 0.32 | max 0.80; both pass |
| longest phrase | 5.68 s | 11.96 s | cap 12; both pass |
| step / leap / repeat | 0.71 / 0.26 / 0.03 | 0.48 / 0.18 / 0.34 | repeat below p10, step above p90 (info) |
| rest ratio | 0.16 | 0.29 | p50 0.45 (info) |
| meter | 2/4 throughout | 1/4 bar inside bridge | section-level meter only |

The candidate's own `BAND (info)` line is a list of exactly the things the
reference does better:

```text
step_ratio 0.71 is above the corpus p10-p90 band
leap_ratio 0.26 is above the corpus p10-p90 band
repeat_ratio 0.03 is below the corpus p10-p90 band
onsets_per_beat 2.07 is above the corpus p10-p90 band
rest_ratio 0.16 is below the corpus p10-p90 band
ins_active_ratio 0.76 is above the corpus p10-p90 band
call_response 1.00 is above the corpus p10-p90 band
chord_changes_per_bar 0.98 is above the corpus p10-p90 band
```

Those are not cosmetic. `repeat_ratio 0.03` vs the reference 0.34 is the
difference between a melody that keeps moving through a scale and one that
repeats and develops a cell. `step_ratio 0.71` vs 0.48 is the "aimless scalar
noodling" the skill warns about in `references/vocal_craft.md`.

---

## 4. Issues, prioritised

### P0-1 — The target profile does not measure what the target wins on

**Symptom.** `assets/target_profile.json` records bars, long-note share,
longest run, note count, notes/second, notes/syllable, rhythm variety,
seconds/line, syllables/second, tempo and minutes. It does **not** record
range, tessitura, chord vocabulary, harmonic rhythm, Ins density, repeat/step/
leap/rest ratios or section lengths. Those are exactly the dimensions where the
reference beats the candidate, and they are measured only against the *corpus*
bands, as info.

**Root cause.** 0.2.5 calibrated pace, long-note ceiling and rhythm variety to
the LoRA files, but left the rest on the 670-song corpus or on schema defaults.
The candidate is therefore gated against a different ideal than the target.

**Proposed fix.**

- Extend `scripts/measure_targets.py` and `assets/target_profile.json` with:
  `vocal_low`, `vocal_high`, `vocal_span`, `verse_median`, `chorus_median`,
  `chorus_peak`, `chord_symbols`, `chord_distinct`, `chord_changes_per_bar`,
  `ins_active_bars`, `ins_under_vocal`, `repeat_ratio`, `step_ratio`,
  `leap_ratio`, `rest_ratio`, `section_lengths`.
- Add a `--target` comparison to `validate_and_inspect.py` that prints the
  candidate-vs-target deltas on the **default** card, not only `--verbose`.
- Make target deltas actionable; keep corpus bands as secondary context.

**Acceptance test.** Running the inspector on the candidate prints lines such
as `range 18 vs target 24`, `ins_active 0.76 vs target 0.24`,
`chords 4 vs target 8`, `repeat 0.03 vs target 0.34`, and a verdict.

---

### P0-2 — Form is bound to lyric headers and cannot represent the target

**Symptom.** `intake_lyrics.py` produced 7 sections / 116 bars from the lyric
headers, with `same_as` for the repeated chorus and 4 bars per shatr. The
reference is 132 bars with a 17-bar intro (4 instrumental bars, 8 vocal bars,
4 instrumental bars, 1-bar pickup), a 9-bar bridge with a 1/4 bar, and a 42-bar
recomposed final chorus with a tag.

**Root cause.** The form is derived from the lyric file's `[Intro]`,
`[Verse 2]`, `[Chorus]` labels, not from the target. The intake banner says
`SKELETON (fill only voc/ins)`; `SKILL.md` says fill `voc`/`ins`; `same_as`
sections "must not appear" in the fill; and corpus bands are "never a reason to
add or remove sections." The model cannot turn Verse 2 into a bridge, add an
instrumental intro, or recompose the final chorus inside the prescribed loop.

**Proposed fix.**

- Accept a form plan (or a target-derived skeleton): section ids, kinds, bar
  counts, and which lyric lines go where. Example: `intro 17, verse 40,
  chorus 24, bridge 9, chorus 42`.
- Allow instrumental bars (`voc: rest`, no `syl`) inside an intro without
  counting the lyric line as unused.
- Allow `same_as` to be overridden with explicit bars for a recomposed final
  chorus, or add a `vary` block.
- Allow re-labelling a lyric section's `kind` (e.g. `[Verse 2]` → `bridge`)
  when the form plan says so.
- Remove or qualify "never add or remove sections" when the target profile has
  a bridge and a longer intro.

**Acceptance test.** A Blueprint with `intro 17`, `bridge 9`, `chorus 42`
compiles without `bad_verse_bars`, and the inspector's `FORM` line matches.

---

### P0-3 — Range and span defaults contradict the target and the brief

**Symptom.** The default `vocal_range` is `[48,84]` (C3–C6) and
`targets.vocal_span` is 20. The reference is D4–D6, 24 semitones; D6 = 86 is a
hard `range` error under the default. `references/vocal_craft.md` also says
"start the verse low" and "lift the ajuz 4–7 semitones", while the reference
sits at a D5 median and belts D6.

**Root cause.** The default range is a generic `[48,84]`, not the LoRA target.
The prose maps "deep mournful vocals" to low pitch; the reference reads "deep"
as chest/belt timbre at a high tessitura.

**Proposed fix.**

- Derive `vocal_range` and the span cap from the target profile, per style.
- Allow 24 st for this profile; make `vocal_span` a target-relative check.
- Reword the register advice: "deep" is timbre, not octave; a high-tessitura
  verse is valid for tarab/operatic styles.
- Make the chorus-lift check peak/registral-contrast aware, not median-only.

**Acceptance test.** A 24-st candidate with D6 compiles with a warning, not an
error, when the target allows it; the inspector reports "within target".

---

### P1-4 — Fixed chord loop and one chord per bar

**Symptom.** The skeleton assigns `Dm–Gm–Bb–A` in every 4-bar group; the
candidate has 4 chords at 0.98 changes/bar (above corpus p90 0.89). The
reference has 9 symbols at 0.43 changes/bar, with mid-bar changes
(`"Gm"z3G"C"G2G2`, `"Bb"f2dd"Gm"ccB2`, `"C"e2ge"Bb"e2ed`).

**Root cause.** `blueprint_schema.md` defines `ch` as one symbol per bar. The
changelog already notes the `chord_loop` was "left for owner approval" (W6).
This is the single biggest musical difference between 6/10 and 8/10.

**Proposed fix.**

- Allow `ch` as a list of `{beat, symbol}` (or a section-level `progression`)
  so two chords can share a bar.
- Retire the fixed loop; derive a progression from the target's chord
  vocabulary and harmonic rhythm.
- Add a "harmony plan" step to the workflow: choose 6–9 chords and a 2-bar
  harmonic rhythm before filling bars.

**Acceptance test.** A bar with two chords compiles; the inspector compares the
candidate's chord vocabulary and changes/bar to the target.

---

### P1-5 — Craft checks flag the target's legitimate traits

**Symptom.** On the reference:

- `register flat: verse line medians span 4 st` — the target's verse is high
  and narrow in median but wide in actual pitch.
- `chorus is not above the verse` — median +0, but the chorus peaks at D6 and
  is denser; the lift is in peak and rhythm, not median.
- `bayt 1 in bridge spans 5 bars` / `bayt 2 ... spans 4 bars` — the 1/4 bar
  breaks the 4-bar shatr assumption.

**Root cause.** `craft_checks.py` uses `verse_register_range_min: 12`, a
median-only chorus lift, and a meter-blind line map. These are generic
prosody heuristics, not target-relative checks.

**Proposed fix.**

- Make register checks target-relative; accept a high, narrow-median verse if
  the target has one.
- Measure chorus lift by peak and by note density, not only median.
- Make the line map meter-aware so a 1/4 bar is not counted as a 5-bar bayt.
- Do not treat a 4-bar shatr as a universal law for a bridge with a metric
  break.

**Acceptance test.** The four LoRA files pass `CRAFT` or produce only
explicitly expected flags; the reference is not told to raise its chorus.

---

### P1-6 — The useful diagnostics are info-only and hidden

**Symptom.** The candidate's `BAND (info)` line named every outlier (Ins
density, chord rhythm, repeat ratio, step ratio, rest ratio), but it prints
only under `--verbose`, and `SKILL.md` says corpus bands are "never a reason to
add or remove sections." The default card is one line: `OK ... CRAFT OK`.

**Root cause.** 0.2.5 deliberately downgraded corpus bands from fix-list flags
to informational notes. That was reasonable for *section count*, but it also
silenced arrangement and melody-quality signals that the target cares about.
There is a related hole in `validate_and_inspect.py`: `seconds_per_lyric_line`
is computed and its band is loaded, but only `syllables_per_second` gates
(the code comment says "Only syllables_per_second gates"). The candidate's
6.46 s/line is just below the profile's 6.52 minimum, and it was not flagged.

**Proposed fix.**

- Print target deltas on the default card; reserve `--verbose` for corpus
  context.
- Distinguish "section-count advice" (non-actionable) from "density/contour/
  harmony deltas" (actionable).
- Gate `seconds_per_lyric_line` as well as `syllables_per_second`.
- Add a one-line verdict that says "matches target" or names the top 3 deltas.

**Acceptance test.** The default run on the candidate prints
`ins_active 0.76 vs target 0.24`, `repeat 0.03 vs 0.34`,
`seconds/line 6.46 vs band 6.52-8.57`, etc., without `--verbose`.

---

### P1-7 — Ins density and under-vocal doubling are not gated

**Symptom.** Candidate: `ins_active 0.76`, `under_vocal 0.75`,
`call_response 1.00`. Reference: `0.24`, `0.18`, `0.77`. The corpus p50
`ins_active` is 0.32 and p90 is 0.45. The candidate accompanied three quarters
of its bars, including a chord ostinato under the chorus.

**Root cause.** The only Ins target is `call_response` (goal 0.6), which
rewards notes in vocal gaps but does not penalise doubling under the vocal.
`ins_active` is corpus-info only.

**Proposed fix.**

- Add `ins_active_bars` and `ins_under_vocal` bands from the target profile.
- Penalise continuous under-vocal doubling; reward rests and melodic answers.
- Make "vocal-forward mix" in the brief map to a low under-vocal ratio.

**Acceptance test.** A score with a chorus ostinato under every vocal bar is
flagged; the reference passes.

---

### P2-8 — Melody-quality metrics are measured but not gated

**Symptom.** Candidate `repeat 0.03` vs target 0.34; `step 0.71` vs 0.48;
`contour overlap 0.66` vs 0.32; rhythm variety 0.38/0.50 vs the reference
0.62/0.51. The candidate passes because `contour_overlap_max` is 0.80, the
rhythm floor is 0.28 (LoRA range 0.33–0.53), and there is no repeat/step gate.

**Root cause.** `craft_checks.py` thresholds are provisional and loose; the
target profile has no repeat/step/contour fields.

**Proposed fix.**

- Add target-relative `repeat_ratio_min`, `step_ratio_max`, and a tighter
  `contour_overlap_max` (the reference is ~0.32; 0.80 is far too permissive).
- Flag "scalar/aimless" lines explicitly; the skill already names this failure
  in `vocal_craft.md`.

**Acceptance test.** The candidate is flagged for scalar motion and low
repetition; a target-like score passes.

---

### P2-9 — Workflow wording discourages chord work

**Symptom.** Intake prints `SKELETON (fill only voc/ins)`. `SKILL.md` says
"fill `voc`/`ins`". `blueprint_schema.md` says `ch` may be overridden. The
model reasonably treats the chord loop as fixed.

**Proposed fix.** Change the intake banner and the skill text to
"fill `voc`/`ins`/`ch`/`syl`", and add a harmony-plan step. Show the skeleton's
loop and ask for a progression.

**Acceptance test.** Docs and intake output agree; a fill with `ch` overrides
is a documented normal path.

---

### P2-10 — CRAFT advisory vs release checklist; 2-round patch limit

**Symptom.** `SKILL.md` says "CRAFT is advisory: mention any flag, do not chase
it", but the release checklist says "the chorus is above the verse". The patch
loop says fix every variety flag in at most 2 rounds. For the reference, the
advisory flags are exactly the target's traits.

**Proposed fix.** Separate hard gates (bar sums, syllables, range) from
target-relative style checks. Make the release checklist match the code. Allow
a "target-match exception" when a flag is a known target trait.

**Acceptance test.** The release checklist and the code's hard failures are the
same list; no contradiction.

---

### P3-11 — Meter is section-level only

**Symptom.** The reference has a 1/4 bar inside a 2/4 bridge; the schema allows
`meter` per section only.

**Proposed fix.** Allow per-bar `meter` (or a meter-change bar object).

**Acceptance test.** A 1/4 bar inside a 2/4 section compiles and the line map
is correct.

---

### P3-12 — L:1/32 from sub-1/16 subdivisions

**Symptom.** The candidate emits `L:1/32` because the rhythm plan used 0.375
and 0.125-beat values; the reference is `L:1/16` and easier to read.

**Proposed fix.** Prefer the 1/16 grid; avoid sub-1/16 values unless a melisma
needs them; normalise or warn when the grid drops to 1/32.

**Acceptance test.** A score with only 1/16 values emits `L:1/16`.

---

### P3-13 — Intro lyric lines are forced to bar 1

**Symptom.** The skeleton assigns `@intro.L1:1-4` to bar 1; `--strict`
requires `syl` on every vocal bar. The reference has four instrumental bars
before the vocal entry.

**Proposed fix.** Allow intro bars with `voc: rest` and no `syl`, and do not
report the line as unused when it is placed later in the section.

**Acceptance test.** An intro with 4 instrumental bars + 8 vocal bars
compiles without an unused-line warning.

---

## 5. What was not the skill's fault

For an honest attribution, these were model choices, not schema limits:

- the chorus power-chord ostinato (the reference leaves the chorus almost
  unaccompanied);
- continuous scalar Hijaz lines instead of repeated cells and leaps;
- not overriding `ch` even though the fill schema allows it;
- a conservative tessitura even though `meta.vocal_range` is editable;
- an arpeggio intro rather than a composed instrumental lead-in.

The skill should still make the target-matching choice the default. But a
maintainer should not "fix" the skill by forbidding the model's choices; the
goal is to expose the target's measurements and remove the blocks.

---

## 6. Suggested priority

1. **P0-1** target-profile fields and default-card deltas — without this, every
   other fix is invisible.
2. **P0-2** form plan / editable skeleton — the largest structural gap.
3. **P0-3** range/span from the target — the largest tessitura gap.
4. **P1-4** chord progression and intra-bar chords — the largest harmonic gap.
5. **P1-5/6/7** stop flagging target traits; surface actionable deltas; gate
   Ins density.
6. **P2-8/9/10** melody-quality gates and workflow wording.
7. **P3-11/12/13** meter, grid, intro.

---

## 7. Acceptance suite (proposed)

Add fixtures/tests so this cannot regress:

- `tests/fixtures/goldfish_lora_2-4_74bpm.abc` (owner-provided target): run the
  inspector; assert no unexpected `CRAFT FLAGS`, or assert the expected flags
  are marked as target traits.
- `tests/test_target_compare.py`: a candidate vs profile report includes range,
  tessitura, chords, Ins density, repeat/step/rest, section lengths.
- `tests/test_form_plan.py`: compile `intro 17, verse 40, chorus 24, bridge 9,
  chorus 42` without `bad_verse_bars`.
- `tests/test_intra_bar_chords.py`: a bar with two chords compiles.
- `tests/test_meter_per_bar.py`: a 1/4 bar inside a 2/4 section compiles.
- `tests/test_range_profile.py`: a 24-st target range compiles with a warning,
  not an error, when the profile allows it.
- `tests/test_ins_density.py`: an ostinato-under-vocal score is flagged; a
  sparse target-like score passes.

---

## 8. Reproduction

```bash
# candidate
python3 skills/abc-score-writer/scripts/intake_lyrics.py \
  --in wolf_lyrics_style.txt -o out/intake.json \
  --skeleton out/blueprint_skeleton.json
python3 out/build_fill.py
python3 skills/abc-score-writer/scripts/compile_abc.py \
  --skeleton out/blueprint_skeleton.json --fill out/fill.json \
  -o out/song.abc --intake out/intake.json \
  --report out/song.report.json \
  --validation-out out/song.validation.abc --strict
python3 skills/abc-score-writer/scripts/validate_and_inspect.py \
  out/song.abc --report out/song.report.json \
  --validation out/song.validation.abc --verbose

# reference
python3 skills/abc-score-writer/scripts/validate_and_inspect.py \
  hilarious-goldfish.abc --verbose
```

---

## 9. Non-goals / caveats

- Do not overfit to one file. The reference is one of four LoRA targets; fixes
  should use the four-file distribution, with goldfish as the worked example.
- The reference's D6 could be a transcription artifact. The point is not that
  every score must reach D6; it is that the skill's default range and span cap
  exclude the target distribution without saying so.
- The 6/10 is partly a taste judgment. This document focuses on the measurable
  causes: form, tessitura, harmony, Ins density, and the feedback loop.
