import { createHash } from 'node:crypto';
import { readFile, writeFile, stat } from 'node:fs/promises';

import { buildReport } from './report-layout.mjs';

const maxInput = 1_050_000;

export async function readJson(path, maxBytes = maxInput) {
  if (!path) throw new Error('请提供 JSON 文件路径');
  const info = await stat(path);
  if (!info.isFile() || info.size > maxBytes) throw new Error('JSON 文件无效或超过大小限制');
  const bytes = await readFile(path);
  if (bytes.length > maxBytes) throw new Error('JSON 文件超过大小限制');
  try {
    return JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(bytes), (_key, value) => {
      if (typeof value === 'number' && !Number.isFinite(value)) throw new Error('number out of range');
      return value;
    });
  } catch {
    throw new Error('请提供有效的 UTF-8 JSON 文件');
  }
}

export async function readConfig(path) {
  const value = await readJson(path);
  buildReport(value);
  return value;
}

export function configHash(value) {
  const canonical = JSON.stringify(value, (_key, item) =>
    item && typeof item === 'object' && !Array.isArray(item)
      ? Object.fromEntries(Object.keys(item).sort().map(key => [key, item[key]]))
      : item);
  return createHash('sha256').update(canonical).digest('hex');
}

export async function writeNewJson(path, value) {
  await writeFile(path, JSON.stringify(value, null, 2) + '\n', { encoding: 'utf8', flag: 'wx', mode: 0o600 });
}

export function compileReport(value) {
  const { after, bindings, mockBindings, document } = buildReport(value);
  if (bindings.length || mockBindings.length) throw new Error('绑定服务端数据集或 Mock 的报表请在线创建，离线文件使用内联 records 或静态明细');
  return { name: after.name, document };
}
