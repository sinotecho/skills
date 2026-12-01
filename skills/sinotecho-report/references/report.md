# 报表参数

以下示例可保存成 UTF-8 JSON 作为 Python 创建脚本的 `--config`，也可作为 `bi_preview_change` 的 `arguments`，预览的 `tool` 为 `bi_create_report`。每次新建生成一次 UUID，预览、保存和核验沿用它。

```json
{
  "requestId": "a4936ce9-a7d5-47b0-b056-af4dce530ef0",
  "name": "生产日报",
  "columns": [{"title": "产线", "width": 160}, {"title": "产量", "width": 100}],
  "rows": [["一线", 320], ["二线", 0]],
  "paper": "A4",
  "orientation": "landscape",
  "margins": {"horizontal": 8, "vertical": 10}
}
```

数据集模式传 `datasetId`，每列的 `field` 取自字段工具，并省略 `rows`。每个静态数据行与表头列数一致，空值用 `null`。纸型是 A4、A3 或 Letter，边距单位是毫米。

## 分组表格与图表

`datasets` 中每个数据集使用唯一的 `code`，并填入内联 `records` 或一个已授权的 `datasetId`。有多个数据集时，用 `tableSource` 为表格选来源，并用 `source` 为每张图表选来源。在线绑定 SQL、接口或文件数据时，先从天工数据集列表选编号，再用字段工具确认表格和图表会使用的字段。

```json
{
  "requestId": "6c086c80-5da7-4cec-92bc-8dfaa6b83e73",
  "name": "车间生产分析",
  "datasets": [
    {"code": "details", "records": [
      {"workshop": "印刷", "shift": "白班", "qty": 0},
      {"workshop": "印刷", "shift": "夜班", "qty": 12},
      {"workshop": "装订", "shift": "白班", "qty": 8}
    ]},
    {"code": "trend", "records": [{"day": "周一", "qty": 0}, {"day": "周二", "qty": 20}]}
  ],
  "tableSource": "details",
  "columns": [
    {"title": "车间", "field": "workshop", "width": 150},
    {"title": "班次", "field": "shift"},
    {"title": "产量", "field": "qty", "aggregate": "SUM"}
  ],
  "groupBy": {"field": "workshop", "sort": "asc", "subtotalText": "车间小计"},
  "charts": [{"type": "bar", "title": "每日产量", "source": "trend", "categoryField": "day", "valueField": "qty"}],
  "layout": "chartsBelow"
}
```

- 分组字段须对应表格中的一列。小计默认开启，可用 `subtotal: false` 关闭。其他列可选 `SUM`、`COUNT`、`AVERAGE`、`MIN` 或 `MAX`。
- 图表支持 `bar`、`line`、`pie`、`doughnut`，最多 6 张。柱状图和折线图可加 `seriesField`。布局可选 `chartsAbove`、`chartsBelow`、`chartsRight`，默认在表格下方。仅创建图表时填 `columns: []`。
- 每份配置最多引用 20 个命名数据集。每个内联数据集最多 500 条扁平记录，字段值可为文本、数字、布尔值或 `null`。需要汇总较大的实时数据时，先在数据集中筛选或聚合。

## 离线设计文件

使用 CLI 时，直接编译使用 `rows` 或内联 `records` 的配置即可。只有文件输出能力时，可用下面的结构生成基础明细表。

在 `sinoWorkbook[0].celldata` 中增加单元格，`r` 和 `c` 从零起算。将数值、真假值和中文文字保存在 `v.v`，空格可省略。套用合并标题时为每个从属单元格填写 `{"mc":{"r":0,"c":0}}`，并同步修改标题格和 `config.merge` 的合并跨度。

```json
{
  "name": "生产日报",
  "document": {
    "format": "sinotecho-report",
    "version": 1,
    "native": {
      "reportKind": "sheet",
      "panels": [],
      "sinoWorkbook": [{
        "id": "report-sheet-1", "name": "报表", "status": 1, "order": 0,
        "row": 30, "column": 12,
        "celldata": [
          {"r": 0, "c": 0, "v": {"v": "生产日报", "bl": 1, "fs": 18, "mc": {"r": 0, "c": 0, "rs": 1, "cs": 2}}},
          {"r": 0, "c": 1, "v": {"mc": {"r": 0, "c": 0}}},
          {"r": 1, "c": 0, "v": {"v": "产线", "bl": 1, "bg": "#E7EFFA"}},
          {"r": 1, "c": 1, "v": {"v": "产量", "bl": 1, "bg": "#E7EFFA"}},
          {"r": 2, "c": 0, "v": {"v": "一线"}},
          {"r": 2, "c": 1, "v": {"v": 320}}
        ],
        "config": {
          "merge": {"0_0": {"r": 0, "c": 0, "rs": 1, "cs": 2}},
          "columnlen": {"0": 160, "1": 100},
          "rowlen": {"0": 36, "1": 28}
        }
      }],
      "sinoPrint": {"width": 297, "height": 210, "marginX": 8, "marginY": 10, "grid": false}
    }
  }
}
```
