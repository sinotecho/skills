# 专项报表命令

以下命令使用 `auth login --manage` 的授权。

## 创建 Mock 接口和报表

在普通报表配置的 `datasets` 中，用 `mock` 描述一份具名示例数据。确认创建时，天工在同一事务内保存 Mock 目录数据集和报表。回执中的 `mocks` 包含数据集编号和接口地址，重复提交沿用原回执。

```json
{
  "requestId": "3add8af4-6fdd-4948-9bc6-0086c45dceb2",
  "name": "Mock 车间产量",
  "datasets": [{"code":"daily","mock":{"records":[{"workshop":"印刷","qty":0},{"workshop":"装订","qty":8}],"paginated":true,"filters":{"selectedWorkshop":"workshop"}}}],
  "columns": [{"title":"车间","field":"workshop"},{"title":"产量","field":"qty"}]
}
```

单独创建或更新 Mock 时使用配置 `{"operation":"saveMock","requestId":"...","name":"...","records":[...],"paginated":true}` 和标准的 `preview`、`manage`、`verify`。更新另填 `datasetId` 和 `revision`。Mock HTTP 接口需要管理授权。分页返回 `count` 条数和 `total` 页数。

```sh
python scripts/sinotecho_report_creator.py mock list
python scripts/sinotecho_report_creator.py mock read --id <数据集ID> --config page.json
python scripts/sinotecho_report_creator.py mock delete --id <数据集ID> --config revision.json --yes
```

`filters` 把最多 20 个查询参数映射到已有记录字段。可把报表筛选、钻取或图表联动参数传给接口，例如 `{"selectedWorkshop":"印刷","pageNo":1,"pageSize":10}`。多个非空参数同时匹配，空值保留全部记录。计数基于匹配后的记录。单独保存 Mock 时也可填写 `filters`。`revision.json` 填当前 `revision`。被报表引用的 Mock 受数据集引用保护。

## 多文件 JOIN

`multi-file` 先检查文件和表结构，经确认上传，再预览 JOIN 并生成可保存的天工文件数据集配置。配置用 `files` 指定相对路径和表别名，多工作表 XLSX 另填 `table`。各表同名字段联接可指定 `joinOn`。不同字段名或复杂筛选用 `querySql` 指定查询。

```json
{
  "requestId": "a08d217e-c6f9-4230-af16-cc5c030b5ec7",
  "name": "车间订单与明细",
  "files": [{"file":"orders.csv","alias":"orders"},{"file":"lines.xlsx","table":"明细","alias":"lines"}],
  "joinOn": "orderId"
}
```

```sh
python scripts/sinotecho_report_creator.py multi-file --config sources.json --output joined-dataset.json --yes
```

使用标准管理流程确认 `joined-dataset.json`。保存后把数据集 ID 绑定到报表配置。

## 报表组合

支持 `composition list`、`detail`、`save`、`delete`。保存配置填 `name` 和 `content.composition`，后者包括 `version: 1` 和 `items`。每项提供页签 UUID `id`、已发布的 `reportId`、`label`、`parameters`。更新另填组合 `id` 和 `revision`。删除用 `--id` 及带版本的配置。

```sh
python scripts/sinotecho_report_creator.py composition save --config composition.json --yes
```

## 定时导出

任务保存配置用 `definition` 包裹名称、Cron、时区、起止时间和报表输出规格。更新在外层加任务 `id`、`revision`。送达配置使用天工已注册的渠道。

```json
{
  "definition": {
    "name": "工作日报",
    "cron": "0 0 8 * * 1-5",
    "timezone": "Asia/Shanghai",
    "startAt": null,
    "endAt": null,
    "layout": {"items":[{"reportId":"6c086c80-5da7-4cec-92bc-8dfaa6b83e73","format":"pdf"}]}
  }
}
```

```sh
python scripts/sinotecho_report_creator.py job save --config job.json --yes
python scripts/sinotecho_report_creator.py job list
python scripts/sinotecho_report_creator.py job status --id <任务ID> --config status.json --yes
python scripts/sinotecho_report_creator.py job run --id <任务ID> --config revision.json --yes
python scripts/sinotecho_report_creator.py job history --id <任务ID>
python scripts/sinotecho_report_creator.py job download --id <任务ID> --entry <运行ID> --output result.pdf
python scripts/sinotecho_report_creator.py job delete --id <任务ID> --config revision.json --yes
```

状态配置含 `enabled` 和当前 `revision`。启用及立即运行要求服务端启用调度器并配置渲染浏览器。下载仅接受成功任务产物。

## 修改图表

从设计 JSON 查找图表 `id`，用 `chart-patch` 生成待确认的报表更新配置。输入含 `reportId`、`revision`、`chartId`、请求 UUID `requestId` 和 `changes`。修改项可含 `presetId`、`title`、六位十六进制的 `colors` 数组，以及布尔值 `legend` 和 `labels`。切换预设沿用图表数据绑定及已有记录。

```sh
python scripts/sinotecho_report_creator.py chart-patch --config chart.json --output update.json
python scripts/sinotecho_report_creator.py preview --config update.json --review review.json
python scripts/sinotecho_report_creator.py manage --config update.json --review review.json --yes
```
