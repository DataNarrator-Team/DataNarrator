from io import BytesIO
from pathlib import Path
import re
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from services.explanation_validation import display_decimal_places, format_display_number


INK = colors.HexColor("#393D38")
MUTED = colors.HexColor("#65665C")
RULE = colors.HexColor("#E9E3D9")
CHAMPAGNE = colors.HexColor("#F5EBDA")
AQUA = colors.HexColor("#E7F3F3")
WARM = colors.HexColor("#F9F1E6")
PAGE = colors.HexColor("#FCF8F0")
GOLD = colors.HexColor("#CDAE7A")
TURQUOISE = colors.HexColor("#52A8B4")
IVORY = colors.HexColor("#FFFDF9")
MARGIN = 44
WIDTH = A4[0] - 2 * MARGIN - 12
BOTTOM_MARGIN = 46
COMFORTABLE_BOTTOM = BOTTOM_MARGIN + 23
LOGO_PATH = Path(__file__).resolve().parents[2] / "frontend" / "public" / "logo.png"


class ReportTable(Table):
    def split(self, available_width, available_height):
        parts = super().split(available_width, available_height)
        if hasattr(self, "report_block"):
            for part in parts:
                part.report_block = self.report_block
        return parts


def report_styles(room=0):
    body = ParagraphStyle("Body", fontName="Helvetica", fontSize=10.5, leading=14, textColor=INK, spaceAfter=5)
    heading = ParagraphStyle("Section", parent=body, fontName="Helvetica-Bold", fontSize=15, leading=18,
                             spaceBefore=10 + 5 * room, spaceAfter=5 + 2 * room, keepWithNext=True)
    return {
        "body": body,
        "small": ParagraphStyle("Small", parent=body, fontSize=9, leading=12, textColor=MUTED, spaceAfter=3),
        "section": heading,
        "subhead": ParagraphStyle("Subhead", parent=heading, fontSize=11, leading=14, spaceBefore=4, spaceAfter=4),
        "summary": ParagraphStyle("Summary", parent=body, fontSize=12, leading=17),
        "value": ParagraphStyle("Value", parent=body, fontName="Helvetica-Bold", fontSize=21, leading=24, spaceAfter=2),
        "long_value": ParagraphStyle("LongValue", parent=body, fontName="Helvetica-Bold", fontSize=12, leading=15, spaceAfter=3),
        "metric_label": ParagraphStyle("MetricLabel", parent=body, fontName="Helvetica-Bold",
                                      fontSize=9, leading=12, spaceAfter=1),
    }


def report_text(value, style):
    return Paragraph(escape(str(value)).replace("\n", "<br/>"), style)


def add_report_header(story, dataset_name, created_at, record_count, styles):
    count = f"{record_count:,}" if type(record_count) is int and record_count >= 0 else "Unavailable"
    date = str(created_at).split(" ")[0].split("T")[0]
    fields = [("Dataset", dataset_name), ("Analysis date", date), ("Records analyzed", count)]
    row = [[report_text(label.upper(), styles["small"]), report_text(value, styles["body"])] for label, value in fields]
    metadata = Table([row], colWidths=[WIDTH * 0.52, WIDTH * 0.24, WIDTH * 0.24])
    metadata.setStyle(TableStyle([
        ("LINEBELOW", (0, 0), (-1, -1), 0.7, RULE), ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 12), ("TOPPADDING", (0, 0), (-1, -1), 8),
    ]))
    story.append(metadata)


def report_panel(content, width, background, padding=6, accent=None, height=None):
    panel = ReportTable([[content]], colWidths=[width], rowHeights=[height], splitInRow=1)
    commands = [("BACKGROUND", (0, 0), (-1, -1), background),
                ("LEFTPADDING", (0, 0), (-1, -1), padding),
                ("RIGHTPADDING", (0, 0), (-1, -1), padding),
                ("TOPPADDING", (0, 0), (-1, -1), padding),
                ("BOTTOMPADDING", (0, 0), (-1, -1), padding)]
    if any(isinstance(item, Image) and item.hAlign == "CENTER" for item in content):
        commands.append(("ALIGN", (0, 0), (-1, -1), "CENTER"))
    if accent:
        commands.append(("LINEBEFORE", (0, 0), (0, -1), 2, accent))
    panel.setStyle(TableStyle(commands))
    return panel


def add_report_metrics(story, metrics, styles, room=0):
    if not metrics:
        return
    story.append(report_text("Key Performance Indicators", styles["section"]))
    columns = 4 if len(metrics) == 4 else min(3, len(metrics))
    gap = 9 + 3 * room
    padding = 5 + 3 * room
    width = (WIDTH - gap * (columns - 1)) / columns
    cards = []
    for metric in metrics:
        value = str(metric.get("value", ""))
        category = re.fullmatch(r"(.+) \(([-+]?\d[\d,.]*%?)\)", value)
        context = [report_text(category[1], styles["small"])] if category else []
        if category:
            value = category[2]
        value_style = styles["long_value"] if len(value) > 22 else styles["value"]
        group = metric.get("group")
        accent = TURQUOISE if type(group) is int and group % 2 else GOLD
        content = [report_text(metric.get("label", ""), styles["metric_label"]),
                   report_text(value, value_style), *context,
                   report_text(metric.get("badge", ""), styles["small"])]
        cards.append((content, accent))
    for index in range(0, len(cards), columns):
        group = cards[index:index + columns]
        height = max(report_panel(content, width, IVORY, padding=padding).wrap(width, 1000)[1] for content, _ in group)
        row = []
        for content, accent in group:
            card = report_panel(content, width, IVORY, padding=padding, height=height)
            card.setStyle(TableStyle([
                ("ROUNDEDCORNERS", [5, 5, 0, 0]),
                ("BOX", (0, 0), (-1, -1), 0.6, RULE),
                ("LINEBELOW", (0, 0), (-1, -1), 2.4, accent),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]))
            row.extend([card, ""])
        story.append(panel_grid([row[:-1]], [width, gap] * (len(group) - 1) + [width]))
        if index + columns < len(cards):
            story.append(Spacer(1, 5 + 3 * room))


def panel_grid(rows, widths, backgrounds=None):
    table = ReportTable(rows, colWidths=widths, hAlign="LEFT")
    table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
    ]))
    if backgrounds:
        for index, color in enumerate(backgrounds):
            table.setStyle(TableStyle([
                ("BACKGROUND", (0, index), (0, index), color),
                ("BACKGROUND", (2, index), (2, index), color),
            ]))
    return table


def chart_heading(chart, number, styles):
    visualization = chart["visualization"]
    kind = visualization["visualization_type"]
    interval = visualization.get("time_interval")
    aggregation = visualization.get("aggregation_label")
    detail = " ".join(value for value in (interval.title() if interval else None, aggregation) if value)
    if not detail:
        detail = kind.replace("_chart", "").replace("_", " ").title()
    columns = ", ".join(column.replace("_", " ") for column in chart["selected_columns"])
    heading = [
        report_text(f'{number:02d}  {chart.get("purpose") or "Visualization"}', styles["subhead"]),
        report_text(f"{detail}  /  {columns}", styles["small"]),
    ]
    if visualization.get("coverage_note"):
        heading.append(report_text(visualization["coverage_note"], styles["small"]))
    return heading


def chart_image(buffer, width, height, centered=False):
    buffer.seek(0)
    image = Image(buffer, width=width, height=height, kind="proportional")
    image.hAlign = "CENTER" if centered else "LEFT"
    return image


def category_values(chart, styles):
    visualization = chart["visualization"]
    kind = visualization["visualization_type"]
    if kind == "frequency_bar_chart":
        group = visualization["charts"][0]
        rows = [(row["category"], row["count"]) for row in group["data"]]
        value_label = "Count"
    elif kind in {"vertical_bar_chart", "horizontal_bar_chart", "lollipop_chart"}:
        rows = [(row["category"], row["value"]) for row in visualization["data"]]
        # Short comparison charts already print every category and its exact value.
        if len(rows) <= 12:
            return []
        value_label = visualization.get("aggregation_label", "Value")
    else:
        return []
    if not rows:
        return []
    places = display_decimal_places(value for _, value in rows)
    table = ReportTable(
        [["Category", value_label]] + [[report_text(name, styles["small"]), report_text(format_display_number(value, places), styles["small"])]
                                      for name, value in rows],
        colWidths=[WIDTH * 0.76, WIDTH * 0.24], repeatRows=1,
    )
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), AQUA), ("TEXTCOLOR", (0, 0), (-1, -1), INK),
        ("LINEBELOW", (0, 0), (-1, -1), 0.35, RULE), ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))
    return [table]


def group_report_findings(charts, findings):
    by_chart = [[] for _ in charts]
    remaining = []
    for finding in findings:
        scope = finding.get("scope")
        goal_id = finding.get("goal_id")
        matches = [index for index, chart in enumerate(charts) if (
            chart.get("goal_id") == goal_id if goal_id else
            scope and scope == " \u00b7 ".join(chart["selected_columns"])
        )]
        if len(matches) == 1:
            by_chart[matches[0]].append(finding)
        elif not goal_id and not scope and len(charts) == 1:
            by_chart[0].append(finding)
        else:
            remaining.append(finding)
    return by_chart, remaining


def report_finding(finding, styles):
    content = [report_text(finding.get("title", ""), styles["subhead"]),
               report_text(finding.get("takeaway", ""), styles["body"])]
    if finding.get("meaning"):
        content.append(Paragraph("<b>Meaning:</b> " + escape(str(finding["meaning"])), styles["body"]))
    return content


def compact_chart(chart, findings, flexible=False):
    return chart.get("compact") and len(findings) <= 1 and all(
        sum(len(str(item.get(field, ""))) for field in ("title", "takeaway", "meaning")) <= (540 if flexible else 275)
        for item in findings
    )


def chart_panel(chart, number, images, findings, width, styles, room):
    sections = [report_panel(chart_heading(chart, number, styles), width, AQUA),
                report_panel(images, width, IVORY)]
    for finding in findings:
        sections.append(report_panel(report_finding(finding, styles), width, WARM, padding=6 + 3 * room))
    return sections


def add_report_charts(story, charts, findings, styles, room=0, flexible=False):
    if not charts:
        return
    index = 0
    while index < len(charts):
        chart = charts[index]
        following = charts[index + 1] if index + 1 < len(charts) else None
        heading = [report_text("Visual Analysis", styles["section"])] if index == 0 else []
        if compact_chart(chart, findings[index], flexible) and following and compact_chart(following, findings[index + 1], flexible):
            half_width = (WIDTH - 20) / 2
            panels = []
            for offset, item in enumerate([chart, following]):
                images = [chart_image(item["images"][0], half_width - 12, 131 + 24 * room)]
                panels.append(chart_panel(item, index + offset + 1, images, findings[index + offset], half_width, styles, room))
            backgrounds = [AQUA, IVORY, WARM]
            rows = [
                [panels[0][row] if row < len(panels[0]) else "", "",
                 panels[1][row] if row < len(panels[1]) else ""]
                for row in range(max(map(len, panels)))
            ]
            pair = panel_grid(rows, [half_width, 20, half_width], backgrounds)
            story.append(KeepTogether(heading + [pair]))
            index += 2
        else:
            width = WIDTH * 0.72 if chart.get("compact") else WIDTH - 12
            values = category_values(chart, styles)
            kind = chart["visualization"]["visualization_type"]
            height = {"horizontal_bar_chart": 215, "vertical_bar_chart": 220, "stacked_proportional_bar": 185}.get(kind, 175)
            if kind != "stacked_proportional_bar":
                height += 24 * room
            centered = kind in {"horizontal_bar_chart", "vertical_bar_chart"}
            images = [chart_image(buffer, width, height, centered) for buffer in chart["images"]]
            block = chart_panel(chart, index + 1, images[:1], findings[index][:1], WIDTH, styles, room)
            story.append(KeepTogether(heading + block))
            story.extend(report_panel([image], WIDTH, IVORY) for image in images[1:])
            for finding in findings[index][1:]:
                story.append(report_panel(report_finding(finding, styles), WIDTH, WARM, padding=6 + 3 * room))
            story.extend(values)
            index += 1
        story.append(Spacer(1, 8 + 2 * room))


def add_report_findings(story, findings, narrative, styles, room=0):
    if findings:
        heading = [report_text("Additional Findings", styles["section"])]
        for finding in findings:
            story.append(KeepTogether(heading + [report_panel(report_finding(finding, styles), WIDTH, WARM, padding=6 + 3 * room)]))
            heading = []
    if narrative.get("next_step"):
        story.append(report_text("Suggested Next Step", styles["section"]))
        story.append(report_panel([report_text(narrative["next_step"], styles["body"])], WIDTH, CHAMPAGNE,
                                  padding=6 + 2 * room, accent=GOLD))


def report_footer(canvas, doc):
    page_width, _ = doc.pagesize
    canvas.saveState()
    canvas.setStrokeColor(GOLD)
    canvas.line(MARGIN, 35, page_width - MARGIN, 35)
    canvas.setStrokeColor(TURQUOISE)
    canvas.line(MARGIN, 35, MARGIN + 34, 35)
    canvas.setFillColor(MUTED)
    canvas.setFont("Helvetica", 9)
    canvas.drawString(MARGIN, 21, "Generated by DataNarrator")
    canvas.drawRightString(page_width - MARGIN, 21, f"Page {doc.page}")
    canvas.restoreState()


def report_page(canvas, doc):
    width, height = doc.pagesize
    first = doc.page == 1
    band = 58 if first else 38
    canvas.saveState()
    canvas.setFillColor(PAGE)
    canvas.rect(0, 0, width, height, fill=1, stroke=0)
    canvas.setFillColor(CHAMPAGNE)
    canvas.rect(0, height - band, width, band, fill=1, stroke=0)
    canvas.setFillColor(GOLD)
    canvas.rect(MARGIN, height - band, 32, 2, fill=1, stroke=0)
    canvas.setStrokeColor(TURQUOISE)
    canvas.line(width - 88, height - band + 8, width - 52, height - 8)
    canvas.setStrokeColor(GOLD)
    for offset in (16, 32):
        canvas.line(width - 88 + offset, height - band + 8, width - 52 + offset, height - 8)
    if first:
        if LOGO_PATH.is_file():
            canvas.drawImage(str(LOGO_PATH), MARGIN, height - 42, 33, 29, preserveAspectRatio=True, mask="auto")
        canvas.setFillColor(INK)
        canvas.setFont("Helvetica-Bold", 10)
        canvas.drawString(MARGIN + 43, height - 20, "DataNarrator")
        canvas.setFillColor(MUTED)
        canvas.setFont("Helvetica", 9)
        canvas.drawString(MARGIN + 117, height - 20, "Analytics Report")
        canvas.setFillColor(INK)
        canvas.setFont("Helvetica-Bold", 20)
        canvas.drawString(MARGIN + 43, height - 43, "Dataset Analysis Report")
    else:
        canvas.setFillColor(INK)
        canvas.setFont("Helvetica-Bold", 11)
        canvas.drawString(MARGIN, height - 23, "DataNarrator")
        canvas.setFont("Helvetica", 10)
        canvas.drawString(MARGIN + 78, height - 23, "Dataset Analysis Report")
    canvas.restoreState()
    report_footer(canvas, doc)


class ReportLayout(SimpleDocTemplate):
    """Record the space used and which blocks were drawn on each page."""

    def beforeDocument(self):
        self.page_bottoms = {}
        self.block_pages = {}

    def afterFlowable(self, flowable):
        block = getattr(flowable, "report_block", None)
        if block is not None:
            self.block_pages.setdefault(block, set()).add(self.page)
        if not isinstance(flowable, Spacer) and getattr(self.frame, "_y", None) is not None:
            self.page_bottoms[self.page] = self.frame._y


def report_story(dataset_name, created_at, metrics, charts, narrative, record_count, room, flexible):
    styles = report_styles(room)
    story = [Spacer(1, 13)]
    add_report_header(story, dataset_name, created_at, record_count, styles)
    if narrative.get("summary"):
        story.append(report_text("Executive Summary", styles["section"]))
        summary = [report_text(narrative["summary"], styles["summary"])]
        source = {"AI": "AI Generated", "Rule-Based Fallback": "Statistical Fallback",
                  "Mixed": "AI Insights / Statistical Fallback"}.get(str(narrative.get("source")))
        if source:
            summary.append(report_text(source, styles["small"]))
        story.append(report_panel(summary, WIDTH, AQUA, padding=6 + 4 * room, accent=TURQUOISE))
    add_report_metrics(story, metrics, styles, room)
    grouped, remaining = group_report_findings(charts, narrative.get("findings", []))
    add_report_charts(story, charts, grouped, styles, room, flexible)
    add_report_findings(story, remaining, narrative, styles, room)
    return story


def render_report(dataset_name, created_at, metrics, charts, narrative, record_count, room, flexible=False,
                  block_spacing=None):
    buffer = BytesIO()
    document = ReportLayout(buffer, pagesize=A4, rightMargin=MARGIN, leftMargin=MARGIN,
                            topMargin=47, bottomMargin=BOTTOM_MARGIN, title="DataNarrator Dataset Analysis Report")
    args = (dataset_name, created_at, metrics, charts, narrative, record_count)
    story = report_story(*args, room, flexible)
    if block_spacing:
        for amount in set(block_spacing.values()):
            variant = report_story(*args, amount, flexible)
            for index, value in block_spacing.items():
                if value == amount:
                    story[index] = variant[index]
    for index, block in enumerate(story):
        block.report_block = index
        if isinstance(block, KeepTogether):
            for child in block._content:
                child.report_block = index
    document.build(story, onFirstPage=report_page, onLaterPages=report_page)
    buffer.seek(0)
    return buffer, document


def generate_pdf_report(dataset_name, created_at, metrics, charts, narrative, *, record_count=None):
    args = (dataset_name, created_at, metrics, charts, narrative, record_count)
    compact, end = render_report(*args, room=0)
    flexible = False
    if end.page > 1 and any(
        chart.get("compact") and following.get("compact")
        for chart, following in zip(charts, charts[1:])
    ):
        alternate, alternate_end = render_report(*args, room=0, flexible=True)
        if alternate_end.page < end.page:
            compact, end, flexible = alternate, alternate_end, True
    block_spacing = {}
    for page, bottom in end.page_bottoms.items():
        room = min(2, (bottom - COMFORTABLE_BOTTOM) / 48)
        if room <= 0:
            continue
        page_blocks = [index for index, pages in end.block_pages.items() if pages == {page}]
        for amount in (room, room / 2):
            candidate = {**block_spacing, **dict.fromkeys(page_blocks, amount)}
            expanded, layout = render_report(*args, room=0, flexible=flexible, block_spacing=candidate)
            # Reject expansion that moves content or comes too close to the footer.
            if (layout.page == end.page and layout.block_pages == end.block_pages
                    and layout.page_bottoms.get(page, 0) >= COMFORTABLE_BOTTOM):
                compact, block_spacing = expanded, candidate
                break
    return compact
