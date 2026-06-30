#!/usr/bin/env python3
"""Build the SPOT-LIFT committee-facing presentation.

Formal English deck for academic/dAIEDGE committee review. Mirrors the
Milestone 2.1 KPI rubric and includes native PPTX charts (editable in
PowerPoint / LibreOffice Impress) showing the key quantitative results.

Output: docs/ppt/SPOT-LIFT_committee_2026-05-20.pptx

Run:
    python3 tools/build_committee_pptx.py
"""

from __future__ import annotations

from pathlib import Path

from pptx import Presentation
from pptx.chart.data import CategoryChartData, XyChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import (
    XL_CHART_TYPE,
    XL_LABEL_POSITION,
    XL_LEGEND_POSITION,
    XL_TICK_MARK,
)
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Emu, Pt


# ---- Theme ---------------------------------------------------------- #
BLUE      = RGBColor(0x44, 0x72, 0xC4)
BLUE_DARK = RGBColor(0x2E, 0x5B, 0xAE)
ORANGE    = RGBColor(0xED, 0x7D, 0x31)
GRAY_TEXT = RGBColor(0x44, 0x54, 0x6A)
GRAY_MID  = RGBColor(0x95, 0xA0, 0xB3)
GRAY_LITE = RGBColor(0xE7, 0xE6, 0xE6)
BG_TINT   = RGBColor(0xF4, 0xF5, 0xF9)
WHITE     = RGBColor(0xFF, 0xFF, 0xFF)
OK_GREEN  = RGBColor(0x70, 0xAD, 0x47)
WARN_YEL  = RGBColor(0xFF, 0xC0, 0x00)
DANGER    = RGBColor(0xC0, 0x00, 0x00)
PURPLE    = RGBColor(0x6F, 0x4E, 0xA3)

# 16:9 at 13.33" × 7.5"
SLIDE_W  = Emu(12192000)
SLIDE_H  = Emu(6858000)
HEADER_H = Emu(457200)
FOOTER_H = Emu(285750)
MARGIN_X = Emu(457200)


# =================================================================== #
# Helpers
# =================================================================== #
def add_rect(slide, left, top, width, height, fill_color, line_color=None):
    shp = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, left, top, width, height)
    shp.fill.solid(); shp.fill.fore_color.rgb = fill_color
    if line_color is None:
        shp.line.fill.background()
    else:
        shp.line.color.rgb = line_color
    shp.shadow.inherit = False
    return shp


def add_rounded(slide, left, top, width, height, fill_color, *,
                line_color=None, corner=0.06):
    shp = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE,
                                 left, top, width, height)
    try:
        shp.adjustments[0] = corner
    except Exception:
        pass
    shp.fill.solid(); shp.fill.fore_color.rgb = fill_color
    if line_color is None:
        shp.line.fill.background()
    else:
        shp.line.color.rgb = line_color
    shp.shadow.inherit = False
    return shp


def add_text(slide, left, top, width, height, runs, *,
             align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP, bg=None,
             v_padding=Pt(4), h_padding=Pt(6)):
    """`runs` is a list of dicts OR a list of list of dicts (paragraphs)."""
    tb = slide.shapes.add_textbox(left, top, width, height)
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = h_padding; tf.margin_right = h_padding
    tf.margin_top = v_padding; tf.margin_bottom = v_padding
    if bg is not None:
        tb.fill.solid(); tb.fill.fore_color.rgb = bg
    else:
        tb.fill.background()
    tb.line.fill.background()
    if runs and isinstance(runs[0], dict):
        runs = [runs]
    for i, para in enumerate(runs):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        for r in para:
            run = p.add_run()
            run.text = r["text"]
            f = run.font
            f.name = r.get("font", "Calibri")
            f.size = Pt(r.get("size", 14))
            f.bold = r.get("bold", False)
            f.italic = r.get("italic", False)
            f.color.rgb = r.get("color", GRAY_TEXT)
    return tb


def add_header(slide, kpi_label, date_label="20 May 2026"):
    add_rect(slide, 0, 0, SLIDE_W, HEADER_H, BLUE)
    add_text(slide, MARGIN_X, 0, Emu(8000000), HEADER_H, [
        {"text": "SPOT-LIFT", "size": 14, "bold": True, "color": WHITE},
        {"text": "  ·  GPU-Optimised Bayesian Grasping on Boston Dynamics Spot",
         "size": 14, "color": WHITE},
    ], anchor=MSO_ANCHOR.MIDDLE)
    # KPI pill
    pill_w = Emu(2100000)
    pill_x = SLIDE_W - pill_w - Emu(1500000)
    pill = add_rounded(slide, pill_x, Emu(110000), pill_w, Emu(230000),
                       BLUE, line_color=WHITE, corner=0.5)
    tf = pill.text_frame
    tf.margin_left = Pt(2); tf.margin_right = Pt(2)
    tf.margin_top = Pt(1); tf.margin_bottom = Pt(1)
    p = tf.paragraphs[0]; p.alignment = PP_ALIGN.CENTER
    r = p.add_run(); r.text = kpi_label
    r.font.name = "Consolas"; r.font.size = Pt(10); r.font.bold = True
    r.font.color.rgb = WHITE
    add_text(slide, SLIDE_W - Emu(1450000), 0, Emu(1200000), HEADER_H, [
        {"text": date_label, "size": 11, "bold": True, "color": WHITE,
         "font": "Consolas"},
    ], anchor=MSO_ANCHOR.MIDDLE, align=PP_ALIGN.RIGHT)


def add_footer(slide, brand_text, page_num):
    add_rect(slide, 0, SLIDE_H - FOOTER_H, SLIDE_W, FOOTER_H, GRAY_LITE)
    add_text(slide, MARGIN_X, SLIDE_H - FOOTER_H, SLIDE_W - 2 * MARGIN_X, FOOTER_H, [
        {"text": brand_text, "size": 10, "color": GRAY_TEXT,
         "font": "Consolas"},
    ], anchor=MSO_ANCHOR.MIDDLE)
    add_text(slide, SLIDE_W - Emu(1500000), SLIDE_H - FOOTER_H,
             Emu(1200000), FOOTER_H, [
        {"text": page_num, "size": 10, "color": GRAY_MID, "font": "Consolas"},
    ], anchor=MSO_ANCHOR.MIDDLE, align=PP_ALIGN.RIGHT)


def add_title(slide, top_y, runs, subtitle=None):
    add_text(slide, MARGIN_X, top_y, SLIDE_W - 2 * MARGIN_X, Emu(700000),
             runs, v_padding=Pt(0))
    if subtitle:
        add_text(slide, MARGIN_X, top_y + Emu(700000),
                 SLIDE_W - 2 * MARGIN_X, Emu(400000), [
            {"text": subtitle, "size": 15, "color": GRAY_MID, "italic": True},
        ], v_padding=Pt(0))


def add_card(slide, left, top, width, height, *, accent=None, bg=WHITE):
    add_rounded(slide, left, top, width, height, bg,
                line_color=GRAY_LITE, corner=0.04)
    if accent is not None:
        add_rect(slide, left, top + Emu(20000), Emu(50000),
                 height - Emu(40000), accent)


def card_title(slide, left, top, width, text, *, color=GRAY_TEXT, size=14):
    add_text(slide, left + Emu(150000), top + Emu(120000),
             width - Emu(200000), Emu(360000), [
        {"text": text, "size": size, "bold": True, "color": color},
    ], v_padding=Pt(0))


def add_kpi_tile(slide, left, top, width, height, lbl, value, *,
                 headline=False, ok=False, warn=False):
    if headline:
        bg, lbl_color, val_color, sub_color, line_color = (
            BLUE, WHITE, WHITE, WHITE, BLUE)
    elif ok:
        bg = RGBColor(0xF1, 0xF8, 0xEC); line_color = RGBColor(0xC7, 0xE0, 0xB4)
        lbl_color, val_color, sub_color = GRAY_MID, OK_GREEN, GRAY_MID
    elif warn:
        bg = RGBColor(0xFF, 0xF8, 0xE5); line_color = RGBColor(0xFF, 0xE5, 0xA1)
        lbl_color, val_color, sub_color = GRAY_MID, RGBColor(0xB0, 0x7A, 0x00), GRAY_MID
    else:
        bg, line_color = WHITE, GRAY_LITE
        lbl_color, val_color, sub_color = GRAY_MID, GRAY_TEXT, GRAY_MID
    add_rounded(slide, left, top, width, height, bg,
                line_color=line_color, corner=0.05)
    add_text(slide, left, top + Emu(110000), width, Emu(240000), [
        {"text": lbl.upper(), "size": 10, "bold": True, "color": lbl_color,
         "font": "Consolas"},
    ], h_padding=Pt(8))
    main, _, extra = value.partition("|")
    runs = [{"text": main.strip(), "size": 26, "bold": True, "color": val_color}]
    if extra.strip():
        runs.append({"text": "  " + extra.strip(), "size": 11,
                     "color": sub_color})
    add_text(slide, left, top + Emu(360000), width, height - Emu(360000),
             runs, h_padding=Pt(8))


def add_bullets(slide, left, top, width, height, items, *, size=12):
    tb = slide.shapes.add_textbox(left, top, width, height)
    tf = tb.text_frame; tf.word_wrap = True
    tf.margin_left = Pt(6); tf.margin_right = Pt(6)
    tf.margin_top = Pt(2); tf.margin_bottom = Pt(2)
    for i, item in enumerate(items):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = PP_ALIGN.LEFT; p.space_after = Pt(3)
        b = p.add_run(); b.text = "•  "
        b.font.name = "Calibri"; b.font.size = Pt(size)
        b.font.color.rgb = BLUE; b.font.bold = True
        if isinstance(item, tuple):
            head, rest = item
            r1 = p.add_run(); r1.text = head
            r1.font.name = "Calibri"; r1.font.size = Pt(size); r1.font.bold = True
            r1.font.color.rgb = GRAY_TEXT
            r2 = p.add_run(); r2.text = rest
            r2.font.name = "Calibri"; r2.font.size = Pt(size)
            r2.font.color.rgb = GRAY_TEXT
        else:
            r = p.add_run(); r.text = item
            r.font.name = "Calibri"; r.font.size = Pt(size)
            r.font.color.rgb = GRAY_TEXT
    return tb


def style_chart(chart, *, title=None, has_legend=True,
                legend_pos=XL_LEGEND_POSITION.BOTTOM):
    if title:
        chart.has_title = True
        chart.chart_title.text_frame.text = title
        for r in chart.chart_title.text_frame.paragraphs[0].runs:
            r.font.size = Pt(14); r.font.bold = True
            r.font.color.rgb = GRAY_TEXT; r.font.name = "Calibri"
    else:
        chart.has_title = False
    chart.has_legend = has_legend
    if has_legend:
        chart.legend.position = legend_pos
        chart.legend.include_in_layout = False
        chart.legend.font.size = Pt(10)
        chart.legend.font.name = "Calibri"
        chart.legend.font.color.rgb = GRAY_TEXT


# =================================================================== #
# Slide builders
# =================================================================== #
def slide_1_title(prs):
    s = prs.slides.add_slide(prs.slide_layouts[6])
    add_header(s, "Committee Review")
    top = HEADER_H + Emu(700000)
    # Banner pill
    pill = add_rounded(s, MARGIN_X, top, Emu(5800000), Emu(380000),
                       BLUE_DARK, corner=0.5)
    tf = pill.text_frame
    tf.margin_left = Pt(20); tf.margin_right = Pt(20)
    p = tf.paragraphs[0]; p.alignment = PP_ALIGN.LEFT
    r = p.add_run(); r.text = "MILESTONE 2.1  ·  PROGRESS REVIEW  ·  20 MAY 2026"
    r.font.name = "Consolas"; r.font.size = Pt(13); r.font.bold = True
    r.font.color.rgb = WHITE
    # Title
    add_text(s, MARGIN_X, top + Emu(550000),
             SLIDE_W - 2 * MARGIN_X, Emu(1100000), [
        [{"text": "Bayesian Grasping at the ", "size": 40, "bold": True, "color": BLUE_DARK},
         {"text": "Edge.", "size": 40, "bold": True, "color": PURPLE}],
    ], v_padding=Pt(0))
    # Hook
    add_text(s, MARGIN_X, top + Emu(1700000),
             SLIDE_W - 2 * MARGIN_X, Emu(1800000), [
        [{"text": "2-D EKF mass + grasp-stability decision block deployed on ",
          "size": 19, "color": GRAY_TEXT},
         {"text": "NVIDIA Jetson Xavier NX 16 GB", "size": 19, "bold": True, "color": GRAY_TEXT},
         {"text": "  ", "size": 19, "color": GRAY_TEXT}],
        [{"text": "with live ROS 2 communication to Isaac Sim on desktop.",
          "size": 19, "color": GRAY_TEXT}],
        [{"text": "", "size": 8, "color": GRAY_TEXT}],
        [{"text": "Energy efficiency: ", "size": 22, "color": GRAY_TEXT},
         {"text": "38 % saving per grasp on edge", "size": 22, "bold": True, "color": OK_GREEN},
         {"text": "  vs desktop CPU — exceeding the ", "size": 22, "color": GRAY_TEXT},
         {"text": "≥ 30 % target", "size": 22, "bold": True, "color": GRAY_TEXT},
         {"text": ".", "size": 22, "color": GRAY_TEXT}],
    ], v_padding=Pt(0))
    # Meta
    add_text(s, MARGIN_X, top + Emu(3900000),
             SLIDE_W - 2 * MARGIN_X, Emu(700000), [
        [{"text": "dAIEDGE Open Call  —  Challenge 4: High-Performance Bayesian-based AI Agents for Embedded Intelligence",
          "size": 13, "color": GRAY_MID}],
        [{"text": "Reporting period: 14 May → 20 May 2026 (1 week)  ·  Reference branch: ",
          "size": 13, "color": GRAY_MID},
         {"text": "demo", "size": 13, "color": GRAY_MID, "bold": True}],
    ], v_padding=Pt(0))
    add_footer(s, "SPOT-LIFT  ·  Bayesian grasping on Spot Arm  ·  Isaac Sim 5.1 + Jetson NX",
               "1 / 13")


def slide_2_overview(prs):
    s = prs.slides.add_slide(prs.slide_layouts[6])
    add_header(s, "Overview")
    add_title(s, HEADER_H + Emu(280000),
              [[{"text": "What we deliver, in one slide.",
                 "size": 30, "bold": True, "color": GRAY_TEXT}]],
              subtitle="An autonomous Bayesian grasping pipeline that runs on edge hardware "
                       "with measurable energy savings vs desktop.")

    # 4 cards
    top = HEADER_H + Emu(1500000)
    card_w = (SLIDE_W - 2 * MARGIN_X - Emu(450000)) // 4
    gap = Emu(150000)
    card_h = Emu(3500000)

    pipeline = [
        ("① Sense", "PhysX raycast depth → 2048-point cloud",
         "Real workspace sensing, not synthetic input."),
        ("② Perceive", "Contact-GraspNet → top-5 6-DoF candidates",
         "NVIDIA Labs network, 119 ms inference."),
        ("③ Reason", "2-D Extended Kalman Filter on [mass, stability]",
         "Three-way decision gate based on posterior confidence."),
        ("④ Act + Recover", "Lula IK → REACH → GRASP → LIFT + re-grasp loop",
         "Closed loop: ABORT → next-best candidate, no manual reset."),
    ]
    for i, (head, body, foot) in enumerate(pipeline):
        x = MARGIN_X + i * (card_w + gap)
        add_card(s, x, top, card_w, card_h, accent=BLUE)
        card_title(s, x, top, card_w, head)
        add_text(s, x + Emu(200000), top + Emu(580000),
                 card_w - Emu(300000), Emu(800000), [
            {"text": body, "size": 13, "bold": True, "color": GRAY_TEXT},
        ], v_padding=Pt(0))
        add_text(s, x + Emu(200000), top + Emu(1500000),
                 card_w - Emu(300000), Emu(1500000), [
            {"text": foot, "size": 11, "color": GRAY_TEXT},
        ], v_padding=Pt(0))

    # Bottom callout
    add_text(s, MARGIN_X, top + card_h + Emu(150000),
             SLIDE_W - 2 * MARGIN_X, Emu(400000), [
        [{"text": "Each step instrumented and reproducible. Same Brain class runs on desktop and edge.",
          "size": 12, "italic": True, "color": GRAY_MID, "align": PP_ALIGN.CENTER}],
    ], align=PP_ALIGN.CENTER, v_padding=Pt(0))

    add_footer(s, "SPOT-LIFT  ·  Pipeline overview", "2 / 13")


def slide_3_kpi_status(prs):
    s = prs.slides.add_slide(prs.slide_layouts[6])
    add_header(s, "Milestone 2.1")
    add_title(s, HEADER_H + Emu(280000),
              [[{"text": "Milestone 2.1: ", "size": 28, "bold": True, "color": GRAY_TEXT},
                {"text": "4 of 6 KPIs complete · 75 % by weight",
                 "size": 28, "bold": True, "color": BLUE_DARK}]],
              subtitle="Status across the six official KPIs, with deadlines.")

    # Status table
    top = HEADER_H + Emu(1500000)
    from pptx.util import Inches
    n_rows = 7; n_cols = 5
    table_h = Emu(3000000); table_w = Emu(7000000)
    tbl_shape = s.shapes.add_table(n_rows, n_cols, MARGIN_X, top, table_w, table_h)
    tbl = tbl_shape.table
    # Column widths
    widths = [Emu(400000), Emu(2700000), Emu(900000), Emu(1100000), Emu(1900000)]
    for i, w in enumerate(widths):
        tbl.columns[i].width = w

    headers = ["#", "KPI", "Weight", "Deadline", "Status"]
    rows = [
        ("1", "Perception pipeline",          "15 %", "15 Mar 2026", "✓ Done",        "ok"),
        ("2", "Bayesian decision block",      "15 %", "15 Apr 2026", "✓ Done (EKF)",  "ok"),
        ("3", "Deployment on embedded device","20 %", "15 May 2026", "✓ Done",        "ok"),
        ("4", "Hardware-aware optimisation",  "15 %", "15 Jun 2026", "⚠ Partial 4/5", "warn"),
        ("5", "Challenge performance KPIs",   "25 %", "15 Jul 2026", "✓ Done 38 %",   "ok"),
        ("6", "Software release (LTS)",       "10 %", "15 Aug 2026", "⚠ In progress", "warn"),
    ]
    for c_idx, h in enumerate(headers):
        cell = tbl.cell(0, c_idx); cell.text = ""
        cell.fill.solid(); cell.fill.fore_color.rgb = RGBColor(0xE7, 0xEF, 0xFA)
        p = cell.text_frame.paragraphs[0]
        p.alignment = PP_ALIGN.LEFT if c_idx in (0, 1) else PP_ALIGN.CENTER
        run = p.add_run(); run.text = h
        run.font.name = "Consolas"; run.font.size = Pt(10); run.font.bold = True
        run.font.color.rgb = BLUE_DARK
    for r_idx, row in enumerate(rows, start=1):
        n, name, wt, dl, st, kind = row
        fills = {"ok": RGBColor(0xF1, 0xF8, 0xEC),
                 "warn": RGBColor(0xFF, 0xF8, 0xE5)}
        values = [n, name, wt, dl, st]
        for c_idx, val in enumerate(values):
            cell = tbl.cell(r_idx, c_idx); cell.text = ""
            cell.fill.solid(); cell.fill.fore_color.rgb = fills.get(kind, WHITE)
            p = cell.text_frame.paragraphs[0]
            p.alignment = PP_ALIGN.LEFT if c_idx in (0, 1) else PP_ALIGN.CENTER
            run = p.add_run(); run.text = val
            run.font.name = "Calibri"; run.font.size = Pt(11)
            if c_idx == 4:
                run.font.bold = True
                run.font.color.rgb = OK_GREEN if kind == "ok" else RGBColor(0xB0, 0x7A, 0x00)
            else:
                run.font.color.rgb = GRAY_TEXT
            if c_idx == 1:
                run.font.bold = True

    # KPI completion donut chart on the right
    chart_x = MARGIN_X + table_w + Emu(300000)
    chart_y = top - Emu(200000)
    chart_w = SLIDE_W - MARGIN_X - chart_x
    chart_h = Emu(3400000)
    cd = CategoryChartData()
    cd.categories = ["Complete (75 %)", "Partial (15 %)", "In progress (10 %)"]
    cd.add_series("Weight", (75, 15, 10))
    chart = s.shapes.add_chart(XL_CHART_TYPE.DOUGHNUT,
                               chart_x, chart_y, chart_w, chart_h, cd).chart
    style_chart(chart, title="Completion by weight",
                legend_pos=XL_LEGEND_POSITION.BOTTOM)
    # Colour the donut slices
    plot = chart.plots[0]
    plot.has_data_labels = True
    dlbls = plot.data_labels
    dlbls.font.size = Pt(11)
    dlbls.font.bold = True
    dlbls.font.color.rgb = WHITE
    series = plot.series[0]
    slice_colors = [OK_GREEN, ORANGE, GRAY_MID]
    for pt_idx, color in enumerate(slice_colors):
        pt = series.points[pt_idx]
        pt.format.fill.solid()
        pt.format.fill.fore_color.rgb = color

    add_footer(s, "SPOT-LIFT  ·  Milestone 2.1 status", "3 / 13")


def slide_4_kpi_2_1(prs):
    s = prs.slides.add_slide(prs.slide_layouts[6])
    add_header(s, "KPI #2.1")
    add_title(s, HEADER_H + Emu(280000),
              [[{"text": "KPI 2.1 — ", "size": 30, "bold": True, "color": GRAY_TEXT},
                {"text": "Perception Pipeline", "size": 30, "bold": True, "color": BLUE_DARK}]],
              subtitle="Stable 6-DoF grasp candidates under representative operating conditions.")

    top = HEADER_H + Emu(1500000)
    card_w = (SLIDE_W - 2 * MARGIN_X - Emu(220000)) // 2
    card_h = Emu(2400000)

    # Left card: what we implemented
    add_card(s, MARGIN_X, top, card_w, card_h, accent=BLUE)
    card_title(s, MARGIN_X, top, card_w, "What we implemented")
    add_bullets(s, MARGIN_X + Emu(200000), top + Emu(550000),
                card_w - Emu(300000), card_h - Emu(600000), [
        ("Real depth sensing.", " PhysX raycast from a workspace camera produces a "
         "2048-point cloud — no synthetic shortcut."),
        ("Contact-GraspNet inference.", " NVIDIA Labs network in a TF 2.12 "
         "subprocess returns top-5 6-DoF grasp candidates, ranked by contact "
         "confidence."),
        ("Top-k buffer.", " Best candidate becomes the REACH target; the rest "
         "remain available for the autonomous re-grasp loop (see KPI 2.2)."),
        ("Logging.", " Each B-press cycle logs candidate poses + scores for audit."),
    ], size=12)

    # Right card: KPI metrics + bar chart placeholder text
    c2_x = MARGIN_X + card_w + Emu(220000)
    add_card(s, c2_x, top, card_w, card_h, accent=BLUE)
    card_title(s, c2_x, top, card_w, "Measured performance")

    # Inline metric tiles
    tile_y = top + Emu(550000)
    tile_h = Emu(700000)
    tile_w = (card_w - Emu(400000) - Emu(150000) * 2) // 3
    add_kpi_tile(s, c2_x + Emu(200000), tile_y, tile_w, tile_h,
                 "Inference latency", "119 ms")
    add_kpi_tile(s, c2_x + Emu(200000) + (tile_w + Emu(150000)),
                 tile_y, tile_w, tile_h,
                 "Top-k / call", "5")
    add_kpi_tile(s, c2_x + Emu(200000) + (tile_w + Emu(150000)) * 2,
                 tile_y, tile_w, tile_h,
                 "Cloud size", "2048")

    add_text(s, c2_x + Emu(200000), tile_y + tile_h + Emu(200000),
             card_w - Emu(400000), Emu(800000), [
        [{"text": "Deliverable: ", "size": 12, "bold": True, "color": GRAY_TEXT},
         {"text": "Logged 6-DoF grasp candidates per cycle in ", "size": 12, "color": GRAY_TEXT},
         {"text": "logs/demo_session.log", "size": 11, "color": BLUE_DARK, "font": "Consolas"},
         {"text": ".", "size": 12, "color": GRAY_TEXT}],
    ], v_padding=Pt(0))

    # Bottom: status pill
    add_status_pill(s, MARGIN_X, top + card_h + Emu(300000),
                    SLIDE_W - 2 * MARGIN_X, Emu(300000),
                    "Status: ✓ Done  ·  Weight 15 %  ·  Deadline 15 Mar 2026",
                    OK_GREEN)

    add_footer(s, "SPOT-LIFT  ·  KPI #2.1  ·  Perception pipeline", "4 / 13")


def add_status_pill(slide, left, top, width, height, text, color):
    pill = add_rounded(slide, left, top, width, height,
                       RGBColor(0xF1, 0xF8, 0xEC) if color == OK_GREEN
                       else RGBColor(0xFF, 0xF8, 0xE5),
                       line_color=color, corner=0.5)
    tf = pill.text_frame
    tf.margin_left = Pt(8); tf.margin_right = Pt(8)
    p = tf.paragraphs[0]; p.alignment = PP_ALIGN.CENTER
    r = p.add_run(); r.text = text
    r.font.name = "Consolas"; r.font.size = Pt(11); r.font.bold = True
    r.font.color.rgb = color


def slide_5_kpi_2_2(prs):
    s = prs.slides.add_slide(prs.slide_layouts[6])
    add_header(s, "KPI #2.2")
    add_title(s, HEADER_H + Emu(280000),
              [[{"text": "KPI 2.2 — ", "size": 30, "bold": True, "color": GRAY_TEXT},
                {"text": "Bayesian Decision Block", "size": 30, "bold": True, "color": BLUE_DARK}]],
              subtitle="2-D Extended Kalman Filter on [mass, stability] with three-way decision gate.")

    top = HEADER_H + Emu(1500000)

    # Decision table on the left
    tbl_w = Emu(6300000)
    tbl_x = MARGIN_X
    tbl_h = Emu(2200000)
    tbl_shape = s.shapes.add_table(4, 3, tbl_x, top, tbl_w, tbl_h)
    tbl = tbl_shape.table
    tbl.columns[0].width = Emu(1200000)
    tbl.columns[1].width = Emu(3200000)
    tbl.columns[2].width = Emu(1900000)
    decision_rows = [
        ("Decision", "Trigger conditions", "Action"),
        ("ABORT",    "mass > limit  OR  stab < 0.30  OR  ds/dt < −0.05",
                     "FSM → PRE_GRASP, next candidate"),
        ("WAIT",     "σ²_m > 0.5  OR  σ²_s > 0.3  OR  stab < 0.60",
                     "Pause, gather more observations"),
        ("PROCEED",  "Otherwise",
                     "Continue normal flow"),
    ]
    cell_colors = [(0xE7, 0xEF, 0xFA), (0xFF, 0xF4, 0xD6),
                   (0xFF, 0xF8, 0xE5), (0xF1, 0xF8, 0xEC)]
    decision_colors = [BLUE_DARK, DANGER, RGBColor(0xB0, 0x7A, 0x00), OK_GREEN]
    for r_idx, row in enumerate(decision_rows):
        for c_idx, val in enumerate(row):
            cell = tbl.cell(r_idx, c_idx); cell.text = ""
            cell.fill.solid()
            cell.fill.fore_color.rgb = RGBColor(*cell_colors[r_idx])
            p = cell.text_frame.paragraphs[0]; p.alignment = PP_ALIGN.LEFT
            run = p.add_run(); run.text = val
            run.font.name = "Calibri" if c_idx != 1 else "Consolas"
            run.font.size = Pt(10) if r_idx > 0 else Pt(10)
            if r_idx == 0:
                run.font.bold = True
                run.font.color.rgb = BLUE_DARK
            elif c_idx == 0:
                run.font.bold = True
                run.font.color.rgb = decision_colors[r_idx]
            else:
                run.font.color.rgb = GRAY_TEXT

    # Right: callout cards
    rc_x = tbl_x + tbl_w + Emu(220000)
    rc_w = SLIDE_W - MARGIN_X - rc_x
    rc_h = Emu(1050000)

    add_card(s, rc_x, top, rc_w, rc_h, accent=ORANGE,
             bg=RGBColor(0xFF, 0xF8, 0xE5))
    card_title(s, rc_x, top, rc_w, "EKF vs UKF: why we chose EKF",
               color=RGBColor(0xB0, 0x7A, 0x00))
    add_text(s, rc_x + Emu(200000), top + Emu(500000),
             rc_w - Emu(300000), rc_h - Emu(550000), [
        [{"text": "Same posterior shape (mean + covariance). Dynamax library "
                  "provides JAX autodiff Jacobians, our emission model has only "
                  "one bilinear term, and EKF has ~3× lower per-call overhead "
                  "than UKF sigma points.", "size": 10, "color": GRAY_TEXT}],
    ], v_padding=Pt(0))

    add_card(s, rc_x, top + rc_h + Emu(150000), rc_w, rc_h, accent=OK_GREEN,
             bg=RGBColor(0xF1, 0xF8, 0xEC))
    card_title(s, rc_x, top + rc_h + Emu(150000), rc_w,
               "Validation", color=OK_GREEN)
    add_bullets(s, rc_x + Emu(200000), top + rc_h + Emu(650000),
                rc_w - Emu(300000), rc_h - Emu(550000), [
        "13 unit tests + 5 parity tests (numpy vs Dynamax)",
        "Live ablation: EKF 0 false positives in 12 cycles (naive: 17 %)",
        "Closed-loop re-grasp on ABORT, no manual intervention",
    ], size=10)

    # Bottom: status
    add_status_pill(s, MARGIN_X, top + Emu(2500000),
                    SLIDE_W - 2 * MARGIN_X, Emu(300000),
                    "Status: ✓ Done  ·  Weight 15 %  ·  Deadline 15 Apr 2026",
                    OK_GREEN)

    add_footer(s, "SPOT-LIFT  ·  KPI #2.2  ·  Bayesian decision block", "5 / 13")


def slide_6_kpi_2_3_arch(prs):
    s = prs.slides.add_slide(prs.slide_layouts[6])
    add_header(s, "KPI #2.3")
    add_title(s, HEADER_H + Emu(280000),
              [[{"text": "KPI 2.3 — ", "size": 30, "bold": True, "color": GRAY_TEXT},
                {"text": "Deployment on Jetson Xavier NX",
                 "size": 30, "bold": True, "color": BLUE_DARK}]],
              subtitle="Same Brain class on desktop and edge. Only the IO adapter changes.")

    top = HEADER_H + Emu(1500000)
    big_card_h = Emu(2700000)
    side_w = Emu(4800000)
    mid_w = SLIDE_W - 2 * MARGIN_X - 2 * side_w

    # Desktop
    add_card(s, MARGIN_X, top, side_w, big_card_h,
             bg=RGBColor(0xEE, 0xF3, 0xFB))
    card_title(s, MARGIN_X, top, side_w,
               "DESKTOP   ·   192.168.11.31 (wired)", color=BLUE_DARK)
    add_text(s, MARGIN_X + Emu(200000), top + Emu(550000),
             side_w - Emu(300000), Emu(400000), [
        [{"text": "RTX 5080  ·  Intel Core Ultra 9  ·  Ubuntu 22",
          "size": 12, "bold": True, "color": GRAY_TEXT}],
    ], v_padding=Pt(0))
    add_bullets(s, MARGIN_X + Emu(200000), top + Emu(900000),
                side_w - Emu(300000), big_card_h - Emu(950000), [
        "Isaac Sim 5.1 + scripted demo (B-press)",
        ("Contact-GraspNet", " — TF 2.12 venv, GPU inference"),
        ("IsaacBridge", " — vendored rclpy in Isaac Python 3.11"),
        "Publishes  /spot/state/observation",
        "Subscribes /spot/cmd/decision",
    ], size=11)

    # Arrow column
    arrow_x = MARGIN_X + side_w + Emu(60000)
    arrow_w = mid_w - Emu(120000)
    add_rounded(s, arrow_x + arrow_w // 4, top + Emu(550000),
                arrow_w // 2, Emu(280000), BLUE, corner=0.3)
    add_text(s, arrow_x + arrow_w // 4, top + Emu(550000),
             arrow_w // 2, Emu(280000), [
        {"text": "obs  →", "size": 11, "bold": True, "color": WHITE, "font": "Consolas"},
    ], align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
    add_rounded(s, arrow_x + arrow_w // 4, top + Emu(900000),
                arrow_w // 2, Emu(280000), ORANGE, corner=0.3)
    add_text(s, arrow_x + arrow_w // 4, top + Emu(900000),
             arrow_w // 2, Emu(280000), [
        {"text": "←  dec", "size": 11, "bold": True, "color": WHITE, "font": "Consolas"},
    ], align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
    add_text(s, arrow_x, top + Emu(1500000), arrow_w, Emu(600000), [
        [{"text": "ROS 2 Humble", "size": 11, "bold": True, "color": GRAY_TEXT}],
        [{"text": "CycloneDDS unicast", "size": 10, "color": GRAY_MID}],
        [{"text": "(cross-subnet)", "size": 10, "color": GRAY_MID}],
    ], align=PP_ALIGN.CENTER, v_padding=Pt(0))

    # Jetson
    j_x = MARGIN_X + side_w + mid_w
    add_card(s, j_x, top, side_w, big_card_h,
             bg=RGBColor(0xFF, 0xF1, 0xE6))
    card_title(s, j_x, top, side_w,
               "JETSON NX 16 GB   ·   192.168.2.140 (WiFi)",
               color=RGBColor(0xB5, 0x60, 0x1E))
    add_text(s, j_x + Emu(200000), top + Emu(550000),
             side_w - Emu(300000), Emu(400000), [
        [{"text": "Tegra T194  ·  6-core ARM  ·  JetPack 5.1.5",
          "size": 12, "bold": True, "color": GRAY_TEXT}],
    ], v_padding=Pt(0))
    add_bullets(s, j_x + Emu(200000), top + Emu(900000),
                side_w - Emu(300000), big_card_h - Emu(950000), [
        "spot_brain Docker container (always-on)",
        ("numpy EKF", " — same math, no JAX dependency"),
        ("kpi_logger_node", " — jtop SoC power every 100 ms"),
        "Writes logs/kpi_*.csv per grasp cycle",
        "--restart unless-stopped  ·  survives reboot",
    ], size=11)

    # Status pill
    add_status_pill(s, MARGIN_X, top + big_card_h + Emu(300000),
                    SLIDE_W - 2 * MARGIN_X, Emu(300000),
                    "Status: ✓ Done  ·  Weight 20 %  ·  Deadline 15 May 2026",
                    OK_GREEN)

    add_footer(s, "SPOT-LIFT  ·  KPI #2.3  ·  Cross-machine architecture", "6 / 13")


def slide_7_kpi_2_4(prs):
    s = prs.slides.add_slide(prs.slide_layouts[6])
    add_header(s, "KPI #2.4")
    add_title(s, HEADER_H + Emu(280000),
              [[{"text": "KPI 2.4 — ", "size": 30, "bold": True, "color": GRAY_TEXT},
                {"text": "Hardware-aware Optimisation",
                 "size": 30, "bold": True, "color": BLUE_DARK},
                {"text": "  (partial)", "size": 22, "color": GRAY_MID, "italic": True}]],
              subtitle="Four of five sub-claims complete; TF-TRT FP16 conversion remains.")

    top = HEADER_H + Emu(1500000)
    card_w = (SLIDE_W - 2 * MARGIN_X - Emu(220000)) // 2
    card_h = Emu(2700000)

    add_card(s, MARGIN_X, top, card_w, card_h, accent=OK_GREEN,
             bg=RGBColor(0xF1, 0xF8, 0xEC))
    card_title(s, MARGIN_X, top, card_w, "Completed (4 / 5)", color=OK_GREEN)
    add_bullets(s, MARGIN_X + Emu(200000), top + Emu(550000),
                card_w - Emu(300000), card_h - Emu(600000), [
        ("JAX backend selection", " (CPU / GPU) with JIT pre-warm cache to "
         "avoid first-call stall."),
        ("EKF throttle at 6 Hz", " — keeps physics callback under the 16 ms "
         "budget on both platforms."),
        ("VRAM coexistence guard", " for TF 2.12 (Contact-GraspNet) ↔ JAX 0.10 "
         "(EKF) sharing a 16 GB GPU."),
        ("numpy port for aarch64", " — eliminates JAX framework overhead on "
         "the edge device (no aarch64 wheel for Python 3.8 anyway)."),
    ], size=11)

    c2_x = MARGIN_X + card_w + Emu(220000)
    add_card(s, c2_x, top, card_w, card_h, accent=ORANGE,
             bg=RGBColor(0xFF, 0xF8, 0xE5))
    card_title(s, c2_x, top, card_w, "Remaining (1 / 5)",
               color=RGBColor(0xB0, 0x7A, 0x00))
    add_text(s, c2_x + Emu(200000), top + Emu(550000),
             card_w - Emu(300000), card_h - Emu(600000), [
        [{"text": "TF-TRT FP16 conversion of the Contact-GraspNet inference graph.",
          "size": 13, "bold": True, "color": GRAY_TEXT}],
        [{"text": "", "size": 6, "color": GRAY_TEXT}],
        [{"text": "Target: ", "size": 12, "color": GRAY_TEXT},
         {"text": "< 60 ms inference, ≥ 2× speedup",
          "size": 12, "bold": True, "color": GRAY_TEXT}],
        [{"text": "", "size": 6, "color": GRAY_TEXT}],
        [{"text": "Scheduled as a follow-up task.", "size": 11, "color": GRAY_TEXT}],
        [{"text": "Does NOT block KPI 2.5 — energy targets already exceeded.",
          "size": 11, "italic": True, "color": GRAY_MID}],
    ], v_padding=Pt(0))

    add_status_pill(s, MARGIN_X, top + card_h + Emu(300000),
                    SLIDE_W - 2 * MARGIN_X, Emu(300000),
                    "Status: ⚠ Partial (4/5)  ·  Weight 15 %  ·  Deadline 15 Jun 2026",
                    RGBColor(0xB0, 0x7A, 0x00))

    add_footer(s, "SPOT-LIFT  ·  KPI #2.4  ·  Hardware-aware optimisation", "7 / 13")


def slide_8_kpi_2_5_energy(prs):
    s = prs.slides.add_slide(prs.slide_layouts[6])
    add_header(s, "KPI #2.5")
    add_title(s, HEADER_H + Emu(280000),
              [[{"text": "KPI 2.5 — Energy: ", "size": 30, "bold": True, "color": GRAY_TEXT},
                {"text": "38 % reduction on edge", "size": 30, "bold": True, "color": OK_GREEN},
                {"text": "  (target ≥ 30 %)", "size": 22, "color": GRAY_MID, "italic": True}]],
              subtitle="10 grasp cycles per side. Same algorithm. Same convergence. Different hardware.")

    # KPI tiles top row
    top = HEADER_H + Emu(1500000)
    kpi_h = Emu(750000)
    kpi_w = (SLIDE_W - 2 * MARGIN_X - Emu(450000)) // 4
    gap = Emu(150000)
    add_kpi_tile(s, MARGIN_X, top, kpi_w, kpi_h,
                 "Mean SoC · NX", "4.77 W|jtop")
    add_kpi_tile(s, MARGIN_X + (kpi_w + gap), top, kpi_w, kpi_h,
                 "Mean CPU · Desktop", "8.44 W|est.")
    add_kpi_tile(s, MARGIN_X + (kpi_w + gap) * 2, top, kpi_w, kpi_h,
                 "Energy / cycle · NX", "161.8 J")
    add_kpi_tile(s, MARGIN_X + (kpi_w + gap) * 3, top, kpi_w, kpi_h,
                 "Energy saving", "38.0 %", headline=True)

    # Two charts side by side
    chart_top = top + kpi_h + Emu(280000)
    chart_w = (SLIDE_W - 2 * MARGIN_X - Emu(200000)) // 2
    chart_h = Emu(2700000)

    # Chart 1: Power comparison
    cd1 = CategoryChartData()
    cd1.categories = ["Desktop CPU", "Jetson NX"]
    cd1.add_series("Mean power (W)", (8.44, 4.77))
    cd1.add_series("Peak power (W)", (19.18, 5.39))
    chart1 = s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED,
                                MARGIN_X, chart_top, chart_w, chart_h, cd1).chart
    style_chart(chart1, title="Power draw (W) — lower is better")
    # Color the series
    plot = chart1.plots[0]
    plot.gap_width = 80
    s1 = plot.series[0]; s1.format.fill.solid(); s1.format.fill.fore_color.rgb = ORANGE
    s2 = plot.series[1]; s2.format.fill.solid(); s2.format.fill.fore_color.rgb = BLUE
    # Data labels
    plot.has_data_labels = True
    plot.data_labels.font.size = Pt(10)
    plot.data_labels.font.color.rgb = GRAY_TEXT

    # Chart 2: Energy per cycle
    cd2 = CategoryChartData()
    cd2.categories = ["Desktop CPU", "Jetson NX"]
    cd2.add_series("Energy / cycle (J)", (260.9, 161.8))
    chart2 = s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED,
                                MARGIN_X + chart_w + Emu(200000),
                                chart_top, chart_w, chart_h, cd2).chart
    style_chart(chart2, title="Energy per grasp (J) — 38 % saving on edge",
                has_legend=False)
    plot2 = chart2.plots[0]
    plot2.gap_width = 100
    # Color individual points
    series = plot2.series[0]
    series.format.fill.solid()
    series.format.fill.fore_color.rgb = ORANGE
    # Override second point to green
    try:
        pt = series.points[1]
        pt.format.fill.solid()
        pt.format.fill.fore_color.rgb = OK_GREEN
    except Exception:
        pass
    plot2.has_data_labels = True
    plot2.data_labels.font.size = Pt(11)
    plot2.data_labels.font.bold = True
    plot2.data_labels.font.color.rgb = GRAY_TEXT

    add_footer(s, "SPOT-LIFT  ·  KPI #2.5  ·  Energy efficiency",
               "8 / 13")


def slide_9_kpi_2_5_table(prs):
    s = prs.slides.add_slide(prs.slide_layouts[6])
    add_header(s, "KPI #2.5")
    add_title(s, HEADER_H + Emu(280000),
              [[{"text": "Apples-to-apples comparison",
                 "size": 30, "bold": True, "color": GRAY_TEXT}]],
              subtitle="All three official challenge KPIs are met or exceeded.")

    top = HEADER_H + Emu(1500000)
    n_rows = 7
    table_w = SLIDE_W - 2 * MARGIN_X
    table_h = Emu(2800000)
    tbl_shape = s.shapes.add_table(n_rows, 4, MARGIN_X, top, table_w, table_h)
    tbl = tbl_shape.table
    tbl.columns[0].width = Emu(4000000)
    tbl.columns[1].width = Emu(2200000)
    tbl.columns[2].width = Emu(2200000)
    tbl.columns[3].width = Emu(2800000)

    rows = [
        ["Metric", "Jetson NX", "Desktop", "Target / Result"],
        ["Mean SoC / CPU power",          "4.77 W",        "8.44 W",         "—"],
        ["Peak power",                     "5.39 W",        "19.18 W",        "—"],
        ["Mean wall time per cycle",       "34 s",          "31 s",           "Equivalent"],
        ["Mean energy per cycle",          "161.8 J",       "260.9 J",        "38 % reduction (≥ 30 % target) ✓"],
        ["Mass estimate (truth 0.10 kg)", "0.07 – 0.14 kg","0.07 – 0.20 kg", "~5 % delta ✓"],
        ["Decision throughput",            "78 / cycle",    "86 / cycle",     "Same logic"],
    ]
    for r_idx, row in enumerate(rows):
        for c_idx, val in enumerate(row):
            cell = tbl.cell(r_idx, c_idx); cell.text = ""
            if r_idx == 0:
                cell.fill.solid(); cell.fill.fore_color.rgb = RGBColor(0xE7, 0xEF, 0xFA)
            elif r_idx == 4:
                cell.fill.solid(); cell.fill.fore_color.rgb = RGBColor(0xF1, 0xF6, 0xFE)
            elif r_idx == 5:
                cell.fill.solid(); cell.fill.fore_color.rgb = RGBColor(0xF4, 0xF9, 0xEE)
            else:
                cell.fill.solid(); cell.fill.fore_color.rgb = WHITE
            p = cell.text_frame.paragraphs[0]
            p.alignment = PP_ALIGN.LEFT if c_idx == 0 else (
                PP_ALIGN.CENTER if r_idx == 0 else PP_ALIGN.RIGHT)
            run = p.add_run(); run.text = val
            run.font.name = "Calibri"
            run.font.size = Pt(12) if r_idx == 0 else Pt(11)
            if r_idx == 0:
                run.font.bold = True; run.font.color.rgb = BLUE_DARK
            elif r_idx == 4 and c_idx == 3:
                run.font.bold = True; run.font.color.rgb = OK_GREEN
            elif r_idx == 5 and c_idx == 3:
                run.font.bold = True; run.font.color.rgb = OK_GREEN
            else:
                run.font.color.rgb = GRAY_TEXT

    # Note card below
    note_top = top + table_h + Emu(200000)
    add_card(s, MARGIN_X, note_top, SLIDE_W - 2 * MARGIN_X,
             Emu(700000), accent=BLUE, bg=RGBColor(0xEE, 0xF3, 0xFB))
    add_text(s, MARGIN_X + Emu(200000), note_top + Emu(150000),
             SLIDE_W - 2 * MARGIN_X - Emu(400000), Emu(450000), [
        [{"text": "Note on latency: ", "size": 12, "bold": True, "color": BLUE_DARK},
         {"text": "the desktop is faster end-to-end due to WiFi RTT on the edge "
                  "side. With wired ethernet the latency gap closes; re-evaluation "
                  "scheduled for the final demo. Energy and accuracy targets are "
                  "independent of this.",
          "size": 11, "color": GRAY_TEXT}],
    ], v_padding=Pt(0))

    add_footer(s, "SPOT-LIFT  ·  KPI #2.5  ·  A/B comparison", "9 / 13")


def slide_10_ablation(prs):
    s = prs.slides.add_slide(prs.slide_layouts[6])
    add_header(s, "Ablation")
    add_title(s, HEADER_H + Emu(280000),
              [[{"text": "Does the Bayesian filter ", "size": 28, "bold": True, "color": GRAY_TEXT},
                {"text": "earn its keep?", "size": 28, "bold": True, "color": BLUE_DARK}]],
              subtitle="EKF vs naive threshold brain · 4 batches × 6 cycles on real NX hardware.")

    top = HEADER_H + Emu(1500000)

    # Left: chart — false positive rate
    chart_w = Emu(5400000)
    chart_h = Emu(3000000)
    cd = CategoryChartData()
    cd.categories = ["EKF\n(Bayesian)", "Naive\n(threshold)"]
    cd.add_series("False-positive rate (%)", (0, 17))
    chart = s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED,
                               MARGIN_X, top, chart_w, chart_h, cd).chart
    style_chart(chart, title="False-positive rate in clean cycles (lower is better)",
                has_legend=False)
    plot = chart.plots[0]
    plot.gap_width = 100
    series = plot.series[0]
    series.format.fill.solid(); series.format.fill.fore_color.rgb = OK_GREEN
    try:
        pt = series.points[1]
        pt.format.fill.solid(); pt.format.fill.fore_color.rgb = DANGER
    except Exception:
        pass
    plot.has_data_labels = True
    plot.data_labels.font.size = Pt(14)
    plot.data_labels.font.bold = True
    plot.data_labels.font.color.rgb = GRAY_TEXT
    plot.data_labels.number_format = '0"%"'

    # Right: KPI tiles + verdict card
    rc_x = MARGIN_X + chart_w + Emu(220000)
    rc_w = SLIDE_W - MARGIN_X - rc_x
    tile_h = Emu(750000)
    add_kpi_tile(s, rc_x, top, rc_w, tile_h,
                 "Energy cost of Bayes", "0 %|vs naive")
    add_kpi_tile(s, rc_x, top + tile_h + Emu(150000), rc_w, tile_h,
                 "EKF false positives", "0 / 12 cycles", ok=True)
    add_kpi_tile(s, rc_x, top + (tile_h + Emu(150000)) * 2, rc_w, tile_h,
                 "Naive false positives", "1 / 6 cycles", warn=True)

    # Verdict callout
    v_top = top + chart_h + Emu(200000)
    v_h = SLIDE_H - v_top - FOOTER_H - Emu(180000)
    add_card(s, MARGIN_X, v_top, SLIDE_W - 2 * MARGIN_X, v_h,
             accent=BLUE, bg=RGBColor(0xEE, 0xF3, 0xFB))
    card_title(s, MARGIN_X, v_top, SLIDE_W - 2 * MARGIN_X,
               "Verdict — the Bayesian filter pays for itself in correctness, not in compute.")
    add_text(s, MARGIN_X + Emu(200000), v_top + Emu(550000),
             SLIDE_W - 2 * MARGIN_X - Emu(400000), v_h - Emu(600000), [
        [{"text": "Both brains consume ~4.8 W on the NX (the EKF math is "
                  "dwarfed by Python + ROS callback overhead). EKF produces "
                  "smooth mass posteriors (0.11–0.20 kg) and zero false "
                  "positives in 12 cycles; naive jumps from 0.01 to 0.29 kg "
                  "and false-positives in 1 of 6 clean cycles — every 6th "
                  "grasp would trigger a spurious re-grasp in production.",
          "size": 12, "color": GRAY_TEXT}],
    ], v_padding=Pt(0))

    add_footer(s, "SPOT-LIFT  ·  Ablation EKF vs Naive", "10 / 13")


def slide_11_kpi_2_6(prs):
    s = prs.slides.add_slide(prs.slide_layouts[6])
    add_header(s, "KPI #2.6")
    add_title(s, HEADER_H + Emu(280000),
              [[{"text": "KPI 2.6 — ", "size": 30, "bold": True, "color": GRAY_TEXT},
                {"text": "Software Release (LTS-ready)",
                 "size": 30, "bold": True, "color": BLUE_DARK}]],
              subtitle="Containerised codebase + reproducible benchmarks + documentation are in place. Versioned SDK packaging remains.")

    top = HEADER_H + Emu(1500000)
    card_w = (SLIDE_W - 2 * MARGIN_X - Emu(220000)) // 2
    card_h = Emu(2700000)

    add_card(s, MARGIN_X, top, card_w, card_h, accent=OK_GREEN,
             bg=RGBColor(0xF1, 0xF8, 0xEC))
    card_title(s, MARGIN_X, top, card_w, "In place", color=OK_GREEN)
    add_bullets(s, MARGIN_X + Emu(200000), top + Emu(550000),
                card_w - Emu(300000), card_h - Emu(600000), [
        ("Containerised codebase.", " docker/Dockerfile.nx_brain + "
         "nx_build_brain.sh + nx_run_brain.sh."),
        ("Reproducible benchmarks.", " nx_run_kpi.sh, "
         "measure_desktop_brain_kpi.sh, nx_run_ablation.sh."),
        ("Configuration files.", " config/cyclonedds.xml (cross-machine ROS), "
         "URDF + USD assets."),
        ("Documentation.", " jetson_setup.md (12-section ops doc), "
         "jetson_port_plan.md, jetson.html dashboard, journal.md."),
    ], size=11)

    c2_x = MARGIN_X + card_w + Emu(220000)
    add_card(s, c2_x, top, card_w, card_h, accent=ORANGE,
             bg=RGBColor(0xFF, 0xF8, 0xE5))
    card_title(s, c2_x, top, card_w, "Remaining",
               color=RGBColor(0xB0, 0x7A, 0x00))
    add_text(s, c2_x + Emu(200000), top + Emu(550000),
             card_w - Emu(300000), card_h - Emu(600000), [
        [{"text": "Versioned SDK package", "size": 13, "bold": True, "color": GRAY_TEXT},
         {"text": " with semantic-versioning tag, CHANGELOG, and a frozen "
                  "API surface for the BrainIO Protocol.",
          "size": 13, "color": GRAY_TEXT}],
        [{"text": "", "size": 6, "color": GRAY_TEXT}],
        [{"text": "Scheduled for the final week before the 15 Aug 2026 deadline.",
          "size": 11, "italic": True, "color": GRAY_MID}],
    ], v_padding=Pt(0))

    add_status_pill(s, MARGIN_X, top + card_h + Emu(300000),
                    SLIDE_W - 2 * MARGIN_X, Emu(300000),
                    "Status: ⚠ In progress  ·  Weight 10 %  ·  Deadline 15 Aug 2026",
                    RGBColor(0xB0, 0x7A, 0x00))

    add_footer(s, "SPOT-LIFT  ·  KPI #2.6  ·  Software release", "11 / 13")


def slide_12_known_issues(prs):
    s = prs.slides.add_slide(prs.slide_layouts[6])
    add_header(s, "Known issues")
    add_title(s, HEADER_H + Emu(280000),
              [[{"text": "Known visual issues for the final demo",
                 "size": 28, "bold": True, "color": DANGER}]],
              subtitle="Do NOT affect KPI measurements (which use synthetic observations). "
                       "Pure animation polish for the recorded video.")

    top = HEADER_H + Emu(1500000)
    # 6 items as a clean table
    table_w = SLIDE_W - 2 * MARGIN_X
    table_h = Emu(3300000)
    tbl_shape = s.shapes.add_table(7, 3, MARGIN_X, top, table_w, table_h)
    tbl = tbl_shape.table
    tbl.columns[0].width = Emu(3500000)
    tbl.columns[1].width = Emu(3800000)
    tbl.columns[2].width = Emu(3900000)

    headers = ["Symptom", "Root cause", "Fix or workaround"]
    issues = [
        ("Cube hangs 6–9 cm in front of the claws instead of being inside them at GRASP/LIFT.",
         "Wrist-flipped pose (from reference video) has fngr xform offset ~[+0.33, +0.14, −0.09] m; CUBE_LOCAL_OFFSET doesn't fully compensate.",
         "Tune CUBE_LOCAL_OFFSET +0.36 → +0.40-0.42 forward, or hand-tune DESCEND el0/wr0 deltas."),
        ("wr0 joint lag ~0.5 rad in DESCEND/LIFT; gripper tilts ~30° from straight down.",
         "Likely Isaac PD controller slewing-rate clamp on the drive output.",
         "Tilt baseline captured at LIFT entry — EKF measures deviation, not raw tilt, avoiding false ABORT."),
        ("f1x jaw stays at -1.57 (max open) throughout the demo; never visibly closes.",
         "Unknown — drive saturation or Isaac articulation quirk.",
         "Contact-latched f1x = 0 written directly to joint position on proximity. Magnet handles lifting."),
        ("Cube flies away after DROP instead of falling into the bucket.",
         "FixedJoint propagates arm velocity to cube body; on release the velocity remains.",
         "stop_carrying_cube BEFORE zeroing velocities at DROP step 100. Partly works under fast arm motion."),
        ("15 s hard-kill watchdog occasionally fires mid-LIFT — looks like a freeze.",
         "Sim runs at 5–25 % real-time under load (recording + dashboard + GraspNet); 15 s wall budget is tight.",
         "Raise watchdog to 25–30 s, or tune phase durations to close faster."),
        ("NVIDIA SurfaceGripper never latches with this URDF.",
         "AttachPoint sits inside the fngr collision mesh; 6-axis raycasts all self-hit at 0.000 m.",
         "Custom FixedJoint magnet at GRASP — formed at current poses, no teleport."),
    ]
    # Header row
    for c_idx, h in enumerate(headers):
        cell = tbl.cell(0, c_idx); cell.text = ""
        cell.fill.solid(); cell.fill.fore_color.rgb = RGBColor(0xE7, 0xEF, 0xFA)
        p = cell.text_frame.paragraphs[0]; p.alignment = PP_ALIGN.LEFT
        run = p.add_run(); run.text = h
        run.font.name = "Consolas"; run.font.size = Pt(10); run.font.bold = True
        run.font.color.rgb = BLUE_DARK
    # Data rows
    for r_idx, (sym, cause, fix) in enumerate(issues, start=1):
        for c_idx, val in enumerate([sym, cause, fix]):
            cell = tbl.cell(r_idx, c_idx); cell.text = ""
            cell.fill.solid()
            cell.fill.fore_color.rgb = (
                RGBColor(0xFB, 0xE9, 0xE9) if c_idx == 0 else
                RGBColor(0xFF, 0xF8, 0xE5) if c_idx == 1 else
                RGBColor(0xF1, 0xF8, 0xEC)
            )
            p = cell.text_frame.paragraphs[0]; p.alignment = PP_ALIGN.LEFT
            run = p.add_run(); run.text = val
            run.font.name = "Calibri"; run.font.size = Pt(9)
            color = (DANGER if c_idx == 0 else
                     RGBColor(0xB0, 0x7A, 0x00) if c_idx == 1 else
                     OK_GREEN)
            run.font.color.rgb = color

    add_footer(s, "SPOT-LIFT  ·  Known issues (animation polish, not KPI blockers)",
               "12 / 13")


def slide_13_summary(prs):
    s = prs.slides.add_slide(prs.slide_layouts[6])
    add_header(s, "Summary")
    add_title(s, HEADER_H + Emu(280000),
              [[{"text": "Bayesian grasping at the edge — ", "size": 28, "bold": True, "color": GRAY_TEXT},
                {"text": "deployed, measured, defensible.",
                 "size": 28, "bold": True, "color": BLUE_DARK}]],
              subtitle=None)

    top = HEADER_H + Emu(1200000)
    n = 3
    card_w = (SLIDE_W - 2 * MARGIN_X - Emu(300000)) // n
    card_h = Emu(1750000)
    wins = [
        ("① 2-D EKF live",
         "Joint mass + stability filter with three-way decision gate. Closed-loop "
         "re-grasp on ABORT loads next-best Contact-GraspNet candidate — autonomous, "
         "not scripted.",
         "13 unit tests · 5 parity tests · validated against forced-slip"),
        ("② Edge deployment",
         "Brain runs on Jetson NX 16 GB inside Docker, talking to Isaac Sim on "
         "desktop over ROS 2 / CycloneDDS unicast. numpy port of the EKF "
         "bypasses the JAX-on-aarch64-Py3.8 wheel gap.",
         "12-section ops doc · --restart unless-stopped · cross-machine verified"),
        ("③ 38 % energy saving",
         "Same algorithm: NX 4.77 W vs desktop 8.44 W (conservative estimate). "
         "24-cycle ablation shows EKF matches naive on energy but gives 0 % "
         "false positives vs naive's 17 %.",
         "Live data in logs/kpi_*.csv · regenerable dashboard"),
    ]
    for i, (title_t, body, foot) in enumerate(wins):
        x = MARGIN_X + i * (card_w + Emu(150000))
        add_card(s, x, top, card_w, card_h, accent=OK_GREEN,
                 bg=RGBColor(0xF4, 0xF9, 0xEE))
        card_title(s, x, top, card_w, title_t)
        # Body text — give it more vertical room
        add_text(s, x + Emu(200000), top + Emu(550000),
                 card_w - Emu(300000), Emu(1000000), [
            {"text": body, "size": 11, "color": GRAY_TEXT},
        ], v_padding=Pt(0))
        # Footer line — push it lower so it doesn't overlap
        add_text(s, x + Emu(200000), top + card_h - Emu(380000),
                 card_w - Emu(300000), Emu(300000), [
            {"text": foot, "size": 9, "color": GRAY_MID, "font": "Consolas"},
        ], v_padding=Pt(0))

    # Bottom: status badges + thank-you
    badge_y = top + card_h + Emu(280000)
    badge_h = Emu(280000)
    badges = [
        ("✓ KPI #2.1 done", RGBColor(0xE9, 0xF4, 0xDE), OK_GREEN),
        ("✓ KPI #2.2 done", RGBColor(0xE9, 0xF4, 0xDE), OK_GREEN),
        ("✓ KPI #2.3 done", RGBColor(0xE9, 0xF4, 0xDE), OK_GREEN),
        ("⚠ KPI #2.4 partial", RGBColor(0xFF, 0xF4, 0xD6), RGBColor(0xB0, 0x7A, 0x00)),
        ("★ KPI #2.5 38 % saving", ORANGE, WHITE),
        ("⚠ KPI #2.6 in progress", RGBColor(0xFF, 0xF4, 0xD6), RGBColor(0xB0, 0x7A, 0x00)),
    ]
    bw = (SLIDE_W - 2 * MARGIN_X - Emu(600000)) // len(badges)
    for i, (txt, bg, fg) in enumerate(badges):
        x = MARGIN_X + Emu(300000) + i * (bw + Emu(60000))
        add_rounded(s, x, badge_y, bw, badge_h, bg, corner=0.5)
        add_text(s, x, badge_y, bw, badge_h, [
            {"text": txt, "size": 10, "bold": True, "color": fg, "font": "Consolas"},
        ], align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE, v_padding=Pt(0))

    # Thank-you line
    add_text(s, MARGIN_X, badge_y + badge_h + Emu(400000),
             SLIDE_W - 2 * MARGIN_X, Emu(500000), [
        [{"text": "Thank you.  Questions?",
          "size": 22, "bold": True, "color": BLUE_DARK}],
    ], align=PP_ALIGN.CENTER, v_padding=Pt(0))

    add_footer(s, "SPOT-LIFT  ·  Thank you", "13 / 13")


# =================================================================== #
def main():
    prs = Presentation()
    prs.slide_width = SLIDE_W
    prs.slide_height = SLIDE_H

    slide_1_title(prs)
    slide_2_overview(prs)
    slide_3_kpi_status(prs)
    slide_4_kpi_2_1(prs)
    slide_5_kpi_2_2(prs)
    slide_6_kpi_2_3_arch(prs)
    slide_7_kpi_2_4(prs)
    slide_8_kpi_2_5_energy(prs)
    slide_9_kpi_2_5_table(prs)
    slide_10_ablation(prs)
    slide_11_kpi_2_6(prs)
    slide_12_known_issues(prs)
    slide_13_summary(prs)

    out = Path(__file__).resolve().parents[1] / "docs/ppt/SPOT-LIFT_committee_2026-05-20.pptx"
    prs.save(str(out))
    print(f"wrote {out}  ({out.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
