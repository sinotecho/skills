import { createHash, randomBytes, randomUUID } from 'node:crypto';
import { spawn } from 'node:child_process';
import { mkdir, readdir, rename, rm } from 'node:fs/promises';
import { createServer } from 'node:http';
import { homedir } from 'node:os';
import { dirname, join } from 'node:path';
import { setTimeout as delay } from 'node:timers/promises';

import { readJson, writeNewJson } from './report-config.mjs';

const path = '/sinotecho-Bi-api/integrations';
const callback = '/sinotecho-report-cli/oauth/callback';
const scope = 'bi.reports.write';
const manageScope = 'bi.reports.manage';
const jsonLimit = 3_000_000;
const tokenPattern = /^[a-z0-9_-]{30,512}$/i;
const digest = (value, encoding = 'hex') => createHash('sha256').update(value).digest(encoding);
const secret = () => randomBytes(32).toString('base64url');

export function siteOrigin(value, allowHttp = false) {
  if (!value) throw new Error('请通过 --host 或 SINOTECHO_REPORT_HOST 指定天工 BI 地址');
  if (!/^https?:\/\/[^/?#\\\s@]+\/?$/i.test(value)) {
    throw new Error('天工地址须为 HTTP 或 HTTPS 站点地址，只包含协议、主机和可选端口');
  }
  const url = new URL(value);
  if (url.port === '0') {
    throw new Error('天工地址的端口必须大于零');
  }
  if (url.protocol === 'http:' && !['127.0.0.1', 'localhost', '[::1]'].includes(url.hostname) && !allowHttp &&
      process.env.SINOTECHO_REPORT_HTTP_ORIGIN !== url.origin) {
    throw new Error('内网 HTTP 需将 SINOTECHO_REPORT_HTTP_ORIGIN 设置为该站点的 origin');
  }
  return url.origin;
}

class RequestError extends Error {
  constructor(status, message, code) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

async function request(origin, route, body, token) {
  const response = await fetch(origin + path + route, {
    method: 'POST', redirect: 'error', signal: AbortSignal.timeout(30_000),
    headers: {
      'Content-Type': 'application/json',
      Accept: route === '/mcp' ? 'application/json, text/event-stream' : 'application/json',
      ...(token ? { Authorization: 'Bearer ' + token, 'MCP-Protocol-Version': '2025-11-25' } : {}),
    },
    body: JSON.stringify(body),
  });
  let bytes = 0;
  const chunks = [];
  for await (const chunk of response.body ?? []) {
    bytes += chunk.length;
    if (bytes > jsonLimit) throw new Error('天工响应超过大小限制');
    chunks.push(chunk);
  }
  let data;
  try {
    data = JSON.parse(Buffer.concat(chunks).toString('utf8'));
  } catch {
    throw new RequestError(response.status, '天工接口返回了无效的 JSON（HTTP ' + response.status + '）');
  }
  if (!response.ok) {
    throw new RequestError(response.status, String(data?.message || data?.error_description ||
      data?.error || '天工请求失败（HTTP ' + response.status + '）').slice(0, 300), data?.error);
  }
  return data;
}

export function client(origin, token) {
  return async (name, args = {}) => {
    const id = randomUUID();
    const reply = await request(origin, '/mcp', {
      jsonrpc: '2.0', id, method: 'tools/call', params: { name, arguments: args },
    }, token);
    if (reply?.id !== id) throw new Error('天工返回的调用编号无效');
    if (reply.error || reply.result?.isError) {
      throw new RequestError(200, String(reply.error?.message ||
        reply.result?.content?.[0]?.text || '天工工具执行失败').slice(0, 300));
    }
    const result = reply.result?.structuredContent;
    if (!result || typeof result !== 'object') throw new Error('天工返回的工具结果无效');
    return result;
  };
}

function sessionFile(origin) {
  return join(configDirectory(), digest(origin) + '.json');
}

function configDirectory() {
  return process.env.SINOTECHO_REPORT_CONFIG_DIR || join(homedir(), '.sinotecho-report');
}

async function readOptionalJson(file, limit) {
  try {
    return await readJson(file, limit);
  } catch (error) {
    if (error.code !== 'ENOENT') throw error;
  }
}

async function readSite(file, packaged = false) {
  const value = await readOptionalJson(file, 4096);
  if (value === undefined) return;
  if (typeof value?.origin !== 'string' || Object.keys(value).some(key => key !== 'origin' &&
      !(packaged && key === 'allowHttp' && value.allowHttp === true))) {
    throw new Error('默认站点配置无效');
  }
  return siteOrigin(value.origin, value.allowHttp === true);
}

export async function resolveOrigin(host) {
  const explicit = host || process.env.SINOTECHO_REPORT_HOST;
  if (explicit) return siteOrigin(explicit);
  const packaged = await readSite(new URL('../site.json', import.meta.url), true);
  if (packaged) return packaged;
  if (process.env.SINOTECHO_REPORT_TOKEN?.trim()) {
    throw new Error('使用 SINOTECHO_REPORT_TOKEN 时，请同时配置令牌所属的天工 BI 站点');
  }
  const folder = configDirectory();
  const remembered = await readSite(join(folder, 'default-site.json'));
  if (remembered) return remembered;

  let files;
  try {
    files = await readdir(folder);
  } catch (error) {
    if (error.code !== 'ENOENT') throw error;
    files = [];
  }
  const sessions = files.filter(file => /^[a-f0-9]{64}\.json$/.test(file));
  if (sessions.length === 1) {
    const file = join(folder, sessions[0]);
    const value = await readOptionalJson(file, 16_000);
    if (typeof value?.origin === 'string') {
      const origin = siteOrigin(value.origin);
      if (sessionFile(origin) === file && await readSession(origin)) return origin;
    }
  }
  throw new Error('报表 Skill 尚未设置默认站点，请使用单位提供的 Skill 安装包，或首次运行 auth login --host <天工 BI 地址>');
}

async function readSession(origin) {
  const value = await readOptionalJson(sessionFile(origin), 16_000);
  if (value === undefined) return;
  if (value?.origin !== origin || !tokenPattern.test(value.accessToken ?? '') ||
      !tokenPattern.test(value.refreshToken ?? '') || typeof value.clientId !== 'string' ||
      !Number.isFinite(value.expiresAt)) throw new Error('本地天工授权记录无效，请重新登录');
  return value;
}

async function writeLocalConfig(file, value) {
  const folder = dirname(file);
  await mkdir(folder, { recursive: true, mode: 0o700 });
  const temp = join(folder, '.' + randomUUID() + '.tmp');
  try {
    await writeNewJson(temp, value);
    await rename(temp, file);
  } finally {
    await rm(temp, { force: true });
  }
}

async function saveSession(origin, clientId, reply) {
  const granted = new Set(typeof reply?.scope === 'string' ? reply.scope.split(/\s+/) : []);
  if (!tokenPattern.test(reply?.access_token ?? '') || !tokenPattern.test(reply?.refresh_token ?? '') ||
      !granted.has(scope) || [...granted].some(item => item !== scope && item !== manageScope) ||
      !Number.isFinite(reply.expires_in) || reply.expires_in <= 0 || reply.expires_in > 86_400) {
    throw new Error('天工返回的授权范围或令牌无效');
  }
  const value = {
    origin, clientId, accessToken: reply.access_token, refreshToken: reply.refresh_token,
    expiresAt: Date.now() + reply.expires_in * 1000, scope: reply.scope,
  };
  await writeLocalConfig(sessionFile(origin), value);
  return value;
}

export async function accessToken(origin) {
  const provided = process.env.SINOTECHO_REPORT_TOKEN?.trim();
  if (provided) {
    if (!tokenPattern.test(provided)) throw new Error('SINOTECHO_REPORT_TOKEN 格式无效');
    return provided;
  }
  const current = await readSession(origin);
  if (!current) throw new Error('该站点尚未授权，请运行 sinotecho-report auth login');
  if (current.expiresAt > Date.now() + 30_000) return current.accessToken;
  try {
    const token = await request(origin, '/token', {
      grant_type: 'refresh_token', refresh_token: current.refreshToken, client_id: current.clientId,
      resource: origin + path + '/mcp',
    });
    return (await saveSession(origin, current.clientId, token)).accessToken;
  } catch (error) {
    if (error.code !== 'invalid_grant') throw error;
    // A second process can reach the server before the single-use refresh is stored locally.
    for (let attempt = 0; attempt < 12; attempt++) {
      const next = await readSession(origin);
      if (next && next.refreshToken !== current.refreshToken && next.expiresAt > Date.now()) return next.accessToken;
      await delay(150);
    }
    throw new Error('天工授权已失效，请重新登录');
  }
}

export async function authStatus(origin) {
  if (process.env.SINOTECHO_REPORT_TOKEN?.trim()) return { origin, source: 'environment' };
  const session = await readSession(origin);
  return session ? { origin, source: 'browser', expiresAt: new Date(session.expiresAt).toISOString() }
    : { origin, source: null };
}

export async function logout(origin) {
  const session = await readSession(origin);
  if (session) {
    await request(origin, '/revoke', { client_id: session.clientId, token: session.refreshToken });
    const active = await readSession(origin);
    if (active?.clientId === session.clientId) await rm(sessionFile(origin), { force: true });
  }
  return { origin, revoked: Boolean(session) };
}

function openBrowser(url) {
  const platform = process.platform;
  const command = platform === 'win32' ? 'rundll32.exe' : platform === 'darwin' ? 'open' : 'xdg-open';
  const args = platform === 'win32' ? ['url.dll,FileProtocolHandler', url] : [url];
  const child = spawn(command, args, { detached: true, stdio: 'ignore', windowsHide: true });
  child.on('error', () => process.stderr.write('浏览器未自动打开，请使用上方地址。\n'));
  child.unref();
}

export async function browserLogin(origin, noBrowser = false) {
  const state = secret();
  const verifier = secret();
  const resource = origin + path + '/mcp';
  let finish;
  const result = new Promise(resolve => { finish = resolve; });
  const server = createServer((req, res) => {
    const intended = req.method === 'GET' && req.headers.host === '127.0.0.1:' + server.address().port &&
      req.url?.startsWith(callback + '?');
    const params = intended ? new URLSearchParams(req.url.slice(callback.length + 1)) : new URLSearchParams();
    const code = params.get('code'), denied = params.get('error');
    const match = params.get('state') === state;
    const success = match && tokenPattern.test(code ?? '');
    res.writeHead(success ? 200 : 400, {
      'Content-Type': 'text/plain; charset=utf-8', 'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer',
      'Content-Security-Policy': "default-src 'none'", Connection: 'close',
    });
    res.end(success ? '已收到天工授权，请返回终端。' : '授权未完成，请查看终端。');
    if (success || match && denied) finish(success ? code : null);
  });
  await new Promise((resolve, reject) => {
    server.once('error', reject);
    server.listen(0, '127.0.0.1', resolve);
  });
  const timeout = setTimeout(() => finish(null), 300_000);
  try {
    const redirect = 'http://127.0.0.1:' + server.address().port + callback;
    const registration = await request(origin, '/register', {
      client_name: '天工报表 CLI', redirect_uris: [redirect], token_endpoint_auth_method: 'none',
    });
    if (typeof registration?.client_id !== 'string' || !registration.client_id) throw new Error('天工未返回客户端编号');
    const authorization = new URL(origin + path + '/authorize');
    authorization.search = new URLSearchParams({
      client_id: registration.client_id, redirect_uri: redirect, scope, resource, state, response_type: 'code',
      code_challenge_method: 'S256', code_challenge: digest(verifier, 'base64url'),
    }).toString();
    process.stderr.write('请在本机浏览器完成天工授权：\n' + authorization.href + '\n');
    if (!noBrowser) openBrowser(authorization.href);
    const code = await result;
    if (!code) throw new Error('天工授权已取消或超时');
    const reply = await request(origin, '/token', {
      grant_type: 'authorization_code', client_id: registration.client_id, resource,
      code, code_verifier: verifier, redirect_uri: redirect,
    });
    await saveSession(origin, registration.client_id, reply);
    await writeLocalConfig(join(configDirectory(), 'default-site.json'), { origin });
    return { origin, authorized: true, scope };
  } finally {
    clearTimeout(timeout);
    await new Promise(resolve => server.close(resolve));
  }
}
