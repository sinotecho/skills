# 复杂报表版式

使用 [工作簿示例](workbook.json) 可创建交叉统计及主子表循环的两张工作表。将名称、字段和请求 UUID 换成本次任务值，使用 `compile` 离线生成，或用 `auth login --manage` 后按 `preview`、`create` 流程在线保存。

每张工作表可用 `rows` 逐行布置，或用 `cells` 按 `A1` 地址定位。支持标量值、`{"f":"=SUM(B2:B5)"}`、合并范围 `merges`、`rowHeights`、`columnWidths`，以及 `bind` 和 `mode` 配置数据扩展。合并可用于多级表头；用 `groupRight` 和 `dynamic` 配置交叉汇总；循环区域提供 `id`、`source`、`range`，以及可选的 `columns`、`gapRows`、`pageEach`。

`freeze` 指定首个滚动单元格。例如 `{"anchor":"C3","color":"#b9b9b9"}` 冻结前两行和前两列，`A1` 表示取消冻结。导入 Excel 时会读取文件中已有的冻结行列。

根节点的 `preview` 可配置 `pageSize`、`backgroundColor`、`showToolbar`、`showPagination`、`showQuality`。可用 `printOptions` 选择打印按钮（默认 `7.1`，当前页 `7.2`，分页缩放 `7.3`，整体缩放 `7.4`）。`exportOptions` 可选 Excel `8.1`、大数据 Excel `8.2`、PDF `8.3`、图片版 PDF `8.4`、图片 `8.5`、Word `8.6`。传空数组可隐藏相应打印或导出入口。

## 图表、打印与填报

- 运行 `python scripts/sinotecho_report_creator.py chart-presets --output presets.json` 取得天工设计器的图表预设。配置根节点可用 `chartPresetsFile` 引用该文件。工作表的 `charts` 条目可以写成 `{"presetId":"bar.stack","anchor":"E2","title":"车间产量","source":"metrics","fields":{"categoryField":"dept","valueField":"qty","seriesField":"shift"}}`。若使用图表联动，设置稳定的 `id`，通过天工的 `links` 配置目标图表和参数。
- 运行 `python scripts/sinotecho_report_creator.py chart-gallery --output gallery.json` 生成涵盖全部天工图表预设的示例配置，再用 `compile` 或标准建报流程打开。
- 套打使用 `print`、`backdrop`、`regions`、`pageBreaks` 和工作表图片。底图可写 `{"mode":"form","file":"领料单.png","width":210,"height":297}`。底图和工作表图片的 `file` 路径相对配置文件，支持 PNG、JPEG、GIF、WebP，单图最多 750 KB。
- 在线填报使用 `fill.controls`，每项指定工作表名称 `sheet`、地址 `cell` 及天工填报 `field`。`handler` 使用天工已配置的处理器标识，`lookup` 使用读回源。正式保存会触发天工填报配置校验。
- 钻取和单元格联动使用天工单元格 `sinoCellLinks`。实时主子表使用 `dataConfig.datasets` 和 `dataConfig.masterDetails`，子表需要声明供主表传入的查询参数。已有天工报表的绑定和联动结构可以通过 `export --format json` 查看。

涉及图表联动、回写或实时主子查询时，用已授权的测试数据验收实际交互。
