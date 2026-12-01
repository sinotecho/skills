export const paperSizes = { A4: [210, 297], A3: [297, 420], Letter: [215.9, 279.4] };
export const fieldPathPattern = /^[\p{L}\p{N}\p{M}\p{Pd}_.$]+(?:\p{Zs}+[\p{L}\p{N}\p{M}\p{Pd}_.$]+)*$/u;
export const datasetCodePattern = /^[a-zA-Z_][a-zA-Z0-9_]{0,63}$/;
export const reportAggregates = ['SUM', 'COUNT', 'AVERAGE', 'MIN', 'MAX'];
export const reportChartTypes = ['bar', 'line', 'pie', 'doughnut'];
export const reportLayouts = ['chartsBelow', 'chartsAbove', 'chartsRight'];
const uuidPattern = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
const reserved = new Set(['__proto__', 'constructor', 'prototype']);
const record = value => value && typeof value === 'object' && !Array.isArray(value);
const onlyKeys = (value, keys) => record(value) && Object.keys(value).every(key => keys.includes(key));
const text = (value, max) => typeof value === 'string' && value.trim().length > 0 && value.trim().length <= max;
const size = (value, min, max) => value === undefined || Number.isInteger(value) && value >= min && value <= max;
const scalar = value => value === null || typeof value === 'boolean' || Number.isFinite(value) || typeof value === 'string' && value.length <= 4000;
const codeName = value => typeof value === 'string' && datasetCodePattern.test(value) && !reserved.has(value);
export const isReportField = value => typeof value === 'string' && value.length <= 200 && fieldPathPattern.test(value) &&
  !value.replace(/^\$\./, '').split('.').some(part => !part || reserved.has(part));

function prepareData(spec) {
  if (!onlyKeys(spec, ['name', 'requestId', 'columns', 'rows', 'datasetId', 'datasets', 'tableSource', 'groupBy', 'charts', 'layout', 'paper', 'orientation', 'margins']) ||
    !text(spec.name, 120) || typeof spec.requestId !== 'string' || !uuidPattern.test(spec.requestId) || !Array.isArray(spec.columns) || spec.columns.length > 30 ||
    !spec.columns.every(column => onlyKeys(column, ['title', 'width', 'field', 'aggregate']) && text(column.title, 120) &&
      size(column.width, 40, 600) && (column.field === undefined || isReportField(column.field)) &&
      (column.aggregate === undefined || reportAggregates.includes(column.aggregate)))) throw new Error('请填写有效的报表参数、表头和列宽');
  const { rows = [], charts = [] } = spec;
  if (!Array.isArray(rows) || rows.length > 500 || rows.some(row => !Array.isArray(row) || row.length !== spec.columns.length || !row.every(scalar)))
    throw new Error('静态明细最多500行，每行须与表头列数一致，空格用 null 表示');
  if (!Array.isArray(charts) || charts.length > 6 || (!spec.columns.length && (!charts.length || rows.length)) ||
    !charts.every(chart => onlyKeys(chart, ['type', 'title', 'source', 'categoryField', 'valueField', 'seriesField', 'width', 'height']) &&
      reportChartTypes.includes(chart.type) && text(chart.title, 120) && isReportField(chart.categoryField) && isReportField(chart.valueField) &&
      (chart.source === undefined || codeName(chart.source)) &&
      (chart.seriesField === undefined || isReportField(chart.seriesField) && !['pie', 'doughnut'].includes(chart.type)) &&
      size(chart.width, 160, 1200) && size(chart.height, 120, 800))) throw new Error('报表须包含表格或图表，最多6张图表。请检查图表类型、字段及尺寸');
  if (spec.layout !== undefined && (!reportLayouts.includes(spec.layout) || !charts.length)) throw new Error('图表布局无效');
  if (spec.datasetId !== undefined && (typeof spec.datasetId !== 'string' || !uuidPattern.test(spec.datasetId))) throw new Error('数据集编号无效');
  if (spec.datasets !== undefined && (!Array.isArray(spec.datasets) || !spec.datasets.length || spec.datasets.length > 20 || spec.datasetId !== undefined))
    throw new Error('请提供1至20个命名数据集，或使用单个 datasetId');
  const datasets = new Map();
  for (const dataset of spec.datasets ?? []) {
    if (!onlyKeys(dataset, ['code', 'datasetId', 'records', 'mock']) || !codeName(dataset.code) || datasets.has(dataset.code) ||
        ['datasetId', 'records', 'mock'].filter(key => Object.hasOwn(dataset, key)).length !== 1)
      throw new Error('命名数据集编码须唯一，每项提供 datasetId、records 或 mock');
    const mock = dataset.mock;
    if (Object.hasOwn(dataset, 'mock') && (!onlyKeys(mock, ['records', 'paginated', 'filters']) ||
        mock.paginated !== undefined && typeof mock.paginated !== 'boolean')) throw new Error('Mock 数据集配置无效');
    const records = mock?.records ?? dataset.records;
    if (dataset.datasetId !== undefined ? typeof dataset.datasetId !== 'string' || !uuidPattern.test(dataset.datasetId)
      : !Array.isArray(records) || records.length > 500 || records.some(row => !record(row) ||
        Object.entries(row).some(([key, value]) => !isReportField(key) || key.includes('.') || !scalar(value))))
      throw new Error('数据集编号无效或静态记录超过限制');
    const inlineFields = new Set(records?.flatMap(Object.keys));
    if (mock?.filters !== undefined && (!record(mock.filters) || Object.keys(mock.filters).length > 20 ||
        Object.entries(mock.filters).some(([parameter, field]) => !codeName(parameter) || parameter.startsWith('__sino') ||
          ['pageNo', 'pageSize', '__sinoPagination', 'customTableTitleSorts'].includes(parameter) || !inlineFields.has(field))))
      throw new Error('Mock filters 须将查询参数映射到已有记录字段，最多20项');
    datasets.set(dataset.code, { ...dataset, records, fields: new Set(), inlineFields });
  }
  if (spec.datasetId) datasets.set('reportRows', { code: 'reportRows', datasetId: spec.datasetId, fields: new Set() });
  if (rows.length && datasets.size || spec.tableSource !== undefined && (!spec.columns.length || !datasets.has(spec.tableSource)))
    throw new Error('请为表格选择有效的数据来源。静态明细 rows 不能与数据集并用');
  const sourceFor = code => code ?? (datasets.size === 1 ? datasets.keys().next().value : undefined);
  const tableSource = spec.columns.length && datasets.size ? sourceFor(spec.tableSource) : undefined;
  if (spec.columns.length && datasets.size && (!tableSource || spec.columns.some(column => !column.field)) ||
    !tableSource && spec.columns.some(column => column.field))
    throw new Error('绑定表格时请选定 tableSource 并为每列填写字段');
  const group = spec.groupBy;
  if (group !== undefined && (!onlyKeys(group, ['field', 'sort', 'subtotal', 'subtotalText']) || !tableSource ||
    spec.columns.filter(column => column.field === group.field).length !== 1 ||
    group.sort !== undefined && !['default', 'asc', 'desc'].includes(group.sort) ||
    group.subtotal !== undefined && typeof group.subtotal !== 'boolean' ||
    group.subtotalText !== undefined && (group.subtotal === false || !text(group.subtotalText, 120)))) throw new Error('请用表格中唯一的一列作为分组字段');
  if (spec.columns.some(column => column.aggregate && (!group || group.subtotal === false || column.field === group.field)))
    throw new Error('聚合列需要开启分组小计，并使用分组列以外的字段');
  const addFields = (code, fields) => {
    const dataset = datasets.get(code);
    if (!dataset) throw new Error('请为每张图表指定有效的 source');
    for (const field of fields) {
      if (dataset.records?.length && !dataset.inlineFields.has(field)) throw new Error(`内联数据集 ${code} 缺少字段 ${field}`);
      dataset.fields.add(field);
    }
  };
  if (tableSource) addFields(tableSource, spec.columns.map(column => column.field));
  for (const chart of charts) addFields(sourceFor(chart.source), [chart.categoryField, chart.valueField, ...(chart.seriesField ? [chart.seriesField] : [])]);
  if (spec.datasets && [...datasets.values()].some(dataset => !dataset.fields.size)) throw new Error('请移除未被表格或图表使用的数据集');
  return { rows, datasets, tableSource, charts: charts.map(chart => ({ ...chart, source: sourceFor(chart.source) })) };
}

function chartOption(chart) {
  const pie = ['pie', 'doughnut'].includes(chart.type);
  const type = pie ? 'pie' : chart.type;
  const preset = `${type}.${chart.type === 'doughnut' ? 'doughnut' : 'simple'}`;
  const option = {
    title: { text: chart.title.trim(), left: 'center' },
    tooltip: { trigger: pie ? 'item' : 'axis', renderMode: 'richText' },
    ...(chart.seriesField ? { legend: { bottom: 0 }, grid: { bottom: 48, containLabel: true } } : {}),
    ...(pie ? {} : { xAxis: { type: 'category' }, yAxis: { type: 'value' } }),
    series: [{ type, data: [], ...(chart.type === 'doughnut' ? { radius: ['40%', '68%'] } : {}) }],
  };
  return { preset, option };
}

export function buildReport(spec) {
  const { rows, datasets, tableSource, charts } = prepareData(spec);
  const columns = spec.columns.length;
  const name = spec.name.trim();
  const title = { v: name, fs: 18, bl: 1, ht: 0, vt: 0 };
  const cells = [{ r: 0, c: 0, v: title }];
  const merge = {};
  if (columns > 1) {
    merge['0_0'] = { r: 0, c: 0, rs: 1, cs: columns };
    title.mc = merge['0_0'];
    for (let c = 1; c < columns; c++) cells.push({ r: 0, c, v: { mc: { r: 0, c: 0 } } });
  }
  const layout = spec.layout ?? 'chartsBelow';
  const chartHeight = charts.reduce((height, chart) => height + (chart.height ?? 320) + 24, 0);
  const header = columns && charts.length && layout === 'chartsAbove' ? 1 + Math.ceil(chartHeight / 20) : 1;
  const body = header + 1;
  spec.columns.forEach(({ title }, c) => cells.push({ r: header, c, v: { v: title.trim(), bl: 1, ht: 0, vt: 0, bg: '#E7EFFA', fc: '#172B47' } }));
  rows.forEach((row, index) => row.forEach((value, c) => {
    if (value !== null) cells.push({ r: index + body, c, v: { v: value } });
  }));
  if (tableSource) spec.columns.forEach(({ field, aggregate }, c) => {
    const group = spec.groupBy?.field === field ? spec.groupBy : undefined;
    const expansion = group ? { version: 1, subtotal: group.subtotal ?? true, sort: group.sort ?? 'default', subtotalText: group.subtotalText?.trim() ?? '小计' }
      : aggregate ? { version: 1, aggregate } : undefined;
    cells.push({ r: body, c, v: {
      v: `{{${tableSource}[].${group ? `group(${field})` : field}}}`,
      ...(expansion ? { sinoDataExpansion: expansion } : {}),
    } });
  });
  const chartRow = !columns || layout !== 'chartsBelow' ? 1 : body + 2;
  const chartColumn = columns && layout === 'chartsRight' ? columns + 1 : 0;
  let offsetY = 0;
  const chartLayers = charts.map((chart, index) => {
    const width = chart.width ?? 600, height = chart.height ?? 320;
    const layer = {
      id: `${spec.requestId}-chart-${index + 1}`, name: chart.title.trim(), ...chartOption(chart),
      row: chartRow, column: chartColumn, offsetX: 0, offsetY, width, height, zIndex: index + 1,
      data: {
        mode: 'report', source: chart.source, categoryField: chart.categoryField, valueField: chart.valueField,
        seriesField: chart.seriesField ?? '', xField: '', yField: '', sizeField: '', sourceField: '', targetField: '',
        longitudeField: '', latitudeField: '', refresh: false, intervalSeconds: 5,
      },
      background: { enabled: true, color: '#ffffff', image: '' }, links: [],
    };
    offsetY += height + 24;
    return layer;
  });
  const { paper = 'A4', orientation = 'portrait', margins = { horizontal: 10, vertical: 10 } } = spec;
  if (typeof paper !== 'string' || !Object.hasOwn(paperSizes, paper) || !['portrait', 'landscape'].includes(orientation) ||
    !onlyKeys(margins, ['horizontal', 'vertical']) || ![margins.horizontal, margins.vertical].every(n => Number.isFinite(n) && n >= 0 && n <= 50))
    throw new Error('纸张、方向或边距无效');
  const [short, long] = paperSizes[paper];
  const landscape = orientation === 'landscape';
  const inline = Object.fromEntries([...datasets.values()].filter(dataset => dataset.records && !dataset.mock).map(dataset => [dataset.code, dataset.records]));
  const mockBindings = [...datasets.values()].filter(dataset => dataset.mock).map(({ code, mock, fields, inlineFields }) => ({
    code, mock, fields: [...new Set([...fields, ...inlineFields])],
    pagingDisabled: charts.some(chart => chart.source === code) || Boolean(spec.groupBy && code === tableSource),
  }));
  const bindings = [...datasets.values()].filter(dataset => dataset.datasetId)
    .map(({ code, datasetId, fields }) => ({
      code, datasetId, fields: [...fields], pagingDisabled: charts.some(chart => chart.source === code) || Boolean(spec.groupBy && code === tableSource),
    }));
  const tableRows = tableSource ? datasets.get(tableSource).records : undefined;
  const samples = tableRows ? tableRows.slice(0, 3).map(row => spec.columns.map(({ field }) => Object.hasOwn(row, field) ? row[field] : null)) : rows.slice(0, 3);
  return {
    bindings, mockBindings,
    after: {
      name, status: 'saved', columns: spec.columns.map(column => column.title.trim()),
      rowCount: tableSource ? tableRows?.length ?? null : rows.length, paper, orientation, margins,
      ...(spec.datasetId ? { dataFields: spec.columns.map(column => column.field) } : {}),
      ...(spec.datasets ? { datasets: [...datasets.values()].map(({ code, records, fields, mock }) => ({ code, ...(records ? { rowCount: records.length } : {}),
        ...(mock ? { mock: true, paginated: mock.paginated ?? false, ...(mock.filters ? { filters: mock.filters } : {}) } : {}), fields: [...fields] })) } : {}),
      ...(spec.groupBy ? { groupBy: spec.groupBy, aggregates: spec.columns.filter(column => column.aggregate).map(({ field, aggregate }) => ({ field, aggregate })) } : {}),
      ...(charts.length ? { charts, layout } : {}),
      sampleRows: samples.map(row => row.map(value => typeof value === 'string' ? value.slice(0, 120) : value)),
    },
    document: {
      format: 'sinotecho-report', version: 1,
      native: {
        reportKind: 'sheet', panels: [],
        sinoWorkbook: [{
          id: spec.requestId, name: '报表', status: 1, order: 0,
          row: Math.max(30, rows.length + body, chartRow + Math.ceil(chartHeight / 20)), column: Math.max(12, columns, chartColumn + (charts.length ? 12 : 0)),
          celldata: cells,
          config: {
            merge, rowlen: { 0: 36, ...(columns ? { [header]: 28 } : {}) },
            columnlen: Object.fromEntries(spec.columns.map((column, index) => [index, column.width ?? 120])),
            ...(chartLayers.length ? { sinoReportCharts: chartLayers } : {}),
          },
        }],
        ...(datasets.size ? { sinoData: { config: { mode: 'static' }, ...(Object.keys(inline).length ? { data: inline } : {}) } } : {}),
        sinoPrint: { width: landscape ? long : short, height: landscape ? short : long, marginX: margins.horizontal, marginY: margins.vertical, grid: false },
      },
    },
  };
}
