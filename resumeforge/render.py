"""Render a selected resume to a one-page .docx (navy, ATS-friendly)."""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Tuple

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

NAVY = RGBColor(0x1B, 0x36, 0x5D)
GRAY = RGBColor(0x55, 0x5F, 0x6B)
FONT = "Calibri"
MARGIN_IN = 0.6
CONTENT_WIDTH_IN = 8.5 - 2 * MARGIN_IN


@dataclass
class ResumePlan:
    """Everything that goes on the page, already chosen."""

    contact: dict
    headline: str
    summary: str
    section_order: List[str]
    skill_lines: List[dict]
    certifications: List[str]
    experience: List[Tuple[object, list]]   # (Entry, [Bullet])
    projects: List[Tuple[object, list]]
    education: dict
    coursework: List[str]


class _Writer:
    def __init__(self, base_size: float):
        self.doc = Document()
        sec = self.doc.sections[0]
        sec.page_width, sec.page_height = Inches(8.5), Inches(11)
        sec.left_margin = sec.right_margin = Inches(MARGIN_IN)
        sec.top_margin = sec.bottom_margin = Inches(0.5)
        normal = self.doc.styles["Normal"]
        normal.font.name = FONT
        normal.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
        normal.font.size = Pt(base_size)
        pf = normal.paragraph_format
        pf.space_after = pf.space_before = Pt(0)
        pf.line_spacing = 1.0

    def run(self, p, text, bold=False, italic=False, size=None, color=None):
        r = p.add_run(text)
        r.bold, r.italic = bold, italic
        if size:
            r.font.size = Pt(size)
        if color is not None:
            r.font.color.rgb = color
        return r

    def para(self, align=None, before=0.0, after=0.0):
        p = self.doc.add_paragraph()
        if align:
            p.alignment = align
        p.paragraph_format.space_before = Pt(before)
        p.paragraph_format.space_after = Pt(after)
        return p

    def heading(self, text):
        p = self.para(before=7, after=2.5)
        p.paragraph_format.keep_with_next = True
        r = self.run(p, text.upper(), bold=True, size=10.5, color=NAVY)
        sp = OxmlElement("w:spacing")
        sp.set(qn("w:val"), "20")
        r._r.get_or_add_rPr().append(sp)
        pPr = p._p.get_or_add_pPr()
        bdr = OxmlElement("w:pBdr")
        bottom = OxmlElement("w:bottom")
        for k, v in (("w:val", "single"), ("w:sz", "8"), ("w:space", "1"), ("w:color", "1B365D")):
            bottom.set(qn(k), v)
        bdr.append(bottom)
        pPr.append(bdr)

    def role(self, title, org, dates):
        p = self.para(before=4, after=1)
        p.paragraph_format.keep_with_next = True
        p.paragraph_format.tab_stops.add_tab_stop(Inches(CONTENT_WIDTH_IN), WD_TAB_ALIGNMENT.RIGHT)
        self.run(p, title, bold=True, size=10.5)
        if org:
            self.run(p, "  |  ", color=GRAY)
            self.run(p, org, italic=True, color=NAVY)
        self.run(p, "\t" + dates, size=9.5, color=GRAY)

    def bullet(self, text):
        p = self.doc.add_paragraph(style="List Bullet")
        p.paragraph_format.left_indent = Inches(0.22)
        p.paragraph_format.first_line_indent = Inches(-0.15)
        p.paragraph_format.space_after = Pt(1)
        self.run(p, text)

    def labeled(self, label, text):
        p = self.para(after=1.5)
        self.run(p, label + ": ", bold=True)
        self.run(p, text)


def render_docx(plan: ResumePlan, path: Path, base_size: float = 9.8) -> Path:
    w = _Writer(base_size)
    c = plan.contact

    p = w.para(WD_ALIGN_PARAGRAPH.CENTER)
    w.run(p, c["name"].upper(), bold=True, size=21, color=NAVY)
    p = w.para(WD_ALIGN_PARAGRAPH.CENTER, before=1)
    w.run(p, plan.headline, size=10.5, color=GRAY)
    p = w.para(WD_ALIGN_PARAGRAPH.CENTER, before=3)
    parts = [c.get(k) for k in ("location", "phone", "email", "linkedin", "github") if c.get(k)]
    w.run(p, "  •  ".join(parts), size=9.5)

    w.heading("Professional Summary")
    w.run(w.para(after=1), plan.summary)

    for section in plan.section_order:
        if section == "skills":
            w.heading("Certifications & Skills")
            if plan.certifications:
                w.labeled("Certifications", "  •  ".join(plan.certifications))
            for line in plan.skill_lines:
                w.labeled(line["label"], line["text"])
        elif section == "experience":
            w.heading("Professional Experience")
            for entry, bullets in plan.experience:
                w.role(entry.title, entry.org, entry.dates)
                for b in bullets:
                    w.bullet(b.text)
        elif section == "projects" and plan.projects:
            w.heading("Technical Projects")
            for entry, bullets in plan.projects:
                w.role(entry.title, entry.org, entry.dates)
                for b in bullets:
                    w.bullet(b.text)
        elif section == "education":
            e = plan.education
            w.heading("Education")
            w.role(e["degree"], e["school"], e["dates"])
            p = w.para(after=1)
            w.run(p, e.get("details", ""), size=9.5)
            if plan.coursework:
                p = w.para()
                w.run(p, "Relevant coursework: ", bold=True, size=9.5)
                w.run(p, ", ".join(plan.coursework), size=9.5)

    w.doc.core_properties.author = c["name"]
    w.doc.core_properties.title = f"{c['name']} Resume"
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    w.doc.save(path)
    return path


def find_office() -> Optional[str]:
    for name in ("soffice", "libreoffice"):
        found = shutil.which(name)
        if found:
            return found
    mac = Path("/Applications/LibreOffice.app/Contents/MacOS/soffice")
    return str(mac) if mac.exists() else None


def to_pdf(docx_path: Path) -> Optional[Path]:
    """Convert with LibreOffice if installed; return None if it isn't."""
    office = find_office()
    if not office:
        return None
    docx_path = Path(docx_path)
    subprocess.run(
        [office, "--headless", "--convert-to", "pdf", "--outdir", str(docx_path.parent), str(docx_path)],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120,
    )
    pdf = docx_path.with_suffix(".pdf")
    return pdf if pdf.exists() else None


def pdf_page_count(pdf_path: Path) -> Optional[int]:
    try:
        from pypdf import PdfReader
    except ImportError:
        return None
    return len(PdfReader(str(pdf_path)).pages)
