"""Turn a job analysis into a ResumePlan."""

from __future__ import annotations

from typing import Dict, Optional

from .data import Profile
from .match import (
    JobAnalysis,
    TRACK_SIGNALS,
    choose_track,
    score_bullet,
    select_bullets,
    select_skill_lines,
)
from .render import ResumePlan

# How many bullets each job gets, by position (most recent first).
EXPERIENCE_LIMITS = [4, 3, 2, 2]
PROJECT_LIMIT = 2
MAX_PROJECTS = 2


def plan_resume(profile: Profile, job: JobAnalysis, track: Optional[str] = None,
                experience_limits=None, max_projects: int = MAX_PROJECTS) -> ResumePlan:
    if track is None:
        track = choose_track(profile, job, TRACK_SIGNALS)
    if track not in profile.tracks:
        raise ValueError(f"unknown track '{track}'. Options: {', '.join(profile.tracks)}")
    t = profile.tracks[track]
    limits = experience_limits or EXPERIENCE_LIMITS

    certs = [c.text for c in profile.certifications if c.allowed_in(track)]

    experience = []
    for i, entry in enumerate(e for e in profile.experience if e.allowed_in(track)):
        limit = limits[i] if i < len(limits) else limits[-1]
        experience.append((entry, select_bullets(entry, job, track, limit)))

    order = t.get("section_order", ["skills", "experience", "projects", "education"])
    projects = []
    if "projects" in order:
        ranked = sorted(
            (p for p in profile.projects if p.allowed_in(track)),
            key=lambda p: -max((score_bullet(b, job) for b in p.bullets), default=0),
        )
        for entry in ranked[:max_projects]:
            projects.append((entry, select_bullets(entry, job, track, PROJECT_LIMIT)))

    coursework = [
        c["name"] for c in sorted(
            profile.education.get("coursework", []),
            key=lambda c: -sum(job.weight(tag) for tag in c.get("tags", [])),
        )
    ][:4]

    return ResumePlan(
        contact=profile.contact,
        headline=t["headline"],
        summary=" ".join(t["summary"].split()),
        section_order=order,
        skill_lines=select_skill_lines(profile, job, limit=3),
        certifications=certs,
        experience=experience,
        projects=projects,
        education=profile.education,
        coursework=coursework,
    )


def shrink(plan_kwargs: Dict) -> Dict:
    """Return tighter limits for when a resume spills onto page two."""
    limits = plan_kwargs.get("experience_limits") or EXPERIENCE_LIMITS
    smaller = [max(1, n - 1) for n in limits]
    return {**plan_kwargs, "experience_limits": smaller, "max_projects": max(1, plan_kwargs.get("max_projects", MAX_PROJECTS) - 1)}
