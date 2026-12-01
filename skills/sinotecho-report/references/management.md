# 报表和数据集管理

从 Skill 目录运行 `python scripts/sinotecho_report_creator.py auth login --manage`。管理命令要求 `bi.reports.manage`，创建普通报表仍使用 `bi.reports.write`。脚本可沿用 `SINOTECHO_REPORT_HOST`。对无浏览器的宿主，使用带相应授权范围的 `SINOTECHO_REPORT_TOKEN`。

## 查询、修改和回收

```sh
python scripts/sinotecho_report_creator.py reports --keyword 仓储
python scripts/sinotecho_report_creator.py report --report-id <报表ID>
python scripts/sinotecho_report_creator.py reports --recycled
```

把本次操作保存为 `change.json`。`copy` 要求 `name`，`update` 接受新名称、设计文件或两者，并按报表中心的正式保存方式更新。`archive` 移入回收站，`restore` 用回收站列表返回的当前版本恢复。

```json
{
  "requestId": "08598d3c-3a0d-42e6-8a74-5aa54fe3d19f",
  "operation": "copy",
  "reportId": "a4936ce9-a7d5-47b0-b056-af4dce530ef0",
  "revision": 2,
  "name": "仓储日报副本"
}
```

操作前展示预览并获得用户确认。提交时使用同一份配置及确认文件。

```sh
python scripts/sinotecho_report_creator.py preview --config change.json --review review.json
python scripts/sinotecho_report_creator.py manage --config change.json --review review.json --yes
python scripts/sinotecho_report_creator.py verify --config change.json --review review.json
```

## 导入、分享和导出

导入用 `operation: "import"`，生成新的 `requestId`，以 `documentFile` 引用天工设计 JSON、积木导出包或 XLSX。支持相对配置目录的路径。优先沿用设计包名称，也可用 `name` 覆盖。XLSX 脚本导入限 4 MB，保留单元格、公式、合并、基础格式、常用原生图表、图片和模板内嵌的天工扩展配置及字典。转换预览会列出未识别的图片或图表。Excel 表面上看到而文件本身没有存储的信息，使用天工设计 JSON 保留。

```sh
python scripts/sinotecho_report_creator.py share status --report-id <报表ID>
python scripts/sinotecho_report_creator.py share create --report-id <报表ID> --revision <版本> --expiration 1d --yes
python scripts/sinotecho_report_creator.py share revoke --report-id <报表ID> --revision <版本> --yes
python scripts/sinotecho_report_creator.py export --report-id <报表ID> --format json --output report-design.json
python scripts/sinotecho_report_creator.py export --report-id <报表ID> --format pdf --output report.pdf
```

创建分享时会返回链接及本次生成的访问密码。制版文件导出支持 `excel`、`pdf`、`word`，使用服务端配置的报表渲染浏览器。查询条件可通过 `--parameters` 指定 JSON 文件。导出文件路径采用独占创建。

## 创建和更新数据集

`sources` 查询现有数据源，`dataset-preview` 预览示例数据和字段。`upload-data` 上传 CSV、XLSX 或 JSON，返回可在数据集引用的文件编号、版本及数据表。更新文件时同时传旧文件编号和版本。

```sh
python scripts/sinotecho_report_creator.py sources --keyword 生产
python scripts/sinotecho_report_creator.py upload-data --file 产量.csv --yes
python scripts/sinotecho_report_creator.py dataset-preview --config dataset.json
```

将 `dataset.json` 写成 `operation: "saveDataset"` 的配置，之后使用同一套 `preview`、`manage`、`verify` 命令。更新目录数据集时，在外层另填 `datasetId` 和 `revision`。

```json
{
  "requestId": "fc2917c1-9c28-40a3-8d43-44c856a51f7c",
  "operation": "saveDataset",
  "dataset": {
    "name": "每日产量",
    "dataType": "json",
    "querySql": "[{\"qty\":0},{\"qty\":36}]",
    "datasetItemList": [{"fieldName":"qty","fieldTxt":"产量","fieldType":"Integer","izShow":"Y"}],
    "datasetParamList": []
  }
}
```

`dataset` 使用天工的数据集结构。SQL 与 NoSQL 选择已配置的 `dbSource`。API 使用已有或明确指定的接口，包括天工目录中的请求设置。文件数据集使用上传结果的原始表名和版本，参考设计器导出的 `fileMode`、`fileSources` 与查询。配置和确认文件可能含业务数据，应存放在私有目录。

需要配置数据源时，用 `operation: "saveSource"` 和 `source` 对象，填写天工连接配置 `name`、`dbType`、`dbUrl`、`dbUsername` 及需要的 `dbPassword`，再按 `preview`、`manage`、`verify` 执行。更新还需在外层指定 `sourceId` 和 `revision`。摘要和回执提供名称、类型、编号及版本，连接凭据由天工数据目录加密保存。

自动创建 Mock 接口、多文件 JOIN、报表组合和定时导出见 [专项命令](workflows.md)。
