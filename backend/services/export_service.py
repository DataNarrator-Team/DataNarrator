from io import BytesIO
import re

from PIL import Image

from services.analysis_service import prepare_analysis_data
from services.dataset_service import read_saved_dataset
from services.pdf_service import IVORY
from services.visualization_service import execute_visualization, generate_visualization_png

COMPARISON_CHARTS = {"vertical_bar_chart", "horizontal_bar_chart", "lollipop_chart"}


def resolve_export_charts(metadata, selections, file_path, require_all=True):
    """Resolve chart choices using their saved goal scope, with no AI calls."""
    if not isinstance(selections, list) or not selections:
        raise ValueError("Select at least one chart to export.")
    saved_charts = {chart["chart_id"]: chart for chart in metadata.get("charts", [])}
    chosen = []
    seen = set()
    for selection in selections:
        if not isinstance(selection, dict) or type(selection.get("chart_id")) is not int:
            raise ValueError("Invalid chart selection.")
        chart_id = selection["chart_id"]
        kind = selection.get("visualization_type")
        chart = saved_charts.get(chart_id)
        if chart_id in seen or chart is None or kind not in chart["visualization_options"]:
            raise ValueError("Each chart must be included once with a supported visualization.")
        if not chart.get("selected_columns"):
            raise ValueError("Run the analysis again to export its chart data.")
        seen.add(chart_id)
        chosen.append((chart, kind))
    if require_all and seen != saved_charts.keys():
        raise ValueError("Include every Storyboard chart in the export.")

    dataframe = None
    columns = list(dict.fromkeys(column for chart, _ in chosen for column in chart["selected_columns"]))
    exported = []
    for chart, kind in chosen:
        saved_data = chart.get("visualization")
        saved_kind = saved_data.get("visualization_type") if saved_data else None
        shared_comparison = saved_kind in COMPARISON_CHARTS and kind in COMPARISON_CHARTS
        if saved_data and (
            kind == saved_kind or shared_comparison or kind in {"line_chart", "area_chart", "step_line_chart"}
        ):
            visualization = {**saved_data, "visualization_type": kind}
        else:
            if dataframe is None:
                dataframe = read_saved_dataset(file_path)
                if dataframe is None:
                    raise ValueError("The analyzed dataset could not be read.")
                dataframe = prepare_analysis_data(dataframe, columns)
            visualization, error = execute_visualization(dataframe, chart["selected_columns"], kind)
            if error:
                raise ValueError(error)
        if kind in COMPARISON_CHARTS:
            visualization = {**visualization, "data": sorted(
                visualization["data"], key=lambda row: row["value"], reverse=True
            )}
        elif kind in {"pie_chart", "donut_chart", "frequency_bar_chart"}:
            visualization = {**visualization, "charts": [
                {**group, "data": sorted(group["data"], key=lambda row: row["count"], reverse=True)}
                for group in visualization["charts"]
            ]}
        elif kind == "stacked_proportional_bar":
            visualization = {**visualization, "data": sorted(
                visualization["data"], key=lambda row: row["percentage"], reverse=True
            )}
        chart_columns = chart["selected_columns"]
        if "category_column" in visualization and "value_column" in visualization:
            chart_columns = [visualization["category_column"], visualization["value_column"]]
        exported.append({**chart, "selected_columns": chart_columns, "visualization": visualization})
    return exported


DEFAULT_PALETTE = {
    "primary": "#2563eb",
    "secondary": "#f97316",
    "series": ["#2563eb", "#f97316", "#38bdf8", "#fbbf24", "#94a3b8"],
}


def export_palette(value):
    if not isinstance(value, dict):
        return DEFAULT_PALETTE
    primary, secondary, series = value.get("primary"), value.get("secondary"), value.get("series")
    if not isinstance(series, list) or not 2 <= len(series) <= 8:
        return DEFAULT_PALETTE
    if not all(isinstance(color, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", color)
               for color in [primary, secondary, *series]):
        return DEFAULT_PALETTE
    return {"primary": primary, "secondary": secondary, "series": series}


def png_chart_rows(charts):
    """Pair neighboring charts when both have short labels and compact axes."""
    rows = []
    for chart in charts:
        payload = chart["visualization"]
        kind = payload["visualization_type"]
        panels = payload.get("histograms") or payload.get("curves") or [payload]
        category_rows = payload["charts"][0]["data"] if payload.get("charts") else payload.get("data", [])
        labels = [str(row["category"]) for row in category_rows if "category" in row]
        wide = kind in {"line_chart", "area_chart", "step_line_chart", "horizontal_bar_chart", "stacked_proportional_bar"}
        fits_pair = not wide and len(panels) == 1 and len(labels) <= 12 and all(len(label) <= 24 for label in labels)
        if fits_pair and rows and rows[-1][0] and len(rows[-1][1]) == 1:
            rows[-1][1].append(chart)
        else:
            rows.append((fits_pair, [chart]))
    return [row for _, row in rows]


def render_export_charts(charts, palette=None, for_pdf=False, png_width=8.8):
    palette = export_palette(palette)
    for chart in charts:
        payload = chart["visualization"]
        title = chart.get("purpose") or "Visualization"
        # The Storyboard shows each histogram or density curve in its own panel.
        panels = payload.get("histograms") or payload.get("curves")
        compact = for_pdf and payload["visualization_type"] in {
            "pie_chart", "donut_chart", "frequency_histogram", "density_area_curve"
        } and (not panels or len(panels) == 1)
        options = {"palette": palette, "compact": compact, "show_title": not for_pdf}
        if for_pdf:
            options["background"] = IVORY.hexval().replace("0x", "#")
        else:
            options["png_width"] = png_width
        if panels:
            key = "histograms" if "histograms" in payload else "curves"
            images = [generate_visualization_png({**payload, key: [panel]}, title, **options) for panel in panels]
        else:
            images = [generate_visualization_png(payload, title, **options)]
        yield {**chart, "images": images, "compact": compact}


def combine_chart_images(charts, palette=None):
    image_buffers = []
    for row in png_chart_rows(charts):
        width = 5.2 if len(row) == 2 else 10.6
        rendered = render_export_charts(row, palette, png_width=width)
        if len(row) == 2:
            image_buffers.append([chart["images"][0] for chart in rendered])
        else:
            image_buffers.extend([buffer] for chart in rendered for buffer in chart["images"])
    if len(image_buffers) == 1 and len(image_buffers[0]) == 1:
        return image_buffers[0][0]

    rows = [[Image.open(buffer) for buffer in row] for row in image_buffers]
    spacing = 36
    row_widths = [sum(image.width for image in row) + spacing * (len(row) - 1) for row in rows]
    row_heights = [max(image.height for image in row) for row in rows]
    width = max(row_widths)
    height = sum(row_heights) + spacing * (len(rows) - 1)
    result = Image.new("RGB", (width, height), "white")
    top = 0
    for row, row_width, row_height in zip(rows, row_widths, row_heights):
        left = (width - row_width) // 2
        for image in row:
            result.paste(image, (left, top))
            left += image.width + spacing
            image.close()
        top += row_height + spacing
    buffer = BytesIO()
    result.save(buffer, format="PNG", dpi=(300, 300))
    buffer.seek(0)
    return buffer
