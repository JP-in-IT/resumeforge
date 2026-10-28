"""Command-line interface.

    python -m resumeforge analyze examples/soc_analyst.txt
    python -m resumeforge build   examples/soc_analyst.txt --company "Binary Defense"
    python -m resumeforge build   job.txt --track data-center
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import List, Optional

from . import builder
from .data import ProfileError, load_profile, load_skills
from .match import TRACK_SIGNALS, analyze_job, choose_track, gap_report, match_score
from .render import pdf_page_count, render_docx, to_pdf

ROOT = Path(__file__).resolve().parent.parent
# Use a private profile.local.yaml (gitignored) when present, so real contact
# details never get committed. Falls back to the public profile.yaml.
_LOCAL_PROFILE = ROOT / "data" / "profile.local.yaml"
DEFAULT_PROFILE = _LOCAL_PROFILE if _LOCAL_PROFILE.exists() else ROOT / "data" / "profile.yaml"
DEFAULT_SKILLS = ROOT / "data" / "skills.yaml"


def _read_job(path: str) -> str:
    if path == "-":
        return sys.stdin.read()
    return Path(path).read_text(encoding="utf-8", errors="replace")


def _slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", text).strip("_") or "Job"


def _load(args):
    skills = load_skills(Path(args.skills))
    profile = load_profile(Path(args.profile), known_tags=set(skills))
    job = analyze_job(_read_job(args.job), skills)
    return skills, profile, job


def cmd_analyze(args) -> int:
    _, profile, job = _load(args)
    if not job.tags:
        print("No known skills found in that posting. Add phrases to data/skills.yaml if it uses new wording.")
        return 0
    track = args.track or choose_track(profile, job, TRACK_SIGNALS)
    matched, missing_req, missing_other = gap_report(profile, job)
    print(f"Match: {match_score(profile, job)}%   Suggested track: {track}\n")
    print("You can back up:")
    for t in matched:
        flag = " (required)" if t in job.required else ""
        print(f"  + {t}{flag}")
    if missing_req:
        print("\nRequired, and NOT in your profile (don't claim these; close the gap or address it honestly):")
        for t in missing_req:
            print(f"  ! {t}")
    if missing_other:
        print("\nMentioned, not in your profile:")
        for t in missing_other:
            print(f"  - {t}")
    return 0


def cmd_build(args) -> int:
    _, profile, job = _load(args)
    track = args.track or choose_track(profile, job, TRACK_SIGNALS)
    name = profile.contact["name"].replace(" ", "_")
    stem = f"{name}_Resume_{_slug(args.company)}" if args.company else f"{name}_Resume_{track}"
    out_dir = Path(args.out)

    kwargs = {}
    for _ in range(3):  # shrink up to twice if the PDF runs past one page
        plan = builder.plan_resume(profile, job, track=track, **kwargs)
        docx_path = render_docx(plan, out_dir / f"{stem}.docx")
        pdf_path = None if args.no_pdf else to_pdf(docx_path)
        pages = pdf_page_count(pdf_path) if pdf_path else None
        if pages is None or pages <= 1:
            break
        kwargs = builder.shrink(kwargs)

    print(f"Track: {track}   Match: {match_score(profile, job)}%")
    print(f"Wrote {docx_path}")
    if pdf_path:
        print(f"Wrote {pdf_path}" + (f" ({pages} page{'s' if pages != 1 else ''})" if pages else ""))
    elif not args.no_pdf:
        print("PDF skipped: LibreOffice not found. Open the .docx and use File > Export as PDF.")
    _, missing_req, _ = gap_report(profile, job)
    if missing_req:
        print("Heads up, required but not in your profile: " + ", ".join(missing_req))
    return 0


def cmd_tracks(args) -> int:
    profile = load_profile(Path(args.profile))
    for name, t in profile.tracks.items():
        print(f"{name:20} {t['headline']}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="resumeforge", description="Tailor a one-page resume to a job posting.")
    p.add_argument("--profile", default=str(DEFAULT_PROFILE), help="Path to profile.yaml")
    p.add_argument("--skills", default=str(DEFAULT_SKILLS), help="Path to skills.yaml")
    sub = p.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser("analyze", help="Show match score and skill gaps for a posting")
    a.add_argument("job", help="Text file with the job description, or - for stdin")
    a.add_argument("--track", help="Force a track instead of auto-choosing")
    a.set_defaults(func=cmd_analyze)

    b = sub.add_parser("build", help="Generate a tailored resume")
    b.add_argument("job", help="Text file with the job description, or - for stdin")
    b.add_argument("--track", help="Force a track (see 'tracks')")
    b.add_argument("--company", help="Company name for the file name")
    b.add_argument("--out", default="output", help="Output folder (default: output)")
    b.add_argument("--no-pdf", action="store_true", help="Skip PDF conversion")
    b.set_defaults(func=cmd_build)

    t = sub.add_parser("tracks", help="List available resume tracks")
    t.set_defaults(func=cmd_tracks)
    return p


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (ProfileError, ValueError) as exc:
        print(f"resumeforge: {exc}", file=sys.stderr)
        return 2
    except FileNotFoundError as exc:
        print(f"resumeforge: file not found: {exc.filename}", file=sys.stderr)
        return 2
