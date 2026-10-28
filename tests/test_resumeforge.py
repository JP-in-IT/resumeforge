import io
import tempfile
import textwrap
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from docx import Document

from resumeforge import builder
from resumeforge.cli import DEFAULT_PROFILE, DEFAULT_SKILLS, main
from resumeforge.data import ProfileError, load_profile, load_skills
from resumeforge.match import analyze_job, gap_report, match_score, score_bullet
from resumeforge.render import render_docx

ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = ROOT / "examples"

SKILLS = load_skills(DEFAULT_SKILLS)
PROFILE = load_profile(DEFAULT_PROFILE, known_tags=set(SKILLS))


def job(text):
    return analyze_job(textwrap.dedent(text), SKILLS)


def all_profile_text(profile):
    lines = [c.text for c in profile.certifications]
    lines += [l["text"] for l in profile.skill_lines]
    for entry in profile.experience + profile.projects:
        lines += [b.text for b in entry.bullets]
    for t in profile.tracks.values():
        lines += [t["headline"], " ".join(t["summary"].split())]
    return set(lines)


class MatchingTests(unittest.TestCase):
    def test_special_character_phrases_match(self):
        j = job("Must hold Security+ and know C++ and MITRE ATT&CK.")
        self.assertIn("security-plus", j.tags)
        self.assertIn("programming", j.tags)
        self.assertIn("mitre", j.tags)

    def test_word_boundaries_prevent_false_hits(self):
        # "password" must not match "word", "startups" must not match "ups".
        j = job("Reset passwords for startups.")
        self.assertNotIn("microsoft-office", j.tags)
        self.assertNotIn("facilities", j.tags)

    def test_required_section_is_detected(self):
        j = job("""
            Requirements:
            - Splunk experience
            Preferred:
            - Python
        """)
        self.assertIn("splunk", j.required)
        self.assertIn("python", j.preferred)
        self.assertNotIn("python", j.required)

    def test_required_skills_weigh_more(self):
        j = job("""
            Requirements:
            - SIEM
            Nice to have:
            - Python
        """)
        self.assertGreater(j.weight("siem"), j.weight("python"))

    def test_unknown_posting_scores_zero(self):
        j = job("Bake bread and decorate cakes.")
        self.assertEqual(match_score(PROFILE, j), 0)


class GapReportTests(unittest.TestCase):
    def test_missing_required_skill_is_reported(self):
        j = job("""
            Requirements:
            - Active CPR and First Aid certification
            - Supervisory experience
        """)
        _, missing_required, _ = gap_report(PROFILE, j)
        self.assertIn("first-aid-cert", missing_required)

    def test_facility_systems_are_a_gap_not_a_match(self):
        j = job("Respond to BMS alarms and read UPS and PDU meters.")
        matched, _, missing = gap_report(PROFILE, j)
        self.assertNotIn("facilities", matched)
        self.assertIn("facilities", missing)


class SelectionTests(unittest.TestCase):
    def test_soc_posting_picks_soc_track(self):
        plan = builder.plan_resume(PROFILE, analyze_job((EXAMPLES / "soc_analyst.txt").read_text(), SKILLS))
        self.assertIn("Security Operations", plan.headline)
        self.assertEqual(plan.section_order[1], "projects")

    def test_data_center_posting_picks_data_center_track(self):
        plan = builder.plan_resume(PROFILE, analyze_job((EXAMPLES / "data_center.txt").read_text(), SKILLS))
        self.assertIn("Critical Facility", plan.headline)

    def test_track_restricted_entries_are_excluded(self):
        plan = builder.plan_resume(PROFILE, job("SOC analyst, SIEM, alerts."), track="soc")
        titles = [e.title for e, _ in plan.experience]
        self.assertNotIn("Owner & Licensed Private Investigator", titles)
        plan = builder.plan_resume(PROFILE, job("Investigations and loss prevention."), track="security-management")
        titles = [e.title for e, _ in plan.experience]
        self.assertIn("Owner & Licensed Private Investigator", titles)

    def test_relevant_bullet_outranks_irrelevant_one(self):
        j = job("Write incident reports and documentation.")
        sis = PROFILE.experience[0]
        report = next(b for b in sis.bullets if "incident reports" in b.text)
        vip = next(b for b in sis.bullets if "VIP" in b.text)
        self.assertGreater(score_bullet(report, j), score_bullet(vip, j))

    def test_bullets_keep_profile_order(self):
        plan = builder.plan_resume(PROFILE, job("Escalate incidents, write reports, work nights."), track="soc")
        entry, chosen = plan.experience[0]
        positions = [entry.bullets.index(b) for b in chosen]
        self.assertEqual(positions, sorted(positions))

    def test_unknown_track_is_rejected(self):
        with self.assertRaises(ValueError):
            builder.plan_resume(PROFILE, job("SOC"), track="astronaut")


class HonestyTests(unittest.TestCase):
    """The tool must never put text on the page that isn't in profile.yaml."""

    def test_output_contains_only_profile_text(self):
        posting = "Requirements: Kubernetes, Terraform, CISSP, 10 years of AWS, Splunk SPL guru."
        plan = builder.plan_resume(PROFILE, job(posting), track="soc")
        allowed = all_profile_text(PROFILE)
        on_page = {plan.headline, plan.summary}
        on_page |= {l["text"] for l in plan.skill_lines}
        on_page |= set(plan.certifications)
        for _, bullets in plan.experience + plan.projects:
            on_page |= {b.text for b in bullets}
        self.assertTrue(on_page <= allowed, on_page - allowed)

    def test_posting_keywords_are_not_injected(self):
        plan = builder.plan_resume(PROFILE, job("Requirements: Kubernetes and Terraform."), track="swe")
        with tempfile.TemporaryDirectory() as d:
            path = render_docx(plan, Path(d) / "r.docx")
            text = "\n".join(p.text for p in Document(path).paragraphs)
        self.assertNotIn("Kubernetes", text)
        self.assertNotIn("Terraform", text)


class ProfileValidationTests(unittest.TestCase):
    def write(self, d, text):
        p = Path(d) / "profile.yaml"
        p.write_text(textwrap.dedent(text))
        return p

    def test_unknown_tag_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            p = self.write(d, """
                contact: {name: Test}
                tracks: {soc: {headline: h, summary: s}}
                education: {degree: d, school: s, dates: x}
                experience:
                  - {title: T, dates: "2020", bullets: [{text: "Did a thing", tags: [made-up-tag]}]}
            """)
            with self.assertRaises(ProfileError):
                load_profile(p, known_tags=set(SKILLS))

    def test_bad_priority_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            p = self.write(d, """
                contact: {name: Test}
                tracks: {soc: {headline: h, summary: s}}
                education: {degree: d, school: s, dates: x}
                experience:
                  - {title: T, dates: "2020", bullets: [{text: "x", tags: [], priority: 9}]}
            """)
            with self.assertRaises(ProfileError):
                load_profile(p)


class CliTests(unittest.TestCase):
    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(list(args))
        return code, out.getvalue(), err.getvalue()

    def test_analyze_prints_score(self):
        code, out, _ = self.run_cli("analyze", str(EXAMPLES / "soc_analyst.txt"))
        self.assertEqual(code, 0)
        self.assertIn("Match:", out)
        self.assertIn("soc", out)

    def test_build_writes_docx(self):
        with tempfile.TemporaryDirectory() as d:
            code, out, _ = self.run_cli("build", str(EXAMPLES / "soc_analyst.txt"),
                                        "--company", "Acme Corp", "--out", d, "--no-pdf")
            self.assertEqual(code, 0)
            self.assertTrue((Path(d) / "Jonathan_Pineset_Resume_Acme_Corp.docx").exists())

    def test_missing_file_returns_2(self):
        code, _, err = self.run_cli("analyze", "nope.txt")
        self.assertEqual(code, 2)
        self.assertIn("not found", err)


if __name__ == "__main__":
    unittest.main()
