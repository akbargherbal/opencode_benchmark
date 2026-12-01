# abc-score-writer 0.2.14: progress

Branch: main (source synchronized to dist/abc-score-writer-0.2.14)
Plan: docs/PLAN_v0.2.14.md
Last updated: 2026-12-01   Tests: 178, 2 skipped (abc2midi present)

## 0.2.14 (out.zip delivery)

- [x] S0 baseline recorded; reference artifact diff is the expected six files
- [x] S1 scripts/package_out.py + tests/test_package_out.py
- [x] S2 SKILL.md section 6, VERSION/frontmatter, CHANGELOG, footprint budget
- [x] S3 progress, version collision, verifier retirement
- [x] S4 suite, footprint, manual packaging checks
- [x] S5 package 0.2.14 (.zip and .skill, byte-identical); retire interim artifact
- [ ] S3B line-length range implementation (moved to 0.2.15); awaits approval

## 0.2.13 (false alarms and separation)

- [x] S0 fixtures: 16 good + 6 weak + FIXTURES.md, byte-identical
- [x] S1 remove false alarms on the good set (seconds, line/verse gating, advisory bands, SKILL wording)
- [x] S2 separate good from weak on step and repeat (`step_ratio_max` 0.69, `tests/test_separation.py`)
- [x] S5 VERSION 0.2.13, CHANGELOG, packages; footprint 31,003 B
- [x] S3A line-length range design document (`docs/design_line_length_range.md`)
- [ ] S3B implementation (0.2.15); awaits the second approval

## 0.2.12 (I1-I4)

- [x] I1/I2 line and section end-hold counts (info only)
- [x] I3 very-short-note count + threshold + metrics doc + flag locations
- [x] I4 step/repeat/variety demoted to info; patch-cap recommendation written
- [x] Hard gates, ABC, report JSON and exit codes unchanged
- [x] VERSION, CHANGELOG, packages; footprint 30,944 B; card 89/66 words

## 0.2.11 (P1-P4)

- [x] P1 meta.breath_beats, clamp + warning, report meta, both printers
- [x] P2 --cadence-reserve with reserve=0 property test
- [x] P3 meta.hold_band + melismatic ceiling + reworded flag + metrics row
- [x] P4 --ins-under-vocal writes targets and intake_targets
- [x] Prompt addendum docs/agent_prompt_0.2.11_addendum.md
- [x] VERSION, CHANGELOG, packages; footprint 30,843 B

## 0.2.10 (T1-T4)

- [x] T1 scripts/author_fill.py + tests/test_author_fill.py
- [x] T2 line-length outlier INFO and intake `outliers`
- [x] T3 REUSE HINT for exact repeated lines
- [x] T4 Kurd progression_by_maqam + --generic-progression
- [x] Goldens from the untouched 0.2.8 tree (tests/fixtures/golden_0_2_8)
- [x] VERSION, CHANGELOG, packages; footprint 30,888 B

## 0.2.9 (D1-D7)

- [x] D1 sanctioned overrides in SKILL.md; detail in vocal_craft.md
- [x] D2 interlude/bridge recipe in the error text, schema and vocal_craft.md
- [x] D3 two-round stop clarified
- [x] D4 pickup documented as instrumental only
- [x] D5 recompose notice reworded
- [x] D6 patch the form before the tempo
- [x] D7 prompt block in docs/agent_prompt_0.2.9.md
- [x] VERSION, CHANGELOG, packages; footprint 30,972 B

## Earlier: 0.2.8

Branch: fix/friction-0.2.8   Plan: docs/v0.2.8_abc-score-writer_fix_plan.md
Last commit: 0a65aba   Tests: 125 passing, 2 skipped

## Decisions (from plan section 3)

- [x] D1 PACE approach: **(b)** keep the band; intake forecasts PACE with the exact fix.
      (c) default-skeleton bars/line is deferred to 0.2.9.
- [x] D2 ins_under_vocal target: **0.167** (reference-file median). Band max 0.23 noted as the loose end.
- [x] D3 rhythm_variety: **keep pitch-blind**, document it and add locations.
- [x] D4 final chorus path: **(A)** `--recompose <section_id>` / form-plan `recompose`; option B deferred.
- [x] D5 flag priority order: **accept proposed order** — hard gates, form flags, TARGET edited,
      rhythm_variety, Ins density vs rest ratio (brief decides conflicts).

## Phase 0: setup

- [x] Snapshot of 0.2.7 committed and tagged v0.2.7-baseline
- [x] Branch created (`fix/friction-0.2.8`)
- [x] Push verified (`git push -u origin fix/friction-0.2.8` succeeded)
- [x] PROGRESS.md committed
- [x] Baseline suite green (99 passing, 2 skipped) — requires `apt-get update` then `apt-get install abcmidi`

## Phase 1: release blockers

- [x] WP1 TARGET edited provenance
- [x] WP2 PACE forecast (D1=b)
- [x] WP3 Breath rule, split, error text
- [x] WP4 Document rhythm_variety
- [x] WP5 ins_under_vocal definition and number (D2=0.167)
- [x] WP6 Final chorus path (D4=A)

## Phase 2: diagnostics and docs

- [x] WP7 --check dry run (investigation first; thin version shipped)
- [x] WP8 Flag -> location
- [x] WP9 rest 0.23 < 0.23 display fix
- [x] WP10 Cadence wording
- [x] WP11 Flag priority guidance (D5=proposed)
- [x] WP12 Two-rounds wording
- [x] WP13 Small docs batch
- [x] WP14 references/metrics.md + drift test

## Release

- [x] CHANGELOG, VERSION 0.2.8, package .skill
- [ ] Layer 3 before/after run on the real brief (owner)

## Next action

Release is packaged and locally verified. The only open item is Layer 3: run
the original brief in fresh 0.2.8 sessions and fill in the before/after table.

## Notes / blockers

- 2026-11-30: Phase 0 complete. `abc2midi` installed (apt-get update first, as the report said).
- 2026-11-30: Decisions D1–D5 taken from the plan's recommendations; the owner can override.
- 2026-11-30: WP1 done. Intake records `meta.intake_targets`; compile copies it into
  the report; `targets_edited(targets, intake_targets)` uses it as the baseline and
  also flags a deleted intake value. Footprint guard raised 2500 -> 3200 B for 0.2.8.
- 2026-11-30: WP3 done. New `tests/test_breath.py`; footprint guard -> 3500 B.
  `test_skeleton_completes_to_same_abc` now copies `syl` with the music, because
  the generated skeleton intentionally uses a different split than the shipped example.
- 2026-11-30: WP2/4/5/6 done and committed together (shared files made clean per-WP
  staging impractical). PACE forecast names the bar/tempo fix; rhythm-variety flag
  states its pitch-blind formula; vocal-forward Ins cap is 0.167; `--recompose` and
  form-plan `recompose` emit ordinary sections and the repeat INFO uses section ids
  from the compile report. Footprint guard -> 4300 B.
- 2026-11-30: WP11/WP14 done. New `references/metrics.md` is the single source for
  definitions, formulas, bands and flag priority; `tests/test_metrics_doc.py` parses
  its tables and fails if a band drifts from `target_profile.json` or
  `craft_thresholds.json`. `blueprint_schema.md` and `vocal_craft.md` now point to it
  instead of repeating numbers. Suite: 119 passing, 2 skipped (abc2midi present).
- 2026-11-30: `git push` from this sandbox needed the provided `GH_TOKEN` via
  `git -c http.extraHeader="AUTHORIZATION: basic $(printf 'x-access-token:%s' "$GH_TOKEN" | base64 -w0)" push`.
  After that, `fix/friction-0.2.8` was pushed successfully.
- 2026-11-30: WP7/WP8 done. `compile_abc.py --check` collects every per-bar
  error and prints the craft/variety card without writing ABC or running
  abc2midi (`tests/test_check.py`). Flags now carry compact `bars=...`
  locations; `--verbose`/`--json` carry full lists (`tests/test_flag_locations.py`).
  Card word counts moved 68/45 -> 70/47 and the footprint guard to 4400 B.
  Suite: 125 passing, 2 skipped.
- 2026-11-30: Release done. `VERSION` and `SKILL.md` frontmatter are 0.2.8,
  `CHANGELOG.md` has a per-WP 0.2.8 entry, and both dist archives were built.
  The extracted `dist/abc-score-writer-0.2.8.zip` passes 125 tests, 2 skipped.
  Tagged `phase-2-done` and `v0.2.8`.
