"""Report discovery, package export and share operations."""

import base64
import re
import sys
from pathlib import Path
from uuid import uuid4

from report_config import UUID, matches, read_json, write_json
from tiangong_client import call_tool, download_layout, report_request


MANAGE = "bi_manage_report"
SAVE_DATASET = "bi_save_report_dataset"
SAVE_SOURCE = "bi_save_report_source"


def register_commands(command):
    for name, description in (("reports", "查询报表或回收站"), ("sources", "查询可用数据源")):
        listed = command(name, description)
        listed.add_argument("--keyword", default="")
        listed.add_argument("--page", type=int, default=1)
        listed.add_argument("--page-size", type=int, default=12)
        if name == "reports":
            listed.add_argument("--recycled", action="store_true")
    command("dataset-preview", "预览数据集查询和字段").add_argument("--config", required=True)
    command("chart-presets", "查询和保存天工图表预设").add_argument("--output")
    gallery = command("chart-gallery", "生成全部图表预设的示例工作簿配置")
    gallery.add_argument("--name", default="天工报表图表示例")
    gallery.add_argument("--output", required=True)
    upload = command("upload-data", "上传带版本的数据文件")
    upload.add_argument("--file", required=True)
    upload.add_argument("--file-id")
    upload.add_argument("--revision", type=int)
    upload.add_argument("--yes", action="store_true")
    for name, description in (("report", "查看报表详情"), ("export", "导出报表"), ("share", "管理报表分享")):
        item = command(name, description)
        item.add_argument("--report-id", required=True)
        if name == "export":
            item.add_argument("--format", choices=("json", "excel", "pdf", "word"), default="json")
            item.add_argument("--output", required=True)
            item.add_argument("--parameters")
        if name == "share":
            item.add_argument("operation", choices=("status", "create", "revoke"))
            item.add_argument("--revision", type=int)
            item.add_argument("--expiration", choices=("1d", "7d", "permanent"), default="1d")
            item.add_argument("--yes", action="store_true")


def management_spec(spec, path):
    if spec.get("operation") not in ("update", "copy", "archive", "restore", "import"):
        raise ValueError("报表管理 operation 须为 update、copy、archive、restore 或 import")
    if not matches(UUID, spec.get("requestId")):
        raise ValueError("管理操作须提供本次请求的 UUID")
    if "documentFile" in spec:
        if any(key in spec for key in ("document", "jimu", "xlsx")) or not isinstance(spec["documentFile"], str) or not spec["documentFile"].strip():
            raise ValueError("请提供有效的 documentFile 或内联设计文档")
        spec = dict(spec)
        source_path = Path(path).resolve().parent / spec.pop("documentFile")
        if source_path.suffix.lower() == ".xlsx":
            if spec["operation"] != "import":
                raise ValueError("Excel 文件请使用 import 操作")
            with source_path.open("rb") as stream:
                content = stream.read(4_000_001)
            if len(content) > 4_000_000:
                raise ValueError("Excel 文件超过4MB脚本导入限制，请使用天工设计器导入")
            spec.setdefault("name", source_path.stem[:120])
            return {**spec, "xlsx": base64.b64encode(content).decode("ascii")}
        try:
            data = read_json(source_path, 4_500_000)
        except ValueError:
            if spec["operation"] != "import":
                raise
            with source_path.open("rb") as stream:
                data = stream.read(4_500_001).decode("utf-8-sig").strip()
            if len(data) > 4_500_000 or not re.fullmatch(r"[A-Za-z0-9+/=\r\n]+", data):
                raise ValueError("请选择有效的天工报表、积木导出包或 Excel 文件") from None
        if isinstance(data, dict) and "document" in data:
            if spec["operation"] == "import" and "name" not in spec and isinstance(data.get("name"), str):
                spec["name"] = data["name"]
            data = data["document"]
        if isinstance(data, dict) and data.get("format") == "sinotecho-report":
            spec["document"] = data
        elif spec["operation"] == "import" and isinstance(data, (dict, str)):
            spec["jimu"] = data
        else:
            raise ValueError("报表设计文件无效")
    return spec


def confirm(message, yes):
    if yes:
        return True
    if not sys.stdin.isatty() or not sys.stderr.isatty():
        raise ValueError("请用户确认操作后再传入 --yes")
    print(message + "？[y/N] ", end="", file=sys.stderr, flush=True)
    return sys.stdin.readline().strip().lower() in ("y", "yes")


def data_file_payload(source):
    if source.suffix.lower() not in (".xlsx", ".csv", ".json"):
        raise ValueError("请选择 Excel、CSV 或 JSON 数据文件")
    with source.open("rb") as stream:
        content = stream.read(10_000_001)
    if len(content) > 10_000_000:
        raise ValueError("数据文件超过10MB")
    return {"name": source.name, "base64": base64.b64encode(content).decode("ascii")}


def execute_report_command(args, origin):
    if args.action in ("chart-presets", "chart-gallery"):
        result = call_tool(origin, "bi_list_report_chart_presets", {})
        if args.action == "chart-gallery":
            presets = result["items"]
            sheets = []
            for index in range(0, len(presets), 4):
                charts = [{"presetId": preset["id"], "anchor": f"{'A' if offset % 2 == 0 else 'I'}{2 + (offset // 2) * 18}"}
                          for offset, preset in enumerate(presets[index:index + 4])]
                sheets.append({"name": f"图表 {index + 1}–{index + len(charts)}", "charts": charts})
            write_json(args.output, {"requestId": str(uuid4()), "name": args.name, "orientation": "landscape",
                                     "sheets": sheets, "chartPresets": presets})
            return {"file": args.output, "count": len(presets), "sheets": len(sheets)}
        if args.output:
            write_json(args.output, result)
            return {"file": args.output, "count": len(result["items"])}
        return {"items": [{key: item[key] for key in ("id", "label", "category")} for item in result["items"]]}
    if args.action in ("reports", "sources"):
        if not 1 <= args.page <= 100_000 or not 1 <= args.page_size <= 50:
            raise ValueError("页码须为1至100000，每页条数须为1至50")
        filters = {"keyword": args.keyword, "page": args.page, "pageSize": args.page_size}
        if args.action == "sources":
            return report_request(origin, "/data/skill/sources", filters)
        return call_tool(origin, "bi_list_reports", {**filters, "recycled": args.recycled})
    if args.action == "dataset-preview":
        config = read_json(args.config)
        if not isinstance(config, dict):
            raise ValueError("需要天工数据集配置")
        return report_request(origin, "/data/skill/dataset-preview", config.get("dataset", config))
    if args.action == "upload-data":
        source = Path(args.file)
        if (args.file_id is None) != (args.revision is None) or args.file_id and (not matches(UUID, args.file_id) or args.revision < 1):
            raise ValueError("更新数据文件须同时提供有效的 file-id 和 revision")
        if not confirm(f"上传数据文件 {source.name}", args.yes):
            return {"status": "cancelled"}
        params = data_file_payload(source)
        if args.file_id:
            params.update(fileId=args.file_id, revision=args.revision)
        return report_request(origin, "/data-files/skill-upload", params)
    if not matches(UUID, args.report_id):
        raise ValueError("请提供有效的报表 UUID")
    if args.action == "report":
        return call_tool(origin, "bi_get_report", {"reportId": args.report_id})
    if args.action == "export":
        if args.format != "json":
            params = read_json(args.parameters, 64_000) if args.parameters else {}
            if not isinstance(params, dict):
                raise ValueError("导出查询参数须为 JSON 对象")
            return download_layout(origin, args.report_id, args.format, params, args.output)
        if args.parameters:
            raise ValueError("设计 JSON 导出无需查询参数")
        detail = call_tool(origin, "bi_get_report", {"reportId": args.report_id, "includeDocument": True})
        write_json(args.output, {"name": detail["name"], "document": detail["document"]})
        return {"file": args.output, "format": "json", "revision": detail["revision"]}

    params = {"operation": args.operation}
    if args.operation != "status":
        if not args.revision or args.revision < 1:
            raise ValueError("请先用 report 读取报表，并传入 --revision")
        if not confirm(f"确认对报表 {args.report_id} 执行分享操作 {args.operation}", args.yes):
            return {"status": "cancelled"}
        params.update(revision=args.revision, expiration=args.expiration)
    result = report_request(origin, f"/resources/report/{args.report_id}/skill-share", params)
    if result.get("token"):
        result["shareUrl"] = f"{origin}/sinotecho-Bi/#/report-share/{result.pop('token')}"
    return result
