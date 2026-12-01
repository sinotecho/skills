#!/usr/bin/env node
import { parseArgs } from 'node:util';
import { stdin, stdout, stderr } from 'node:process';
import { createInterface } from 'node:readline/promises';

import { accessToken, authStatus, browserLogin, client, logout, resolveOrigin } from './bi-client.mjs';
import { compileReport, configHash, readConfig, readJson, writeNewJson } from './report-config.mjs';

const createTool = 'bi_create_report';
const help = `天工 BI 报表 CLI

sinotecho-report auth login|status|logout [--host <BI站点>]
sinotecho-report datasets [--keyword <名称>] [--page <页码>] [--page-size <条数>]
sinotecho-report fields --dataset-id <ID>
sinotecho-report compile --config <参数.json> [--output <设计.json>]
sinotecho-report preview --config <参数.json> [--review <确认记录.json>]
sinotecho-report create --config <参数.json> [--review <确认记录.json> --yes]
sinotecho-report verify --config <参数.json> --review <确认记录.json>

在线命令可加 --host 临时指定站点。默认使用已配置或上次登录的站点。
无浏览器运行环境可通过 SINOTECHO_REPORT_TOKEN 注入天工 MCP 访问令牌，并配置令牌所属的站点。
auth login 可加 --no-browser，仅打印本机可以打开的授权地址。
`;
const output = value => stdout.write(JSON.stringify(value, null, 2) + '\n');

function options(args, names, flags = []) {
  const schema = Object.fromEntries([...names.map(name => [name, { type: 'string' }]),
    ...flags.map(name => [name, { type: 'boolean' }])]);
  return parseArgs({ args, options: schema }).values;
}

function number(value, fallback, max, label) {
  if (value === undefined) return fallback;
  const parsed = Number(value);
  if (!/^\d+$/.test(value) || !Number.isInteger(parsed) || parsed < 1 || parsed > max)
    throw new Error(label + '必须是 1 至 ' + max + ' 的整数');
  return parsed;
}

async function preview(call, origin, spec) {
  const result = await call('bi_preview_change', { tool: createTool, arguments: spec });
  if (typeof result.previewToken !== 'string' || typeof result.baseVersion !== 'string' || !result.after) {
    throw new Error('天工没有返回有效的报表确认信息');
  }
  return {
    origin, configHash: configHash(spec), requestId: spec.requestId, after: result.after,
    expiresAt: result.expiresAt,
    proof: { previewToken: result.previewToken, expectedVersion: result.baseVersion, idempotencyKey: spec.requestId },
  };
}

async function readReview(file, origin, spec) {
  const review = await readJson(file, 64_000);
  if (review?.origin !== origin || review.requestId !== spec.requestId || review.configHash !== configHash(spec) ||
      typeof review.proof?.previewToken !== 'string' || typeof review.proof?.expectedVersion !== 'string' ||
      review.proof?.idempotencyKey !== spec.requestId || !review.after) {
    throw new Error('报表参数或站点与原确认记录不一致，请重新预览');
  }
  return review;
}

function verify(call, spec, review) {
  return call('bi_verify_change', {
    tool: createTool, arguments: spec, previewToken: review.proof.previewToken, idempotencyKey: spec.requestId,
  });
}

async function confirmReview({ origin, after }) {
  stderr.write(JSON.stringify({ origin, after }, null, 2) + '\n');
  const input = createInterface({ input: stdin, output: stderr });
  try {
    return /^(y|yes)$/i.test((await input.question('保存此报表？[y/N] ')).trim());
  } finally {
    input.close();
  }
}

async function run([action, ...args]) {
  if (!action || ['--help', '-h', 'help'].includes(action)) {
    stdout.write(help);
    return;
  }
  if (action === 'compile') {
    const opts = options(args, ['config', 'output']);
    const design = compileReport(await readJson(opts.config));
    if (opts.output) {
      await writeNewJson(opts.output, design);
      output({ name: design.name, file: opts.output });
    } else output(design);
    return;
  }
  if (action === 'auth') {
    const [command, ...authArgs] = args;
    if (!['login', 'status', 'logout'].includes(command)) throw new Error('请使用 auth login、auth status 或 auth logout');
    const opts = options(authArgs, ['host'], command === 'login' ? ['no-browser'] : []);
    const origin = await resolveOrigin(opts.host);
    const methods = { login: browserLogin, status: authStatus, logout };
    output(await methods[command](origin, opts['no-browser']));
    return;
  }
  const optionsByAction = {
    datasets: ['keyword', 'page', 'page-size'], fields: ['dataset-id'],
    preview: ['config', 'review'], create: ['config', 'review'], verify: ['config', 'review'],
  };
  if (!Object.hasOwn(optionsByAction, action)) throw new Error('未知命令，请运行 sinotecho-report --help');
  const opts = options(args, ['host', ...optionsByAction[action]], action === 'create' ? ['yes'] : []);
  if (action === 'create' && (opts.yes ? !opts.review : !stdin.isTTY)) {
    throw new Error('批量创建请先 preview 生成确认记录，用户确认后再用 --review 和 --yes 保存');
  }
  const origin = await resolveOrigin(opts.host);
  const call = async (name, params) => client(origin, await accessToken(origin))(name, params);
  if (action === 'datasets') {
    output(await call('bi_list_report_datasets', {
      keyword: opts.keyword ?? '', page: number(opts.page, 1, 100_000, '页码'),
      pageSize: number(opts['page-size'], 12, 50, '每页条数'),
    }));
    return;
  }
  if (action === 'fields') {
    if (!opts['dataset-id']) throw new Error('请提供 --dataset-id');
    output(await call('bi_get_report_dataset', { datasetId: opts['dataset-id'] }));
    return;
  }
  const spec = await readConfig(opts.config);
  const existingReview = action !== 'preview' && opts.review ? await readReview(opts.review, origin, spec) : undefined;
  if (action === 'verify' && !existingReview) throw new Error('核验需要提供 --review');
  if (action === 'verify') {
    output(await verify(call, spec, existingReview));
    return;
  }
  const review = existingReview ?? await preview(call, origin, spec);
  if (action === 'preview') {
    if (opts.review) await writeNewJson(opts.review, review);
    output({ origin: review.origin, after: review.after, expiresAt: review.expiresAt, ...(opts.review ? { review: opts.review } : {}) });
    return;
  }
  if (!opts.yes && !await confirmReview(review)) {
    output({ saved: false, reason: 'cancelled' });
    return;
  }
  try {
    output(await call(createTool, { ...spec, _changeReview: review.proof }));
  } catch (error) {
    const checked = await verify(call, spec, review).catch(() => null);
    if (checked?.status === 'APPLIED' && checked.receipt?.output) output(checked.receipt.output);
    else throw error;
  }
}

run(process.argv.slice(2)).catch(error => {
  const message = error.code === 'EEXIST' ? '输出文件已存在，请使用新路径' : error.message;
  stderr.write((message || '执行失败') + '\n');
  process.exitCode = 1;
});
