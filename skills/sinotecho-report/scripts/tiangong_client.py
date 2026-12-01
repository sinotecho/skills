"""Transport and OAuth for the TianGong report tools."""

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import sys
import time
import webbrowser
from datetime import datetime, timezone
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import uuid4

from report_config import matches, number, read_json, write_json


INTEGRATION = "/sinotecho-Bi-api/integrations"
CALLBACK = "/sinotecho-report-cli/oauth/callback"
SCOPE = "bi.reports.write"
MANAGE_SCOPE = "bi.reports.manage"
TOKEN = re.compile(r"[a-zA-Z0-9_-]{30,512}")
REPLY_LIMIT = 3_000_000
LOOPBACK = ("127.0.0.1", "localhost", "::1")


class RequestError(ValueError):
    def __init__(self, message, code=None):
        super().__init__(str(message)[:300])
        self.code = code


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, *args):
        # An access token must stay on the configured origin.
        return None


def site_origin(value, *, allow_http=False):
    if not value:
        raise ValueError("请通过 --host 或 SINOTECHO_REPORT_HOST 指定天工 BI 地址")
    if any(char.isspace() or ord(char) < 32 for char in value) or any(char in value for char in "\\?#"):
        raise ValueError("天工地址须为 HTTP 或 HTTPS 站点地址，只包含协议、主机和可选端口")
    url = urlsplit(value)
    host, port = url.hostname, url.port
    if (not host or url.username is not None or url.password is not None or url.path not in ("", "/")
            or url.scheme not in ("https", "http") or port == 0):
        raise ValueError("天工地址须为 HTTP 或 HTTPS 站点地址，只包含协议、主机和可选端口")
    authority = f"[{host}]" if ":" in host else host.encode("idna").decode("ascii")
    origin = f"{url.scheme}://{authority}" + (f":{port}" if port is not None and port != {"http": 80, "https": 443}[url.scheme] else "")
    if (url.scheme == "http" and host not in LOOPBACK and not allow_http
            and os.environ.get("SINOTECHO_REPORT_HTTP_ORIGIN") != origin):
        raise ValueError("内网 HTTP 需将 SINOTECHO_REPORT_HTTP_ORIGIN 设置为该站点的 origin")
    return origin


def config_directory():
    return Path(os.environ.get("SINOTECHO_REPORT_CONFIG_DIR") or Path.home() / ".sinotecho-report")


def read_site(path, *, packaged=False):
    try:
        value = read_json(path, 4096)
    except FileNotFoundError:
        return None
    fields = {"origin", "allowHttp"} if packaged else {"origin"}
    if (not isinstance(value, dict) or not value.keys() <= fields or not isinstance(value.get("origin"), str)
            or ("allowHttp" in value and value["allowHttp"] is not True)):
        raise ValueError(f"默认站点配置 {path.name} 无效")
    return site_origin(value["origin"], allow_http=value.get("allowHttp") is True)


def resolve_origin(host):
    explicit = host or os.environ.get("SINOTECHO_REPORT_HOST")
    if explicit:
        return site_origin(explicit)
    packaged = read_site(Path(__file__).resolve().parents[1] / "site.json", packaged=True)
    if packaged:
        return packaged
    if os.environ.get("SINOTECHO_REPORT_TOKEN", "").strip():
        raise ValueError("使用 SINOTECHO_REPORT_TOKEN 时，请同时配置令牌所属的天工 BI 站点")
    remembered = read_site(config_directory() / "default-site.json")
    if remembered:
        return remembered

    # Installations that already have a single authorization can use it immediately.
    sessions = [path for path in config_directory().glob("*.json") if re.fullmatch(r"[a-f0-9]{64}\.json", path.name)]
    if len(sessions) == 1:
        value = read_json(sessions[0], 16_000)
        if isinstance(value, dict) and isinstance(value.get("origin"), str):
            origin = site_origin(value["origin"])
            if session_file(origin) == sessions[0] and read_session(origin):
                return origin
    raise ValueError("报表 Skill 尚未设置默认站点，请使用单位提供的 Skill 安装包，或首次运行 auth login --host <天工 BI 地址>")


def request(origin, path, data, token=None, *, base=INTEGRATION, reply_limit=REPLY_LIMIT):
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if path == "/mcp":
        headers["Accept"] = "application/json, text/event-stream"
    if token:
        headers.update({"Authorization": f"Bearer {token}", "MCP-Protocol-Version": "2025-11-25"})
    payload = None if data is None else json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8")
    req = Request(origin + base + path, payload, headers)
    try:
        response = build_opener(NoRedirect).open(req, timeout=30)
    except HTTPError as error:
        response = error
    except (OSError, URLError, HTTPException) as error:
        raise RequestError("无法连接天工接口，请检查站点地址和网络") from error
    with response:
        status = response.status
        if 300 <= status < 400:
            raise RequestError(f"天工接口返回重定向（HTTP {status}）")
        try:
            raw = response.read(reply_limit + 1)
        except (OSError, HTTPException) as error:
            raise RequestError("天工响应中断") from error
        if len(raw) > reply_limit:
            raise RequestError("天工响应超过大小限制")
        try:
            result = json.loads(raw)
        except (ValueError, RecursionError) as error:
            raise RequestError(f"天工接口返回了无效的 JSON（HTTP {status}）") from error
    if not isinstance(result, dict):
        raise RequestError("天工返回的接口结果无效")
    if status >= 400:
        raise RequestError(result.get("message") or result.get("error_description") or result.get("error") or f"天工请求失败（HTTP {status}）", result.get("error"))
    return result


def call_tool(origin, name, arguments):
    manage = "bi_manage_report"
    if name == "bi_plan_report_chart" or (name == "bi_get_report" and arguments.get("includeDocument")) or (
        (name == manage or name in ("bi_preview_change", "bi_verify_change") and arguments.get("tool") == manage)
        and len(json.dumps(arguments, ensure_ascii=False).encode("utf-8")) > 900_000
    ):
        return report_request(origin, "/report-skill-design", {"name": name, "arguments": arguments}, reply_limit=10_000_000)
    call_id = str(uuid4())
    reply = request(origin, "/mcp", {"jsonrpc": "2.0", "id": call_id, "method": "tools/call",
                                     "params": {"name": name, "arguments": arguments}}, access_token(origin))
    if reply.get("id") != call_id:
        raise RequestError("天工返回的调用编号无效")
    error = reply.get("error")
    result = reply.get("result")
    if isinstance(error, dict):
        raise RequestError(error.get("message") or "天工工具执行失败")
    if not isinstance(result, dict):
        raise RequestError("天工返回的工具结果无效")
    if result.get("isError"):
        blocks = result.get("content")
        message = next((block.get("text") for block in blocks if isinstance(block, dict) and block.get("text")), None) if isinstance(blocks, list) else None
        raise RequestError(message or "天工工具执行失败")
    structured = result.get("structuredContent")
    if not isinstance(structured, dict):
        raise RequestError("天工返回的工具结果无效")
    return structured


def session_file(origin):
    return config_directory() / (hashlib.sha256(origin.encode("utf-8")).hexdigest() + ".json")


def read_session(origin):
    try:
        value = read_json(session_file(origin), 16_000)
    except FileNotFoundError:
        return None
    if (not isinstance(value, dict) or value.get("origin") != origin or not matches(TOKEN, value.get("accessToken"))
            or not matches(TOKEN, value.get("refreshToken")) or not isinstance(value.get("clientId"), str)
            or not number(value.get("expiresAt")) or not 0 < value["expiresAt"] < 253402300799000):
        raise ValueError("本地天工授权记录无效，请重新登录")
    return value


def write_local_config(path, value):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temporary = path.with_name(f".{uuid4()}.tmp")
    try:
        write_json(temporary, value)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def save_session(origin, client_id, reply):
    lifetime = reply.get("expires_in")
    scope = reply.get("scope")
    if (not matches(TOKEN, reply.get("access_token")) or not matches(TOKEN, reply.get("refresh_token"))
            or not isinstance(scope, str) or set(scope.split()) not in ({SCOPE}, {SCOPE, MANAGE_SCOPE})
            or not number(lifetime) or not 0 < lifetime <= 86_400):
        raise ValueError("天工返回的授权范围或令牌无效")
    value = {"origin": origin, "clientId": client_id, "accessToken": reply["access_token"], "refreshToken": reply["refresh_token"],
             "expiresAt": int((time.time() + lifetime) * 1000), "scope": scope}
    write_local_config(session_file(origin), value)
    return value


def access_token(origin):
    token = os.environ.get("SINOTECHO_REPORT_TOKEN", "").strip()
    if token:
        if not matches(TOKEN, token):
            raise ValueError("SINOTECHO_REPORT_TOKEN 格式无效")
        return token
    current = read_session(origin)
    if not current:
        raise ValueError("该站点尚未授权，请运行 auth login")
    if current["expiresAt"] > (time.time() + 30) * 1000:
        return current["accessToken"]
    try:
        reply = request(origin, "/token", {"grant_type": "refresh_token", "refresh_token": current["refreshToken"],
                                           "client_id": current["clientId"], "resource": origin + INTEGRATION + "/mcp"})
    except RequestError as error:
        if error.code != "invalid_grant":
            raise
        # A concurrent command may have just rotated the refresh token.
        for _ in range(12):
            latest = read_session(origin)
            if latest and latest["refreshToken"] != current["refreshToken"] and latest["expiresAt"] > time.time() * 1000:
                return latest["accessToken"]
            time.sleep(0.15)
        raise ValueError("天工授权已失效，请重新登录") from error
    return save_session(origin, current["clientId"], reply)["accessToken"]


def auth_status(origin):
    if os.environ.get("SINOTECHO_REPORT_TOKEN", "").strip():
        return {"origin": origin, "source": "environment"}
    current = read_session(origin)
    if not current:
        return {"origin": origin, "source": None}
    expiry = datetime.fromtimestamp(current["expiresAt"] / 1000, timezone.utc)
    return {"origin": origin, "source": "browser", "scope": current.get("scope", SCOPE),
            "expiresAt": expiry.isoformat(timespec="milliseconds").replace("+00:00", "Z")}


def auth_logout(origin):
    current = read_session(origin)
    if current:
        request(origin, "/revoke", {"client_id": current["clientId"], "token": current["refreshToken"]})
        latest = read_session(origin)
        if latest and latest["clientId"] == current["clientId"]:
            session_file(origin).unlink(missing_ok=True)
    return {"origin": origin, "revoked": bool(current)}


def callback_handler(state, result):
    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            self.request.settimeout(3)
            super().setup()

        def log_message(self, *args):
            # The callback query contains a short-lived authorization code.
            pass

        def do_GET(self):
            params = {}
            if self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}" and self.path.startswith(CALLBACK + "?"):
                try:
                    params = parse_qs(self.path[len(CALLBACK) + 1:], max_num_fields=12)
                except ValueError:
                    pass
            received = params.get("state", [""])
            state_matches = len(received) == 1 and hmac.compare_digest(received[0].encode("utf-8"), state.encode("ascii"))
            codes = params.get("code", [])
            success = state_matches and len(codes) == 1 and matches(TOKEN, codes[0]) and "error" not in params
            if success or (state_matches and "error" in params):
                result.append(codes[0] if success else None)
            message = ("已收到天工授权，请返回终端。" if success else "授权未完成，请查看终端。").encode("utf-8")
            self.send_response(200 if success else 400)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(message)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", "default-src 'none'")
            self.end_headers()
            self.wfile.write(message)

    return Handler


def auth_login(origin, no_browser, manage=False):
    state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")
    resource = origin + INTEGRATION + "/mcp"
    scope = f"{SCOPE} {MANAGE_SCOPE}" if manage else SCOPE
    result = []
    with HTTPServer(("127.0.0.1", 0), callback_handler(state, result)) as server:
        server.timeout = 1
        redirect = f"http://127.0.0.1:{server.server_port}{CALLBACK}"
        registered = request(origin, "/register", {"client_name": "天工报表 CLI", "redirect_uris": [redirect], "token_endpoint_auth_method": "none"})
        client_id = registered.get("client_id")
        if not isinstance(client_id, str) or not client_id:
            raise ValueError("天工未返回客户端编号")
        authorization = origin + INTEGRATION + "/authorize?" + urlencode({
            "client_id": client_id, "redirect_uri": redirect, "scope": scope, "resource": resource,
            "state": state, "response_type": "code", "code_challenge_method": "S256", "code_challenge": challenge,
        })
        print("请在本机浏览器完成天工授权：\n" + authorization, file=sys.stderr, flush=True)
        if not no_browser:
            try:
                webbrowser.open(authorization)
            except webbrowser.Error:
                pass
        deadline = time.monotonic() + 300
        while not result and time.monotonic() < deadline:
            server.handle_request()
    if not result or not result[0]:
        raise ValueError("天工授权已取消或超时")
    reply = request(origin, "/token", {"grant_type": "authorization_code", "client_id": client_id, "resource": resource,
                                       "code": result[0], "code_verifier": verifier, "redirect_uri": redirect})
    if not isinstance(reply.get("scope"), str) or set(reply["scope"].split()) != set(scope.split()):
        raise ValueError("天工返回的授权范围与请求不一致")
    save_session(origin, client_id, reply)
    write_local_config(config_directory() / "default-site.json", {"origin": origin})
    return {"origin": origin, "authorized": True, "scope": reply["scope"]}


def report_request(origin, route, arguments, *, reply_limit=REPLY_LIMIT):
    result = request(origin, route, arguments, access_token(origin), base="/sinotecho-Bi-api/visual-studio", reply_limit=reply_limit)
    if result.get("code") != 0 or not isinstance(result.get("data"), dict):
        raise RequestError(result.get("message") or "天工报表接口返回无效结果")
    return result["data"]


def download_layout(origin, report_id, format_name, parameters, output):
    spec = {"items": [{"reportId": report_id, "format": format_name, "parameters": parameters}]}
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {access_token(origin)}"}
    req = Request(origin + "/sinotecho-Bi-api/visual-studio/report-export/skill-layout", json.dumps(spec).encode("utf-8"), headers)
    expected = {"pdf": "application/pdf", "excel": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                "word": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}[format_name]
    return {**download_report_file(req, output, {expected}), "format": format_name}


def download_job_artifact(origin, job_id, entry, output):
    url = f"{origin}/sinotecho-Bi-api/visual-studio/report-export-jobs/skill/{job_id}/history/{entry}/download"
    req = Request(url, headers={"Authorization": f"Bearer {access_token(origin)}"})
    return download_report_file(req, output, {"application/zip", "application/pdf", "application/octet-stream",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"})


def download_report_file(req, output, allowed_types):
    try:
        response = build_opener(NoRedirect).open(req, timeout=120)
    except HTTPError as error:
        with error:
            try:
                result = json.loads(error.read(32_768))
            except (ValueError, HTTPException):
                result = {}
        raise RequestError((result.get("message") if isinstance(result, dict) else None) or f"导出失败（HTTP {error.status}）") from error
    with response:
        if response.headers.get_content_type() not in allowed_types:
            raise RequestError("天工未返回请求的文件格式")
        path = Path(output)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            with os.fdopen(fd, "wb") as target:
                size = 0
                while chunk := response.read(65_536):
                    size += len(chunk)
                    if size > 100 * 1024 * 1024:
                        raise RequestError("报表导出文件超过100MB")
                    target.write(chunk)
                length = response.headers.get("Content-Length")
                if not size or length and size != int(length):
                    raise RequestError("报表导出文件不完整")
        except (OSError, ValueError, KeyboardInterrupt):
            path.unlink(missing_ok=True)
            raise
        except HTTPException as error:
            path.unlink(missing_ok=True)
            raise RequestError("报表导出响应中断") from error
    return {"file": str(path), "size": size}
