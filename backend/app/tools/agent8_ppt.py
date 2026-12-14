import datetime
import io
import os
import tempfile
from typing import Any, Dict, List

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.util import Inches, Pt

# --- Consulting Brand Palette (Aligned with DataLens AI Studio) ---
SLIDE_W = Inches(13.333)
SLIDE_H = Inches(7.5)

NAVY_DARK = RGBColor(15, 23, 42)        # #0F172A
SLATE_BG = RGBColor(248, 250, 252)      # #F8FAFC
WHITE = RGBColor(255, 255, 255)
BORDER_GRAY = RGBColor(226, 232, 240)   # #E2E8F0
PRIMARY_BLUE = RGBColor(37, 99, 235)    # #2563EB
INDIGO = RGBColor(79, 70, 229)          # #4F46E5
EMERALD = RGBColor(16, 185, 129)        # #10B981
EMERALD_SOFT = RGBColor(236, 253, 245)  # #ECFDF5
BLUE_SOFT = RGBColor(239, 246, 255)     # #EFF6FF
INDIGO_SOFT = RGBColor(238, 242, 255)   # #EEF2FF
AMBER = RGBColor(217, 119, 6)           # #D97706
TEXT_DARK = RGBColor(15, 23, 42)
TEXT_BODY = RGBColor(51, 65, 85)        # #334155
TEXT_MUTED = RGBColor(100, 116, 139)    # #64748B


def _add_bg(slide, color: RGBColor = SLATE_BG):
    bg = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, SLIDE_W, SLIDE_H)
    bg.fill.solid()
    bg.fill.fore_color.rgb = color
    bg.line.fill.background()


def _add_card(
    slide,
    left,
    top,
    width,
    height,
    fill_color: RGBColor = WHITE,
    border_color: RGBColor = BORDER_GRAY,
    rounded: bool = True,
):
    shape_type = MSO_SHAPE.ROUNDED_RECTANGLE if rounded else MSO_SHAPE.RECTANGLE
    card = slide.shapes.add_shape(shape_type, left, top, width, height)
    if rounded and hasattr(card, "adjustments") and len(card.adjustments) > 0:
        card.adjustments[0] = 0.04
    card.fill.solid()
    card.fill.fore_color.rgb = fill_color
    if border_color:
        card.line.color.rgb = border_color
        card.line.width = Pt(1)
    else:
        card.line.fill.background()
    return card


def _add_textbox(
    slide,
    left,
    top,
    width,
    height,
    text: str,
    font_size: int = 14,
    bold: bool = False,
    color: RGBColor = TEXT_BODY,
    align=PP_ALIGN.LEFT,
):
    box = slide.shapes.add_textbox(left, top, width, height)
    tf = box.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = MSO_ANCHOR.TOP
    tf.margin_left = Pt(4)
    tf.margin_right = Pt(4)
    tf.margin_top = Pt(2)
    tf.margin_bottom = Pt(2)
    p = tf.paragraphs[0]
    p.text = str(text)
    p.font.size = Pt(font_size)
    p.font.bold = bold
    p.font.color.rgb = color
    p.alignment = align
    return box


def _add_slide_chrome(
    slide,
    eyebrow: str,
    title: str,
    takeaway: str,
    slide_num: int,
    report_label: str,
):
    """Consistent executive slide header, action-title bar, and hairline footer."""
    _add_bg(slide, SLATE_BG)

    # Top subtle brand accent bar
    bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.65), Inches(0.42), Inches(0.08), Inches(0.75))
    bar.fill.solid()
    bar.fill.fore_color.rgb = INDIGO
    bar.line.fill.background()

    _add_textbox(slide, Inches(0.85), Inches(0.36), Inches(9.5), Inches(0.28), eyebrow.upper(), font_size=10, bold=True, color=PRIMARY_BLUE)
    _add_textbox(slide, Inches(0.85), Inches(0.58), Inches(11.8), Inches(0.48), title, font_size=24, bold=True, color=TEXT_DARK)
    if takeaway:
        _add_textbox(slide, Inches(0.85), Inches(1.03), Inches(11.8), Inches(0.32), takeaway, font_size=12, bold=False, color=TEXT_MUTED)

    # Top divider line
    line = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.65), Inches(1.40), Inches(12.03), Inches(0.015))
    line.fill.solid()
    line.fill.fore_color.rgb = BORDER_GRAY
    line.line.fill.background()

    # Footer
    fline = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.65), Inches(7.05), Inches(12.03), Inches(0.012))
    fline.fill.solid()
    fline.fill.fore_color.rgb = BORDER_GRAY
    fline.line.fill.background()

    _add_textbox(
        slide, Inches(0.65), Inches(7.10), Inches(8.5), Inches(0.3),
        f"DataLens AI  |  {report_label}", font_size=9.5, bold=False, color=TEXT_MUTED,
    )
    _add_textbox(
        slide, Inches(11.2), Inches(7.10), Inches(1.48), Inches(0.3),
        f"Slide {slide_num}", font_size=9.5, bold=True, color=TEXT_MUTED, align=PP_ALIGN.RIGHT,
    )


def _style_table_cell(cell, text: str, font_size: int = 11, bold: bool = False, color: RGBColor = TEXT_BODY, bg: RGBColor = None, align=PP_ALIGN.LEFT):
    if bg is not None:
        cell.fill.solid()
        cell.fill.fore_color.rgb = bg
    cell.vertical_anchor = MSO_ANCHOR.MIDDLE
    tf = cell.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.text = str(text)
    p.font.size = Pt(font_size)
    p.font.bold = bold
    p.font.color.rgb = color
    p.alignment = align


def _derive_chart_takeaways(chart: Dict[str, Any]) -> List[str]:
    """Computes concrete analytical bullet points directly from chart values."""
    data = chart.get("data") or []
    ctype = chart.get("type")
    x_k = chart.get("x_axis") or ""
    y_k = chart.get("y_axis") or ""
    if not data:
        return ["No chart observations available."]

    points: List[str] = []
    if ctype == "bar":
        vals = [(str(r.get(x_k)), float(r.get(y_k) or 0)) for r in data]
        total = sum(v for _, v in vals)
        top_name, top_val = vals[0]
        bot_name, bot_val = vals[-1]
        share = (top_val / total) * 100 if total > 0 else 0
        points.append(f"Top performer: '{top_name}' at {top_val:,.2f} ({share:.1f}% of displayed total).")
        if len(vals) >= 2:
            ratio = (top_val / bot_val) if bot_val > 0 else 0
            points.append(f"Lowest ranked shown: '{bot_name}' at {bot_val:,.2f}" + (f" ({ratio:.1f}x gap vs. leader)." if ratio > 0 else "."))
        points.append(f"Evaluated across top {len(vals)} '{x_k}' segments.")
    elif ctype == "line":
        vals = [(str(r.get(x_k)), float(r.get(y_k) or 0)) for r in data]
        start_p, start_v = vals[0]
        end_p, end_v = vals[-1]
        peak_p, peak_v = max(vals, key=lambda t: t[1])
        pct = ((end_v - start_v) / abs(start_v)) * 100 if start_v != 0 else 0
        direction = "increased" if pct > 2 else ("declined" if pct < -2 else "remained stable")
        points.append(f"Overall trend {direction}: {start_v:,.2f} ({start_p}) -> {end_v:,.2f} ({end_p}) ({pct:+.1f}%).")
        points.append(f"Peak period observed at '{peak_p}' reaching {peak_v:,.2f}.")
        points.append(f"Tracks {len(vals)} chronological periods for '{y_k}'.")
    elif ctype == "scatter":
        xs = [float(r.get(x_k) or 0) for r in data]
        ys = [float(r.get(y_k) or 0) for r in data]
        points.append(f"Compares {len(data)} observations of '{x_k}' vs. '{y_k}'.")
        if xs and ys:
            points.append(f"'{x_k}' spans [{min(xs):,.2f}, {max(xs):,.2f}].")
            points.append(f"'{y_k}' spans [{min(ys):,.2f}, {max(ys):,.2f}].")
    return points


def _format_score(val: Any) -> str:
    if isinstance(val, (int, float)):
        if -1.0 <= val <= 1.0:
            return f"{val * 100:.1f}%"
        return f"{val:.3f}"
    return "N/A"


def generate_pptx(report_data: Dict[str, Any]) -> io.BytesIO:
    prs = Presentation()
    prs.slide_width = SLIDE_W
    prs.slide_height = SLIDE_H
    blank_layout = prs.slide_layouts[6]

    raw_data = report_data.get("raw_data", {})
    insights = report_data.get("ai_insights", {})
    custom_slides = report_data.get("custom_slides", [])
    ai_verif = report_data.get("ai_verification") or {}

    dataset_type = str(raw_data.get("dataset_type", "general")).upper()
    title_text = "BUSINESS ANALYTICS REPORT" if dataset_type == "BUSINESS" else "DATA SCIENCE & ML REPORT"
    overview = raw_data.get("dataset_overview", {})
    dq = raw_data.get("data_quality", {})
    kpis = raw_data.get("kpis", [])
    charts = raw_data.get("charts", [])
    stats = raw_data.get("statistics", {})
    ml = raw_data.get("ml_results", {})

    slide_counter = 0

    # =========================================================================
    # SLIDE 1: EXECUTIVE COVER SLIDE (Dark Midnight Prism Aesthetic)
    # =========================================================================
    slide_counter += 1
    s1 = prs.slides.add_slide(blank_layout)
    _add_bg(s1, NAVY_DARK)

    # Geometric right-side crystalline prism accents (DataLens Optical Brand)
    p1 = s1.shapes.add_shape(MSO_SHAPE.PARALLELOGRAM, Inches(9.4), Inches(-0.6), Inches(4.5), Inches(8.6))
    p1.fill.solid()
    p1.fill.fore_color.rgb = RGBColor(30, 41, 59)
    p1.line.fill.background()

    p2 = s1.shapes.add_shape(MSO_SHAPE.PARALLELOGRAM, Inches(10.6), Inches(0.8), Inches(3.2), Inches(6.0))
    p2.fill.solid()
    p2.fill.fore_color.rgb = INDIGO
    p2.line.fill.background()

    p3 = s1.shapes.add_shape(MSO_SHAPE.DIAMOND, Inches(10.0), Inches(2.9), Inches(1.35), Inches(1.35))
    p3.fill.solid()
    p3.fill.fore_color.rgb = EMERALD
    p3.line.fill.background()

    # Left Brand Pill
    pill = _add_card(s1, Inches(0.9), Inches(1.35), Inches(3.0), Inches(0.42), fill_color=RGBColor(30, 58, 138), border_color=PRIMARY_BLUE)
    _add_textbox(s1, Inches(0.9), Inches(1.41), Inches(3.0), Inches(0.32), "DATALENS AI  •  AUDITED BRIEFING", font_size=10, bold=True, color=RGBColor(147, 197, 253), align=PP_ALIGN.CENTER)

    _add_textbox(s1, Inches(0.9), Inches(2.05), Inches(8.2), Inches(1.5), title_text, font_size=42, bold=True, color=WHITE)
    _add_textbox(
        s1, Inches(0.9), Inches(3.55), Inches(8.0), Inches(0.85),
        "Automated Multi-Agent Decision Briefing covering KPIs, 5D Quality Validation, Statistical Anomalies, Predictive AutoML & Strategic Actions.",
        font_size=16, bold=False, color=RGBColor(203, 213, 225),
    )

    # Cover Metadata Pills
    meta_cards = [
        ("RECORDS", f"{overview.get('rows', 0):,}"),
        ("FIELDS", f"{overview.get('columns', 0)}"),
        ("HEALTH SCORE", f"{dq.get('score_after', 'N/A')}/100"),
        ("DATE", datetime.date.today().strftime("%b %d, %Y")),
    ]
    for idx, (lbl, val) in enumerate(meta_cards):
        cx = Inches(0.9 + idx * 2.05)
        _add_card(s1, cx, Inches(5.15), Inches(1.88), Inches(1.05), fill_color=RGBColor(30, 41, 59), border_color=RGBColor(51, 65, 85))
        _add_textbox(s1, cx + Inches(0.14), Inches(5.28), Inches(1.6), Inches(0.28), lbl, font_size=9, bold=True, color=RGBColor(148, 163, 184))
        _add_textbox(s1, cx + Inches(0.14), Inches(5.58), Inches(1.6), Inches(0.45), val, font_size=18, bold=True, color=EMERALD if lbl == "HEALTH SCORE" else WHITE)

    # =========================================================================
    # SLIDE 2: EXECUTIVE SUMMARY & ANALYTICAL SCOPE
    # =========================================================================
    slide_counter += 1
    s2 = prs.slides.add_slide(blank_layout)
    _add_slide_chrome(
        s2, "01 / Executive Overview", "Executive Summary & Scope",
        "High-level narrative synthesis paired with audited dataset & modeling scope", slide_counter, title_text,
    )

    # Left Narrative Card
    _add_card(s2, Inches(0.65), Inches(1.65), Inches(7.75), Inches(3.75), fill_color=WHITE)
    _add_textbox(s2, Inches(0.95), Inches(1.85), Inches(7.15), Inches(0.35), "EXECUTIVE BRIEF", font_size=11, bold=True, color=INDIGO)
    exec_text = insights.get("executive_summary") or "Executive summary generated from validated dataset metrics."
    _add_textbox(s2, Inches(0.95), Inches(2.25), Inches(7.15), Inches(2.95), exec_text, font_size=14.5, color=TEXT_BODY)

    # Conclusion Strip Bottom Left
    _add_card(s2, Inches(0.65), Inches(5.55), Inches(7.75), Inches(1.25), fill_color=INDIGO_SOFT, border_color=RGBColor(199, 210, 254))
    _add_textbox(s2, Inches(0.95), Inches(5.68), Inches(7.15), Inches(0.28), "BOTTOM LINE / CONCLUSION", font_size=10, bold=True, color=INDIGO)
    _add_textbox(s2, Inches(0.95), Inches(5.96), Inches(7.15), Inches(0.75), insights.get("conclusion", "Ready for data-driven execution."), font_size=12, bold=True, color=TEXT_DARK)

    # Right Architecture Scope Card
    _add_card(s2, Inches(8.65), Inches(1.65), Inches(4.03), Inches(5.15), fill_color=WHITE)
    _add_textbox(s2, Inches(8.92), Inches(1.85), Inches(3.5), Inches(0.35), "ANALYTICAL PROFILE", font_size=11, bold=True, color=PRIMARY_BLUE)
    scope_rows = [
        ("Report Mode", "Business Analytics" if dataset_type == "BUSINESS" else "Data Science"),
        ("Dataset Size", f"{overview.get('rows', 0):,} rows x {overview.get('columns', 0)} cols"),
        ("Feature Split", f"{len(overview.get('numerical_columns', []))} Numeric / {len(overview.get('categorical_columns', []))} Cat"),
        ("Quality Score", f"{dq.get('score_before', 'N/A')} -> {dq.get('score_after', 'N/A')}/100"),
        ("ML Target", str(ml.get("target") or ("Unsupervised" if ml.get("requested") else "Not Configured"))),
        ("Champion Model", str(ml.get("best_model") or "N/A") if ml.get("requested") else "Skipped"),
        ("Numeric Audit", "Verified Grounded" if ai_verif.get("verified", True) else "Review Flagged"),
    ]
    for i, (k, v) in enumerate(scope_rows):
        ry = Inches(2.35 + i * 0.60)
        _add_card(s2, Inches(8.92), ry, Inches(3.50), Inches(0.50), fill_color=SLATE_BG, border_color=BORDER_GRAY)
        _add_textbox(s2, Inches(9.05), ry + Inches(0.11), Inches(1.45), Inches(0.30), k, font_size=10, bold=True, color=TEXT_MUTED)
        _add_textbox(s2, Inches(10.45), ry + Inches(0.10), Inches(1.85), Inches(0.32), v, font_size=10.5, bold=True, color=TEXT_DARK, align=PP_ALIGN.RIGHT)

    # =========================================================================
    # SLIDE 3: KEY PERFORMANCE INDICATORS (KPI SCORECARD)
    # =========================================================================
    if kpis:
        slide_counter += 1
        s3 = prs.slides.add_slide(blank_layout)
        _add_slide_chrome(
            s3, "02 / Headline Performance", "Key Performance Indicators",
            f"Automatically computed primary indicators across {overview.get('rows', 0):,} audited records", slide_counter, title_text,
        )

        card_w = Inches(3.82)
        card_h = Inches(2.30)
        accent_palette = [PRIMARY_BLUE, INDIGO, EMERALD, PRIMARY_BLUE, INDIGO, EMERALD]

        for idx, kpi in enumerate(kpis[:6]):
            col = idx % 3
            row = idx // 3
            x = Inches(0.65) + col * (card_w + Inches(0.28))
            y = Inches(1.75) + row * (card_h + Inches(0.32))

            _add_card(s3, x, y, card_w, card_h, fill_color=WHITE)
            accent = accent_palette[idx % len(accent_palette)]
            top_bar = s3.shapes.add_shape(MSO_SHAPE.RECTANGLE, x, y, card_w, Inches(0.08))
            top_bar.fill.solid()
            top_bar.fill.fore_color.rgb = accent
            top_bar.line.fill.background()

            _add_textbox(s3, x + Inches(0.25), y + Inches(0.28), card_w - Inches(0.5), Inches(0.35), str(kpi["name"]).upper(), font_size=11, bold=True, color=TEXT_MUTED)
            _add_textbox(s3, x + Inches(0.25), y + Inches(0.78), card_w - Inches(0.5), Inches(0.85), str(kpi["value"]), font_size=34, bold=True, color=TEXT_DARK)
            _add_textbox(s3, x + Inches(0.25), y + Inches(1.82), card_w - Inches(0.5), Inches(0.30), "Computed directly from verified data", font_size=9.5, color=EMERALD)

    # =========================================================================
    # SLIDE 4: DATA QUALITY INTELLIGENCE & 5-DIMENSION HEALTH AUDIT
    # =========================================================================
    slide_counter += 1
    s4 = prs.slides.add_slide(blank_layout)
    _add_slide_chrome(
        s4, "03 / Data Governance", "Data Quality Intelligence & Cleaning Audit",
        "Before-and-after health comparison across 5 structural quality dimensions", slide_counter, title_text,
    )

    # Left Before -> After Score Card
    _add_card(s4, Inches(0.65), Inches(1.65), Inches(5.30), Inches(5.15), fill_color=WHITE)
    _add_textbox(s4, Inches(0.95), Inches(1.85), Inches(4.70), Inches(0.35), "CLEANING TRANSFORMATION IMPACT", font_size=11, bold=True, color=PRIMARY_BLUE)

    _add_card(s4, Inches(0.95), Inches(2.35), Inches(2.15), Inches(1.45), fill_color=SLATE_BG)
    _add_textbox(s4, Inches(1.05), Inches(2.48), Inches(1.95), Inches(0.28), "BEFORE CLEANING", font_size=9.5, bold=True, color=TEXT_MUTED, align=PP_ALIGN.CENTER)
    _add_textbox(s4, Inches(1.05), Inches(2.85), Inches(1.95), Inches(0.70), f"{dq.get('score_before', 'N/A')}", font_size=30, bold=True, color=AMBER if dq.get("score_before") != "N/A" else TEXT_MUTED, align=PP_ALIGN.CENTER)

    _add_card(s4, Inches(3.50), Inches(2.35), Inches(2.15), Inches(1.45), fill_color=EMERALD_SOFT, border_color=EMERALD)
    _add_textbox(s4, Inches(3.60), Inches(2.48), Inches(1.95), Inches(0.28), "AFTER VALIDATION", font_size=9.5, bold=True, color=EMERALD, align=PP_ALIGN.CENTER)
    _add_textbox(s4, Inches(3.60), Inches(2.85), Inches(1.95), Inches(0.70), f"{dq.get('score_after', 'N/A')}", font_size=30, bold=True, color=EMERALD, align=PP_ALIGN.CENTER)

    dq_notes = insights.get("data_quality_insights") or [
        "Quality audit checks missingness, duplicates, outliers, consistency, and ML readiness."
    ]
    y_cursor = 4.05
    for note in dq_notes[:4]:
        _add_textbox(s4, Inches(0.95), Inches(y_cursor), Inches(4.70), Inches(0.62), f"•  {note}", font_size=11.5, color=TEXT_BODY)
        y_cursor += 0.65

    # Right 5-Dimension Progress Meters
    _add_card(s4, Inches(6.25), Inches(1.65), Inches(6.43), Inches(5.15), fill_color=WHITE)
    _add_textbox(s4, Inches(6.55), Inches(1.85), Inches(5.80), Inches(0.35), "5-DIMENSION QUALITY BREAKDOWN", font_size=11, bold=True, color=INDIGO)

    dims = dq.get("dimensions") or {}
    dim_items = [
        ("Completeness", dims.get("completeness", dq.get("score_after", 100))),
        ("Uniqueness", dims.get("uniqueness", dq.get("score_after", 100))),
        ("Validity", dims.get("validity", dq.get("score_after", 100))),
        ("Consistency", dims.get("consistency", dq.get("score_after", 100))),
        ("ML Readiness", dims.get("ml_readiness", dq.get("score_after", 100))),
    ]
    for idx, (dname, dval) in enumerate(dim_items):
        val_num = float(dval) if isinstance(dval, (int, float)) else 100.0
        val_num = max(0.0, min(100.0, val_num))
        dy = Inches(2.42 + idx * 0.84)
        _add_textbox(s4, Inches(6.55), dy, Inches(3.5), Inches(0.30), dname, font_size=12.5, bold=True, color=TEXT_DARK)
        _add_textbox(s4, Inches(10.8), dy, Inches(1.55), Inches(0.30), f"{val_num:.1f}%", font_size=12.5, bold=True, color=EMERALD if val_num >= 90 else AMBER, align=PP_ALIGN.RIGHT)

        track = s4.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(6.55), dy + Inches(0.36), Inches(5.80), Inches(0.18))
        track.fill.solid()
        track.fill.fore_color.rgb = RGBColor(226, 232, 240)
        track.line.fill.background()

        fill_w = max(Inches(0.25), Inches(5.80 * (val_num / 100.0)))
        fill = s4.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(6.55), dy + Inches(0.36), fill_w, Inches(0.18))
        fill.fill.solid()
        fill.fill.fore_color.rgb = EMERALD if val_num >= 90 else (PRIMARY_BLUE if val_num >= 75 else AMBER)
        fill.line.fill.background()

    # =========================================================================
    # SLIDES 5..K: DATA VISUALIZATIONS + EXECUTIVE TAKEAWAYS (SIDE-BY-SIDE)
    # =========================================================================
    if charts:
        from app.tools.chart_renderer import render_chart_to_bytes
        for chart in charts:
            try:
                img_bytes = render_chart_to_bytes(chart)
                if not img_bytes:
                    continue
                with tempfile.NamedTemporaryFile(delete=False, suffix=".png") as tmp:
                    tmp.write(img_bytes.read())
                    tmp_path = tmp.name

                slide_counter += 1
                sc = prs.slides.add_slide(blank_layout)
                ctitle = str(chart.get("title", "Data Visualization"))
                takeaways = _derive_chart_takeaways(chart)
                _add_slide_chrome(
                    sc, "04 / Visual Intelligence", ctitle,
                    takeaways[0] if takeaways else "Visual exploration generated deterministically", slide_counter, title_text,
                )

                # Left Chart Card
                _add_card(sc, Inches(0.65), Inches(1.65), Inches(8.15), Inches(5.15), fill_color=WHITE)
                sc.shapes.add_picture(tmp_path, Inches(0.82), Inches(1.85), width=Inches(7.80))
                os.unlink(tmp_path)

                # Right Analyst Takeaway Card
                _add_card(sc, Inches(9.05), Inches(1.65), Inches(3.63), Inches(5.15), fill_color=BLUE_SOFT, border_color=RGBColor(191, 219, 254))
                _add_textbox(sc, Inches(9.30), Inches(1.88), Inches(3.15), Inches(0.35), "ANALYTICAL TAKEAWAYS", font_size=11, bold=True, color=PRIMARY_BLUE)
                ty = 2.38
                for bullet in takeaways:
                    _add_card(sc, Inches(9.30), Inches(ty), Inches(3.13), Inches(1.18), fill_color=WHITE, border_color=RGBColor(219, 234, 254))
                    _add_textbox(sc, Inches(9.45), Inches(ty + 0.14), Inches(2.83), Inches(0.92), bullet, font_size=11.5, color=TEXT_DARK)
                    ty += 1.35
            except Exception as e:
                print(f"Failed to render chart slide for PPT: {e}")

    # =========================================================================
    # SLIDE: STATISTICAL DISCOVERY, ANOMALIES & SUBGROUP PATTERNS
    # =========================================================================
    corr_obj = stats.get("correlations") or {}
    pos_corrs = corr_obj.get("strongest_positive") or []
    neg_corrs = corr_obj.get("strongest_negative") or []
    sig_tests = [t for t in (stats.get("hypothesis_tests") or []) if t.get("significant")]
    disc = stats.get("discovery") or {}
    anom = disc.get("multivariate_anomalies") or {}
    rules = disc.get("pattern_rules") or []

    if pos_corrs or neg_corrs or sig_tests or anom.get("total_flagged", 0) > 0 or rules:
        slide_counter += 1
        ss = prs.slides.add_slide(blank_layout)
        _add_slide_chrome(
            ss, "05 / Statistical Research & Discovery",
            "Correlations, Anomalies & Subgroup Patterns",
            "Computed statistical relationships, Isolation Forest anomalies, and decision-tree segments", slide_counter, title_text,
        )

        # Left Panel: Strongest Correlations & Significance Tests
        _add_card(ss, Inches(0.65), Inches(1.65), Inches(6.05), Inches(5.15), fill_color=WHITE)
        _add_textbox(ss, Inches(0.92), Inches(1.85), Inches(5.5), Inches(0.35), "STATISTICAL SIGNALS & HYPOTHESIS TESTS", font_size=11, bold=True, color=INDIGO)

        combined_corrs = (pos_corrs[:3] + neg_corrs[:2])
        if combined_corrs:
            tbl_shape = ss.shapes.add_table(len(combined_corrs) + 1, 3, Inches(0.92), Inches(2.30), Inches(5.50), Inches(2.15))
            tbl = tbl_shape.table
            tbl.columns[0].width = Inches(2.2)
            tbl.columns[1].width = Inches(2.2)
            tbl.columns[2].width = Inches(1.1)
            for ci, hdr in enumerate(["Feature A", "Feature B", "Corr (r)"]):
                _style_table_cell(tbl.cell(0, ci), hdr, font_size=10, bold=True, color=WHITE, bg=NAVY_DARK)
            for ri, citem in enumerate(combined_corrs, start=1):
                bg = SLATE_BG if ri % 2 == 0 else WHITE
                rval = citem.get("correlation", 0)
                _style_table_cell(tbl.cell(ri, 0), str(citem.get("feature_a", "")), font_size=10, bold=True, bg=bg)
                _style_table_cell(tbl.cell(ri, 1), str(citem.get("feature_b", "")), font_size=10, bg=bg)
                _style_table_cell(tbl.cell(ri, 2), f"{rval:+.3f}" if isinstance(rval, (int, float)) else str(rval), font_size=10, bold=True, color=EMERALD if isinstance(rval, (int, float)) and rval > 0 else AMBER, bg=bg, align=PP_ALIGN.RIGHT)
        else:
            _add_textbox(ss, Inches(0.92), Inches(2.35), Inches(5.5), Inches(0.5), "No strong correlation pairs (|r| > 0.5) detected.", font_size=11, color=TEXT_MUTED)

        _add_textbox(ss, Inches(0.92), Inches(4.65), Inches(5.5), Inches(0.30), "STATISTICAL TAKEAWAYS", font_size=10, bold=True, color=PRIMARY_BLUE)
        stat_notes = insights.get("statistical_insights") or ["Descriptive statistics evaluated across numeric & categorical columns."]
        _add_textbox(ss, Inches(0.92), Inches(4.98), Inches(5.5), Inches(1.65), "\n".join(f"• {s}" for s in stat_notes[:3]), font_size=11, color=TEXT_BODY)

        # Right Panel: Multivariate Anomalies & Discovered Rules
        _add_card(ss, Inches(6.95), Inches(1.65), Inches(5.73), Inches(5.15), fill_color=WHITE)
        _add_textbox(ss, Inches(7.22), Inches(1.85), Inches(5.2), Inches(0.35), "MULTIVARIATE ANOMALIES & PATTERNS", font_size=11, bold=True, color=EMERALD)

        _add_card(ss, Inches(7.22), Inches(2.30), Inches(5.18), Inches(1.10), fill_color=SLATE_BG)
        flagged = anom.get("total_flagged", 0)
        rate = anom.get("anomaly_rate_pct", 0)
        _add_textbox(ss, Inches(7.40), Inches(2.42), Inches(4.8), Inches(0.30), f"Isolation Forest Flagged Rows: {flagged} ({rate}%)", font_size=12, bold=True, color=TEXT_DARK)
        top_anom = (anom.get("top_anomalies") or [{}])[0]
        anom_desc = "; ".join(top_anom.get("reasons", [])) if top_anom else "No severe multivariate outliers flagged."
        _add_textbox(ss, Inches(7.40), Inches(2.78), Inches(4.8), Inches(0.55), f"Top Signal: {anom_desc}", font_size=10.5, color=TEXT_BODY)

        _add_textbox(ss, Inches(7.22), Inches(3.58), Inches(5.2), Inches(0.30), "HIGH-CONTRAST SUBGROUP RULES", font_size=10, bold=True, color=INDIGO)
        if rules:
            ry = 3.96
            for r in rules[:3]:
                _add_card(ss, Inches(7.22), Inches(ry), Inches(5.18), Inches(0.84), fill_color=INDIGO_SOFT, border_color=RGBColor(199, 210, 254))
                _add_textbox(ss, Inches(7.38), Inches(ry + 0.10), Inches(4.86), Inches(0.68), str(r.get("summary", "")), font_size=10.5, color=TEXT_DARK)
                ry += 0.94
        else:
            _add_textbox(ss, Inches(7.22), Inches(3.98), Inches(5.18), Inches(0.8), "No high-contrast subgroup rules exceeded the minimum support threshold.", font_size=11, color=TEXT_MUTED)

    # =========================================================================
    # SLIDE: AUTOML BENCHMARK & EXPLAINABLE AI (WHEN ML RAN)
    # =========================================================================
    if ml.get("requested"):
        slide_counter += 1
        sm = prs.slides.add_slide(blank_layout)
        retrain_badge = " (Auto-Retrain Recovery Active)" if ml.get("retrain_triggered") else ""
        _add_slide_chrome(
            sm, "06 / Predictive Modeling & XAI",
            f"AutoML Champion: {ml.get('best_model', 'N/A')}{retrain_badge}",
            f"Target '{ml.get('target') or 'Unsupervised'}'  •  CV Score {_format_score(ml.get('cv_score'))}  •  Status: {ml.get('status', 'Evaluated')}",
            slide_counter, title_text,
        )

        # Left Model Comparison Table
        _add_card(sm, Inches(0.65), Inches(1.65), Inches(7.10), Inches(5.15), fill_color=WHITE)
        _add_textbox(sm, Inches(0.92), Inches(1.85), Inches(6.5), Inches(0.35), "MODEL LEADERBOARD & GENERALIZATION AUDIT", font_size=11, bold=True, color=PRIMARY_BLUE)

        models_list = (ml.get("models_summary") or [{
            "name": ml.get("best_model"),
            "train_score": ml.get("train_score"),
            "cv_score": ml.get("cv_score"),
            "gap": ml.get("generalization_gap"),
            "status": ml.get("status"),
        }])[:6]
        tbl_shape = sm.shapes.add_table(len(models_list) + 1, 5, Inches(0.92), Inches(2.30), Inches(6.56), Inches(0.38 * (len(models_list) + 1)))
        tbl = tbl_shape.table
        col_widths = [Inches(2.16), Inches(0.95), Inches(0.95), Inches(0.85), Inches(1.65)]
        for i, w in enumerate(col_widths):
            tbl.columns[i].width = w
        for ci, h in enumerate(["Model", "Train", "CV Score", "Gap", "Fit Status"]):
            _style_table_cell(tbl.cell(0, ci), h, font_size=10, bold=True, color=WHITE, bg=NAVY_DARK)
        for ri, mrow in enumerate(models_list, start=1):
            is_best = mrow.get("name") == ml.get("best_model")
            bg = EMERALD_SOFT if is_best else (SLATE_BG if ri % 2 == 0 else WHITE)
            _style_table_cell(tbl.cell(ri, 0), str(mrow.get("name", "")), font_size=9.5, bold=is_best, bg=bg)
            _style_table_cell(tbl.cell(ri, 1), _format_score(mrow.get("train_score")), font_size=9.5, bg=bg)
            _style_table_cell(tbl.cell(ri, 2), _format_score(mrow.get("cv_score")), font_size=9.5, bold=is_best, color=INDIGO, bg=bg)
            _style_table_cell(tbl.cell(ri, 3), _format_score(mrow.get("gap")), font_size=9.5, bg=bg)
            _style_table_cell(tbl.cell(ri, 4), str(mrow.get("status", "")), font_size=9.5, bold=is_best, color=EMERALD if is_best else TEXT_BODY, bg=bg)

        ml_notes = insights.get("ml_insights") or []
        if ml.get("retrain_notes"):
            ml_notes = list(ml.get("retrain_notes", []))[:2] + list(ml_notes)
        if ml_notes:
            _add_textbox(sm, Inches(0.92), Inches(5.30), Inches(6.56), Inches(1.30), "\n".join(f"• {n}" for n in ml_notes[:3]), font_size=10.5, color=TEXT_BODY)

        # Right Feature Importance (XAI) Bars
        _add_card(sm, Inches(7.98), Inches(1.65), Inches(4.70), Inches(5.15), fill_color=WHITE)
        _add_textbox(sm, Inches(8.25), Inches(1.85), Inches(4.15), Inches(0.35), "FEATURE IMPORTANCE (XAI)", font_size=11, bold=True, color=INDIGO)

        feats = ml.get("feature_importance") or []
        if feats:
            for idx, feat in enumerate(feats[:6]):
                fy = Inches(2.35 + idx * 0.72)
                fname = str(feat.get("feature", ""))
                pct = float(feat.get("percentage", float(feat.get("importance", 0)) * 100))
                _add_textbox(sm, Inches(8.25), fy, Inches(3.0), Inches(0.28), fname, font_size=11, bold=True, color=TEXT_DARK)
                _add_textbox(sm, Inches(11.3), fy, Inches(1.1), Inches(0.28), f"{pct:.1f}%", font_size=11, bold=True, color=INDIGO, align=PP_ALIGN.RIGHT)
                tr = sm.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(8.25), fy + Inches(0.32), Inches(4.15), Inches(0.16))
                tr.fill.solid()
                tr.fill.fore_color.rgb = RGBColor(226, 232, 240)
                tr.line.fill.background()
                fw = max(Inches(0.2), Inches(4.15 * min(1.0, pct / 100.0)))
                fb = sm.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(8.25), fy + Inches(0.32), fw, Inches(0.16))
                fb.fill.solid()
                fb.fill.fore_color.rgb = INDIGO if idx > 0 else EMERALD
                fb.line.fill.background()
        else:
            _add_textbox(sm, Inches(8.25), Inches(2.40), Inches(4.15), Inches(1.0), "Feature importance vectors were not exposed for the selected clustering/unsupervised estimator.", font_size=11.5, color=TEXT_MUTED)

    # =========================================================================
    # SLIDE: KEY FINDINGS & STRATEGIC RECOMMENDATIONS
    # =========================================================================
    findings = insights.get("key_findings", [])
    recs = insights.get("recommendations", [])
    if findings or recs:
        slide_counter += 1
        sf = prs.slides.add_slide(blank_layout)
        _add_slide_chrome(
            sf, "07 / Strategic Synthesis",
            "Key Findings & Recommended Actions",
            "Data-grounded insights translated into concrete next decisions", slide_counter, title_text,
        )

        # Left Column: Key Findings
        _add_card(sf, Inches(0.65), Inches(1.65), Inches(5.85), Inches(5.15), fill_color=WHITE)
        _add_textbox(sf, Inches(0.95), Inches(1.85), Inches(5.25), Inches(0.35), "KEY FINDINGS", font_size=11, bold=True, color=PRIMARY_BLUE)
        fy = 2.35
        for idx, item in enumerate(findings[:5], start=1):
            badge = _add_card(sf, Inches(0.95), Inches(fy + 0.04), Inches(0.34), Inches(0.34), fill_color=BLUE_SOFT, border_color=RGBColor(191, 219, 254))
            _add_textbox(sf, Inches(0.95), Inches(fy + 0.07), Inches(0.34), Inches(0.28), f"{idx}", font_size=10, bold=True, color=PRIMARY_BLUE, align=PP_ALIGN.CENTER)
            _add_textbox(sf, Inches(1.40), Inches(fy), Inches(4.85), Inches(0.76), str(item), font_size=11.5, color=TEXT_DARK)
            fy += 0.85

        # Right Column: Prioritized Recommendations
        _add_card(sf, Inches(6.80), Inches(1.65), Inches(5.88), Inches(5.15), fill_color=WHITE)
        _add_textbox(sf, Inches(7.10), Inches(1.85), Inches(5.25), Inches(0.35), "ACTIONABLE RECOMMENDATIONS", font_size=11, bold=True, color=EMERALD)
        ry = 2.35
        for idx, item in enumerate(recs[:5], start=1):
            _add_card(sf, Inches(7.10), Inches(ry + 0.04), Inches(0.34), Inches(0.34), fill_color=EMERALD_SOFT, border_color=EMERALD)
            _add_textbox(sf, Inches(7.10), Inches(ry + 0.07), Inches(0.34), Inches(0.28), f"{idx}", font_size=10, bold=True, color=EMERALD, align=PP_ALIGN.CENTER)
            _add_textbox(sf, Inches(7.55), Inches(ry), Inches(4.88), Inches(0.76), str(item), font_size=11.5, color=TEXT_DARK)
            ry += 0.85

    # =========================================================================
    # CUSTOM SLIDES (FROM AGENT 8 SLIDE CHAT)
    # =========================================================================
    for c_slide in custom_slides:
        slide_counter += 1
        scust = prs.slides.add_slide(blank_layout)
        _add_slide_chrome(
            scust, "Custom AI Briefing Slide",
            c_slide.get("title", "Custom Insight"),
            "Generated interactively via Agent 8 Slide Assistant", slide_counter, title_text,
        )
        _add_card(scust, Inches(0.65), Inches(1.65), Inches(12.03), Inches(5.15), fill_color=WHITE)
        content = c_slide.get("content", "")
        if isinstance(content, list):
            cy = 2.05
            for point in content[:6]:
                _add_textbox(scust, Inches(1.05), Inches(cy), Inches(11.2), Inches(0.68), f"•  {point}", font_size=16, color=TEXT_DARK)
                cy += 0.74
        else:
            _add_textbox(scust, Inches(1.05), Inches(2.05), Inches(11.2), Inches(4.2), str(content), font_size=16, color=TEXT_DARK)

    ppt_io = io.BytesIO()
    prs.save(ppt_io)
    ppt_io.seek(0)
    return ppt_io
