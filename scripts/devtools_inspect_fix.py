#!/usr/bin/env python3
"""
诊断并规避 chrome://inspect 里的 serve_rev 404 问题。

核心思路：
1) 连接远程调试端口（默认 127.0.0.1:9222）
2) 读取 /json/version 与 /json/list
3) 输出可直接使用的 inspector URL（基于 ws=...）
4) 若检测到 serve_rev 哈希，额外探测该路径是否 404 并给出结论
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from typing import Any
from urllib import error, request


@dataclass
class Endpoint:
    host: str
    port: int

    @property
    def base(self) -> str:
        return f"http://{self.host}:{self.port}"


def get_json(url: str, timeout: float) -> Any:
    req = request.Request(url, headers={"User-Agent": "devtools-inspect-fix/1.0"})
    try:
        with request.urlopen(req, timeout=timeout) as resp:
            if resp.status != 200:
                raise RuntimeError(f"请求 {url} 返回状态码 {resp.status}")
            return json.loads(resp.read().decode("utf-8"))
    except error.HTTPError as exc:
        raise RuntimeError(f"请求 {url} 失败：HTTP {exc.code}") from exc
    except error.URLError as exc:
        raise RuntimeError(f"请求 {url} 失败：{exc.reason}") from exc
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"请求 {url} 成功，但响应不是合法 JSON") from exc


def get_status_code(url: str, timeout: float) -> int | None:
    req = request.Request(url, method="GET")
    try:
        with request.urlopen(req, timeout=timeout) as resp:
            return resp.status
    except error.HTTPError as exc:
        return exc.code
    except error.URLError:
        return None


def parse_serve_rev_hash(text: str) -> str | None:
    match = re.search(r"serve_rev/@([0-9a-f]{40})", text, flags=re.IGNORECASE)
    if not match:
        return None
    return match.group(1)


def pick_target(targets: list[dict[str, Any]], target_index: int) -> dict[str, Any] | None:
    if not targets:
        return None

    if target_index >= 0 and target_index < len(targets):
        return targets[target_index]

    # 优先挑 page/webview，其次第一个可调试对象
    preferred = ("page", "webview")
    for target in targets:
        if target.get("type") in preferred:
            return target
    return targets[0]


def normalize_ws_value(ws_url: str) -> str:
    # inspector.html?ws= 后面需要 host:port/path 形式
    if ws_url.startswith("ws://"):
        return ws_url[len("ws://") :]
    if ws_url.startswith("wss://"):
        return ws_url[len("wss://") :]
    return ws_url


def print_header(endpoint: Endpoint, version_info: dict[str, Any]) -> None:
    print("=== DevTools 远程调试诊断 ===")
    print(f"调试端点: {endpoint.base}")
    print(f"Browser: {version_info.get('Browser', 'unknown')}")
    print(f"Protocol-Version: {version_info.get('Protocol-Version', 'unknown')}")
    print(f"webSocketDebuggerUrl: {version_info.get('webSocketDebuggerUrl', 'N/A')}")
    print()


def main() -> int:
    parser = argparse.ArgumentParser(
        description="修复/规避 chrome://inspect 的 serve_rev 404 问题"
    )
    parser.add_argument("--host", default="127.0.0.1", help="远程调试主机，默认 127.0.0.1")
    parser.add_argument("--port", type=int, default=9222, help="远程调试端口，默认 9222")
    parser.add_argument(
        "--target-index",
        type=int,
        default=-1,
        help="选中 /json/list 的第几个 target（从 0 开始），默认自动挑选",
    )
    parser.add_argument(
        "--failing-url",
        default="",
        help="可选：把报错里的 URL 贴进来，脚本会提取 serve_rev 哈希并探测 404",
    )
    parser.add_argument("--timeout", type=float, default=3.0, help="请求超时时间（秒）")
    args = parser.parse_args()

    endpoint = Endpoint(args.host, args.port)

    try:
        version_info = get_json(f"{endpoint.base}/json/version", timeout=args.timeout)
    except RuntimeError as exc:
        print(f"[错误] 无法连接远程调试端口：{exc}")
        print()
        print("建议检查：")
        print("1) Chrome 是否以 --remote-debugging-port 启动")
        print("2) adb 端口转发是否正确（Android 场景）")
        print("3) 本机防火墙/代理是否拦截了该端口")
        return 2

    try:
        targets = get_json(f"{endpoint.base}/json/list", timeout=args.timeout)
        if not isinstance(targets, list):
            raise RuntimeError("/json/list 返回数据不是数组")
    except RuntimeError as exc:
        print_header(endpoint, version_info)
        print(f"[警告] 读取 /json/list 失败：{exc}")
        targets = []

    print_header(endpoint, version_info)

    selected = pick_target(targets, args.target_index)
    ws_url = ""
    frontend_url = ""

    if selected:
        ws_url = str(selected.get("webSocketDebuggerUrl", "")).strip()
        frontend_url = str(selected.get("devtoolsFrontendUrl", "")).strip()
        print("已选 target:")
        print(f"  id: {selected.get('id', 'unknown')}")
        print(f"  type: {selected.get('type', 'unknown')}")
        print(f"  title: {selected.get('title', '')}")
        print()
    else:
        ws_url = str(version_info.get("webSocketDebuggerUrl", "")).strip()

    if ws_url:
        inspector_url = f"{endpoint.base}/devtools/inspector.html?ws={normalize_ws_value(ws_url)}"
        print("推荐打开以下 URL（通常可绕过 chrome://inspect 的 serve_rev 404）:")
        print(inspector_url)
        print()
    else:
        print("[警告] 未拿到 webSocketDebuggerUrl，无法生成 inspector URL。")
        print()

    if frontend_url:
        if frontend_url.startswith("http://") or frontend_url.startswith("https://"):
            full_frontend = frontend_url
        elif frontend_url.startswith("/"):
            full_frontend = f"{endpoint.base}{frontend_url}"
        else:
            full_frontend = f"{endpoint.base}/{frontend_url}"
        print("目标返回的 devtoolsFrontendUrl:")
        print(full_frontend)
        print()

    serve_rev_hash = None
    if args.failing_url:
        serve_rev_hash = parse_serve_rev_hash(args.failing_url)
    if not serve_rev_hash and frontend_url:
        serve_rev_hash = parse_serve_rev_hash(frontend_url)

    if serve_rev_hash:
        probe_url = f"{endpoint.base}/devtools/remote/serve_rev/@{serve_rev_hash}/inspector.html"
        code = get_status_code(probe_url, timeout=args.timeout)
        print(f"探测 serve_rev 资源: {probe_url}")
        if code == 404:
            print("[结论] serve_rev 资源返回 404，属于前端版本不匹配或资源缺失。")
            print("       请优先使用上面的 inspector.html?ws=... 链接调试。")
        elif code is None:
            print("[结论] 无法探测 serve_rev 资源（网络不可达或被拦截）。")
            print("       请检查代理/防火墙，并优先使用 inspector.html?ws=... 链接。")
        else:
            print(f"[结论] serve_rev 资源可访问（HTTP {code}）。")
            print("       若 chrome://inspect 仍报错，请清理浏览器缓存并确保本机 Chrome 与目标版本接近。")
        print()

    print("附加建议:")
    print("- 本机 Chrome 与被调试目标尽量使用相近主版本号")
    print("- 不要通过会改写 URL/响应头的代理访问调试端口")
    print("- Android 场景先执行: adb forward tcp:9222 localabstract:chrome_devtools_remote")
    return 0


if __name__ == "__main__":
    sys.exit(main())
