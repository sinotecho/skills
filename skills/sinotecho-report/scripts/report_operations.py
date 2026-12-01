"""Commands for report compositions, scheduled export jobs and mock APIs."""

from pathlib import Path
import sys
from urllib.parse import urlencode

from report_config import CODE, RESERVED, UUID, field_name, keys, matches, mock_filter_map, read_json, scalar, text, write_json
from report_management import confirm, data_file_payload
from tiangong_client import access_token, call_tool, download_job_artifact, report_request, request


OPERATIONS = {
    "composition": ("list", "detail", "save", "delete"),
    "job": ("list", "save", "status", "run", "history", "delete", "download"),
    "mock": ("list", "read", "delete"),
}


def register_operations(command):
    for name, description in (("composition", "管理报表组合"), ("job", "管理定时导出任务"), ("mock", "查询和管理 Mock 接口")):
        item = command(name, description)
        item.add_argument("operation", choices=OPERATIONS[name])
        item.add_argument("--id")
        item.add_argument("--config")
        item.add_argument("--yes", action="store_true")
        if name == "job":
            item.add_argument("--entry")
            item.add_argument("--output")
    join = command("multi-file", "上传多个数据文件并生成 JOIN 数据集配置")
    join.add_argument("--config", required=True)
    join.add_argument("--output", required=True)
    join.add_argument("--yes", action="store_true")
    chart = command("chart-patch", "生成图表类型与样式修改配置")
    chart.add_argument("--config", required=True)
    chart.add_argument("--output", required=True)


def mock_config(spec):
    if not keys(spec, "operation requestId name records paginated filters datasetId revision") or not text(spec.get("name"), 120):
        raise ValueError("Mock 配置需要名称、请求 UUID、记录和可选分页设置")
    records, paginated = spec.get("records"), spec.get("paginated", False)
    if (not isinstance(records, list) or len(records) > 1000 or type(paginated) is not bool
            or any(not isinstance(row, dict) or any(not field_name(key) or "." in key or not scalar(value) for key, value in row.items()) for row in records)):
        raise ValueError("Mock 记录须为最多1000条扁平记录")
    fields = dict.fromkeys(key for row in records for key in row)
    filters = mock_filter_map(spec.get("filters", {}), records)
    parameters = [{"paramName": key, "widgetType": "string", "paramValue": ""} for key in filters]
    if paginated:
        parameters.extend({"paramName": key, "widgetType": "number", "paramValue": value}
                          for key, value in (("pageNo", 1), ("pageSize", 20)))
    dataset = {"name": spec["name"], "dataType": "api", "querySql": "mock://sinotecho/report", "apiMethod": "get",
               "izAgent": "1", "responsePath": "data", "totalPath": "count",
               "reportMock": {"records": records, "paginated": paginated, **({"filters": filters} if filters else {})},
               "datasetItemList": [{"fieldName": key, "fieldTxt": key, "fieldType": "String", "izShow": "Y"} for key in fields],
               "datasetParamList": parameters}
    return {"operation": "saveDataset", "dataset": dataset,
            **{key: spec[key] for key in ("requestId", "datasetId", "revision") if key in spec}}


def execute_operation(args, origin):
    action = args.operation
    config = read_json(args.config) if args.config else {}
    if not isinstance(config, dict):
        raise ValueError("操作参数须为 JSON 对象")
    if action not in ("list", "save") and not matches(UUID, args.id):
        raise ValueError("请通过 --id 指定有效的资源 UUID")
    if action in ("save", "status", "run", "delete") and not confirm(f"执行 {args.action} {action}", args.yes):
        return {"status": "cancelled"}
    if args.action == "mock":
        if action == "list":
            return report_request(origin, "/data/skill/mocks", config)
        url = f"/data/skill/mock/{args.id}"
        if action == "delete":
            return report_request(origin, url + "/delete", config)
        if any(not matches(CODE, key) or key in RESERVED or not scalar(value) for key, value in config.items()):
            raise ValueError("Mock 查询参数须为具名标量")
        query = {key: str(value).lower() if isinstance(value, bool) else value for key, value in config.items() if value is not None}
        route = url + ("?" + urlencode(query) if query else "")
        return request(origin, route, None, access_token(origin), base="/sinotecho-Bi-api/visual-studio")
    if args.action == "job":
        if action == "download":
            if not matches(UUID, args.entry) or not args.output:
                raise ValueError("下载任务产物需要 --entry 和 --output")
            return download_job_artifact(origin, args.id, args.entry, args.output)
        return report_request(origin, "/report-export-jobs/skill", {"operation": action, "jobId": args.id, "arguments": config})
    return report_request(origin, "/report-compositions/skill", {"operation": action, "compositionId": args.id, "arguments": config})


def chart_patch(args, origin):
    config = read_json(args.config)
    if not keys(config, "reportId requestId revision chartId changes"):
        raise ValueError("请提供报表编号、图表编号、报表版本、请求 UUID 和修改项")
    update = call_tool(origin, "bi_plan_report_chart", config)
    write_json(args.output, update)
    return {"file": args.output, "reportId": update["reportId"], "revision": update["revision"]}


def multi_file(args, origin):
    spec = read_json(args.config)
    if (not keys(spec, "requestId name files joinOn querySql datasetParamList") or not matches(UUID, spec.get("requestId"))
            or not text(spec.get("name"), 120) or not isinstance(spec.get("files"), list) or not 2 <= len(spec["files"]) <= 5
            or spec.get("querySql") is None and (not matches(CODE, spec.get("joinOn")) or spec.get("joinOn") in RESERVED)
            or not isinstance(spec.get("datasetParamList", []), list)):
        raise ValueError("多文件配置需要请求 UUID、名称、2至5个文件，以及 JOIN 字段或查询 SQL")
    output = Path(args.output)
    if output.exists():
        raise FileExistsError(output)
    base = Path(args.config).resolve().parent
    aliases, plans = set(), []
    query = spec.get("querySql")
    if query is not None and not text(query, 100_000):
        raise ValueError("查询 SQL 无效")
    for item in spec["files"]:
        if (not keys(item, "file table alias") or not text(item.get("file"), 4096) or not matches(CODE, item.get("alias"))
                or item["alias"] in aliases or item["alias"] in RESERVED):
            raise ValueError("每个数据文件需要路径和唯一的英文表别名")
        aliases.add(item["alias"])
        payload = data_file_payload(base / item["file"])
        source = report_request(origin, "/data-files/skill-inspect", payload)
        tables = source.get("tables", [])
        if not isinstance(tables, list):
            raise ValueError("天工未能返回文件的数据表")
        candidates = [table for table in tables if table.get("name") == item.get("table")] if "table" in item else tables
        if len(candidates) != 1:
            raise ValueError(f"文件 {item['file']} 需要指定唯一的表名")
        table = candidates[0]
        names = [column["fieldName"] for column in table["columns"]]
        if query is None and spec["joinOn"] not in names:
            raise ValueError(f"文件 {item['file']} 缺少 JOIN 字段 {spec['joinOn']}")
        plans.append((item["alias"], table["name"], payload, names))
    if query is None:
        query = join_query(plans, spec["joinOn"])
    if not confirm("上传已检查的文件并准备 JOIN 数据集", args.yes):
        return {"status": "cancelled"}
    references = []
    for alias, table, payload, _ in plans:
        uploaded = report_request(origin, "/data-files/skill-upload", payload)
        references.append({"fileId": uploaded["id"], "revision": uploaded["revision"], "table": table, "alias": alias})
        print(f"已上传 {payload['name']}，文件编号 {uploaded['id']}，版本 {uploaded['revision']}", file=sys.stderr)
    dataset = {"name": spec["name"], "dataType": "file", "fileMode": "multiple", "querySql": query,
               "fileSources": references, "datasetItemList": [], "datasetParamList": spec.get("datasetParamList", [])}
    preview = report_request(origin, "/data/skill/dataset-preview", dataset)
    dataset["datasetItemList"] = preview["fields"]
    write_json(output, {"requestId": spec["requestId"], "operation": "saveDataset", "dataset": dataset})
    return {"file": str(output), "fields": preview["fields"], "sampleRows": preview["rows"][:3]}


def join_query(plans, join_on):
    def quoted(value):
        return "`" + value.replace("`", "``") + "`"

    first = plans[0][0]
    columns, names = [], set()
    for alias, _, _, fields in plans:
        for field in fields:
            if field == join_on and alias != first:
                continue
            output = field if field not in names else f"{alias}_{field}"
            while output in names:
                output = f"{alias}_{output}"
            names.add(output)
            columns.append(f"{quoted(alias)}.{quoted(field)} AS {quoted(output)}")
    tables = [f"FROM jmf.{quoted(first)} AS {quoted(first)}"]
    tables.extend(f"JOIN jmf.{quoted(alias)} AS {quoted(alias)} ON {quoted(first)}.{quoted(join_on)} = {quoted(alias)}.{quoted(join_on)}"
                  for alias, _, _, _ in plans[1:])
    return "SELECT " + ", ".join(columns) + " " + " ".join(tables)
