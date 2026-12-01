"""Compile multi-sheet layouts with native report regions and cell properties."""

import base64
import re
from pathlib import Path

from report_config import UUID, field_name, keys, matches, number, print_settings, read_json, scalar, text


ADDRESS = re.compile(r"([A-Za-z]{1,3})([1-9][0-9]{0,4})")
COLOR = re.compile(r"#[0-9a-fA-F]{6}")
MODES = ("list", "group", "groupRight", "customGroup", "dynamic")
CELL_PROPERTIES = "v f fs bl it fc bg ht vt tb ct un cl sinoDataExpansion sinoCellLinks sinoDictionary sinoCellType sinoCellValue sinoRuntimeInput"
IMAGE_TYPES = {".png": "png", ".jpg": "jpeg", ".jpeg": "jpeg", ".gif": "gif", ".webp": "webp"}


def address(value):
    match = ADDRESS.fullmatch(value) if isinstance(value, str) else None
    if not match:
        raise ValueError("单元格地址应使用 A1 格式")
    column = 0
    for letter in match[1].upper():
        column = column * 26 + ord(letter) - ord("A") + 1
    row = int(match[2])
    if row > 50_000 or column > 1000:
        raise ValueError("工作表单元格地址超出范围")
    return row - 1, column - 1


def area(value):
    parts = value.split(":") if isinstance(value, str) else ()
    if len(parts) not in (1, 2):
        raise ValueError("区域应使用 A1:B2 格式")
    (r, c), (last_row, last_col) = address(parts[0]), address(parts[-1])
    if (last_row < r or last_col < c or (last_row - r + 1) * (last_col - c + 1) > 200_000):
        raise ValueError("工作表区域超出范围")
    return r, c, last_row, last_col


def worksheet_cell(value):
    if scalar(value):
        return {"v": value}
    if not keys(value, CELL_PROPERTIES + " bind mode"):
        raise ValueError("工作表单元格格式无效")
    value = dict(value)
    if "bind" in value:
        binding = value.pop("bind")
        mode = value.pop("mode", "list")
        source, sep, field = binding.partition("[].") if isinstance(binding, str) else ("", "", "")
        if (not sep or not field_name(source) or not field_name(field) or mode not in MODES or "v" in value or "f" in value):
            raise ValueError("绑定请使用数据集[].字段，并为交叉表或分组指定扩展模式")
        expression = field if mode == "list" else f"{mode}({field})"
        value["v"] = "{{" + source + "[]." + expression + "}}"
    if "mode" in value or ("v" in value and not scalar(value["v"])) or ("f" in value and (not text(value["f"], 4000) or not value["f"].startswith("="))):
        raise ValueError("单元格值或公式无效")
    return value


def merge_regions(values):
    if not isinstance(values, list) or len(values) > 1000:
        raise ValueError("工作表最多配置1000个合并区域")
    occupied, result = set(), {}
    for entry in values:
        r, c, last_row, last_col = area(entry)
        if (r, c) == (last_row, last_col):
            raise ValueError("合并区域至少包含两个单元格")
        coords = {(row, col) for row in range(r, last_row + 1) for col in range(c, last_col + 1)}
        if occupied & coords or len(occupied) + len(coords) > 200_000:
            raise ValueError("合并区域重叠或超出容量")
        occupied.update(coords)
        result[f"{r}_{c}"] = {"r": r, "c": c, "rs": last_row - r + 1, "cs": last_col - c + 1}
    return result


def read_report_spec(config):
    spec = read_json(config, 4_500_000)
    if not isinstance(spec, dict) or not isinstance(spec.get("sheets"), list):
        return spec
    base = Path(config).resolve().parent
    if "chartPresetsFile" in spec:
        filename = spec.pop("chartPresetsFile")
        if not isinstance(filename, str) or not filename.strip() or "chartPresets" in spec:
            raise ValueError("请提供有效的 chartPresetsFile")
        presets = read_json(base / filename)
        if not isinstance(presets, dict) or not isinstance(presets.get("items"), list):
            raise ValueError("图表预设文件无效，请重新获取")
        spec["chartPresets"] = presets["items"]
    if "backdrop" in spec:
        spec["backdrop"] = local_image(base, spec["backdrop"])
    for sheet in spec["sheets"]:
        if isinstance(sheet, dict) and isinstance(sheet.get("images"), list):
            sheet["images"] = [local_image(base, item) for item in sheet["images"]]
    return spec


def local_image(base, image):
    if not isinstance(image, dict) or "file" not in image:
        return image
    if "src" in image or not isinstance(image["file"], str) or not image["file"].strip():
        raise ValueError("请在图片配置中选择本地 file 或 src")
    path = base / image["file"]
    mime = IMAGE_TYPES.get(path.suffix.lower())
    if not mime:
        raise ValueError("报表图片支持 PNG、JPEG、GIF 和 WebP 文件")
    with path.open("rb") as stream:
        content = stream.read(750_001)
    if not content or len(content) > 750_000:
        raise ValueError("请提供不超过750KB的报表图片")
    if not {"png": content.startswith(b"\x89PNG\r\n\x1a\n"), "jpeg": content.startswith(b"\xff\xd8"),
            "gif": content.startswith((b"GIF87a", b"GIF89a")), "webp": content.startswith(b"RIFF") and content[8:12] == b"WEBP"}[mime]:
        raise ValueError("报表图片格式与扩展名不一致")
    value = {key: item for key, item in image.items() if key != "file"}
    return {**value, "src": f"data:image/{mime};base64," + base64.b64encode(content).decode("ascii")}


def workbook_charts(values, presets, prefix):
    if not isinstance(values, list) or len(values) > 100:
        raise ValueError("每个工作表最多配置100张图表")
    charts = []
    fields = "categoryField valueField seriesField xField yField sizeField sourceField targetField longitudeField latitudeField"
    defaults = dict(zip(fields.split(), ("name", "value", "series", "x", "y", "size", "source", "target", "longitude", "latitude")))
    for position, chart in enumerate(values, 1):
        if not isinstance(chart, dict):
            raise ValueError("图表配置无效")
        if "presetId" not in chart:
            charts.append(chart)
            continue
        if not keys(chart, "presetId id title anchor width height source fields links") or not isinstance(chart.get("presetId"), str):
            raise ValueError("请填写图表预设和锚点")
        preset = presets.get(chart["presetId"])
        if not preset:
            raise ValueError(f"缺少图表预设 {chart['presetId']}，请用 chart-presets 获取")
        name = chart.get("title", preset["label"])
        row, column = address(chart.get("anchor", "A1"))
        width, height = chart.get("width", 650), chart.get("height", 350)
        source, mappings = chart.get("source", ""), chart.get("fields", {})
        if (not text(name, 120) or not number(width) or not number(height) or not 40 <= width <= 4000 or not 40 <= height <= 4000
                or not isinstance(source, str) or len(source) > 200 or not keys(mappings, fields)
                or any(not field_name(field) for field in mappings.values())):
            raise ValueError("图表标题、尺寸或绑定字段无效")
        option = {**preset["option"], "title": {"text": name.strip(), "left": "center"}}
        charts.append({"id": chart.get("id", f"{prefix}-chart-{position}"), "name": name.strip(), "preset": preset["id"],
                       "row": row, "column": column, "width": width, "height": height, "offsetX": 0, "offsetY": 0, "zIndex": position,
                       "option": option, "data": {**defaults, **mappings, "mode": "report" if source else "static", "source": source,
                                                   "refresh": False, "intervalSeconds": 5},
                       "background": {"enabled": True, "color": "#ffffff", "image": ""}, "links": chart.get("links", [])})
    return charts


def worksheet(spec, request, index, presets):
    if not keys(spec, "name rows cells merges columnWidths rowHeights loops charts regions pageBreaks images freeze") or not text(spec.get("name"), 31):
        raise ValueError("工作表名称或结构无效")
    rows, addressed = spec.get("rows", []), spec.get("cells", {})
    if (not isinstance(rows, list) or len(rows) > 50_000 or any(not isinstance(row, list) or len(row) > 1000 for row in rows)
            or not isinstance(addressed, dict) or len(addressed) + sum(map(len, rows)) > 200_000):
        raise ValueError("工作表行列或单元格超出范围")
    cells = {(r, c): worksheet_cell(value) for r, row in enumerate(rows) for c, value in enumerate(row) if value is not None}
    cells.update({address(key): worksheet_cell(value) for key, value in addressed.items()})
    merges = merge_regions(spec.get("merges", []))
    loops = spec.get("loops", [])
    if not isinstance(loops, list) or len(loops) > 50:
        raise ValueError("工作表最多配置50个循环区域")
    dimensions = [(r + 1, c + 1) for r, c in cells]
    dimensions.extend((item["r"] + item["rs"], item["c"] + item["cs"]) for item in merges.values())
    freeze = spec.get("freeze", {"anchor": "A1"})
    if not keys(freeze, "anchor color") or not matches(COLOR, freeze.get("color", "#b9b9b9")):
        raise ValueError("冻结请指定首个滚动单元格和六位十六进制线色")
    freeze_row, freeze_column = address(freeze.get("anchor"))
    if freeze_row or freeze_column:
        dimensions.append((freeze_row + 1, freeze_column + 1))
    for loop in loops:
        if not isinstance(loop, dict) or not text(loop.get("id"), 100) or not text(loop.get("source"), 200):
            raise ValueError("循环区域需要 id、source 和 range")
        _, _, r, c = area(loop.get("range"))
        dimensions.append((r + 1, c + 1))
    sheet_id = f"{request}-{index + 1}"
    charts = workbook_charts(spec.get("charts", []), presets, sheet_id)
    for chart in charts:
        r, c = chart.get("row"), chart.get("column")
        if type(r) is not int or type(c) is not int or not 0 <= r < 50_000 or not 0 <= c < 1000:
            raise ValueError("图表锚点超出范围")
        dimensions.append((r + 1, c + 1))
    widths, heights = spec.get("columnWidths", []), spec.get("rowHeights", [])
    if (not isinstance(widths, list) or len(widths) > 1000 or not isinstance(heights, list) or len(heights) > 50_000
            or any(value is not None and (not number(value) or not 1 <= value <= 2000) for value in widths + heights)):
        raise ValueError("行高或列宽无效，可用 null 表示默认值")
    dimensions.append((max(30, len(heights)), max(12, len(widths))))
    row_extent = max(r for r, _ in dimensions)
    col_extent = max(c for _, c in dimensions)
    if row_extent * col_extent > 200_000:
        raise ValueError("单个工作表的设计网格超过200000格")
    config = {"merge": merges, "rowlen": {str(i): value for i, value in enumerate(heights) if value is not None},
              "columnlen": {str(i): value for i, value in enumerate(widths) if value is not None}}
    for key, native in (("loops", "sinoLoops"), ("charts", "sinoReportCharts"), ("regions", "sinoReportRegions"), ("pageBreaks", "sinoPageBreaks")):
        if key in spec:
            config[native] = charts if key == "charts" else spec[key]
    result = {"id": sheet_id, "name": spec["name"].strip(), "status": int(index == 0), "order": index,
              "row": row_extent, "column": col_extent, "config": config,
              "celldata": [{"r": r, "c": c, "v": cells[r, c]} for r, c in sorted(cells)]}
    if freeze_row or freeze_column:
        kind = "rangeBoth" if freeze_row and freeze_column else "rangeRow" if freeze_row else "rangeColumn"
        result["frozen"] = {"type": kind, "range": {"row_focus": max(0, freeze_row - 1), "column_focus": max(0, freeze_column - 1)}}
        result["sinoFreezeColor"] = freeze.get("color", "#b9b9b9")
    if "images" in spec:
        result["images"] = spec["images"]
    return result


def preview_settings(settings):
    if not keys(settings, "showToolbar showQuality showPagination pageSize printOptions exportOptions backgroundColor") or any(
        key in settings and type(settings[key]) is not bool for key in ("showToolbar", "showQuality", "showPagination")
    ):
        raise ValueError("报表预览工具栏配置无效")
    size = settings.get("pageSize", 10)
    if type(size) is not int or not 1 <= size <= 1000:
        raise ValueError("预览页大小须为1至1000")
    if "backgroundColor" in settings and not matches(COLOR, settings["backgroundColor"]):
        raise ValueError("预览背景色须为六位十六进制色值")
    for key, allowed in (("printOptions", (7.1, 7.2, 7.3, 7.4)), ("exportOptions", (8.1, 8.2, 8.3, 8.4, 8.5, 8.6))):
        options = settings.get(key, [])
        if not isinstance(options, list) or len(options) > len(allowed) or any(option not in allowed for option in options):
            raise ValueError("未识别的预览打印或导出按钮")
    return settings


def compile_workbook(spec):
    if (not keys(spec, "name requestId sheets data dataConfig print paper orientation margins backdrop fill chartPresets preview")
            or not text(spec.get("name"), 120) or not matches(UUID, spec.get("requestId"))
            or not isinstance(spec.get("sheets"), list) or not 1 <= len(spec["sheets"]) <= 20):
        raise ValueError("复杂报表需要名称、请求 UUID 和1至20张工作表")
    catalog = spec.get("chartPresets", [])
    if not isinstance(catalog, list) or len(catalog) > 100 or any(
        not isinstance(entry, dict) or not text(entry.get("id"), 100) or not text(entry.get("label"), 120) or not isinstance(entry.get("option"), dict) for entry in catalog
    ):
        raise ValueError("图表预设结构无效")
    presets = {entry["id"]: entry for entry in catalog}
    sheets = [worksheet(sheet, spec["requestId"], index, presets) for index, sheet in enumerate(spec["sheets"])]
    by_name = {sheet["name"]: sheet for sheet in sheets}
    if len({name.casefold() for name in by_name}) != len(sheets):
        raise ValueError("工作表名称不能重复")
    config, data, settings = spec.get("dataConfig", {}), spec.get("data", {}), spec.get("print", {})
    if any(not isinstance(item, dict) for item in (config, data, settings)):
        raise ValueError("数据、数据配置和打印设置须为对象")
    if "preview" in spec:
        config = {**config, "preview": preview_settings(spec["preview"])}
    native = {"reportKind": "sheet", "panels": [], "sinoWorkbook": sheets,
              "sinoPrint": {**print_settings(spec), **settings}, "sinoData": {"data": data, "config": {"mode": "static", **config}}}
    if "backdrop" in spec:
        native["sinoBackdrop"] = spec["backdrop"]
    if "fill" in spec:
        fill = spec["fill"]
        if not keys(fill, "controls lookup handler") or not isinstance(fill.get("controls"), list) or not 1 <= len(fill["controls"]) <= 50:
            raise ValueError("填报须配置1至50个字段控件")
        controls = []
        for control in fill["controls"]:
            if (not isinstance(control, dict) or not isinstance(control.get("sheet"), str) or control["sheet"] not in by_name
                    or not isinstance(control.get("field"), dict)):
                raise ValueError("填报控件需要有效的工作表、单元格和字段")
            row, column = address(control.get("cell"))
            other = {key: value for key, value in control.items() if key not in ("sheet", "cell")}
            controls.append({**other, "sheetId": by_name[control["sheet"]]["id"], "row": row, "column": column})
        native["sinoOnlineFill"] = {"version": 1, **fill, "controls": controls}
    return {"name": spec["name"].strip(), "document": {"format": "sinotecho-report", "version": 1, "native": native}}
