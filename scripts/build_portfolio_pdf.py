#!/usr/bin/env python3
"""
Genereert strakke, A4-geformatteerde PDF's (inclusief ingebedde afbeeldingen, tabellen en codeblokken)
rechtstreeks via Headless Chrome voor het Case 3 Portfolio.
"""

import base64
import html
import io
import re
import subprocess
import tempfile
from pathlib import Path
from PIL import Image as PILImage

REPO = Path("/home/emirozcan/Downloads/IT_Projects-20260825T101708Z-1-001/IT_Projects/SCHOOLBRAIN/Case 3 Infra")
INLEVER = Path("/home/emirozcan/Downloads/IT_Projects-20260825T101708Z-1-001/IT_Projects/SCHOOLBRAIN/INLEVEREN producten/04_CASE_3_Bergman_Clinics_Identity_Lifecycle")


def fmt_inline(text: str) -> str:
    # Bewaar <br> voor tabellen
    parts = text.split("<br>")
    out_parts = []
    for part in parts:
        esc = html.escape(part)
        esc = re.sub(r"`([^`]+)`", r"<code>\1</code>", esc)
        esc = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", esc)
        esc = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<em>\1</em>", esc)
        esc = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"<strong>\1</strong>", esc)
        out_parts.append(esc)
    return "<br>".join(out_parts)


def img_to_data_uri(img_path: Path) -> str:
    buf = io.BytesIO()
    with PILImage.open(img_path) as im:
        im.convert("RGB").save(buf, format="PNG")
    b64 = base64.b64encode(buf.getvalue()).decode()
    return f"data:image/png;base64,{b64}"


def md_to_html(md_path: Path) -> str:
    lines = md_path.read_text(encoding="utf-8").splitlines()
    blocks = []
    i = 0
    while i < len(lines):
        line = lines[i]
        s = line.strip()

        if not s:
            i += 1
            continue
        if s == "---":
            blocks.append("<hr>")
            i += 1
            continue

        # Codeblok
        if s.startswith("```"):
            code_lines = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code_lines.append(html.escape(lines[i]))
                i += 1
            i += 1
            blocks.append(f"<pre><code>{chr(10).join(code_lines)}</code></pre>")
            continue

        # Tabel
        if s.startswith("|") and i + 1 < len(lines) and re.match(r"^\s*\|[\s\-:|]+\|\s*$", lines[i + 1]):
            headers = [c.strip() for c in s.strip("|").split("|")]
            i += 2
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
                i += 1
            th_html = "".join(f"<th>{fmt_inline(h)}</th>" for h in headers)
            tr_html = []
            for r in rows:
                tds = "".join(f"<td>{fmt_inline(r[c] if c < len(r) else '')}</td>" for c in range(len(headers)))
                tr_html.append(f"<tr>{tds}</tr>")
            blocks.append(f"<table><thead><tr>{th_html}</tr></thead><tbody>{''.join(tr_html)}</tbody></table>")
            continue

        # Afbeelding
        img_m = re.match(r"^!\[(.*?)\]\((.*?)\)$", s)
        if img_m:
            cap, rel = img_m.group(1), img_m.group(2)
            p = (md_path.parent / rel).resolve()
            if p.exists():
                uri = img_to_data_uri(p)
                cap_html = f"<figcaption>Figuur: {html.escape(cap)}</figcaption>" if cap else ""
                blocks.append(f'<figure><img src="{uri}" alt="{html.escape(cap)}">{cap_html}</figure>')
            i += 1
            continue

        # Koppen
        if s.startswith("# "):
            blocks.append(f"<h1>{fmt_inline(s[2:].strip())}</h1>")
            i += 1
            continue
        if s.startswith("## "):
            blocks.append(f"<h2>{fmt_inline(s[3:].strip())}</h2>")
            i += 1
            continue
        if s.startswith("### "):
            blocks.append(f"<h3>{fmt_inline(s[4:].strip())}</h3>")
            i += 1
            continue

        # Quote
        if s.startswith(">"):
            q_lines = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                q_lines.append(fmt_inline(lines[i].strip().lstrip("> ").strip()))
                i += 1
            blocks.append(f"<blockquote>{'<br>'.join(q_lines)}</blockquote>")
            continue

        # Lijsten
        if re.match(r"^[-*]\s+", s):
            items = []
            while i < len(lines) and re.match(r"^\s*[-*]\s+", lines[i]):
                items.append(f"<li>{fmt_inline(re.sub(r'^\\s*[-*]\\s+', '', lines[i]))}</li>")
                i += 1
            blocks.append(f"<ul>{''.join(items)}</ul>")
            continue

        if re.match(r"^\d+\.\s+", s):
            items = []
            while i < len(lines) and re.match(r"^\s*\d+\.\s+", lines[i]):
                items.append(f"<li>{fmt_inline(re.sub(r'^\\s*\\d+\\.\\s+', '', lines[i]))}</li>")
                i += 1
            blocks.append(f"<ol>{''.join(items)}</ol>")
            continue

        # Paragraaf
        p_lines = []
        while i < len(lines) and lines[i].strip() and not re.match(r"^(#{1,3}\s|```|\||!\[|>|[-*]\s|\d+\.\s|---$)", lines[i].strip()):
            p_lines.append(fmt_inline(lines[i].strip()))
            i += 1
        blocks.append(f"<p>{'<br>'.join(p_lines)}</p>")

    css = """
    @page { size: A4; margin: 16mm 15mm 16mm 15mm; }
    * { box-sizing: border-box; }
    body {
      font-family: 'Inter', 'Segoe UI', Calibri, Ubuntu, sans-serif;
      font-size: 10pt;
      line-height: 1.48;
      color: #1e293b;
      margin: 0;
    }
    h1 {
      font-size: 17pt;
      color: #0f172a;
      border-bottom: 2.5px solid #1e3a8a;
      padding-bottom: 6px;
      margin: 0 0 12px 0;
    }
    h2 {
      font-size: 12.5pt;
      color: #1e3a8a;
      margin: 18px 0 8px 0;
      border-bottom: 1px solid #cbd5e1;
      padding-bottom: 3px;
      page-break-after: avoid;
    }
    h3 {
      font-size: 10.8pt;
      color: #1e40af;
      margin: 13px 0 5px 0;
      page-break-after: avoid;
    }
    p, li { margin: 4px 0; }
    ul, ol { margin: 6px 0 10px 20px; padding: 0; }
    hr { border: none; border-top: 1px solid #e2e8f0; margin: 14px 0; }
    code {
      font-family: 'DejaVu Sans Mono', 'JetBrains Mono', monospace;
      font-size: 8.8pt;
      background: #f1f5f9;
      color: #1e3a8a;
      padding: 1px 4px;
      border-radius: 3px;
    }
    pre {
      background: #0f172a;
      color: #f8fafc;
      padding: 10px 13px;
      border-radius: 7px;
      overflow-x: auto;
      white-space: pre-wrap;
      word-break: break-word;
      margin: 8px 0 12px 0;
      page-break-inside: avoid;
    }
    pre code {
      background: transparent;
      color: #f8fafc;
      padding: 0;
      font-size: 8.4pt;
    }
    blockquote {
      margin: 8px 0 12px 0;
      padding: 9px 13px;
      background: #eff6ff;
      border-left: 4px solid #2563eb;
      border-radius: 5px;
      color: #1e293b;
      page-break-inside: avoid;
    }
    table {
      width: 100%;
      border-collapse: collapse;
      margin: 10px 0 14px 0;
      font-size: 8.9pt;
      page-break-inside: auto;
    }
    tr { page-break-inside: avoid; }
    th {
      background: #0f172a !important;
      color: #ffffff !important;
      -webkit-print-color-adjust: exact;
      print-color-adjust: exact;
      text-align: left;
      padding: 7px 9px;
      border: 1px solid #0f172a;
    }
    td {
      padding: 6px 9px;
      border: 1px solid #cbd5e1;
      vertical-align: top;
      -webkit-print-color-adjust: exact;
      print-color-adjust: exact;
    }
    tbody tr:nth-child(even) td { background: #f8fafc; }
    figure {
      margin: 12px 0 16px 0;
      text-align: center;
      page-break-inside: avoid;
    }
    figure img {
      max-width: 100%;
      max-height: 185mm;
      border: 1px solid #cbd5e1;
      border-radius: 6px;
    }
    figcaption {
      font-size: 8.6pt;
      color: #475569;
      font-style: italic;
      margin-top: 4px;
    }
    """
    return f"<!doctype html><html lang='nl'><head><meta charset='utf-8'><style>{css}</style></head><body>{''.join(blocks)}</body></html>"


def render_pdf(md_path: Path, pdf_out: Path):
    html_str = md_to_html(md_path)
    with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8") as tf:
        tf.write(html_str)
        tmp_html = Path(tf.name)
    try:
        subprocess.run(
            [
                "google-chrome",
                "--headless=new",
                "--disable-gpu",
                "--no-pdf-header-footer",
                f"--print-to-pdf={pdf_out}",
                tmp_html.as_uri(),
            ],
            check=True,
            capture_output=True,
            timeout=60,
        )
        print(f"✔ PDF: {pdf_out.name} ({pdf_out.stat().st_size // 1024} KB)")
    finally:
        tmp_html.unlink(missing_ok=True)


def main():
    jobs = [
        (REPO / "AS-BUILT.md", INLEVER / "09_As_Built_Architectuur_en_RBAC_Waarheid_CS3.pdf"),
        (REPO / "docs/rapporten/RAPPORT_LU4_BEHEER_RESILIENCE_FINOPS.md", INLEVER / "10_Beheeranalyse_Monitoring_Resilience_en_FinOps_LU4.pdf"),
        (REPO / "docs/rapporten/RAPPORT_LU3_AUTOMATION_CICD.md", INLEVER / "11_Automatisering_CICD_Pipeline_en_K3s_CronJob_LU3.pdf"),
        (REPO / "docs/rapporten/RAPPORT_K3S_KEYCLOAK.md", INLEVER / "12_Troubleshooting_en_Debug_Log_K3s_Keycloak.pdf"),
    ]
    for src, dst in jobs:
        render_pdf(src, dst)


if __name__ == "__main__":
    main()
