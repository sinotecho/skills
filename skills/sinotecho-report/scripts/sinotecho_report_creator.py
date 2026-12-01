#!/usr/bin/env python3
"""Create a TianGong report from a native JSON configuration."""

import argparse
import json
import sys

from report_config import compile_report, config_hash, prepare_report, read_json, write_json
from report_management import MANAGE, SAVE_DATASET, SAVE_SOURCE, execute_report_command, management_spec, register_commands
from report_operations import OPERATIONS, chart_patch, execute_operation, mock_config, multi_file, register_operations
from report_workbook import compile_workbook, read_report_spec
from tiangong_client import auth_login, auth_logout, auth_status, call_tool, resolve_origin


CREATE = "bi_create_report"


def output(data, stream=None):
    print(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False), file=stream or sys.stdout)


def cli_parser():
    parser = argparse.ArgumentParser(description="天工 BI 报表", allow_abbrev=False)
    commands = parser.add_subparsers(dest="action")

    def command(name, description, offline=False, parent=commands):
        item = parent.add_parser(name, help=description, allow_abbrev=False)
        if not offline:
            item.add_argument("--host", help="指定本次使用的天工站点")
        return item

    auth = command("auth", "浏览器登录、查看或撤销授权", offline=True)
    authentication = auth.add_subparsers(dest="auth_action", required=True)
    login = command("login", "登录", parent=authentication)
    login.add_argument("--no-browser", action="store_true")
    login.add_argument("--manage", action="store_true", help="同时申请报表管理权限")
    command("status", "查看授权状态", parent=authentication)
    command("logout", "撤销授权", parent=authentication)
    datasets = command("datasets", "查询已授权的数据集")
    datasets.add_argument("--keyword", default="")
    datasets.add_argument("--page", type=int, default=1)
    datasets.add_argument("--page-size", type=int, default=12)
    command("fields", "查询一个数据集的字段").add_argument("--dataset-id", required=True)
    compile_command = command("compile", "离线生成可导入的报表设计", offline=True)
    compile_command.add_argument("--config", required=True)
    compile_command.add_argument("--output")
    register_commands(command)
    register_operations(command)
    for name, description in (("preview", "预览变更"), ("create", "预览并正式保存报表"), ("manage", "执行已确认的报表管理变更"), ("verify", "核验一次保存")):
        item = command(name, description)
        item.add_argument("--config", required=True)
        item.add_argument("--review", required=name == "verify")
        if name in ("create", "manage"):
            item.add_argument("--yes", action="store_true", help="使用已由用户确认的 --review 保存")
    return parser


def preview(origin, spec, tool):
    result = call_tool(origin, "bi_preview_change", {"tool": tool, "arguments": spec})
    token, version = result.get("previewToken"), result.get("baseVersion")
    if not isinstance(token, str) or not isinstance(version, str) or not isinstance(result.get("after"), dict):
        raise ValueError("天工没有返回有效的报表确认信息")
    return {"origin": origin, "tool": tool, "requestId": spec["requestId"], "configHash": config_hash(spec), "after": result["after"],
            "before": result.get("before"),
            "expiresAt": result.get("expiresAt"), "proof": {"previewToken": token, "expectedVersion": version, "idempotencyKey": spec["requestId"]}}


def load_review(path, origin, spec, tool):
    review = read_json(path, 64_000)
    proof = review.get("proof") if isinstance(review, dict) else None
    if (not isinstance(proof, dict) or review.get("origin") != origin or review.get("requestId") != spec["requestId"] or review.get("tool", CREATE) != tool
            or review.get("configHash") != config_hash(spec) or not isinstance(review.get("after"), dict)
            or proof.get("idempotencyKey") != spec["requestId"] or not isinstance(proof.get("expectedVersion"), str)
            or not isinstance(proof.get("previewToken"), str)):
        raise ValueError("报表参数或站点与原确认记录不一致，请重新预览")
    return review


def verify(origin, spec, review, tool):
    return call_tool(origin, "bi_verify_change", {"tool": tool, "arguments": spec,
                                                  "previewToken": review["proof"]["previewToken"], "idempotencyKey": spec["requestId"]})


def save(origin, spec, review, tool):
    try:
        return call_tool(origin, tool, {**spec, "_changeReview": review["proof"]})
    except (ValueError, OSError) as error:
        try:
            checked = verify(origin, spec, review, tool)
            receipt = checked.get("receipt")
            if checked.get("status") == "APPLIED" and isinstance(receipt, dict) and isinstance(receipt.get("output"), dict):
                return receipt["output"]
        except (ValueError, OSError):
            pass
        raise error


def online_report(args, origin):
    if args.action in ("create", "manage"):
        interactive = sys.stdin.isatty() and sys.stderr.isatty()
        if (args.yes and not args.review) or (not args.yes and not interactive):
            raise ValueError("批量创建请先 preview 生成确认记录，用户确认后再用 --review 和 --yes 保存")
    spec = read_report_spec(args.config)
    if isinstance(spec, dict) and spec.get("operation") == "saveMock":
        spec = mock_config(spec)
    operation = spec.get("operation") if isinstance(spec, dict) else None
    workbook = isinstance(spec, dict) and "sheets" in spec and operation is None
    tools = {"saveDataset": SAVE_DATASET, "saveSource": SAVE_SOURCE}
    tool = tools.get(operation, MANAGE) if isinstance(operation, str) else MANAGE if workbook else CREATE
    if (args.action == "create" and tool != CREATE and not workbook) or (args.action == "manage" and tool == CREATE):
        raise ValueError("请使用与配置类型匹配的 create 或 manage 命令")
    if workbook:
        spec = {**compile_workbook(spec), "operation": "import", "requestId": spec["requestId"]}
    elif tool == MANAGE:
        spec = management_spec(spec, args.config)
    elif tool == CREATE:
        prepare_report(spec)
    if args.action == "preview":
        review = preview(origin, spec, tool)
        result = {"origin": review["origin"], "after": review["after"], "expiresAt": review["expiresAt"]}
        if tool != CREATE and review["before"] is not None:
            result["before"] = review["before"]
        if args.review:
            write_json(args.review, review)
            result["review"] = args.review
        return result

    review = load_review(args.review, origin, spec, tool) if args.review else preview(origin, spec, tool)
    if args.action == "verify":
        return verify(origin, spec, review, tool)
    if not args.yes:
        output({"origin": review["origin"], "after": review["after"]}, sys.stderr)
        print("保存此报表？[y/N] ", end="", file=sys.stderr, flush=True)
        if sys.stdin.readline().strip().lower() not in ("y", "yes"):
            return {"saved": False, "reason": "cancelled"}
    return save(origin, spec, review, tool)


def execute(args):
    if args.action == "compile":
        spec = read_report_spec(args.config)
        design = compile_workbook(spec) if isinstance(spec, dict) and "sheets" in spec else compile_report(spec)
        if args.output:
            write_json(args.output, design)
            return {"name": design["name"], "file": args.output}
        return design
    origin = resolve_origin(args.host)
    if args.action == "auth":
        if args.auth_action == "login":
            return auth_login(origin, args.no_browser, args.manage)
        return (auth_status if args.auth_action == "status" else auth_logout)(origin)
    if args.action == "datasets":
        if not 1 <= args.page <= 100_000 or not 1 <= args.page_size <= 50:
            raise ValueError("页码须为1至100000，每页条数须为1至50")
        return call_tool(origin, "bi_list_report_datasets", {"keyword": args.keyword, "page": args.page, "pageSize": args.page_size})
    if args.action == "fields":
        return call_tool(origin, "bi_get_report_dataset", {"datasetId": args.dataset_id})
    if args.action in ("reports", "report", "export", "share", "sources", "dataset-preview", "upload-data", "chart-presets", "chart-gallery"):
        return execute_report_command(args, origin)
    if args.action in OPERATIONS:
        return execute_operation(args, origin)
    if args.action == "multi-file":
        return multi_file(args, origin)
    if args.action == "chart-patch":
        return chart_patch(args, origin)
    return online_report(args, origin)


def main(argv):
    parser = cli_parser()
    if not argv:
        parser.print_help()
        return 0
    if argv[0] not in ("-h", "--help") and argv[0].startswith("--"):
        argv = ["create", *argv]
    args = parser.parse_args(argv)
    try:
        output(execute(args))
        return 0
    except FileExistsError:
        print("输出文件已存在，请使用新路径", file=sys.stderr)
    except (OSError, ValueError) as error:
        print(str(error), file=sys.stderr)
    except KeyboardInterrupt:
        print("操作已取消", file=sys.stderr)
        return 130
    return 1


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if not stream.isatty():
            stream.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
