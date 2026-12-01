# Rated score fixtures (v0.2.13)

Three sets of scores, copied byte-for-byte from the files the user supplied
(`score.abc`, `good_abc.zip`, `6_mediocre_abc_scores.zip`). They are read-only:
never edit an `.abc` file here, and never regenerate one in place. The file
names are shortened so the tests can address them; the mapping is below.

A "fixture" is simply a fixed input file that tests read. "Bars" are the short
sections between vertical barlines in written music; they are mentioned here
only because later checks count them.

## Must-pass set (`good/`, 16 scores)

The user rated every one of these scores 8/10 or better.

| label | original file | label | original file |
|---|---|---|---|
| g01 | 05ded404-a6b0-4380-9147-2c256ed32a31.abc | g09 | 72283fe1-2b5f-4268-bd72-5442484204e1.abc |
| g02 | 100eb2ec-8574-43b7-9067-4bc816d28f50.abc | g10 | 8ea19939-73b9-49f7-a9c9-654837016d23.abc |
| g03 | 1c04c6a7-8936-41c8-908e-6fe05b9a01b8.abc | g11 | 99dd0dab-38a5-48cf-b97b-c5d4d9e06f8a.abc |
| g04 | 272ac238-23d6-4d57-a35c-f0b53049e9d9.abc | g12 | a5ef80bd-c453-4e19-8f40-b960da341296.abc |
| g05 | 28df4f0d-1d66-45b1-8766-d457cc45da48.abc | g13 | c54d343c-2884-4fd3-947a-cb3dbda1fec8.abc |
| g06 | 51aa3856-0b16-42cc-ac94-32f17b557eff.abc | g14 | e4a4138a-ff90-4a1c-9103-18a8e41ca3f6.abc |
| g07 | 57012957-7e5f-4d68-9a74-965b8f811e43.abc | g15 | f59546b6-afa8-4139-a1b2-a3f9a6160f23.abc |
| g08 | 6fce90eb-5e78-42cc-a418-a2e00d347d03.abc | s00 | `score.abc` |

`g01`…`g15` are the sixteen files of `good_abc/` in sorted filename order;
`s00` is `score.abc`.

## Weak set (`weak/`, 6 scores)

Agent output from version 0.2.8, rated mediocre by the user. These are the
scores the checker must keep rejecting on the "too stepwise" and "too few
repeated notes" measures.

| label | original file |
|---|---|
| a01 | `artifacts_chat_01/v028_claude_01_song.abc` |
| a02 | `artifacts_chat_01/v028_claude_02_song.abc` |
| a03 | `artifacts_chat_01/v028_claude_03_song.abc` |
| a04 | `artifacts_chat_02/v028_claude_04_song.abc` |
| a05 | `artifacts_chat_02/v028_claude_05_song.abc` |
| a06 | `artifacts_chat_02/v028_claude_06_song.abc` |

Both groups were rated by the user (session 5): the sixteen good scores 8/10
or better, the six weak scores mediocre. The ratings are the user's judgment;
the numeric measures in the tests are measurements, not ratings.

## Retired fixtures

`07-score.txt`, `11-score.txt` and `16-score.txt` are retired: the user withdrew
them as reference scores, so tests must not treat them as good or bad examples.
The files stay in the repository and are not deleted.

## Adding or replacing a fixture

Do not. Ask the user for a new attachment and record its provenance here first.
