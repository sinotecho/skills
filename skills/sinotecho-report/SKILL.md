---
name: sinotecho-report
description: 根据需求、字段清单或截图创建和管理天工 BI 可编辑报表。支持明细、分组交叉统计、图表、多工作表和打印版式，也可离线生成设计、导入文件和管理数据集。
---

# 天工 BI 报表

用用户的原始业务名称、字段顺序和打印要求生成报表。收到截图时，把标题、表头、可辨识的列宽和纸张方向转成可编辑单元格。细节无法从图片确定时简要说明假设。只有用户提供了数据，或明确要求演示数据时，才添加静态明细。

## 通过 Python 创建或编译

从本 Skill 目录运行 `python scripts/sinotecho_report_creator.py`。脚本仅使用 Python 3.10+ 标准库。在线命令沿用安装包设定的 BI 站点或本机授权站点。按 [脚本用法](references/cli.md) 查找数据集和字段，再写天工报表配置。计算小计时明确分组列和各指标的聚合规则。在线创建先用 `preview` 展示返回的 `origin` 和 `after`，用户确认后用同一配置和确认记录保存。生成离线文件时运行 `compile`。

客户内网使用 HTTP 时，按 [内网 HTTP](references/cli.md#内网-http) 设置服务端和 CLI 的站点地址。

需要从 Python 程序调用时，可从 `scripts/sinotecho_report_gen.py` 导入同一流程。它读取和生成天工 JSON，使用现有授权和确认记录。

复杂版式使用 [工作簿配置](references/workbook.md)。查询、更新、复制、回收、导入导出、分享和数据集管理使用 [管理命令](references/management.md)。

遇到 Mock 接口、多个文件 JOIN、报表组合或定时导出，按 [专项命令](references/workflows.md) 处理。

## 宿主直接连接天工 MCP

1. 用 `bi_list_report_datasets` 搜索用户指定的数据集，选择后用 `bi_get_report_dataset` 获取可用字段。普通静态明细用 `rows`，需要分组或图表的静态记录用命名 `datasets` 的 `records`。
2. 为本次创建生成一个 UUID `requestId`。准备 `bi_create_report` 的参数，用 `bi_preview_change` 预览名称、列、数据来源及打印设置。在宿主显示结果并获得用户确认后，由宿主提交原参数和 `_changeReview`。文件夹及复杂版式可在报表编辑器中继续调整。
3. 返回工具提供的 `editorUrl` 和 `previewUrl`。报表保存后可由有权限的用户预览。如果写入结果不确定，用原参数和宿主保留的确认凭据调用 `bi_verify_change`，沿用本次请求标识。

连接地址为天工 BI 站点下的 `/sinotecho-Bi-api/integrations/mcp`。创建和数据集元数据读取需要 `bi.reports.write`，由天工授权页授权。示例参数见 [报表参数](references/report.md)。

## 仅支持文件输出的宿主

按 [报表参数](references/report.md) 的离线结构输出 UTF-8 JSON。用户可在报表中心选择「导入报表」，有实时数据需求时在设计器绑定对应的数据集。已有积木导出包也使用报表中心的导入入口。
