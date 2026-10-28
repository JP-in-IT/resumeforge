"""Loading and validating the profile and skill vocabulary."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

import yaml


class ProfileError(ValueError):
    """Raised when profile.yaml or skills.yaml is malformed."""


@dataclass
class Bullet:
    text: str
    tags: List[str]
    priority: int = 2
    tracks: Optional[List[str]] = None

    def allowed_in(self, track: str) -> bool:
        return self.tracks is None or track in self.tracks


@dataclass
class Entry:
    """A job or project: a heading plus candidate bullets."""

    title: str
    org: str
    dates: str
    bullets: List[Bullet]
    tracks: Optional[List[str]] = None

    def allowed_in(self, track: str) -> bool:
        return self.tracks is None or track in self.tracks


@dataclass
class Profile:
    contact: Dict[str, str]
    tracks: Dict[str, dict]
    certifications: List[Bullet]
    skill_lines: List[dict]
    experience: List[Entry]
    projects: List[Entry]
    education: dict
    all_tags: set = field(default_factory=set)


def _bullet(raw: dict, where: str) -> Bullet:
    if not isinstance(raw, dict) or "text" not in raw:
        raise ProfileError(f"{where}: every bullet needs a 'text' field")
    tags = raw.get("tags") or []
    if not isinstance(tags, list):
        raise ProfileError(f"{where}: 'tags' must be a list")
    priority = raw.get("priority", 2)
    if priority not in (1, 2, 3):
        raise ProfileError(f"{where}: 'priority' must be 1, 2, or 3")
    return Bullet(text=str(raw["text"]).strip(), tags=list(tags), priority=priority, tracks=raw.get("tracks"))


def _entries(raw_list: list, kind: str) -> List[Entry]:
    out = []
    for i, raw in enumerate(raw_list or []):
        where = f"{kind}[{i}]"
        for key in ("title", "dates", "bullets"):
            if key not in raw:
                raise ProfileError(f"{where}: missing '{key}'")
        out.append(
            Entry(
                title=raw["title"],
                org=raw.get("org") or raw.get("meta", ""),
                dates=str(raw["dates"]),
                bullets=[_bullet(b, f"{where}.bullets[{j}]") for j, b in enumerate(raw["bullets"])],
                tracks=raw.get("tracks"),
            )
        )
    return out


def load_skills(path: Path) -> Dict[str, List[str]]:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    skills = data.get("skills")
    if not isinstance(skills, dict) or not skills:
        raise ProfileError(f"{path}: expected a top-level 'skills' mapping")
    return {tag: [p.lower() for p in phrases] for tag, phrases in skills.items()}


def load_profile(path: Path, known_tags: Optional[set] = None) -> Profile:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    for key in ("contact", "tracks", "experience", "education"):
        if key not in data:
            raise ProfileError(f"{path}: missing top-level '{key}'")

    profile = Profile(
        contact=data["contact"],
        tracks=data["tracks"],
        certifications=[_bullet(c, f"certifications[{i}]") for i, c in enumerate(data.get("certifications", []))],
        skill_lines=data.get("skill_lines", []),
        experience=_entries(data["experience"], "experience"),
        projects=_entries(data.get("projects", []), "projects"),
        education=data["education"],
    )

    used = set()
    for b in profile.certifications:
        used.update(b.tags)
    for line in profile.skill_lines:
        used.update(line.get("tags", []))
    for entry in profile.experience + profile.projects:
        for b in entry.bullets:
            used.update(b.tags)
    for course in profile.education.get("coursework", []):
        used.update(course.get("tags", []))
    profile.all_tags = used

    if known_tags is not None:
        unknown = sorted(used - known_tags)
        if unknown:
            raise ProfileError(f"profile uses tags not defined in skills.yaml: {', '.join(unknown)}")
    return profile
