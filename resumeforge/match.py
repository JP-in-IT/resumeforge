"""Matching a job description against the profile.

Design rule: this module only SCORES and SELECTS content that already exists
in profile.yaml. It never generates resume text from the job description,
so every line on the output is something the candidate wrote and verified.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from typing import Dict, List, Tuple

from .data import Bullet, Entry, Profile

# Headings that usually introduce must-have requirements in a posting.
_REQUIRED_HEADINGS = re.compile(
    r"(required|requirements|basic qualifications|minimum qualifications|must have|what you'll need|what you will need)",
    re.I,
)
_PREFERRED_HEADINGS = re.compile(r"(preferred|nice to have|bonus|desired|plus)", re.I)


def _pattern(phrase: str) -> re.Pattern:
    # Word boundaries only where the phrase starts/ends with a word character,
    # so "c++", "security+", and "att&ck" still match.
    start = r"\b" if phrase[0].isalnum() else ""
    end = r"\b" if phrase[-1].isalnum() else ""
    return re.compile(start + re.escape(phrase) + end, re.I)


@dataclass
class JobAnalysis:
    counts: Counter            # tag -> number of mentions in the posting
    required: set              # tags mentioned under a "required" heading
    preferred: set             # tags mentioned under a "preferred" heading

    @property
    def tags(self) -> set:
        return set(self.counts)

    def weight(self, tag: str) -> float:
        if tag not in self.counts:
            return 0.0
        w = 1.0 + min(self.counts[tag], 4) * 0.5     # repeated mentions matter, with a cap
        if tag in self.required:
            w += 2.0
        elif tag in self.preferred:
            w += 0.5
        return w


def analyze_job(text: str, skills: Dict[str, List[str]]) -> JobAnalysis:
    compiled = {tag: [_pattern(p) for p in phrases] for tag, phrases in skills.items()}
    counts: Counter = Counter()
    required: set = set()
    preferred: set = set()

    section = None
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        # Bullets are never headings, even in all caps ("- SIEM").
        # A short line ending in ":" is a heading; an all-caps line is one
        # only if it names a known section ("REQUIREMENTS").
        is_bullet = stripped[0] in "-*•·"
        if not is_bullet and len(stripped) < 60:
            req = _REQUIRED_HEADINGS.search(stripped)
            pref = _PREFERRED_HEADINGS.search(stripped)
            if stripped.endswith(":"):
                section = "required" if req else "preferred" if pref else None
            elif stripped.isupper() and (req or pref):
                section = "required" if req else "preferred"
        for tag, patterns in compiled.items():
            hits = sum(len(p.findall(stripped)) for p in patterns)
            if hits:
                counts[tag] += hits
                if section == "required":
                    required.add(tag)
                elif section == "preferred":
                    preferred.add(tag)
    return JobAnalysis(counts=counts, required=required, preferred=preferred)


def score_bullet(bullet: Bullet, job: JobAnalysis) -> float:
    relevance = sum(job.weight(t) for t in bullet.tags)
    # Priority breaks ties and keeps strong bullets alive when a posting is thin.
    return relevance + (4 - bullet.priority) * 0.75


def choose_track(profile: Profile, job: JobAnalysis, track_tags: Dict[str, set]) -> str:
    best, best_score = None, -1.0
    for track in profile.tracks:
        score = sum(job.weight(t) for t in track_tags.get(track, set()))
        if score > best_score:
            best, best_score = track, score
    return best


# Tags that signal each track. Used only to pick a default track.
TRACK_SIGNALS: Dict[str, set] = {
    "soc": {"soc", "siem", "splunk", "triage", "threat-hunting", "mitre", "log-analysis", "edr", "incident-response"},
    "swe": {"programming", "python", "git", "testing"},
    "data-center": {"facilities", "hardware", "shift-work", "microsoft-office"},
    "security-management": {"leadership", "physical-security", "emergency", "investigations", "client-service"},
    "grc": {"risk", "clearance", "federal"},
}


def select_bullets(entry: Entry, job: JobAnalysis, track: str, limit: int) -> List[Bullet]:
    eligible = [b for b in entry.bullets if b.allowed_in(track)]
    ranked = sorted(eligible, key=lambda b: (-score_bullet(b, job), b.priority))
    chosen = ranked[:limit]
    # Keep the profile's original order for readability.
    return [b for b in entry.bullets if b in chosen]


def select_skill_lines(profile: Profile, job: JobAnalysis, limit: int = 4) -> List[dict]:
    scored = []
    for i, line in enumerate(profile.skill_lines):
        s = sum(job.weight(t) for t in line.get("tags", []))
        scored.append((s, -i, line))
    scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
    return [line for _, _, line in scored[:limit]]


def gap_report(profile: Profile, job: JobAnalysis) -> Tuple[List[str], List[str], List[str]]:
    """Return (matched, missing_required, missing_other) tags."""
    matched = sorted(job.tags & profile.all_tags, key=lambda t: -job.weight(t))
    missing = job.tags - profile.all_tags
    missing_required = sorted(missing & job.required)
    missing_other = sorted(missing - job.required, key=lambda t: -job.weight(t))
    return matched, missing_required, missing_other


def match_score(profile: Profile, job: JobAnalysis) -> int:
    """Percent of the posting's weighted skills that the profile can back up."""
    total = sum(job.weight(t) for t in job.tags)
    if total == 0:
        return 0
    covered = sum(job.weight(t) for t in job.tags & profile.all_tags)
    return round(covered / total * 100)
