# ResumeForge

Paste in a job posting, get back a tailored one-page resume and an honest gap report.

ResumeForge reads a job description, works out which skills it asks for (and which ones are under a *Requirements* heading), scores every bullet in your profile against them, and renders a clean, ATS-friendly `.docx` (plus PDF when LibreOffice is installed).

**It never invents anything.** The tool only selects and orders lines you wrote yourself in `data/profile.yaml`. If a posting asks for something you don't have, it shows up in the gap report, not on your resume. That rule is enforced by tests.

## Quick start

```bash
git clone https://github.com/JP-in-IT/resumeforge.git
cd resumeforge
pip install -r requirements.txt

# 1. See how well you match and what's missing
python3 -m resumeforge analyze examples/soc_analyst.txt

# 2. Build the resume
python3 -m resumeforge build examples/soc_analyst.txt --company "Binary Defense"
```

Example `analyze` output:

```
Match: 80%   Suggested track: security-management

You can back up:
  + physical-security (required)
  + documentation (required)
  + leadership
  ...

Required, and NOT in your profile (don't claim these; close the gap or address it honestly):
  ! first-aid-cert
```

To use a real posting, copy the job description into a text file (or pipe it in with `-`) and run the same commands.

## Commands

| Command | What it does |
|---|---|
| `analyze JOB` | Match score, skills you can back up, and gaps (required gaps flagged separately) |
| `build JOB [--company NAME] [--track TRACK] [--out DIR] [--no-pdf]` | Writes `Name_Resume_Company.docx` (and `.pdf`) |
| `tracks` | Lists resume tracks (SOC, SWE, data center, security management, GRC) |

If the PDF runs past one page, `build` automatically trims bullets and rebuilds, up to twice.

## How it works

```
job.txt ──► match.analyze_job ──► skill tags + required/preferred
                                        │
profile.yaml ──► data.load_profile ─────┤
                                        ▼
                         builder.plan_resume  (pick track, score + select bullets)
                                        │
                                        ▼
                         render.render_docx ──► .docx ──► LibreOffice ──► .pdf
```

- **`data/skills.yaml`**: a vocabulary of skill tags and the phrases postings use for them (`siem: ["siem", "splunk", "sentinel", ...]`). Matching is case-insensitive on word boundaries, with special handling so `C++`, `Security+`, and `ATT&CK` still match.
- **`data/profile.yaml`**: your real experience. Every bullet carries tags and a priority (1–3). Tracks define the headline, summary, and section order for each kind of role.
- **Scoring**: each posting skill gets a weight (more mentions → higher, capped; under *Requirements* → +2). A bullet's score is the sum of its tags' weights plus a small priority bonus. Each job keeps its best bullets in their original order.
- **Validation**: the profile is checked on load. A bullet tagged with a skill that isn't in the vocabulary is an error, so typos can't silently drop content.

## Design decisions

- **Selection, not generation.** Keyword-stuffing and AI-invented bullets can get past a filter and then fall apart in the interview. ResumeForge matches the posting's language only where your real experience supports it.
- **Adjacent ≠ equivalent.** Walking a site and checking alarms is tagged `inspections`, not `facilities` (BMS/UPS/HVAC). Keeping those separate means the gap report tells you the truth.
- **Headings are parsed, not guessed.** Lines ending in `:` (or all-caps known headings like `REQUIREMENTS`) set the section; bullets never do, so an all-caps bullet like `- SIEM` can't reset it. A test covers this, since it was a real bug.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

20 tests cover keyword matching and word boundaries, required/preferred detection, track and bullet selection, profile validation, the CLI, and two **honesty tests** that prove nothing from a posting is ever written onto the resume. GitHub Actions runs them on Python 3.10–3.13.

## Keeping contact details private

`data/profile.yaml` uses placeholder contact info so it's safe to publish. Copy it to `data/profile.local.yaml` and put your real phone and email there. That file is gitignored, and the CLI uses it automatically when it exists.

## Adding a new posting's wording

If `analyze` misses a skill, the posting is using a phrase the vocabulary doesn't know yet. Add it to the right tag in `data/skills.yaml`. If it's a skill you really have, tag the bullet that proves it in `profile.yaml`.

## Requirements

Python 3.10+, `python-docx`, `PyYAML`. Optional: `pypdf` (page counting) and LibreOffice (PDF export). Without LibreOffice, open the `.docx` and export to PDF.

## License

MIT
