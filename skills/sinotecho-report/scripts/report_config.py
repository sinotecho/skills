"""Validate the TianGong report configuration and compile it to an editable design."""

import json
import math
import os
import re
import unicodedata
from hashlib import sha256


UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}", re.I | re.ASCII)
CODE = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,63}")
RESERVED = {"__proto__", "constructor", "prototype"}
MOCK_RESERVED_PARAMETERS = RESERVED | {"pageNo", "pageSize", "__sinoPagination", "customTableTitleSorts"}
AGGREGATES = ("SUM", "COUNT", "AVERAGE", "MIN", "MAX")
CHART_TYPES = ("bar", "line", "pie", "doughnut")
LAYOUTS = ("chartsAbove", "chartsBelow", "chartsRight")
PAPERS = {"A4": (210, 297), "A3": (297, 420), "Letter": (215.9, 279.4)}


def read_json(path, limit=1_050_000):
    def read_number(value):
        result = float(value)
        if not math.isfinite(result):
            raise ValueError("number out of range")
        return result

    with open(path, "rb") as stream:
        content = stream.read(limit + 1)
    if len(content) > limit:
        raise ValueError("JSON 文件超过大小限制")
    try:
        value = json.loads(content.decode("utf-8-sig"), parse_float=read_number, parse_constant=read_number)
        json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8")
        return value
    except (ValueError, RecursionError) as error:
        raise ValueError("请提供有效的 UTF-8 JSON 文件") from error


def write_json(path, data):
    payload = (json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(payload)


def config_hash(config):
    payload = json.dumps(config, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return sha256(payload.encode("utf-8")).hexdigest()


def keys(value, names):
    return isinstance(value, dict) and value.keys() <= set(names.split())


def matches(pattern, value):
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def text(value, maximum):
    return isinstance(value, str) and 0 < utf16_size(value.strip()) <= maximum


def utf16_size(value):
    return len(value.encode("utf-16-le")) // 2


def number(value):
    return type(value) in (int, float) and -1.7976931348623157e308 <= value <= 1.7976931348623157e308


def optional_size(item, field, minimum, maximum):
    if field not in item:
        return True
    value = item[field]
    return number(value) and minimum <= value <= maximum and value == int(value)


def scalar(value):
    return value is None or isinstance(value, bool) or number(value) or isinstance(value, str) and utf16_size(value) <= 4000


def field_name(value):
    if not isinstance(value, str) or not value or utf16_size(value) > 200:
        return False
    categories = [unicodedata.category(char) for char in value]
    if categories[0] == "Zs" or categories[-1] == "Zs":
        return False
    if any(char not in "_.$" and kind[0] not in "LNM" and kind not in ("Pd", "Zs") for char, kind in zip(value, categories)):
        return False
    return all(part and part not in RESERVED for part in value.removeprefix("$.").split("."))


def mock_filter_map(filters, records):
    fields = {key for row in records for key in row}
    if not isinstance(filters, dict) or len(filters) > 20 or any(
        not matches(CODE, parameter) or parameter.startswith("__sino") or parameter in MOCK_RESERVED_PARAMETERS
        or not isinstance(field, str) or field not in fields
        for parameter, field in filters.items()
    ):
        raise ValueError("Mock filters 须将查询参数映射到已有记录字段，最多20项")
    return filters


def validate_table(spec):
    if not keys(spec, "name requestId columns rows datasetId datasets tableSource groupBy charts layout paper orientation margins"):
        raise ValueError("请填写有效的报表参数")
    columns = spec.get("columns")
    if not text(spec.get("name"), 120) or not matches(UUID, spec.get("requestId")) or not isinstance(columns, list) or len(columns) > 30:
        raise ValueError("请填写有效的报表名称、请求 UUID 和表头")
    for column in columns:
        if not keys(column, "title width field aggregate") or not text(column.get("title"), 120) or not optional_size(column, "width", 40, 600):
            raise ValueError("请填写有效的表头和列宽")
        if ("field" in column and not field_name(column["field"])) or ("aggregate" in column and column["aggregate"] not in AGGREGATES):
            raise ValueError("表格列字段或聚合方式无效")
    rows = spec.get("rows", [])
    if not isinstance(rows, list) or len(rows) > 500 or any(
        not isinstance(row, list) or len(row) != len(columns) or not all(map(scalar, row)) for row in rows
    ):
        raise ValueError("静态明细最多500行，每行须与表头列数一致，空格用 null 表示")
    return columns, rows


def validate_charts(spec, columns, rows):
    charts = spec.get("charts", [])
    if not isinstance(charts, list) or len(charts) > 6 or (not columns and (not charts or rows)):
        raise ValueError("报表须包含表格或图表，最多6张图表")
    if "layout" in spec and (spec["layout"] not in LAYOUTS or not charts):
        raise ValueError("图表布局无效")
    for chart in charts:
        if (not keys(chart, "type title source categoryField valueField seriesField width height") or chart.get("type") not in CHART_TYPES
                or not text(chart.get("title"), 120) or not field_name(chart.get("categoryField")) or not field_name(chart.get("valueField"))
                or not optional_size(chart, "width", 160, 1200) or not optional_size(chart, "height", 120, 800)):
            raise ValueError("请检查图表类型、字段及尺寸")
        if "seriesField" in chart and (not field_name(chart["seriesField"]) or chart["type"] in ("pie", "doughnut")):
            raise ValueError("只有柱状图和折线图支持系列字段")
    return charts


def prepare_datasets(spec):
    sources = spec.get("datasets", [])
    if "datasets" in spec and (not isinstance(sources, list) or not 1 <= len(sources) <= 20 or "datasetId" in spec):
        raise ValueError("请提供1至20个命名数据集，或使用单个 datasetId")
    datasets = {}
    for source in sources:
        if not keys(source, "code datasetId records mock") or not matches(CODE, source.get("code")) or source["code"] in RESERVED or source["code"] in datasets:
            raise ValueError("命名数据集编码须有效且唯一")
        if sum(key in source for key in ("datasetId", "records", "mock")) != 1:
            raise ValueError("命名数据集须提供 datasetId、records 或 mock")
        if "datasetId" in source and not matches(UUID, source["datasetId"]):
            raise ValueError("数据集编号无效")
        mock = source.get("mock")
        if "mock" in source and (not keys(mock, "records paginated filters") or "records" not in mock or type(mock.get("paginated", False)) is not bool):
            raise ValueError("Mock 数据集配置无效")
        records = mock["records"] if mock is not None else source.get("records", [])
        if not isinstance(records, list) or len(records) > 500 or any(
            not isinstance(row, dict) or any(not field_name(key) or "." in key or not scalar(value) for key, value in row.items()) for row in records
        ):
            raise ValueError("内联数据集最多500条扁平 records")
        if mock is not None and "filters" in mock:
            mock_filter_map(mock["filters"], records)
        datasets[source["code"]] = {**source, "records": records} if mock is not None else source
    if "datasetId" in spec:
        if not matches(UUID, spec["datasetId"]):
            raise ValueError("数据集编号无效")
        datasets["reportRows"] = {"datasetId": spec["datasetId"]}
    return datasets


def validate_group(spec, columns, source):
    group = spec.get("groupBy", {})
    if "groupBy" in spec and (not keys(group, "field sort subtotal subtotalText") or not source or not field_name(group.get("field"))
            or sum(column.get("field") == group["field"] for column in columns) != 1
            or group.get("sort", "default") not in ("default", "asc", "desc") or type(group.get("subtotal", True)) is not bool
            or ("subtotalText" in group and (not group.get("subtotal", True) or not text(group["subtotalText"], 120)))):
        raise ValueError("请用表格中唯一的一列作为分组字段")
    if any("aggregate" in column and (not group or not group.get("subtotal", True) or column["field"] == group["field"]) for column in columns):
        raise ValueError("聚合列需要开启分组小计，并使用分组列以外的字段")


def prepare_sources(spec, columns, rows, charts):
    datasets = prepare_datasets(spec)
    default = next(iter(datasets)) if len(datasets) == 1 else None
    table = spec.get("tableSource", default) if columns and datasets else None
    if (rows and datasets) or ("tableSource" in spec and (not matches(CODE, spec["tableSource"]) or table not in datasets)):
        raise ValueError("请为表格选择有效的数据来源。静态明细 rows 不能与数据集并用")
    if (columns and datasets and (not table or any("field" not in column for column in columns))) or (not table and any("field" in column for column in columns)):
        raise ValueError("绑定表格时请选定 tableSource 并为每列填写字段")
    validate_group(spec, columns, table)

    used = set()

    def require_source(code, fields):
        if not matches(CODE, code) or code not in datasets:
            raise ValueError("请为每张图表指定有效的 source")
        used.add(code)
        records = datasets[code].get("records")
        if records:
            available = {key for row in records for key in row}
            for field in fields:
                if field not in available:
                    raise ValueError(f"内联数据集 {code} 缺少字段 {field}")

    if table:
        require_source(table, [column["field"] for column in columns])
    resolved = []
    for chart in charts:
        code = chart.get("source", default)
        require_source(code, [chart[field] for field in ("categoryField", "valueField", "seriesField") if field in chart])
        resolved.append({**chart, "source": code})
    if "datasets" in spec and used != datasets.keys():
        raise ValueError("请移除未被表格或图表使用的数据集")
    return datasets, table, resolved


def print_settings(spec):
    paper = spec.get("paper", "A4")
    orientation = spec.get("orientation", "portrait")
    margins = spec.get("margins", {"horizontal": 10, "vertical": 10})
    if (not isinstance(paper, str) or paper not in PAPERS or orientation not in ("portrait", "landscape")
            or not keys(margins, "horizontal vertical") or any(not number(margins.get(key)) or not 0 <= margins[key] <= 50 for key in ("horizontal", "vertical"))):
        raise ValueError("纸张、方向或边距无效")
    width, height = PAPERS[paper][::-1] if orientation == "landscape" else PAPERS[paper]
    return {"width": width, "height": height, "marginX": margins["horizontal"], "marginY": margins["vertical"], "grid": False}


def chart_layer(chart, request_id, index, row, column, offset):
    doughnut = chart["type"] == "doughnut"
    kind = "pie" if doughnut else chart["type"]
    title = chart["title"].strip()
    series = {"type": kind, "data": []}
    if doughnut:
        series["radius"] = ["40%", "68%"]
    option = {"title": {"text": title, "left": "center"}, "series": [series],
              "tooltip": {"trigger": "item" if kind == "pie" else "axis", "renderMode": "richText"}}
    if kind != "pie":
        option.update(xAxis={"type": "category"}, yAxis={"type": "value"})
    if chart.get("seriesField"):
        option.update(legend={"bottom": 0}, grid={"bottom": 48, "containLabel": True})
    data = dict.fromkeys(("xField", "yField", "sizeField", "sourceField", "targetField", "longitudeField", "latitudeField"), "")
    data.update(mode="report", source=chart["source"], categoryField=chart["categoryField"], valueField=chart["valueField"],
                seriesField=chart.get("seriesField", ""), refresh=False, intervalSeconds=5)
    return {"id": f"{request_id}-chart-{index}", "name": title, "preset": f"{kind}.{'doughnut' if doughnut else 'simple'}", "option": option,
            "row": row, "column": column, "offsetX": 0, "offsetY": offset, "width": chart.get("width", 600), "height": chart.get("height", 320),
            "zIndex": index, "data": data, "background": {"enabled": True, "color": "#ffffff", "image": ""}, "links": []}


def worksheet(spec, columns, rows, source, charts):
    title = {"v": spec["name"].strip(), "fs": 18, "bl": 1, "ht": 0, "vt": 0}
    cells = [{"r": 0, "c": 0, "v": title}]
    merge = {}
    if len(columns) > 1:
        merge["0_0"] = title["mc"] = {"r": 0, "c": 0, "rs": 1, "cs": len(columns)}
        cells.extend({"r": 0, "c": column, "v": {"mc": {"r": 0, "c": 0}}} for column in range(1, len(columns)))
    layout = spec.get("layout", "chartsBelow")
    height = sum(chart.get("height", 320) + 24 for chart in charts)
    header = 1 + math.ceil(height / 20) if columns and charts and layout == "chartsAbove" else 1
    body = header + 1
    cells.extend({"r": header, "c": index, "v": {"v": column["title"].strip(), "bl": 1, "ht": 0, "vt": 0, "bg": "#E7EFFA", "fc": "#172B47"}}
                 for index, column in enumerate(columns))
    cells.extend({"r": row, "c": column, "v": {"v": value}} for row, values in enumerate(rows, body)
                 for column, value in enumerate(values) if value is not None)
    if source:
        group = spec.get("groupBy", {})
        for index, column in enumerate(columns):
            field = column["field"]
            cell = {"v": "{{" + source + "[]." + field + "}}"}
            if group.get("field") == field:
                cell["v"] = "{{" + source + "[].group(" + field + ")}}"
                cell["sinoDataExpansion"] = {"version": 1, "subtotal": group.get("subtotal", True),
                                             "sort": group.get("sort", "default"), "subtotalText": group.get("subtotalText", "小计").strip()}
            elif "aggregate" in column:
                cell["sinoDataExpansion"] = {"version": 1, "aggregate": column["aggregate"]}
            cells.append({"r": body, "c": index, "v": cell})

    chart_row = body + 2 if columns and layout == "chartsBelow" else 1
    chart_col = len(columns) + 1 if columns and layout == "chartsRight" else 0
    rowlen = {"0": 36}
    if columns:
        rowlen[str(header)] = 28
    config = {"merge": merge, "rowlen": rowlen, "columnlen": {str(index): column.get("width", 120) for index, column in enumerate(columns)}}
    if charts:
        config["sinoReportCharts"] = []
        offset = 0
        for index, chart in enumerate(charts, 1):
            config["sinoReportCharts"].append(chart_layer(chart, spec["requestId"], index, chart_row, chart_col, offset))
            offset += chart.get("height", 320) + 24
    return {"id": spec["requestId"], "name": "报表", "status": 1, "order": 0, "celldata": cells, "config": config,
            "row": max(30, len(rows) + body, chart_row + math.ceil(height / 20)), "column": max(12, len(columns), chart_col + (12 if charts else 0))}


def prepare_report(spec):
    columns, rows = validate_table(spec)
    charts = validate_charts(spec, columns, rows)
    datasets, source, charts = prepare_sources(spec, columns, rows, charts)
    return columns, rows, datasets, source, charts, print_settings(spec)


def compile_report(spec):
    columns, rows, datasets, source, charts, paper = prepare_report(spec)
    if any("datasetId" in dataset or "mock" in dataset for dataset in datasets.values()):
        raise ValueError("绑定服务端数据集或 Mock 的报表请在线创建，离线文件使用内联 records 或静态明细")
    native = {"reportKind": "sheet", "panels": [], "sinoWorkbook": [worksheet(spec, columns, rows, source, charts)], "sinoPrint": paper}
    if datasets:
        native["sinoData"] = {"config": {"mode": "static"}, "data": {code: dataset["records"] for code, dataset in datasets.items()}}
    return {"name": spec["name"].strip(), "document": {"format": "sinotecho-report", "version": 1, "native": native}}
