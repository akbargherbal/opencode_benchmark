#!/usr/bin/env python3
"""Zip the artifacts of one abc-score-writer run into ``out.zip``.

Each artifact gets a two-digit prefix that records the order in which the
workflow produced it, so the archive lists in pipeline order:

    00_form_plan.json          optional (``--form-plan``)
    01_intake.json
    02_blueprint_skeleton.json
    03_fill.json
    04_song.abc
    05_song.report.json
    06_song.validation.abc

The numbers are fixed slots, not a running count: a skipped optional file
leaves a gap rather than renumbering the rest, so ``01_`` is always the
intake and ``04_`` is always the delivered score.

Usage:
    python3 package_out.py --intake intake.json \
        --skeleton blueprint_skeleton.json --fill fill.json \
        --abc song.abc --report song.report.json \
        --validation song.validation.abc [--form-plan plan.json] \
        [-o out.zip]

Required: intake, skeleton, fill, abc, report, validation.  Exit status is
non-zero (and no zip is written) if a required file is missing or empty.
Stdlib only.
"""

from __future__ import annotations

import argparse
import os
import sys
import zipfile

# (option, prefix, archive name, required)
SLOTS = [
    ("form_plan", "00", "form_plan.json", False),
    ("intake", "01", "intake.json", True),
    ("skeleton", "02", "blueprint_skeleton.json", True),
    ("fill", "03", "fill.json", True),
    ("abc", "04", "song.abc", True),
    ("report", "05", "song.report.json", True),
    ("validation", "06", "song.validation.abc", True),
]


def archive_name(prefix: str, name: str) -> str:
    return f"{prefix}_{name}"


def build(paths: dict[str, str | None], out: str) -> list[str]:
    """Write ``out`` and return the archive member names in order."""
    missing = []
    for opt, _prefix, name, required in SLOTS:
        path = paths.get(opt)
        if not path:
            if required:
                missing.append(f"--{opt.replace('_', '-')} ({name})")
            continue
        if not os.path.isfile(path) or os.path.getsize(path) == 0:
            missing.append(f"{path} (missing or empty)")
    if missing:
        raise SystemExit("package_out: cannot build out.zip; " + "; ".join(missing))

    members = []
    tmp = out + ".tmp"
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        for opt, prefix, name, _required in SLOTS:
            path = paths.get(opt)
            if not path:
                continue
            arc = archive_name(prefix, name)
            z.write(path, arc)
            members.append(arc)
    os.replace(tmp, out)
    return members


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    for opt, _prefix, name, required in SLOTS:
        ap.add_argument("--" + opt.replace("_", "-"), dest=opt,
                        help=f"{name} ({'required' if required else 'optional'})")
    ap.add_argument("-o", "--out", default="out.zip",
                    help="archive to write (default: out.zip)")
    args = ap.parse_args(argv)
    paths = {opt: getattr(args, opt) for opt, *_ in SLOTS}
    members = build(paths, args.out)
    print(f"{args.out}: " + ", ".join(members))
    return 0


if __name__ == "__main__":
    sys.exit(main())
