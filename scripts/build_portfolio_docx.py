#!/usr/bin/env python3
"""
Converteert Case 3 Markdown-rapporten (inclusief tabellen, codeblokken en afbeeldingen)
naar professioneel opgemaakte Word (.docx) documenten voor het portfolio.
"""

import io
import re
from pathlib import Path
from PIL import Image as PILImage
import docx
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Inches, Pt, RGBColor

REPO = Path("/home/emirozcan/Downloads/IT_Projects-20260825T101708Z-1-001/IT_Projects/SCHOOLBRAIN/Case 3 Infra")
INLEVER = Path("/home/emirozcan/Downloads/IT_Projects-20260825T101708Z-1-001/IT_Projects/SCHOOLBRAIN/INLEVEREN producten/04_CASE_3_Bergman_Clinics_Identity_Lifecycle")
BRON_DOCX = INLEVER / "Bronbestanden_DOCX"
CASE3_DOCS = Path("/home/emirozcan/Downloads/IT_Projects-20260825T101708Z-1-001/IT_Projects/SCHOOLBRAIN/Case 3 Documenten")


def set_cell_bg(cell, hex_color):
    shading = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{hex_color}"/>')
    cell._tc.get_or_add_tcPr().append(shading)


def set_cell_margins(cell, top=90, bottom=90, left=130, right=130):
    tcPr = cell._tc.get_or_add_tcPr()
    tcMar = OxmlElement("w:tcMar")
    for m, val in (("top", top), ("bottom", bottom), ("left", left), ("right", right)):
        node = OxmlElement(f"w:{m}")
        node.set(qn("w:w"), str(val))
        node.set(qn("w:type"), "dxa")
        tcMar.append(node)
    tcPr.append(tcMar)


def add_inline_formatted(p, text, base_size=10.5, force_color=None):
    text = text.replace("<br>", "\n")
    tokens = re.split(r"(\*\*.*?\*\*|`[^`]+`|\*[^*]+\*)", text)
    for tok in tokens:
        if not tok:
            continue
        if tok.startswith("**") and tok.endswith("**"):
            r = p.add_run(tok[2:-2])
            r.bold = True
            r.font.size = Pt(base_size)
        elif tok.startswith("`") and tok.endswith("`"):
            r = p.add_run(tok[1:-1])
            r.font.name = "DejaVu Sans Mono"
            r.font.size = Pt(base_size - 1)
            r.font.color.rgb = force_color or RGBColor(0x1E, 0x3A, 0x8A)
        elif tok.startswith("*") and tok.endswith("*") and len(tok) > 2:
            r = p.add_run(tok[1:-1])
            r.italic = True
            r.font.size = Pt(base_size)
        else:
            r = p.add_run(tok)
            r.font.size = Pt(base_size)
        if force_color:
            r.font.color.rgb = force_color


def md_to_docx(md_path: Path, out_paths: list[Path]):
    doc = docx.Document()
    for s in doc.sections:
        s.top_margin = Inches(0.8)
        s.bottom_margin = Inches(0.8)
        s.left_margin = Inches(0.8)
        s.right_margin = Inches(0.8)

    normal = doc.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(10.5)
    normal.font.color.rgb = RGBColor(0x1E, 0x29, 0x3B)

    lines = md_path.read_text(encoding="utf-8").splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        if not stripped or stripped == "---":
            i += 1
            continue

        # Code block
        if stripped.startswith("```"):
            code_lines = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code_lines.append(lines[i])
                i += 1
            i += 1
            tbl = doc.add_table(rows=1, cols=1)
            tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
            cell = tbl.cell(0, 0)
            set_cell_bg(cell, "F1F5F9")
            set_cell_margins(cell, 110, 110, 150, 150)
            cp = cell.paragraphs[0]
            cp.paragraph_format.space_after = Pt(0)
            r = cp.add_run("\n".join(code_lines))
            r.font.name = "DejaVu Sans Mono"
            r.font.size = Pt(8.8)
            r.font.color.rgb = RGBColor(0x0F, 0x17, 0x2A)
            sp = doc.add_paragraph()
            sp.paragraph_format.space_after = Pt(4)
            continue

        # Table
        if stripped.startswith("|") and i + 1 < len(lines) and re.match(r"^\s*\|[\s\-:|]+\|\s*$", lines[i + 1]):
            headers = [c.strip() for c in stripped.strip("|").split("|")]
            i += 2
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
                i += 1
            tbl = doc.add_table(rows=1 + len(rows), cols=len(headers))
            tbl.style = "Table Grid"
            tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
            for c_idx, h in enumerate(headers):
                cell = tbl.cell(0, c_idx)
                set_cell_bg(cell, "0F172A")
                set_cell_margins(cell, 90, 90, 110, 110)
                hp = cell.paragraphs[0]
                hp.paragraph_format.space_after = Pt(0)
                add_inline_formatted(hp, f"**{h}**", base_size=9.5, force_color=RGBColor(0xFF, 0xFF, 0xFF))
            for r_idx, row in enumerate(rows):
                bg = "F8FAFC" if r_idx % 2 == 1 else "FFFFFF"
                for c_idx in range(len(headers)):
                    val = row[c_idx] if c_idx < len(row) else ""
                    cell = tbl.cell(r_idx + 1, c_idx)
                    set_cell_bg(cell, bg)
                    set_cell_margins(cell, 80, 80, 110, 110)
                    cp = cell.paragraphs[0]
                    cp.paragraph_format.space_after = Pt(0)
                    add_inline_formatted(cp, val, base_size=9.3)
            sp = doc.add_paragraph()
            sp.paragraph_format.space_after = Pt(4)
            continue

        # Image
        img_m = re.match(r"^!\[(.*?)\]\((.*?)\)$", stripped)
        if img_m:
            caption, rel = img_m.group(1), img_m.group(2)
            img_path = (md_path.parent / rel).resolve()
            if img_path.exists():
                ip = doc.add_paragraph()
                ip.alignment = WD_ALIGN_PARAGRAPH.CENTER
                buf = io.BytesIO()
                with PILImage.open(img_path) as im:
                    im.convert("RGB").save(buf, format="PNG")
                buf.seek(0)
                ip.add_run().add_picture(buf, width=Inches(6.6))
                if caption:
                    cap = doc.add_paragraph()
                    cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    cap.paragraph_format.space_after = Pt(8)
                    cr = cap.add_run(f"Figuur: {caption}")
                    cr.italic = True
                    cr.font.size = Pt(9)
                    cr.font.color.rgb = RGBColor(0x47, 0x55, 0x69)
            i += 1
            continue

        # Headings
        if stripped.startswith("# "):
            h = doc.add_heading(stripped[2:].strip(), level=1)
            for r in h.runs:
                r.font.color.rgb = RGBColor(0x0F, 0x17, 0x2A)
            i += 1
            continue
        if stripped.startswith("## "):
            h = doc.add_heading(stripped[3:].strip(), level=2)
            for r in h.runs:
                r.font.color.rgb = RGBColor(0x1E, 0x3A, 0x8A)
            i += 1
            continue
        if stripped.startswith("### "):
            h = doc.add_heading(stripped[4:].strip(), level=3)
            for r in h.runs:
                r.font.color.rgb = RGBColor(0x1E, 0x40, 0xAF)
            i += 1
            continue

        # Blockquote
        if stripped.startswith(">"):
            tbl = doc.add_table(rows=1, cols=1)
            cell = tbl.cell(0, 0)
            set_cell_bg(cell, "EFF6FF")
            set_cell_margins(cell, 90, 90, 140, 140)
            qp = cell.paragraphs[0]
            qp.paragraph_format.space_after = Pt(0)
            add_inline_formatted(qp, stripped.lstrip("> ").strip(), base_size=10)
            doc.add_paragraph().paragraph_format.space_after = Pt(3)
            i += 1
            continue

        # Bullets / numbered
        if re.match(r"^[-*]\s+", stripped):
            bp = doc.add_paragraph(style="List Bullet")
            bp.paragraph_format.space_after = Pt(3)
            add_inline_formatted(bp, re.sub(r"^[-*]\s+", "", stripped))
            i += 1
            continue
        num_m = re.match(r"^\d+\.\s+(.*)$", stripped)
        if num_m:
            np = doc.add_paragraph(style="List Number")
            np.paragraph_format.space_after = Pt(3)
            add_inline_formatted(np, num_m.group(1))
            i += 1
            continue

        # Regular paragraph
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(5)
        add_inline_formatted(p, stripped)
        i += 1

    for out in out_paths:
        out.parent.mkdir(parents=True, exist_ok=True)
        doc.save(str(out))
        print(f"✔ DOCX: {out}")


def patch_doc08():
    for path in (
        BRON_DOCX / "08_Realisatie_Week13_K3s_Keycloak_Observability_en_IAM.docx",
        CASE3_DOCS / "08_Realisatie_Week13_K3s_Keycloak_Observability_en_IAM.docx",
    ):
        if not path.exists():
            continue
        d = docx.Document(str(path))
        already = any("Transparantie (naamgeving" in p.text for p in d.paragraphs)
        if not already:
            for p in d.paragraphs:
                if "groep ino-alle-medewerkers aangemaakt" in p.text:
                    note = p.insert_paragraph_before(
                        "Transparantie (naamgeving): onderstaande terminaluitvoer is vastgelegd tijdens de initiële "
                        "Week-13 testrun vóór de harmonisatie naar bergman-* groepen en is bewust ongewijzigd gelaten. "
                        "De opgeschoonde as-built waarheid en live her-run staan in document 09 en 11."
                    )
                    for r in note.runs:
                        r.italic = True
                        r.font.size = Pt(9.5)
                    break
        d.save(str(path))
    # Kopieer ook direct naar hoofdmap van INLEVEREN producten als .docx
    (INLEVER / "08_Realisatie_Week13_K3s_Keycloak_Observability_en_IAM.docx").write_bytes(
        (BRON_DOCX / "08_Realisatie_Week13_K3s_Keycloak_Observability_en_IAM.docx").read_bytes()
    )


def main():
    # Kopieer alle bestaande 01..08 .docx uit Bronbestanden_DOCX ook direct naar de hoofdmap INLEVEREN
    for existing in sorted(BRON_DOCX.glob("0*.docx")):
        target = INLEVER / existing.name
        target.write_bytes(existing.read_bytes())
        print(f"✔ Gekopieerd naar hoofdmap INLEVEREN: {target.name}")

    patch_doc08()

    jobs = [
        (
            REPO / "AS-BUILT.md",
            "09_As_Built_Architectuur_en_RBAC_Waarheid_CS3.docx",
        ),
        (
            REPO / "docs/rapporten/RAPPORT_LU4_BEHEER_RESILIENCE_FINOPS.md",
            "10_Beheeranalyse_Monitoring_Resilience_en_FinOps_LU4.docx",
        ),
        (
            REPO / "docs/rapporten/RAPPORT_LU3_AUTOMATION_CICD.md",
            "11_Automatisering_CICD_Pipeline_en_K3s_CronJob_LU3.docx",
        ),
        (
            REPO / "docs/rapporten/RAPPORT_K3S_KEYCLOAK.md",
            "12_Troubleshooting_en_Debug_Log_K3s_Keycloak.docx",
        ),
    ]
    for src, fname in jobs:
        md_to_docx(
            src,
            [
                INLEVER / fname,
                BRON_DOCX / fname,
                CASE3_DOCS / fname,
            ],
        )


if __name__ == "__main__":
    main()
