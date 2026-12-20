#!/usr/bin/env python
"""在场 ZAICHANG · Windows 桌面启动器。

从桌面 / 开始菜单快捷方式（pythonw，无控制台窗口）启动：

    python desktop.py                      # 沿用 .env / 环境变量中的 provider
    python desktop.py --provider damai     # 本次仅覆盖 TICKET_PROVIDER（不改 .env）
    python desktop.py --provider bilibili
    python desktop.py --no-browser --port 8890 --data-dir D:\\tmp\\zc-data
    python desktop.py --check
    python desktop.py --install
    python desktop.py --uninstall

行为概要（详见 docs/DESKTOP.md）：
  * 首选端口上已有「本应用 + 同 provider」→ 直接复用，不新起、不停止它；
  * 否则从首选端口向上找空闲端口，在当前进程的后台线程内启动 uvicorn（仅 127.0.0.1）；
  * 用 Edge / Chrome 的独立 profile（<data_dir>/desktop_profile）以 --app 模式打开窗口；
  * 若服务由本启动器启动：以 desktop_profile 下的窗口 / 浏览器进程全部关闭为准，优雅停止 uvicorn；
  * 若只是复用已有服务：窗口关闭后直接退出，绝不停止已有服务；
  * 同一 (数据目录, provider) 同时只允许一个负责服务生命周期的「主启动器」；
    后打开的启动器复用主启动器发布在本机锁文件里的 URL 打开新窗口后立即退出。

只写 <data_dir>/logs/desktop.log；不记录访问密码、Cookie 或 token。
"""

from __future__ import annotations

import argparse
import http.client
import importlib
import importlib.util
import json
import logging
import logging.handlers
import os
import platform
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import uuid
import webbrowser
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable, Sequence

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

APP_NAME = "在场 ZAICHANG"
APP_VERSION = "1.0.0"
PROVIDERS = ("demo", "damai", "bilibili")
PROVIDER_LABELS = {"demo": "演示模式", "damai": "大麦网", "bilibili": "B站会员购"}

PORT_SCAN_LIMIT = 20
HEALTH_TIMEOUT = 0.8
READY_TIMEOUT = 25.0
GRACEFUL_STOP_TIMEOUT = 8.0
FORCE_STOP_TIMEOUT = 3.0
BROWSER_WINDOW_SIZE = "1440,960"
LOG_FILE_NAME = "desktop.log"
PROFILE_DIR_NAME = "desktop_profile"
LOCK_FILE_PREFIX = "desktop.launcher"
READY_PREFIX = "DESKTOP_READY"
STOPPED_PREFIX = "DESKTOP_STOPPED"
CHECK_OK = "DESKTOP_CHECK_OK"
CHECK_FAIL = "DESKTOP_CHECK_FAIL"
INSTALL_OK = "DESKTOP_INSTALL_OK"
UNINSTALL_OK = "DESKTOP_UNINSTALL_OK"

# 运行服务时必需的第三方模块（与 requirements.txt 对应；playwright 仅浏览器下单需要）。
REQUIRED_MODULES = ("fastapi", "uvicorn", "httpx", "dotenv", "qrcode", "PIL", "pydantic")


class DesktopError(RuntimeError):
    """可以直接展示给用户的启动 / 自检 / 安装错误。"""


class _LaunchCancelled(Exception):
    """启动过程中收到 Ctrl+C / SIGTERM / SIGBREAK。"""


# --------------------------------------------------------------------------- 基础输出


def _configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            if stream is not None:
                stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001
            pass


def _stdout_write(text: str) -> None:
    """向 stdout 写一行；pythonw 下 sys.stdout 为 None，静默忽略。"""

    try:
        if sys.stdout is not None:
            sys.stdout.write(text + "\n")
            sys.stdout.flush()
    except Exception:  # noqa: BLE001
        pass


def _stderr_write(text: str) -> None:
    try:
        if sys.stderr is not None:
            sys.stderr.write(text + "\n")
            sys.stderr.flush()
    except Exception:  # noqa: BLE001
        pass


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _resolve_cli_path(raw: str | os.PathLike[str]) -> Path:
    """命令行路径：相对路径按当前工作目录解析（快捷方式的 WorkingDirectory=项目根）。"""

    path = Path(raw).expanduser()
    if not path.is_absolute():
        path = Path.cwd() / path
    return path.resolve()


# --------------------------------------------------------------------------- 参数解析


def _port_value(text: str) -> int:
    try:
        value = int(text)
    except (TypeError, ValueError) as exc:
        raise argparse.ArgumentTypeError("端口必须是 1–65535 的整数") from exc
    if not 1 <= value <= 65535:
        raise argparse.ArgumentTypeError("端口必须在 1–65535 之间")
    return value


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="desktop.py",
        description="在场 ZAICHANG · Windows 桌面启动器：按需启动本地服务，并用 Edge / Chrome 的独立应用窗口打开控制台。",
        epilog=(
            "示例：\n"
            "  python desktop.py\n"
            "  python desktop.py --provider damai\n"
            "  python desktop.py --no-browser --port 8890 --data-dir D:\\tmp\\zc-data\n"
            "  python desktop.py --check\n"
            "  python desktop.py --install\n"
            "  python desktop.py --uninstall\n"
            "详细说明见 docs/DESKTOP.md。"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--provider",
        type=lambda s: s.strip().lower(),
        choices=PROVIDERS,
        default=None,
        metavar="{demo,damai,bilibili}",
        help="本次启动覆盖 TICKET_PROVIDER（不写 .env）；不传则沿用 .env / 环境变量 / 默认 demo。",
    )
    parser.add_argument(
        "--port",
        type=_port_value,
        default=None,
        metavar="N",
        help="首选端口（默认沿用 Settings.from_env().port，一般为 8000）；被占用时向上顺延，最多尝试 20 个。",
    )
    parser.add_argument(
        "--data-dir",
        default=None,
        metavar="PATH",
        help="本次运行的数据目录（日志、密钥、Cookie、桌面 profile 都放这里）；不传沿用 DATA_DIR / data。",
    )
    parser.add_argument(
        "--no-browser",
        action="store_true",
        help="不打开窗口：只启动或复用服务并等待退出（自动化 / 排障用）。就绪后打印 DESKTOP_READY 行。",
    )
    parser.add_argument(
        "--ready-file",
        default=None,
        metavar="PATH",
        help="就绪后把 URL / PID / provider / 是否复用 等写入该 JSON 文件（自动化用）。",
    )
    parser.add_argument(
        "--exit-after",
        type=float,
        default=None,
        metavar="SECONDS",
        help="测试用：就绪 N 秒后自动退出（仅与 --no-browser 搭配，走优雅停止）。",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="只做环境 / 配置 / 浏览器 / 端口 / 图标自检并退出，不启动服务，返回码 0=可启动。",
    )
    parser.add_argument(
        "--install",
        action="store_true",
        help="在当前用户桌面与开始菜单 Programs 创建三个快捷方式后退出（参数 --desktop-dir 等可改目标目录）。",
    )
    parser.add_argument(
        "--uninstall",
        action="store_true",
        help="按精确名称删除三个快捷方式后退出（不存在不报错）。",
    )
    parser.add_argument("--desktop-dir", default=None, metavar="DIR", help="安装 / 卸载用：覆盖桌面目录（测试用）。")
    parser.add_argument("--start-menu-dir", default=None, metavar="DIR", help="安装 / 卸载用：覆盖开始菜单 Programs 目录（测试用）。")
    parser.add_argument(
        "--pythonw-path",
        default=None,
        metavar="EXE",
        help="安装用：指定快捷方式 Target 的 pythonw.exe / python.exe；默认使用当前运行 desktop.py 的 Python。",
    )
    parser.add_argument("--version", action="version", version=f"{APP_NAME} desktop launcher {APP_VERSION}")
    return parser


def _validate_args(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    selected = int(bool(args.install)) + int(bool(args.uninstall)) + int(bool(args.check))
    if selected > 1:
        parser.error("--install、--uninstall、--check 只能同时使用其中一个。")
    install_like = bool(args.install or args.uninstall)
    if (args.desktop_dir or args.start_menu_dir or args.pythonw_path) and not install_like:
        parser.error("--desktop-dir / --start-menu-dir / --pythonw-path 只能与 --install 或 --uninstall 一起使用。")
    if args.exit_after is not None:
        if args.exit_after <= 0:
            parser.error("--exit-after 必须大于 0。")
        if not args.no_browser:
            parser.error("--exit-after 仅与 --no-browser 搭配使用（测试 / 自动化）。")
        if install_like or args.check:
            parser.error("--exit-after 不能与 --install / --uninstall / --check 一起使用。")
    if args.ready_file and (install_like or args.check):
        parser.error("--ready-file 仅用于启动模式。")


# --------------------------------------------------------------------------- 配置 / 环境


def _prepare_env(args: argparse.Namespace) -> None:
    """把本次命令行覆盖写进当前进程环境（不改 .env），之后再导入 app.config。"""

    if args.provider:
        os.environ["TICKET_PROVIDER"] = args.provider
    if args.port is not None:
        os.environ["PORT"] = str(args.port)
    if args.data_dir:
        os.environ["DATA_DIR"] = str(_resolve_cli_path(args.data_dir))


def _load_settings() -> Any:
    """导入 Settings、读取 .env / 环境并校验。仅在配置或依赖错误时抛出 DesktopError。"""

    try:
        from app.config import Settings
    except Exception as exc:  # noqa: BLE001 - 依赖缺失 / 配置模块损坏
        raise DesktopError(
            f"无法加载项目配置（{type(exc).__name__}: {exc}）。"
            "请确认使用安装过 requirements.txt 依赖的 Python 运行，或先执行 pip install -r requirements.txt。"
        ) from exc
    try:
        settings = Settings.from_env()
        settings.validate()
    except ValueError as exc:
        raise DesktopError(f"配置无效：{exc}") from exc
    return settings


def _set_service_env(provider: str, data_dir: Path, port: int) -> None:
    """为本次启动的进程内服务固定环境变量（不写回 .env）。"""

    os.environ["TICKET_PROVIDER"] = provider
    os.environ["DATA_DIR"] = str(data_dir)
    os.environ["PORT"] = str(port)
    os.environ["HOST"] = "127.0.0.1"  # 桌面启动只监听本机回环
    # 控制台窗口与收银台都在本机 127.0.0.1:<port>，避免 .env 里旧端口 / 反代地址导致链接错位。
    os.environ["PUBLIC_BASE_URL"] = f"http://127.0.0.1:{port}"


def _create_app() -> tuple[Any, Any]:
    """按当前环境变量创建 FastAPI app。app.main 的模块级 app 会在此前导入时创建一次（无 lifespan）。"""

    try:
        from app.config import Settings
        from app.main import create_app
    except ImportError as exc:
        raise DesktopError(
            f"缺少运行依赖（{exc}）。请使用安装过 requirements.txt 依赖的 Python，或先执行 pip install -r requirements.txt。"
        ) from exc
    try:
        settings = Settings.from_env()
        settings.validate()
        app = create_app(settings)
    except ValueError as exc:
        raise DesktopError(f"配置无效：{exc}") from exc
    return app, settings


# --------------------------------------------------------------------------- 健康检查与端口


def probe_health(port: int, timeout: float = HEALTH_TIMEOUT) -> dict[str, Any] | None:
    """GET http://127.0.0.1:<port>/api/health；只认「在场」后端（status=ok + provider + version）。

    直连 127.0.0.1，不走系统代理；任何异常 / 非本应用响应都返回 None。
    """

    conn = http.client.HTTPConnection("127.0.0.1", int(port), timeout=timeout)
    try:
        conn.request(
            "GET",
            "/api/health",
            headers={
                "Accept": "application/json",
                "Connection": "close",
                "User-Agent": f"zaichang-desktop/{APP_VERSION}",
            },
        )
        response = conn.getresponse()
        body = response.read(65536)
        if response.status != 200:
            return None
        data = json.loads(body.decode("utf-8"))
    except (OSError, http.client.HTTPException, ValueError, UnicodeDecodeError):
        return None
    finally:
        try:
            conn.close()
        except Exception:  # noqa: BLE001
            pass
    if not isinstance(data, dict):
        return None
    if data.get("status") != "ok":
        return None
    provider = data.get("provider")
    if not isinstance(provider, str) or not provider:
        return None
    if "version" not in data:
        return None
    return data


@dataclass
class PortPlan:
    """端口决策：reused=False 时 sock 已经 bind(127.0.0.1:port)，稍后原样交给 uvicorn。"""

    port: int
    reused: bool
    health: dict[str, Any] | None = None
    sock: socket.socket | None = None


def _try_bind(port: int) -> socket.socket | None:
    """尝试只绑定 127.0.0.1:<port>；成功返回仍处于 bound 状态的 socket（尚未 listen）。"""

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind(("127.0.0.1", int(port)))
    except OSError:
        try:
            sock.close()
        except OSError:
            pass
        return None
    return sock


def plan_port(preferred: int, provider: str, scan_limit: int = PORT_SCAN_LIMIT) -> PortPlan:
    """先决定复用还是新起服务，并占用新服务的端口。

    顺序（先 bind 再探测，避免在空闲端口上白等 HTTP 连接超时）：
      1. bind(127.0.0.1:port) 成功 → 端口空闲，直接作为新服务端口（socket 留给 uvicorn，无 TOCTOU 竞争）；
      2. bind 失败 → 端口已被占用，GET /api/health：是本应用且 provider 相同 → 复用；
         是其他程序或 provider 不同 → 试下一个端口，最多 scan_limit 个。
    """

    preferred = int(preferred)
    upper = min(65535, preferred + max(1, int(scan_limit)) - 1)
    for port in range(preferred, upper + 1):
        sock = _try_bind(port)
        if sock is not None:
            return PortPlan(port=port, reused=False, sock=sock)
        health = probe_health(port)
        if health is not None and health.get("provider") == provider:
            return PortPlan(port=port, reused=True, health=health)
    raise DesktopError(
        f"端口 {preferred}–{upper} 均被占用，或已被其他 provider 的服务占用，未找到可用端口。"
        "请关闭占用程序，或用 --port 指定其他首选端口。"
    )


# --------------------------------------------------------------------------- 浏览器发现与启动


@dataclass(frozen=True)
class Browser:
    kind: str  # "msedge" | "chrome"
    path: Path

    @property
    def label(self) -> str:
        return "Microsoft Edge" if self.kind == "msedge" else "Google Chrome"


def _browser_candidates() -> list[tuple[str, Path]]:
    """Edge 优先，其次 Chrome；只用系统固定安装位置（外加 LOCALAPPDATA 的用户级安装）。"""

    program_files = Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
    program_files_x86 = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"))
    local_app_data = os.environ.get("LOCALAPPDATA", "")
    candidates: list[tuple[str, Path]] = [
        ("msedge", program_files_x86 / "Microsoft" / "Edge" / "Application" / "msedge.exe"),
        ("msedge", program_files / "Microsoft" / "Edge" / "Application" / "msedge.exe"),
        ("chrome", program_files / "Google" / "Chrome" / "Application" / "chrome.exe"),
        ("chrome", program_files_x86 / "Google" / "Chrome" / "Application" / "chrome.exe"),
    ]
    if local_app_data:
        local = Path(local_app_data)
        candidates.append(("chrome", local / "Google" / "Chrome" / "Application" / "chrome.exe"))
        candidates.append(("msedge", local / "Microsoft" / "Edge" / "Application" / "msedge.exe"))
    return candidates


def find_browser(candidates: Iterable[tuple[str, Path]] | None = None) -> Browser | None:
    """返回第一个存在的 Chromium 浏览器（Edge 优先，其次 Chrome）；找不到返回 None。"""

    seen: set[str] = set()
    for kind, path in candidates if candidates is not None else _browser_candidates():
        try:
            resolved = Path(path).expanduser().resolve()
        except OSError:
            continue
        key = str(resolved).lower()
        if key in seen:
            continue
        seen.add(key)
        try:
            if resolved.is_file():
                return Browser(kind=kind, path=resolved)
        except OSError:
            continue
    return None


def build_browser_args(browser: Browser, url: str, profile_dir: Path) -> list[str]:
    """独立 profile + app 模式；不添加任何隐藏自动化 / 反检测参数。"""

    return [
        str(browser.path),
        f"--app={url}",
        f"--user-data-dir={Path(profile_dir).resolve()}",
        "--no-first-run",
        "--no-default-browser-check",
        f"--window-size={BROWSER_WINDOW_SIZE}",
    ]


def _spawn_browser(browser: Browser, url: str, profile_dir: Path, logger: logging.Logger) -> subprocess.Popen[Any]:
    profile_dir = Path(profile_dir).resolve()
    profile_dir.mkdir(parents=True, exist_ok=True)
    args = build_browser_args(browser, url, profile_dir)
    logger.info("启动 %s 应用窗口（profile=%s）: %s", browser.label, profile_dir, args[1:])
    return subprocess.Popen(
        args,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
    )


# --------------------------------------------------------------------------- Windows 进程 / profile 检测


def _exe_basename(cmdline: str) -> str:
    text = cmdline.lstrip()
    if text.startswith('"'):
        end = text.find('"', 1)
        exe = text[1:end] if end > 0 else text
    else:
        exe = text.split(" ", 1)[0]
    return exe.replace("/", "\\").rsplit("\\", 1)[-1].lower()


def iter_process_command_lines() -> dict[int, str] | None:
    """Windows: 返回 {pid: 命令行}（仅当前账户能查询的进程）；非 Windows / 失败返回 None。

    用 NtQueryInformationProcess(ProcessCommandLineInformation=60) 直接读命令行，
    单次扫描约数毫秒；仅用于识别 / 清理使用本启动器 profile 的浏览器进程，不会结束任何进程。
    """

    if os.name != "nt":
        return None
    try:
        import ctypes
        import ctypes.wintypes as wt

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        ntdll = ctypes.WinDLL("ntdll")
        psapi = ctypes.WinDLL("psapi", use_last_error=True)

        class _UnicodeString(ctypes.Structure):
            _fields_ = [
                ("Length", wt.USHORT),
                ("MaximumLength", wt.USHORT),
                ("Buffer", ctypes.c_void_p),
            ]

        process_query_limited_information = 0x1000
        psapi.EnumProcesses.restype = wt.BOOL
        psapi.EnumProcesses.argtypes = [ctypes.POINTER(wt.DWORD), wt.DWORD, ctypes.POINTER(wt.DWORD)]
        kernel32.OpenProcess.restype = wt.HANDLE
        kernel32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
        kernel32.CloseHandle.restype = wt.BOOL
        kernel32.CloseHandle.argtypes = [wt.HANDLE]
        ntdll.NtQueryInformationProcess.restype = ctypes.c_long
        ntdll.NtQueryInformationProcess.argtypes = [
            wt.HANDLE,
            ctypes.c_ulong,
            ctypes.c_void_p,
            ctypes.c_ulong,
            ctypes.POINTER(ctypes.c_ulong),
        ]

        capacity = 32768
        buffer = (wt.DWORD * capacity)()
        needed = wt.DWORD(0)
        if not psapi.EnumProcesses(buffer, ctypes.sizeof(buffer), ctypes.byref(needed)):
            return None
        count = needed.value // ctypes.sizeof(wt.DWORD)
        result: dict[int, str] = {}
        for index in range(count):
            pid = int(buffer[index])
            if pid <= 0:
                continue
            handle = kernel32.OpenProcess(process_query_limited_information, False, pid)
            if not handle:
                continue
            try:
                required = ctypes.c_ulong(0)
                status = ntdll.NtQueryInformationProcess(handle, 60, None, 0, ctypes.byref(required))
                if (status & 0xFFFFFFFF) != 0xC0000004 or required.value == 0:
                    continue
                raw = ctypes.create_string_buffer(required.value)
                status = ntdll.NtQueryInformationProcess(handle, 60, raw, required.value, ctypes.byref(required))
                if status != 0:
                    continue
                info = ctypes.cast(raw, ctypes.POINTER(_UnicodeString)).contents
                if not info.Buffer or not info.Length:
                    continue
                result[pid] = ctypes.wstring_at(info.Buffer, info.Length // 2)
            except Exception:  # noqa: BLE001 - 单个进程失败不影响整体扫描
                continue
            finally:
                kernel32.CloseHandle(handle)
        return result
    except Exception:  # noqa: BLE001
        return None


def find_profile_browser_pids(
    profile_dir: Path | str,
    exe_names: Sequence[str] = ("msedge.exe", "chrome.exe"),
) -> set[int] | None:
    """返回命令行里带有该 --user-data-dir= 的 msedge.exe / chrome.exe PID 集合。

    找不到（或无法枚举）时返回空集合 / None。只做识别，绝不结束进程。
    """

    commands = iter_process_command_lines()
    if commands is None:
        return None
    needle = os.path.normpath(str(Path(profile_dir))).lower().replace("/", "\\")
    wanted_exe = {name.lower() for name in exe_names}
    pids: set[int] = set()
    for pid, cmdline in commands.items():
        low = cmdline.lower()
        if needle not in low.replace("/", "\\"):
            continue
        if _exe_basename(cmdline) in wanted_exe:
            pids.add(pid)
    return pids


def _pid_alive(pid: int) -> bool:
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    if os.name == "nt":
        try:
            import ctypes
            import ctypes.wintypes as wt

            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.OpenProcess.restype = wt.HANDLE
            kernel32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
            kernel32.GetExitCodeProcess.argtypes = [wt.HANDLE, ctypes.POINTER(wt.DWORD)]
            kernel32.CloseHandle.argtypes = [wt.HANDLE]
            handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
            if not handle:
                return False
            try:
                code = wt.DWORD(0)
                if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                    return False
                return code.value == 259  # STILL_ACTIVE
            finally:
                kernel32.CloseHandle(handle)
        except Exception:  # noqa: BLE001
            return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


# --------------------------------------------------------------------------- 单实例锁（OS 字节锁，进程退出自动释放）


def _lock_path(data_dir: Path, provider: str) -> Path:
    return Path(data_dir) / f"{LOCK_FILE_PREFIX}.{provider}.lock"


def _lock_fd_nonblocking(fd: int) -> None:
    """对锁文件第 1 个字节加非阻塞独占锁；被占用时抛 OSError。"""

    if os.name == "nt":
        import msvcrt

        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
    else:
        import fcntl

        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)


def _unlock_fd(fd: int) -> None:
    if os.name == "nt":
        import msvcrt

        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
    else:
        import fcntl

        fcntl.flock(fd, fcntl.LOCK_UN)


@dataclass
class LauncherLock:
    path: Path
    fd: int
    payload: dict[str, Any] = field(default_factory=dict)

    def update(self, **fields: Any) -> None:
        self.payload.update(fields)
        data = json.dumps(self.payload, ensure_ascii=False).encode("utf-8")
        # 第 0 个字节用于 Windows 字节范围锁（msvcrt.locking 是强制锁，读第 0 字节会被拒绝），
        # JSON 状态从偏移 1 开始写；其它进程只读偏移 1 之后的内容。
        os.lseek(self.fd, 1, os.SEEK_SET)
        os.ftruncate(self.fd, 1)
        os.write(self.fd, data)
        os.fsync(self.fd)

    def release(self) -> None:
        if self.fd < 0:
            return
        try:
            self.update(state="stopped", stopped_at=_now_iso())
        except OSError:
            pass
        try:
            _unlock_fd(self.fd)
        except OSError:
            pass
        try:
            os.close(self.fd)
        except OSError:
            pass
        self.fd = -1


def _try_acquire_lock(path: Path, payload: dict[str, Any]) -> LauncherLock | None:
    """尝试非阻塞拿锁：拿不到（另一进程持有）返回 None；其他 OSError 向上抛出。"""

    fd = os.open(str(path), os.O_RDWR | os.O_CREAT, 0o600)
    try:
        if os.fstat(fd).st_size < 1:
            os.lseek(fd, 0, os.SEEK_SET)
            os.write(fd, b" ")
            os.fsync(fd)
    except OSError:
        os.close(fd)
        raise
    try:
        _lock_fd_nonblocking(fd)
    except OSError:
        os.close(fd)
        return None
    lock = LauncherLock(path=path, fd=fd, payload=dict(payload))
    try:
        lock.update()
    except OSError:
        try:
            _unlock_fd(fd)
        except OSError:
            pass
        os.close(fd)
        raise
    return lock


def _read_lock(path: Path) -> dict[str, Any] | None:
    """读取锁文件里的状态 JSON（偏移 0 是锁字节；偏移 1 起是 JSON，读到半截时短暂重试）。"""

    for _ in range(4):
        try:
            fd = os.open(str(path), os.O_RDONLY | getattr(os, "O_BINARY", 0))
        except OSError:
            return None
        try:
            try:
                os.lseek(fd, 1, os.SEEK_SET)
                chunks: list[bytes] = []
                while True:
                    chunk = os.read(fd, 65536)
                    if not chunk:
                        break
                    chunks.append(chunk)
            except OSError:
                return None
        finally:
            try:
                os.close(fd)
            except OSError:
                pass
        raw = b"".join(chunks)
        if not raw.strip():
            time.sleep(0.03)
            continue
        try:
            data = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            time.sleep(0.03)
            continue
        if isinstance(data, dict):
            return data
        return None
    return None


def _lock_is_held(path: Path) -> bool | None:
    """True=有进程持锁；False=锁空闲；None=锁文件不存在 / 不可读。"""

    try:
        if not path.exists():
            return None
        fd = os.open(str(path), os.O_RDWR)
    except OSError:
        return None
    try:
        try:
            if os.fstat(fd).st_size == 0:
                os.write(fd, b" ")
        except OSError:
            pass
        try:
            _lock_fd_nonblocking(fd)
        except OSError:
            return True
        try:
            _unlock_fd(fd)
        except OSError:
            pass
        return False
    finally:
        try:
            os.close(fd)
        except OSError:
            pass


def _reusable_session(info: dict[str, Any] | None, provider: str) -> dict[str, Any] | None:
    """锁文件里是否是「已就绪、同 provider、健康检查通过」的可复用会话。"""

    if not isinstance(info, dict):
        return None
    if info.get("state") != "ready" or info.get("provider") != provider:
        return None
    port = info.get("port")
    url = info.get("url")
    if not isinstance(port, int) or not 1 <= port <= 65535 or not isinstance(url, str) or not url:
        return None
    health = probe_health(port)
    if health is None or health.get("provider") != provider:
        return None
    return info


# --------------------------------------------------------------------------- 日志


class _RedactTokenFilter(logging.Filter):
    """避免一次性收银台 token 等出现在 uvicorn access log 的查询串里。"""

    _pattern = re.compile(r"([?&](?:token|access_token)=)[^&\s\"']+")

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            if isinstance(record.msg, str):
                record.msg = self._pattern.sub(r"\1[redacted]", record.msg)
            args = record.args
            if isinstance(args, tuple):
                record.args = tuple(
                    self._pattern.sub(r"\1[redacted]", item) if isinstance(item, str) else item
                    for item in args
                )
            elif isinstance(args, dict):
                record.args = {
                    key: self._pattern.sub(r"\1[redacted]", value) if isinstance(value, str) else value
                    for key, value in args.items()
                }
        except Exception:  # noqa: BLE001
            pass
        return True


def _setup_logging(log_path: Path) -> logging.Logger:
    """所有启动器 / uvicorn / 应用日志统一写 <data_dir>/logs/desktop.log（2MB × 3 轮转）；有控制台时同时写 stderr。"""

    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.handlers.RotatingFileHandler(
            log_path, maxBytes=2_000_000, backupCount=3, encoding="utf-8"
        )
    except OSError as exc:
        raise DesktopError(f"无法打开日志文件 {log_path}：{exc}") from exc

    root = logging.getLogger()
    root.setLevel(logging.INFO)
    for handler in list(root.handlers):
        if getattr(handler, "_zaichang_desktop", False):
            root.removeHandler(handler)
            try:
                handler.close()
            except Exception:  # noqa: BLE001
                pass

    redaction = _RedactTokenFilter()
    file_handler.setFormatter(
        logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s", datefmt="%Y-%m-%d %H:%M:%S")
    )
    file_handler.addFilter(redaction)
    file_handler._zaichang_desktop = True  # type: ignore[attr-defined]
    root.addHandler(file_handler)

    if sys.stderr is not None:
        stream_handler = logging.StreamHandler(sys.stderr)
        stream_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S"))
        stream_handler.addFilter(redaction)
        stream_handler._zaichang_desktop = True  # type: ignore[attr-defined]
        root.addHandler(stream_handler)

    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        logging.getLogger(name).setLevel(logging.INFO)
    return logging.getLogger("zaichang.desktop")


# --------------------------------------------------------------------------- 进程内 uvicorn


@dataclass
class _ServerHandle:
    server: Any
    thread: threading.Thread
    sock: socket.socket
    errors: dict[str, BaseException | None] = field(default_factory=dict)

    def stop(self, logger: logging.Logger, timeout: float = GRACEFUL_STOP_TIMEOUT) -> bool:
        try:
            self.server.should_exit = True
        except Exception:  # noqa: BLE001
            pass
        self.thread.join(timeout)
        if self.thread.is_alive():
            logger.warning("本地服务未在 %.0f 秒内优雅退出，强制结束 uvicorn ...", timeout)
            try:
                self.server.force_exit = True
            except Exception:  # noqa: BLE001
                pass
            self.thread.join(FORCE_STOP_TIMEOUT)
        alive = self.thread.is_alive()
        try:
            self.sock.close()
        except OSError:
            pass
        return not alive


def _start_server(app: Any, port: int, sock: socket.socket, logger: logging.Logger) -> _ServerHandle:
    """在当前进程的后台线程运行 uvicorn.Server；listening socket 由调用方预先绑定并传入（无端口竞争）。"""

    try:
        import uvicorn
    except ImportError as exc:
        raise DesktopError("缺少运行依赖 uvicorn。请先执行 pip install -r requirements.txt。") from exc

    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=port,
        log_config=None,  # 沿用本启动器的 root logger → desktop.log
        access_log=True,
        lifespan="on",
        timeout_graceful_shutdown=5,
    )
    server = uvicorn.Server(config)
    errors: dict[str, BaseException | None] = {"error": None}

    def run() -> None:
        try:
            server.run(sockets=[sock])
        except BaseException as exc:  # noqa: BLE001 - 线程内异常要记录并让主线程感知
            errors["error"] = exc
            logger.exception("uvicorn 后台线程异常退出：%s", exc)

    thread = threading.Thread(target=run, name="zaichang-uvicorn", daemon=True)
    thread.start()
    return _ServerHandle(server=server, thread=thread, sock=sock, errors=errors)


def _wait_until_ready(
    handle: _ServerHandle,
    port: int,
    provider: str,
    stop_event: threading.Event,
    log_path: Path,
) -> None:
    deadline = time.monotonic() + READY_TIMEOUT
    while True:
        if stop_event.is_set():
            raise _LaunchCancelled()
        if not handle.thread.is_alive():
            detail = handle.errors.get("error")
            suffix = f"（{type(detail).__name__}: {detail}）" if detail is not None else ""
            raise DesktopError(f"本地服务启动失败{suffix}。请查看日志 {log_path}。")
        health = probe_health(port, timeout=0.5)
        if health is not None:
            if health.get("provider") != provider:
                raise DesktopError(
                    f"端口 {port} 上响应的服务 provider={health.get('provider')!r} 与期望的 {provider!r} 不一致。"
                )
            return
        if time.monotonic() >= deadline:
            raise DesktopError(
                f"本地服务在 {int(READY_TIMEOUT)} 秒内未就绪（GET http://127.0.0.1:{port}/api/health 无有效响应）。"
                f"请查看日志 {log_path}。"
            )
        time.sleep(0.1)


# --------------------------------------------------------------------------- 信号处理


def _install_signal_handlers(stop_event: threading.Event, logger: logging.Logger) -> dict[int, Any]:
    """主线程：SIGINT / SIGTERM / SIGBREAK → 置位 stop_event（第二次信号才强制退出）。"""

    if threading.current_thread() is not threading.main_thread():
        return {}
    previous: dict[int, Any] = {}

    def handler(signum: int, _frame: Any) -> None:
        if stop_event.is_set():
            logger.warning("再次收到退出信号 %s，立即退出。", signum)
            try:
                logging.shutdown()
            except Exception:  # noqa: BLE001
                pass
            os._exit(130)
        logger.info("收到退出信号 %s，准备停止 ...", signum)
        stop_event.set()

    for name in ("SIGINT", "SIGTERM", "SIGBREAK"):
        sig = getattr(signal, name, None)
        if sig is None:
            continue
        try:
            previous[sig] = signal.getsignal(sig)
            signal.signal(sig, handler)
        except (ValueError, OSError):
            continue
    return previous


def _restore_signal_handlers(previous: dict[int, Any]) -> None:
    for sig, handler in previous.items():
        try:
            signal.signal(sig, handler)
        except (ValueError, OSError):
            pass


# --------------------------------------------------------------------------- 就绪文件 / 消息框 / 回退


def _write_ready_file(raw_path: str, payload: dict[str, Any]) -> None:
    path = _resolve_cli_path(raw_path)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, path)
    except OSError as exc:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise DesktopError(f"无法写入 --ready-file {path}：{exc}") from exc


def _announce_ready(
    args: argparse.Namespace,
    *,
    provider: str,
    port: int,
    url: str,
    owned: bool,
    data_dir: Path,
    log_path: Path,
    profile_dir: Path,
    mode: str,
) -> None:
    """写 ready-file（若有）并打印稳定的 DESKTOP_READY 行。"""

    payload = {
        "state": "ready",
        "pid": os.getpid(),
        "url": url,
        "port": port,
        "provider": provider,
        "reused": not owned,
        "owned": owned,
        "mode": mode,
        "data_dir": str(data_dir),
        "log_file": str(log_path),
        "profile_dir": str(profile_dir),
        "started_at": _now_iso(),
    }
    if args.ready_file:
        _write_ready_file(args.ready_file, payload)
    _stdout_write(f"{READY_PREFIX} {url} provider={provider}")


def _is_windowless() -> bool:
    return sys.stdout is None or sys.stderr is None


def _should_prompt(args: argparse.Namespace) -> bool:
    """只有 pythonw 窗口模式 / 安装模式才弹窗；--no-browser 与 --check 永不弹窗。"""

    return not args.no_browser and not args.check and _is_windowless()


def _show_messagebox(kind: str, title: str, message: str) -> bool:
    try:
        import tkinter as tk
        from tkinter import messagebox
    except Exception:  # noqa: BLE001
        return False
    root = None
    try:
        root = tk.Tk()
        root.withdraw()
        try:
            root.attributes("-topmost", True)
        except Exception:  # noqa: BLE001
            pass
        if kind == "warning":
            messagebox.showwarning(title, message, parent=root)
        elif kind == "info":
            messagebox.showinfo(title, message, parent=root)
        else:
            messagebox.showerror(title, message, parent=root)
        return True
    except Exception:  # noqa: BLE001
        return False
    finally:
        if root is not None:
            try:
                root.destroy()
            except Exception:  # noqa: BLE001
                pass


def _report_failure(
    args: argparse.Namespace,
    title: str,
    message: str,
    logger: logging.Logger | None = None,
    log_path: Path | None = None,
) -> None:
    if logger is not None:
        logger.error("%s：%s", title, message)
    _stderr_write(f"[{title}] {message}")
    if log_path is not None:
        _stderr_write(f"日志：{log_path}")
    if _should_prompt(args):
        body = message
        if log_path is not None:
            body += f"\n\n日志：{log_path}"
        _show_messagebox("error", f"{APP_NAME} · {title}", body)


def _open_default_browser_simple(url: str) -> None:
    try:
        opened = webbrowser.open(url, new=1)
    except Exception as exc:  # noqa: BLE001
        raise DesktopError(f"无法打开浏览器：{exc}。请安装 Microsoft Edge 或 Google Chrome 后重试。") from exc
    if not opened:
        raise DesktopError(
            "未能打开浏览器窗口：未找到 Microsoft Edge / Google Chrome，系统默认浏览器也无法启动。"
            "请安装 Microsoft Edge 或 Google Chrome 后重试。"
        )


def _fallback_open(args: argparse.Namespace, browser_url: str, logger: logging.Logger) -> None:
    """找不到 Chromium 浏览器 / 启动失败时的回退：系统默认浏览器 + 等待 Ctrl+C（或结束进程）。"""

    _open_default_browser_simple(browser_url)
    logger.warning(
        "已回退到系统默认浏览器打开 %s。此模式无法检测窗口关闭，本地服务会继续运行；"
        "请在终端按 Ctrl+C（或结束本启动器进程）来停止服务。",
        browser_url,
    )
    if _should_prompt(args):
        _show_messagebox(
            "warning",
            f"{APP_NAME} · 已用系统默认浏览器打开",
            "未检测到可用的 Microsoft Edge / Google Chrome，已改用系统默认浏览器打开控制台。\n\n"
            "注意：此回退模式无法自动检测窗口关闭，本地服务会继续运行。\n"
            "请关闭本提示后，在任务管理器中结束本次启动器对应的 pythonw.exe 进程"
            "（PID 见桌面日志），或安装 Microsoft Edge / Google Chrome 后重新从快捷方式打开。\n\n"
            f"{browser_url}",
        )


# --------------------------------------------------------------------------- 等待逻辑


def _ready_deadline(args: argparse.Namespace) -> float | None:
    return time.monotonic() + float(args.exit_after) if args.exit_after else None


def _reason_text(reason: str) -> str:
    return {
        "signal": "收到退出信号",
        "exit_after": "达到 --exit-after 自动退出",
        "window_closed": "应用窗口已关闭",
        "owner_exited": "原启动器已退出",
        "server_died": "本地服务意外退出",
    }.get(reason, reason)


def _wait_primary(
    stop_event: threading.Event,
    deadline: float | None,
    handle: _ServerHandle | None,
) -> str:
    """主启动器等待：Ctrl+C / SIGTERM / --exit-after；启动的服务意外退出则报错。"""

    while True:
        if stop_event.is_set():
            return "signal"
        if deadline is not None and time.monotonic() >= deadline:
            return "exit_after"
        if handle is not None and not handle.thread.is_alive():
            return "server_died"
        if stop_event.wait(0.2):
            return "signal"


def _wait_secondary(stop_event: threading.Event, lock_path: Path, deadline: float | None) -> str:
    """复用实例等待：--exit-after / 收到信号 / 原启动器退出。绝不停止服务。"""

    while True:
        if stop_event.is_set():
            return "signal"
        if deadline is not None and time.monotonic() >= deadline:
            return "exit_after"
        if not _lock_is_held(lock_path):
            return "owner_exited"
        if stop_event.wait(0.25):
            return "signal"


def _wait_for_browser_window(
    proc: subprocess.Popen[Any],
    profile_dir: Path,
    *,
    stop_event: threading.Event,
    deadline: float | None,
    handle: _ServerHandle | None,
    logger: logging.Logger,
) -> str:
    """等待应用窗口关闭。

    1. 先等本次启动的浏览器父进程退出（全新 profile 时它会一直活到窗口关闭）；
    2. 父进程退出后，检查是否仍有命令行带有本 profile 的 msedge/chrome 进程——若有，说明
       msedge 把新窗口交给了已有 profile 进程（Popen 提前退出），继续等到这些进程全部退出；
    3. 返回 window_closed / browser_failed / signal / exit_after / server_died。
    """

    started = time.monotonic()
    while True:
        if stop_event.is_set():
            return "signal"
        if deadline is not None and time.monotonic() >= deadline:
            return "exit_after"
        if handle is not None and not handle.thread.is_alive():
            return "server_died"
        returncode = proc.poll()
        if returncode is not None:
            break
        if stop_event.wait(0.2):
            return "signal"

    logger.info("浏览器父进程已退出（exit code=%s），检查该 profile 是否仍有浏览器进程 ...", returncode)
    saw_remaining = False
    while True:
        if stop_event.is_set():
            return "signal"
        if deadline is not None and time.monotonic() >= deadline:
            return "exit_after"
        if handle is not None and not handle.thread.is_alive():
            return "server_died"
        pids = find_profile_browser_pids(profile_dir)
        if pids is None:
            logger.warning("无法枚举浏览器进程，按浏览器父进程已退出处理（服务将停止）。")
            return "window_closed"
        if not pids:
            if returncode not in (0, None) and not saw_remaining and time.monotonic() - started < 10.0:
                logger.error("浏览器进程异常退出（exit code=%s），没有发现使用该 profile 的窗口进程。", returncode)
                return "browser_failed"
            logger.info("已没有使用该 profile 的浏览器进程，应用窗口视为全部关闭。")
            return "window_closed"
        if not saw_remaining:
            logger.info(
                "仍有 %d 个使用该 profile 的浏览器进程（Popen 已退出，说明窗口复用了已有 profile 进程）；"
                "继续等待全部窗口关闭 ...",
                len(pids),
            )
            saw_remaining = True
        if stop_event.wait(0.5):
            return "signal"


def _open_secondary_window(
    args: argparse.Namespace,
    browser_url: str,
    profile_dir: Path,
    logger: logging.Logger,
) -> None:
    """后打开的窗口实例：请求同一 profile 打开新窗口后立即退出，不接管服务。"""

    browser = find_browser()
    if browser is None:
        logger.warning("未找到 Microsoft Edge / Google Chrome；用系统默认浏览器打开 %s", browser_url)
        _open_default_browser_simple(browser_url)
        return
    try:
        proc = _spawn_browser(browser, browser_url, profile_dir, logger)
    except OSError as exc:
        logger.warning("启动 %s 失败（%s）；回退到系统默认浏览器。", browser.path, exc)
        _open_default_browser_simple(browser_url)
        return
    # 已有 profile 进程时，msedge 会立即把窗口交给它并退出（exit code 0）——这是正常复用。
    try:
        returncode = proc.wait(timeout=1.0)
    except subprocess.TimeoutExpired:
        returncode = None
    if returncode not in (0, None):
        pids = find_profile_browser_pids(profile_dir)
        if pids is not None and not pids:
            logger.warning("浏览器进程异常退出（exit code=%s）；回退到系统默认浏览器打开新窗口。", returncode)
            _open_default_browser_simple(browser_url)
            return
    logger.info("已请求在已有桌面 profile 中打开新窗口；本实例立即退出，不负责服务生命周期。")


# --------------------------------------------------------------------------- 自检


def _check_dir_writable(path: Path) -> tuple[bool, str]:
    if path.exists() and not path.is_dir():
        return False, f"{path} 已存在但不是目录"
    probe = path
    while not probe.exists():
        parent = probe.parent
        if parent == probe:
            break
        probe = parent
    if not probe.exists() or not probe.is_dir():
        return False, f"找不到可写的父目录（{probe}）"
    temp_name: str | None = None
    try:
        fd, temp_name = tempfile.mkstemp(prefix=".zaichang_check_", dir=str(probe))
        os.close(fd)
    except OSError as exc:
        return False, f"{probe} 不可写（{exc}）"
    finally:
        if temp_name is not None:
            try:
                os.unlink(temp_name)
            except OSError:
                pass
    if probe == path:
        return True, f"{path} 已存在且可写"
    return True, f"将在此创建 {path}（父目录 {probe} 可写）"


def _run_check(args: argparse.Namespace) -> int:
    _stdout_write(f"{APP_NAME} · 桌面启动自检")
    _stdout_write("")
    failures: list[str] = []

    def ok(message: str) -> None:
        _stdout_write(f"[OK]   {message}")

    def warn(message: str) -> None:
        _stdout_write(f"[WARN] {message}")

    def fail(message: str) -> None:
        failures.append(message)
        _stdout_write(f"[FAIL] {message}")

    if sys.version_info >= (3, 11):
        ok(f"Python {platform.python_version()}（{sys.executable}）")
    else:
        fail(f"Python {platform.python_version()} 过旧，需要 3.11+（{sys.executable}）")

    versions: list[str] = []
    missing: list[str] = []
    for module in REQUIRED_MODULES:
        try:
            loaded = importlib.import_module(module)
        except Exception as exc:  # noqa: BLE001
            missing.append(f"{module}（{type(exc).__name__}）")
        else:
            versions.append(f"{module} {getattr(loaded, '__version__', '?')}")
    if missing:
        fail("缺少运行依赖：" + "、".join(missing) + "；请执行 pip install -r requirements.txt")
    else:
        ok("运行依赖：" + "、".join(versions))
    if importlib.util.find_spec("playwright") is not None:
        ok("Playwright：已安装（浏览器能力可用：演示浏览器下单 / 大麦人工验证窗口）")
    else:
        warn("Playwright：未安装（影响演示浏览器下单与「大麦验证」窗口；API 直连 / 监控不受影响）")

    try:
        _prepare_env(args)
        settings = _load_settings()
    except DesktopError as exc:
        fail(f"配置：{exc}")
        _stdout_write("")
        _stdout_write("结论：自检未通过，请先修复 [FAIL] 项。")
        _stdout_write(f"{CHECK_FAIL} provider={args.provider or os.getenv('TICKET_PROVIDER', 'demo')}")
        return 1

    provider = settings.provider
    preferred = int(settings.port)
    data_dir = Path(settings.data_dir)
    log_path = data_dir / "logs" / LOG_FILE_NAME
    profile_dir = data_dir / PROFILE_DIR_NAME
    source = "命令行 --provider" if args.provider else "环境变量 / .env / 默认"
    ok(f"provider={provider}（{PROVIDER_LABELS.get(provider, provider)}，来源：{source}）；Settings.validate() 通过")
    ok(f"首选端口={preferred}；数据目录={data_dir}；桌面 profile={profile_dir}")

    writable, detail = _check_dir_writable(data_dir)
    if writable:
        ok(f"数据目录可写：{detail}")
    else:
        fail(f"数据目录不可写：{detail}")

    chosen_port: int | None = None
    reuse_mode = "new"
    lock_path = _lock_path(data_dir, provider)
    lock_info = _read_lock(lock_path)
    try:
        existing: dict[str, Any] | None = None
        if (
            lock_info
            and lock_info.get("state") == "ready"
            and lock_info.get("provider") == provider
            and isinstance(lock_info.get("port"), int)
            and _pid_alive(int(lock_info.get("pid", 0)))
        ):
            health = probe_health(int(lock_info["port"]))
            if health is not None and health.get("provider") == provider:
                existing = lock_info
        if existing is not None:
            chosen_port = int(existing["port"])
            reuse_mode = "reuse"
            ok(
                f"端口：检测到运行中的在场桌面会话（启动器 PID {existing.get('pid')}）"
                f"→ 将复用 http://127.0.0.1:{chosen_port}"
            )
        else:
            plan = plan_port(preferred, provider)
            try:
                chosen_port = plan.port
                reuse_mode = "reuse" if plan.reused else "new"
                if plan.reused:
                    ok(f"端口：首选 {preferred} 已有同 provider 服务 → 将复用 http://127.0.0.1:{chosen_port}")
                elif chosen_port == preferred:
                    ok(f"端口：首选 {preferred} 可用 → 将启动新服务")
                else:
                    ok(f"端口：首选 {preferred} 被占用或 provider 不同 → 将改用 {chosen_port}")
            finally:
                if plan.sock is not None:
                    try:
                        plan.sock.close()
                    except OSError:
                        pass
            if (
                existing is None
                and lock_info
                and lock_info.get("state") in {"starting", "ready"}
                and _pid_alive(int(lock_info.get("pid", 0)))
            ):
                warn("检测到另一个在场启动器正在启动（尚未发布就绪地址），实际启动时可能会复用它。")
    except DesktopError as exc:
        fail(f"端口：{exc}")

    browser = find_browser()
    if browser is not None:
        ok(f"浏览器：{browser.label} → {browser.path}")
    else:
        warn("浏览器：未找到 Microsoft Edge / Google Chrome；将回退系统默认浏览器（无法自动检测窗口关闭，需 Ctrl+C 停止服务）")

    icon_path = ROOT / "web" / "app.ico"
    if icon_path.is_file():
        try:
            from PIL import Image

            with Image.open(icon_path) as image:
                ico = getattr(image, "ico", None)
                sizes = sorted(ico.sizes()) if ico is not None else []
            size_text = "/".join(str(item[0]) for item in sizes) if sizes else "未知"
            ok(f"应用图标：{icon_path}（ICO 尺寸 {size_text}）")
        except Exception as exc:  # noqa: BLE001
            warn(f"应用图标无法读取：{icon_path}（{type(exc).__name__}: {exc}）")
    else:
        warn(f"未找到应用图标：{icon_path}（快捷方式会使用默认图标）")

    for name in ("install_desktop.ps1", "uninstall_desktop.ps1"):
        script = ROOT / "scripts" / name
        if script.is_file():
            ok(f"快捷方式脚本：{script}")
        else:
            warn(f"缺少快捷方式脚本：{script}（不影响直接启动，但无法安装 / 卸载快捷方式）")

    powershell = _find_powershell()
    if powershell is None:
        warn("未找到 PowerShell；无法通过 --install / --uninstall 管理快捷方式")
    else:
        ok(f"PowerShell：{powershell}")

    try:
        importlib.import_module("tkinter")
        ok("错误提示：tkinter 可用（pythonw 启动失败 / 回退浏览器时会弹窗）")
    except Exception:  # noqa: BLE001
        warn("tkinter 不可用：pythonw 启动失败时只能写日志，无法弹窗")

    _stdout_write("")
    if failures or chosen_port is None:
        _stdout_write("结论：自检未通过，请先修复 [FAIL] 项。")
        _stdout_write(f"{CHECK_FAIL} provider={provider} failures={len(failures)}")
        return 1
    _stdout_write("结论：自检通过，可以启动。")
    _stdout_write(f"{CHECK_OK} provider={provider} port={chosen_port} mode={reuse_mode} url=http://127.0.0.1:{chosen_port}")
    return 0


# --------------------------------------------------------------------------- PowerShell 脚本 / 安装


def _find_powershell() -> str | None:
    system_root = os.environ.get("SystemRoot", r"C:\Windows")
    candidates: list[str | None] = [
        str(Path(system_root) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"),
        shutil.which("powershell.exe"),
        shutil.which("powershell"),
        shutil.which("pwsh.exe"),
        shutil.which("pwsh"),
    ]
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return str(Path(candidate))
    return None


def _decode_bytes(data: bytes) -> str:
    if not data:
        return ""
    for encoding in ("utf-8-sig", "gbk", "mbcs"):
        try:
            return data.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            continue
    return data.decode("utf-8", errors="replace")


def _run_powershell_script(script_name: str, extra_args: Sequence[str]) -> tuple[int, str, str]:
    script = ROOT / "scripts" / script_name
    if not script.is_file():
        raise DesktopError(f"未找到脚本 {script}，无法安装 / 卸载快捷方式。")
    powershell = _find_powershell()
    if powershell is None:
        raise DesktopError("未找到 PowerShell（powershell.exe / pwsh），无法安装 / 卸载快捷方式。")
    command = [
        powershell,
        "-NoProfile",
        "-NonInteractive",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(script),
        *extra_args,
    ]
    try:
        completed = subprocess.run(command, capture_output=True, timeout=180, cwd=str(ROOT))
    except subprocess.TimeoutExpired as exc:
        raise DesktopError("快捷方式脚本执行超时（180 秒）。") from exc
    except OSError as exc:
        raise DesktopError(f"无法运行 PowerShell：{exc}") from exc
    return completed.returncode, _decode_bytes(completed.stdout), _decode_bytes(completed.stderr)


def _emit_script_output(stdout: str, stderr: str) -> None:
    # PowerShell 重定向输出带 \r\n；统一成 \n，避免在 Python 文本 stdout 上出现双倍空行。
    for text, writer in ((stdout, _stdout_write), (stderr, _stderr_write)):
        normalized = text.replace("\r\n", "\n").replace("\r", "\n").rstrip()
        if normalized:
            writer(normalized)


def _current_pythonw() -> Path:
    exe = Path(sys.executable).resolve()
    if exe.name.lower() == "pythonw.exe":
        return exe
    sibling = exe.with_name("pythonw.exe")
    return sibling if sibling.is_file() else exe


def _run_install(args: argparse.Namespace) -> int:
    extra = ["-ProjectRoot", str(ROOT)]
    if args.desktop_dir:
        extra += ["-DesktopDir", str(_resolve_cli_path(args.desktop_dir))]
    if args.start_menu_dir:
        extra += ["-StartMenuDir", str(_resolve_cli_path(args.start_menu_dir))]
    if args.pythonw_path:
        python_exe = _resolve_cli_path(args.pythonw_path)
        if not python_exe.is_file():
            raise DesktopError(f"--pythonw-path 指定的文件不存在：{python_exe}")
    else:
        python_exe = _current_pythonw()
    extra += ["-PythonwPath", str(python_exe)]
    returncode, stdout, stderr = _run_powershell_script("install_desktop.ps1", extra)
    _emit_script_output(stdout, stderr)
    if returncode != 0:
        raise DesktopError(
            f"安装快捷方式失败（PowerShell 退出码 {returncode}）。请查看上方输出；"
            "可尝试在当前用户下运行，或检查执行策略与目录权限。"
        )
    _stdout_write(INSTALL_OK)
    return 0


def _run_uninstall(args: argparse.Namespace) -> int:
    extra = ["-ProjectRoot", str(ROOT)]
    if args.desktop_dir:
        extra += ["-DesktopDir", str(_resolve_cli_path(args.desktop_dir))]
    if args.start_menu_dir:
        extra += ["-StartMenuDir", str(_resolve_cli_path(args.start_menu_dir))]
    returncode, stdout, stderr = _run_powershell_script("uninstall_desktop.ps1", extra)
    _emit_script_output(stdout, stderr)
    if returncode != 0:
        raise DesktopError(f"卸载快捷方式失败（PowerShell 退出码 {returncode}）。请查看上方输出。")
    _stdout_write(UNINSTALL_OK)
    return 0


# --------------------------------------------------------------------------- 启动主流程


def _run_launch(args: argparse.Namespace) -> int:
    try:
        _prepare_env(args)
        settings = _load_settings()
    except DesktopError as exc:
        _report_failure(args, "启动失败", str(exc))
        return 1
    except Exception as exc:  # noqa: BLE001
        _report_failure(args, "启动失败", f"读取配置时发生错误：{type(exc).__name__}: {exc}")
        return 1

    provider = settings.provider
    preferred_port = int(settings.port)
    data_dir = Path(settings.data_dir)
    log_path = data_dir / "logs" / LOG_FILE_NAME
    profile_dir = data_dir / PROFILE_DIR_NAME

    try:
        data_dir.mkdir(parents=True, exist_ok=True)
        logger = _setup_logging(log_path)
    except DesktopError as exc:
        _report_failure(args, "启动失败", str(exc))
        return 1
    except OSError as exc:
        _report_failure(args, "启动失败", f"无法创建数据目录或日志目录（{data_dir}）：{exc}")
        return 1

    mode = "no-browser" if args.no_browser else "window"
    lock_path = _lock_path(data_dir, provider)
    stop_event = threading.Event()

    logger.info("========== 在场 ZAICHANG 桌面启动 ==========")
    logger.info(
        "启动器 PID=%s；Python=%s；provider=%s；首选端口=%s；模式=%s",
        os.getpid(),
        platform.python_version(),
        provider,
        preferred_port,
        mode,
    )
    logger.info("数据目录=%s；桌面 profile=%s；日志=%s", data_dir, profile_dir, log_path)

    previous_signals = _install_signal_handlers(stop_event, logger)

    lock: LauncherLock | None = None
    session: dict[str, Any] | None = None
    server_handle: _ServerHandle | None = None
    owned = False
    ready_announced = False
    port: int | None = None
    exit_code = 0

    initial_payload: dict[str, Any] = {
        "pid": os.getpid(),
        "provider": provider,
        "mode": mode,
        "state": "starting",
        "started_at": _now_iso(),
        "token": uuid.uuid4().hex,
        "data_dir": str(data_dir),
        "log_file": str(log_path),
        "profile_dir": str(profile_dir),
        "url": None,
        "port": None,
        "reused": False,
        "owned": False,
    }

    try:
        # 1) 拿单实例锁；拿不到就等主启动器发布就绪 URL，作为复用实例。
        wait_deadline = time.monotonic() + READY_TIMEOUT + 15.0
        while True:
            if stop_event.is_set():
                raise _LaunchCancelled()
            try:
                lock = _try_acquire_lock(lock_path, initial_payload)
            except OSError as exc:
                raise DesktopError(
                    f"无法创建单实例锁文件 {lock_path}：{exc}。请检查数据目录权限。"
                ) from exc
            if lock is not None:
                logger.info("已获取单实例锁：%s", lock_path)
                break
            info = _read_lock(lock_path)
            usable = _reusable_session(info, provider)
            if usable is not None:
                session = usable
                port = int(usable["port"])
                logger.info(
                    "检测到运行中的在场桌面会话（启动器 PID=%s，URL=%s），将复用而不新起服务。",
                    usable.get("pid"),
                    usable.get("url"),
                )
                break
            if time.monotonic() >= wait_deadline:
                raise DesktopError(
                    "已有另一个在场桌面启动器正在启动，但等待其就绪超时。"
                    f"请稍后重试；若确认没有在场窗口在运行，可删除锁文件 {lock_path} 后重试。"
                )
            if stop_event.wait(0.15):
                raise _LaunchCancelled()

        if session is not None:
            # ---------------- 复用实例（另一个启动器负责服务生命周期） ----------------
            assert port is not None
            base_url = f"http://127.0.0.1:{port}"
            owned = False
            _announce_ready(
                args,
                provider=provider,
                port=port,
                url=base_url,
                owned=False,
                data_dir=data_dir,
                log_path=log_path,
                profile_dir=profile_dir,
                mode=mode,
            )
            ready_announced = True
            deadline = _ready_deadline(args)
            if args.no_browser:
                reason = _wait_secondary(stop_event, lock_path, deadline)
                logger.info("复用实例等待结束（%s）；原服务由主启动器管理，本实例不停止它。", _reason_text(reason))
            else:
                _open_secondary_window(args, base_url + "/", profile_dir, logger)
                logger.info("复用实例已请求打开新窗口，立即退出；不停止原服务。")
        else:
            # ---------------- 主启动器：复用已有服务，或在空闲端口启动新服务 ----------------
            assert lock is not None
            plan = plan_port(preferred_port, provider)
            port = plan.port
            base_url = f"http://127.0.0.1:{port}"
            if plan.reused:
                owned = False
                logger.info(
                    "首选端口范围扫描到已有同 provider 服务：%s（provider=%s）；直接复用，不新起、不改动它。",
                    base_url,
                    provider,
                )
            else:
                owned = True
                sock = plan.sock
                if sock is None:
                    raise DesktopError("内部错误：未获得可用端口套接字。")
                logger.info("端口 %s 可用，将在后台线程启动本地服务（provider=%s）...", port, provider)
                try:
                    _set_service_env(provider, data_dir, port)
                    app, _live_settings = _create_app()
                    handle = _start_server(app, port, sock, logger)
                    server_handle = handle
                    _wait_until_ready(handle, port, provider, stop_event, log_path)
                except BaseException:
                    try:
                        sock.close()
                    except OSError:
                        pass
                    raise
                logger.info("本地服务已就绪：%s（provider=%s，仅监听 127.0.0.1）", base_url, provider)

            lock.update(state="ready", port=port, url=base_url, reused=not owned, owned=owned)
            _announce_ready(
                args,
                provider=provider,
                port=port,
                url=base_url,
                owned=owned,
                data_dir=data_dir,
                log_path=log_path,
                profile_dir=profile_dir,
                mode=mode,
            )
            ready_announced = True
            deadline = _ready_deadline(args)

            if args.no_browser:
                reason = _wait_primary(stop_event, deadline, server_handle)
                if reason == "server_died":
                    raise DesktopError(f"本地服务意外退出。请查看日志 {log_path}。")
                logger.info("等待结束（%s）。", _reason_text(reason))
            else:
                browser = find_browser()
                browser_url = base_url + "/"
                use_fallback = False
                if browser is None:
                    logger.warning("未找到 Microsoft Edge / Google Chrome，将回退到系统默认浏览器 ...")
                    use_fallback = True
                else:
                    logger.info("使用 %s 的独立应用窗口打开控制台：%s", browser.label, browser.path)
                    try:
                        proc = _spawn_browser(browser, browser_url, profile_dir, logger)
                    except OSError as exc:
                        logger.error("启动浏览器失败（%s）：%s；回退到系统默认浏览器 ...", browser.path, exc)
                        use_fallback = True
                    else:
                        reason = _wait_for_browser_window(
                            proc,
                            profile_dir,
                            stop_event=stop_event,
                            deadline=deadline,
                            handle=server_handle,
                            logger=logger,
                        )
                        if reason == "browser_failed":
                            logger.error("浏览器未能正常打开应用窗口；回退到系统默认浏览器 ...")
                            use_fallback = True
                        elif reason == "server_died":
                            raise DesktopError(f"本地服务意外退出。请查看日志 {log_path}。")
                        elif reason in ("signal", "exit_after"):
                            logger.info("窗口等待结束（%s）。", _reason_text(reason))
                        else:  # window_closed
                            logger.info(
                                "应用窗口已全部关闭；%s",
                                "正在优雅停止本次启动的本地服务 ..."
                                if owned
                                else "服务为复用实例，不停止原服务，本实例退出。",
                            )
                if use_fallback:
                    _fallback_open(args, browser_url, logger)
                    reason = _wait_primary(stop_event, deadline, server_handle)
                    if reason == "server_died":
                        raise DesktopError(f"本地服务意外退出。请查看日志 {log_path}。")
                    logger.info("回退模式等待结束（%s）。", _reason_text(reason))
    except _LaunchCancelled:
        exit_code = 0
        logger.info("启动已取消（收到退出信号）。")
    except DesktopError as exc:
        exit_code = 1
        _report_failure(args, "启动失败", str(exc), logger=logger, log_path=log_path)
    except Exception as exc:  # noqa: BLE001
        exit_code = 1
        logger.exception("启动失败（未预期异常）：%s", exc)
        _report_failure(
            args,
            "启动失败",
            f"未预期错误：{type(exc).__name__}: {exc}",
            logger=logger,
            log_path=log_path,
        )
    finally:
        if server_handle is not None:
            stopped = server_handle.stop(logger)
            if not stopped:
                logger.critical("uvicorn 后台线程在强制退出后仍未结束，将直接结束本启动器进程以释放端口。")
                try:
                    if lock is not None:
                        lock.release()
                        lock = None
                except OSError:
                    pass
                try:
                    logging.shutdown()
                except Exception:  # noqa: BLE001
                    pass
                os._exit(3)
        if lock is not None:
            try:
                lock.release()
            except OSError as exc:
                logger.warning("释放启动器锁失败：%s", exc)
        _restore_signal_handlers(previous_signals)
        if ready_announced and port is not None:
            _stdout_write(f"{STOPPED_PREFIX} port={port} owned={1 if owned else 0}")
        logger.info("启动器退出（code=%s，owned=%s，port=%s）。", exit_code, owned, port)

    return exit_code


# --------------------------------------------------------------------------- 入口


def main(argv: Sequence[str] | None = None) -> int:
    _configure_stdio()
    parser = build_parser()
    args = parser.parse_args(argv)
    _validate_args(parser, args)
    try:
        if args.install:
            return _run_install(args)
        if args.uninstall:
            return _run_uninstall(args)
        if args.check:
            return _run_check(args)
        return _run_launch(args)
    except DesktopError as exc:
        _stderr_write(f"[失败] {exc}")
        if _should_prompt(args):
            _show_messagebox("error", f"{APP_NAME} · 操作失败", str(exc))
        return 1
    except KeyboardInterrupt:
        _stderr_write("已取消。")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
