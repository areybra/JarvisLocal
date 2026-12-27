#!/usr/bin/env python3
"""Menu CLI kontrol J.A.R.V.I.S.: server, crawler daemon, dan dashboard.

Mode interaktif:
    .venv/bin/python scripts/jarvis_cli.py
    .venv/bin/python scripts/jarvis_cli.py menu

Mode perintah langsung:
    .venv/bin/python scripts/jarvis_cli.py status
    .venv/bin/python scripts/jarvis_cli.py server run [--kiosk]
    .venv/bin/python scripts/jarvis_cli.py server restart [--kiosk]
    .venv/bin/python scripts/jarvis_cli.py server stop
    .venv/bin/python scripts/jarvis_cli.py server status
    .venv/bin/python scripts/jarvis_cli.py crawler run [--interval DETIK]
    .venv/bin/python scripts/jarvis_cli.py crawler once
    .venv/bin/python scripts/jarvis_cli.py crawler dashboard [--no-browser]
    .venv/bin/python scripts/jarvis_cli.py crawler dashboard-restart
    .venv/bin/python scripts/jarvis_cli.py crawler dashboard-stop
    .venv/bin/python scripts/jarvis_cli.py crawler restart
    .venv/bin/python scripts/jarvis_cli.py crawler stop

File runtime (PID, log, state) disimpan di `.jarvis/` dan tidak ikut git.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
import urllib.request
import webbrowser
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = ROOT / "scripts"
CRAWLER_SCRIPT = SCRIPTS_DIR / "scientific_crawler.py"
DASHBOARD_PORT = 8001

_runtime_env = os.environ.get("JARVIS_RUNTIME_DIR")
if _runtime_env:
    _runtime_path = Path(_runtime_env)
    RUNTIME_DIR = _runtime_path if _runtime_path.is_absolute() else (ROOT / _runtime_path)
elif ROOT is None:  # pragma: no cover - defensive
    RUNTIME_DIR = Path(".jarvis")
else:
    RUNTIME_DIR = ROOT / ".jarvis"
RUNTIME_DIR = RUNTIME_DIR.resolve()

SERVER_PID_FILE = RUNTIME_DIR / "server.pid"
CRAWLER_STATE_FILE = RUNTIME_DIR / "crawler.json"
DASHBOARD_STATE_FILE = RUNTIME_DIR / "dashboard.json"
CRAWLER_LOG_FILE = RUNTIME_DIR / "crawler.log"
DASHBOARD_LOG_FILE = RUNTIME_DIR / "dashboard.log"

# Popen objects for background daemons started by this CLI process; kept so
# exited children can be reaped cleanly and Python does not warn at shutdown.
_children: list[subprocess.Popen[Any]] = []


# ---------------------------------------------------------------------------
# Helpers umum
# ---------------------------------------------------------------------------


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _read_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    tmp.replace(path)


def _as_int(value: Any) -> int | None:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def _format_pids(pids: list[int]) -> str:
    return ", ".join(str(pid) for pid in sorted(set(pids)))


def _read_pid_file(path: Path) -> int | None:
    try:
        first = path.read_text(encoding="utf-8").strip().split()[0]
    except (OSError, IndexError):
        return None
    return _as_int(first)


def load_config_port() -> int:
    """Baca port server seperti utils.load_config, tanpa mencetak log."""
    for name in (".config.json", "config.json"):
        path = ROOT / name
        if not path.is_file():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(data, dict):
            port = _as_int(data.get("port"))
            if port and port < 65536:
                return port
            return 8000
    return 8000


def format_duration(seconds: float) -> str:
    total = int(round(seconds))
    if total > 0 and total % 86400 == 0:
        return f"{total // 86400} hari"
    if total > 0 and total % 3600 == 0:
        return f"{total // 3600} jam"
    if total > 0 and total % 60 == 0:
        return f"{total // 60} menit"
    return f"{total} detik"


def format_interval_arg(seconds: float) -> str:
    if float(seconds).is_integer():
        return str(int(seconds))
    return f"{seconds:.3f}".rstrip("0").rstrip(".")


def parse_interval(value: str) -> float | None:
    """Terima angka detik atau sufiks s/m/h/d, mis. '3600', '30m', '1h'."""
    text = value.strip().lower().replace(" ", "")
    if not text:
        return None
    match = re.fullmatch(r"(\d+(?:\.\d+)?)([smhd]?)", text)
    if not match:
        return None
    number = float(match.group(1))
    unit = match.group(2)
    factor = {"": 1.0, "s": 1.0, "m": 60.0, "h": 3600.0, "d": 86400.0}[unit]
    seconds = number * factor
    if seconds <= 0:
        return None
    return seconds


def crawler_default_interval_seconds() -> float:
    data = _read_json(ROOT / "crawler_sources.json")
    settings = data.get("settings") if isinstance(data.get("settings"), dict) else {}
    try:
        hours = float(settings.get("crawl_interval_hours", 24))
    except (TypeError, ValueError):
        hours = 24.0
    return max(1.0, hours * 3600.0)


def describe_crawler_args(args: list[str]) -> str:
    if "--interval" in args:
        index = args.index("--interval")
        if index + 1 < len(args):
            try:
                seconds = float(args[index + 1])
            except (TypeError, ValueError):
                seconds = None
            if seconds is not None:
                return (
                    f"interval {format_duration(seconds)} "
                    f"({format_interval_arg(seconds)} detik)"
                )
        return "interval kustom"
    if "--once" in args:
        return "sekali (--once)"
    default_text = format_duration(crawler_default_interval_seconds())
    if args:
        extras = " ".join(args)
        return f"default config ({default_text}) + {extras}"
    return f"default config tanpa --interval ({default_text})"


# ---------------------------------------------------------------------------
# Proses, PID, dan HTTP
# ---------------------------------------------------------------------------


def _posix_proc_state(pid: int) -> str | None:
    try:
        content = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    fields = content.rsplit(")", 1)
    if len(fields) != 2:
        return None
    parts = fields[1].strip().split()
    return parts[0] if parts else None


def _win_pid_alive(pid: int) -> bool:
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        try:
            exit_code = ctypes.c_ulong()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                return False
            return exit_code.value == 259  # STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    except Exception:
        return False


def pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        return _win_pid_alive(pid)
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    if Path("/proc").is_dir():
        state = _posix_proc_state(pid)
        if state is None:
            return False
        return state != "Z"
    return True


def _classify_args(args: list[str], cwd: Path | None) -> str | None:
    server_script = (ROOT / "server.py").resolve()
    crawler_script = CRAWLER_SCRIPT.resolve()
    found_server = False
    found_crawler = False
    for arg in args:
        if not arg or arg.startswith("-"):
            continue
        if Path(arg).name not in ("server.py", "scientific_crawler.py"):
            continue
        candidate = Path(arg)
        try:
            resolved = (
                candidate.resolve()
                if candidate.is_absolute()
                else ((cwd or ROOT) / candidate).resolve()
            )
        except OSError:
            continue
        if resolved == server_script:
            found_server = True
        elif resolved == crawler_script:
            found_crawler = True
    if found_server:
        return "server"
    if found_crawler:
        return "dashboard" if "--dashboard" in args else "crawler"
    return None


def _discover_posix_processes() -> list[dict[str, Any]]:
    processes: list[dict[str, Any]] = []
    proc_root = Path("/proc")
    if not proc_root.is_dir():
        return processes
    for entry in proc_root.iterdir():
        if not entry.name.isdigit():
            continue
        pid = int(entry.name)
        if pid == os.getpid():
            continue
        try:
            raw = (entry / "cmdline").read_bytes()
            if not raw:
                continue
            args = [part.decode("utf-8", "replace") for part in raw.split(b"\0") if part]
            if not args or not Path(args[0]).name.lower().startswith("python"):
                continue
            try:
                cwd = Path(os.readlink(entry / "cwd")).resolve()
            except OSError:
                cwd = None
        except OSError:
            continue
        role = _classify_args(args[1:], cwd)
        if role:
            processes.append({"pid": pid, "role": role, "cmdline": " ".join(args)})
    return processes


def _discover_windows_processes() -> list[dict[str, Any]]:
    powershell = shutil.which("powershell") or shutil.which("pwsh")
    if not powershell:
        return []
    command = (
        "[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
        "Get-CimInstance Win32_Process -Filter "
        "\"Name = 'python.exe' OR Name = 'pythonw.exe'\" "
        "| Select-Object ProcessId,ExecutablePath,CommandLine | ConvertTo-Json -Compress"
    )
    try:
        result = subprocess.run(
            [powershell, "-NoProfile", "-Command", command],
            capture_output=True,
            text=True,
            timeout=15,
            encoding="utf-8",
            errors="replace",
        )
        if result.returncode != 0 or not result.stdout.strip():
            return []
        data = json.loads(result.stdout)
    except Exception:
        return []
    if isinstance(data, dict):
        data = [data]
    processes: list[dict[str, Any]] = []
    root_text = str(ROOT).lower()
    server_pattern = re.compile(r'(?:^|[\s"\\])server\.py(?:$|[\s"\\])')
    for item in data:
        if not isinstance(item, dict):
            continue
        pid = _as_int(item.get("ProcessId"))
        if not pid or pid == os.getpid():
            continue
        cmd = str(item.get("CommandLine") or "")
        exe = str(item.get("ExecutablePath") or "")
        if root_text not in exe.lower() and root_text not in cmd.lower():
            continue
        low_cmd = cmd.lower()
        if "scientific_crawler.py" in low_cmd:
            role = "dashboard" if "--dashboard" in low_cmd else "crawler"
        elif server_pattern.search(low_cmd):
            role = "server"
        else:
            continue
        processes.append({"pid": pid, "role": role, "cmdline": cmd})
    return processes


def discover_project_processes() -> list[dict[str, Any]]:
    if os.name == "nt":
        return _discover_windows_processes()
    return _discover_posix_processes()


def _role_pids(role: str, state_path: Path | None = None) -> list[int]:
    discovered = discover_project_processes()
    pids = {
        int(process["pid"])
        for process in discovered
        if process.get("role") == role and pid_alive(int(process["pid"]))
    }
    if state_path is not None:
        state = _read_json(state_path)
        state_pid = _as_int(state.get("pid"))
        if state_pid and pid_alive(state_pid):
            # Di POSIX selalu cocokkan dengan hasil discovery agar PID lama yang
            # sudah dipakai proses lain tidak ikut dihentikan.
            if os.name == "nt" or state_pid in pids or not Path("/proc").is_dir():
                pids.add(state_pid)
    return sorted(pids)


def _reap_children() -> None:
    global _children
    _children = [child for child in _children if child.poll() is None]


def _terminate_pids(pids: list[int]) -> list[int]:
    unique = sorted({pid for pid in pids if pid_alive(pid)})
    if not unique:
        return []
    for pid in unique:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/PID", str(pid), "/T", "/F"],
                capture_output=True,
                text=True,
                check=False,
            )
        else:
            try:
                os.kill(pid, signal.SIGTERM)
            except OSError:
                pass
    deadline = time.time() + 10.0
    while time.time() < deadline:
        _reap_children()
        if not any(pid_alive(pid) for pid in unique):
            break
        time.sleep(0.2)
    remaining = [pid for pid in unique if pid_alive(pid)]
    for pid in remaining:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/PID", str(pid), "/T", "/F"],
                capture_output=True,
                text=True,
                check=False,
            )
        else:
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
    deadline = time.time() + 2.0
    while time.time() < deadline:
        _reap_children()
        if not any(pid_alive(pid) for pid in remaining):
            break
        time.sleep(0.1)
    _reap_children()
    return unique


def _mark_state_stopped(path: Path) -> None:
    state = _read_json(path)
    if not state:
        return
    state["pid"] = None
    state["stopped_at"] = _now_iso()
    _write_json(path, state)


def _print_tail(path: Path, lines: int = 20) -> None:
    try:
        content = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return
    for line in content[-lines:]:
        print(f"  {line}")


def _http_get(url: str, timeout: float = 1.5) -> bytes | None:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            if response.status != 200:
                return None
            return response.read()
    except Exception:
        return None


def _http_json(url: str, timeout: float = 1.5) -> dict[str, Any] | None:
    raw = _http_get(url, timeout=timeout)
    if raw is None:
        return None
    try:
        data = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _server_health_payload() -> dict[str, Any] | None:
    payload = _http_json(f"http://127.0.0.1:{load_config_port()}/api/health")
    if payload and payload.get("status") == "ok":
        return payload
    return None


def _dashboard_healthy() -> bool:
    raw = _http_get(f"http://127.0.0.1:{DASHBOARD_PORT}/")
    if raw is None:
        return False
    text = raw.decode("utf-8", "ignore")
    return "Crawler Dashboard" in text


def _open_url(url: str) -> None:
    if os.environ.get("JARVIS_NO_BROWSER") == "1":
        print(f"Buka di browser: {url}")
        return
    try:
        opened = webbrowser.open(url)
    except Exception:
        opened = False
    if not opened:
        print(f"Buka di browser: {url}")


def _spawn_detached(command: list[str], log_path: Path) -> subprocess.Popen[Any]:
    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["PYTHONUNBUFFERED"] = "1"
    with open(log_path, "ab") as log_handle:
        log_handle.write(
            f"\n=== [{_now_iso()}] {' '.join(command)} ===\n".encode("utf-8")
        )
        log_handle.flush()
        kwargs: dict[str, Any] = {
            "cwd": str(ROOT),
            "env": env,
            "stdin": subprocess.DEVNULL,
            "stdout": log_handle,
            "stderr": subprocess.STDOUT,
        }
        if os.name == "nt":
            kwargs["creationflags"] = (
                getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
                | getattr(subprocess, "CREATE_NO_WINDOW", 0)
            )
            process = subprocess.Popen(command, **kwargs)
        else:
            process = subprocess.Popen(command, start_new_session=True, **kwargs)
    _children.append(process)
    return process


def _powershell_executable() -> str:
    return shutil.which("powershell") or shutil.which("pwsh") or "powershell"


def project_python() -> str:
    """Pilih interpreter .venv proyek untuk crawler/dashboard (butuh dependensi)."""
    if os.name == "nt":
        venv_python = ROOT / ".venv" / "Scripts" / "python.exe"
    else:
        venv_python = ROOT / ".venv" / "bin" / "python"
    if venv_python.is_file():
        return str(venv_python)
    return sys.executable


# ---------------------------------------------------------------------------
# Server J.A.R.V.I.S.
# ---------------------------------------------------------------------------


def server_running_pids() -> list[int]:
    pids = _role_pids("server")
    pid_from_file = _read_pid_file(SERVER_PID_FILE)
    if (
        pid_from_file
        and pid_alive(pid_from_file)
        and (os.name == "nt" or pid_from_file in pids or not Path("/proc").is_dir())
    ):
        pids = sorted(set(pids) | {pid_from_file})
    return pids


def server_status() -> None:
    port = load_config_port()
    url = f"http://127.0.0.1:{port}"
    pids = server_running_pids()
    payload = _server_health_payload()
    if payload is not None:
        pid_text = _format_pids(pids) if pids else "PID tidak tercatat"
        print(f"J.A.R.V.I.S. server : RUNNING (PID {pid_text}) - {url}")
        flags: list[str] = []
        for label, key in (
            ("STT", "stt_loaded"),
            ("TTS", "tts_loaded"),
            ("LLM", "llm_reachable"),
        ):
            if key in payload:
                flags.append(f"{label}={'OK' if payload.get(key) else 'BELUM'}")
        if "global_knowledge_entries" in payload:
            flags.append(f"Global KB={payload.get('global_knowledge_entries')}")
        if flags:
            print("                     " + ", ".join(flags))
    elif pids:
        print(
            f"J.A.R.V.I.S. server : PROSES ADA (PID {_format_pids(pids)}) "
            f"tetapi /api/health belum siap - {url}"
        )
    else:
        print(f"J.A.R.V.I.S. server : STOPPED - {url}")


def server_run(kiosk: bool = False) -> int:
    if os.name == "nt":
        script = SCRIPTS_DIR / "run_jarvis.ps1"
        command = [
            _powershell_executable(),
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(script),
        ]
        if kiosk:
            command.append("-Kiosk")
    else:
        command = ["bash", str(SCRIPTS_DIR / "run_jarvis.sh")]
        if kiosk:
            command.append("--kiosk")
    result = subprocess.run(command, cwd=ROOT, check=False)
    return int(result.returncode)


def server_stop() -> int:
    pids = server_running_pids()
    if not pids:
        try:
            SERVER_PID_FILE.unlink()
        except FileNotFoundError:
            pass
        print("Server J.A.R.V.I.S. tidak sedang berjalan.")
        return 0
    stopped = _terminate_pids(pids)
    try:
        SERVER_PID_FILE.unlink()
    except FileNotFoundError:
        pass
    remaining = [pid for pid in stopped if pid_alive(pid)]
    if remaining:
        print(
            f"Peringatan: proses server masih hidup (PID {_format_pids(remaining)})."
        )
        return 1
    print(f"Server J.A.R.V.I.S. dihentikan (PID {_format_pids(stopped)}).")
    return 0


def server_restart(kiosk: bool = False) -> int:
    stop_code = server_stop()
    if stop_code != 0:
        return stop_code
    # Pastikan pesan stop tercetak sebelum output peluncur server muncul.
    sys.stdout.flush()
    return server_run(kiosk=kiosk)


# ---------------------------------------------------------------------------
# Crawler & dashboard
# ---------------------------------------------------------------------------


def crawler_status() -> None:
    state = _read_json(CRAWLER_STATE_FILE)
    args = state.get("args") if isinstance(state.get("args"), list) else []
    normalized_args = [str(item) for item in args]
    pids = _role_pids("crawler", CRAWLER_STATE_FILE)
    if pids:
        mode = describe_crawler_args(normalized_args)
        print(
            f"Crawler daemon      : RUNNING (PID {_format_pids(pids)}) - {mode}"
        )
        print(f"                      Log: {CRAWLER_LOG_FILE}")
    else:
        print("Crawler daemon      : STOPPED")


def crawler_start(extra_args: list[str] | None = None) -> int:
    extra = [str(arg) for arg in (extra_args or [])]
    pids = _role_pids("crawler", CRAWLER_STATE_FILE)
    if pids:
        print(
            f"Crawler daemon sudah berjalan (PID {_format_pids(pids)}). "
            "Gunakan Restart atau Stop terlebih dahulu."
        )
        return 0
    if not CRAWLER_SCRIPT.is_file():
        print(f"Skrip crawler tidak ditemukan: {CRAWLER_SCRIPT}")
        return 1
    command = [project_python(), str(CRAWLER_SCRIPT), *extra]
    process = _spawn_detached(command, CRAWLER_LOG_FILE)
    time.sleep(1.0)
    exit_code = process.poll()
    if exit_code is not None:
        print(f"Crawler gagal dijalankan (exit code {exit_code}). Cuplikan log:")
        _print_tail(CRAWLER_LOG_FILE)
        _mark_state_stopped(CRAWLER_STATE_FILE)
        return 1
    _write_json(
        CRAWLER_STATE_FILE,
        {
            "pid": process.pid,
            "args": extra,
            "started_at": _now_iso(),
        },
    )
    print(f"Crawler daemon berjalan (PID {process.pid}).")
    print(f"  Mode : {describe_crawler_args(extra)}")
    print(f"  Log  : {CRAWLER_LOG_FILE}")
    return 0


def crawler_restart() -> int:
    state = _read_json(CRAWLER_STATE_FILE)
    args = state.get("args") if isinstance(state.get("args"), list) else []
    stored_args = [str(item) for item in args]
    pids = _role_pids("crawler", CRAWLER_STATE_FILE)
    if pids:
        stopped = _terminate_pids(pids)
        _mark_state_stopped(CRAWLER_STATE_FILE)
        print(f"Crawler daemon dihentikan (PID {_format_pids(stopped)}).")
    else:
        print("Crawler daemon tidak sedang berjalan; menjalankan ulang daemon.")
    return crawler_start(stored_args)


def crawler_stop() -> int:
    pids = _role_pids("crawler", CRAWLER_STATE_FILE)
    if not pids:
        _mark_state_stopped(CRAWLER_STATE_FILE)
        print("Crawler daemon tidak sedang berjalan.")
        return 0
    stopped = _terminate_pids(pids)
    _mark_state_stopped(CRAWLER_STATE_FILE)
    remaining = [pid for pid in stopped if pid_alive(pid)]
    if remaining:
        print(
            f"Peringatan: proses crawler masih hidup (PID {_format_pids(remaining)})."
        )
        return 1
    print(f"Crawler daemon dihentikan (PID {_format_pids(stopped)}).")
    return 0


def crawler_once(extra_args: list[str] | None = None) -> int:
    extra = [str(arg) for arg in (extra_args or [])]
    pids = _role_pids("crawler", CRAWLER_STATE_FILE)
    if pids:
        print(
            f"Crawler daemon sedang berjalan (PID {_format_pids(pids)}). "
            "Stop daemon terlebih dahulu sebelum menjalankan --once."
        )
        return 1
    command = [project_python(), str(CRAWLER_SCRIPT), "--once", *extra]
    try:
        result = subprocess.run(command, cwd=ROOT, check=False)
    except KeyboardInterrupt:
        print("\nCrawler sekali jalan dibatalkan.")
        return 130
    return int(result.returncode)


def dashboard_running_pids() -> list[int]:
    return _role_pids("dashboard", DASHBOARD_STATE_FILE)


def dashboard_status() -> None:
    url = f"http://localhost:{DASHBOARD_PORT}"
    pids = dashboard_running_pids()
    healthy = _dashboard_healthy()
    if healthy:
        pid_text = _format_pids(pids) if pids else "PID tidak tercatat"
        print(f"Dashboard crawler   : RUNNING (PID {pid_text}) - {url}")
    elif pids:
        print(
            f"Dashboard crawler   : PROSES ADA (PID {_format_pids(pids)}) "
            f"tetapi belum merespons - {url}"
        )
    else:
        print(f"Dashboard crawler   : STOPPED - {url}")


def dashboard_start(open_browser: bool = True) -> int:
    url = f"http://localhost:{DASHBOARD_PORT}"
    if _dashboard_healthy():
        print(f"Dashboard crawler sudah berjalan: {url}")
        if open_browser:
            _open_url(url)
        return 0
    pids = dashboard_running_pids()
    if pids:
        deadline = time.time() + 10.0
        while time.time() < deadline:
            if _dashboard_healthy():
                print(f"Dashboard crawler siap: {url}")
                if open_browser:
                    _open_url(url)
                return 0
            time.sleep(0.5)
        print(
            f"Dashboard ditemukan berjalan (PID {_format_pids(pids)}) "
            "tetapi belum merespons. Coba Restart dashboard."
        )
        return 1
    if not CRAWLER_SCRIPT.is_file():
        print(f"Skrip crawler tidak ditemukan: {CRAWLER_SCRIPT}")
        return 1
    command = [
        project_python(),
        str(CRAWLER_SCRIPT),
        "--dashboard",
        "--dashboard-port",
        str(DASHBOARD_PORT),
    ]
    process = _spawn_detached(command, DASHBOARD_LOG_FILE)
    _write_json(
        DASHBOARD_STATE_FILE,
        {
            "pid": process.pid,
            "port": DASHBOARD_PORT,
            "started_at": _now_iso(),
        },
    )
    deadline = time.time() + 30.0
    ready = False
    while time.time() < deadline:
        if process.poll() is not None:
            break
        if _dashboard_healthy():
            ready = True
            break
        time.sleep(0.5)
    if not ready:
        exit_code = process.poll()
        print(f"Dashboard gagal siap (exit code {exit_code}). Cuplikan log:")
        _print_tail(DASHBOARD_LOG_FILE)
        _mark_state_stopped(DASHBOARD_STATE_FILE)
        return 1
    print(f"Dashboard crawler siap di {url} (PID {process.pid}).")
    print(f"Log: {DASHBOARD_LOG_FILE}")
    if open_browser:
        _open_url(url)
    return 0


def dashboard_stop() -> int:
    pids = dashboard_running_pids()
    if not pids:
        _mark_state_stopped(DASHBOARD_STATE_FILE)
        print("Dashboard crawler tidak sedang berjalan.")
        return 0
    stopped = _terminate_pids(pids)
    _mark_state_stopped(DASHBOARD_STATE_FILE)
    remaining = [pid for pid in stopped if pid_alive(pid)]
    if remaining:
        print(
            f"Peringatan: proses dashboard masih hidup (PID {_format_pids(remaining)})."
        )
        return 1
    print(f"Dashboard crawler dihentikan (PID {_format_pids(stopped)}).")
    return 0


def dashboard_restart(open_browser: bool = True) -> int:
    stop_code = dashboard_stop()
    if stop_code != 0:
        return stop_code
    return dashboard_start(open_browser=open_browser)


def print_all_status() -> None:
    print("=== STATUS LAYANAN ===")
    server_status()
    crawler_status()
    dashboard_status()


# ---------------------------------------------------------------------------
# Menu interaktif
# ---------------------------------------------------------------------------


def _pause() -> None:
    if not sys.stdin.isatty():
        return
    try:
        input("\nTekan Enter untuk melanjutkan...")
    except (EOFError, KeyboardInterrupt):
        pass


def _call_action(action: Any, *args: Any, **kwargs: Any) -> int:
    try:
        result = action(*args, **kwargs)
    except KeyboardInterrupt:
        print("\nDibatalkan.")
        return 130
    except Exception as exc:  # pragma: no cover - jaring pengaman menu
        print(f"Gagal: {exc}")
        return 1
    return int(result) if isinstance(result, int) else 0


def server_menu() -> None:
    while True:
        print()
        print("=== J.A.R.V.I.S. SERVER ===")
        print("  1. Run (server + browser)")
        print("  2. Run Kiosk (layar penuh)")
        print("  3. Restart")
        print("  4. Stop")
        print("  5. Status")
        print("  0. Kembali")
        try:
            choice = input("Pilih menu [0-5]: ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return
        if choice == "0":
            return
        if choice == "1":
            _call_action(server_run, kiosk=False)
            _pause()
        elif choice == "2":
            _call_action(server_run, kiosk=True)
            _pause()
        elif choice == "3":
            _call_action(server_restart, kiosk=False)
            _pause()
        elif choice == "4":
            _call_action(server_stop)
            _pause()
        elif choice == "5":
            _call_action(server_status)
            _pause()
        else:
            print("Pilihan tidak valid.")


def crawler_menu() -> None:
    while True:
        print()
        print("=== CRAWLER & DASHBOARD ===")
        print("  1. Run daemon crawler - dengan interval")
        print("  2. Run daemon crawler - tanpa --interval (pakai config)")
        print("  3. Run crawler sekali (--once)")
        print("  4. Buka dashboard (otomatis start bila belum)")
        print("  5. Restart crawler daemon")
        print("  6. Stop crawler daemon")
        print("  7. Restart dashboard")
        print("  8. Stop dashboard")
        print("  9. Status crawler & dashboard")
        print("  0. Kembali")
        try:
            choice = input("Pilih menu [0-9]: ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return
        if choice == "0":
            return
        if choice == "1":
            default_seconds = crawler_default_interval_seconds()
            default_text = format_duration(default_seconds)
            try:
                raw = input(
                    "Interval (detik / 30m / 1h / 1d) "
                    f"[default {format_interval_arg(default_seconds)} = {default_text}]: "
                ).strip()
            except (EOFError, KeyboardInterrupt):
                print()
                return
            seconds = default_seconds if raw == "" else parse_interval(raw)
            if seconds is None:
                print("Interval tidak valid. Contoh: 3600, 30m, 1h, atau 1d.")
            else:
                _call_action(
                    crawler_start,
                    ["--interval", format_interval_arg(seconds)],
                )
            _pause()
        elif choice == "2":
            _call_action(crawler_start, [])
            _pause()
        elif choice == "3":
            _call_action(crawler_once, [])
            _pause()
        elif choice == "4":
            _call_action(dashboard_start, open_browser=True)
            _pause()
        elif choice == "5":
            _call_action(crawler_restart)
            _pause()
        elif choice == "6":
            _call_action(crawler_stop)
            _pause()
        elif choice == "7":
            _call_action(dashboard_restart)
            _pause()
        elif choice == "8":
            _call_action(dashboard_stop)
            _pause()
        elif choice == "9":
            _call_action(crawler_status)
            _call_action(dashboard_status)
            _pause()
        else:
            print("Pilihan tidak valid.")


def interactive_menu() -> int:
    while True:
        print()
        print("=" * 54)
        print("            J.A.R.V.I.S. CONTROL MENU")
        print("=" * 54)
        print("  1. J.A.R.V.I.S. server  (run / restart / stop)")
        print("  2. Crawler & dashboard  (run / restart / stop)")
        print("  3. Status semua layanan")
        print("  0. Keluar")
        try:
            choice = input("\nPilih menu [0-3]: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nKeluar.")
            return 0
        if choice == "0":
            print("Keluar.")
            return 0
        if choice == "1":
            server_menu()
        elif choice == "2":
            crawler_menu()
        elif choice == "3":
            _call_action(print_all_status)
            _pause()
        else:
            print("Pilihan tidak valid.")


# ---------------------------------------------------------------------------
# Argparse & main
# ---------------------------------------------------------------------------


def _add_crawler_options(
    parser: argparse.ArgumentParser, *, include_interval: bool = False
) -> None:
    if include_interval:
        parser.add_argument(
            "--interval",
            type=float,
            default=None,
            help=(
                "Jeda antarsiklus dalam detik; bila tidak diisi memakai "
                "crawl_interval_hours dari crawler_sources.json"
            ),
        )
    parser.add_argument(
        "--sources", default=None, help="Berkas definisi sumber crawler"
    )
    parser.add_argument("--db", default=None, help="Lokasi berkas state SQLite")
    parser.add_argument(
        "--output-dir", default=None, help="Folder output JSONL crawler"
    )
    parser.add_argument(
        "--no-retrain",
        action="store_true",
        help="Jangan latih ulang indeks global setelah crawl",
    )


def _crawler_extra_args(namespace: argparse.Namespace) -> list[str]:
    options: list[str] = []
    if getattr(namespace, "sources", None):
        options.extend(["--sources", str(namespace.sources)])
    if getattr(namespace, "db", None):
        options.extend(["--db", str(namespace.db)])
    if getattr(namespace, "output_dir", None):
        options.extend(["--output-dir", str(namespace.output_dir)])
    if getattr(namespace, "no_retrain", False):
        options.append("--no-retrain")
    return options


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Menu CLI J.A.R.V.I.S. untuk mengontrol server, crawler daemon, "
            "dan dashboard. Tanpa argumen membuka menu interaktif."
        )
    )
    parser.add_argument(
        "-V", "--version", action="version", version="J.A.R.V.I.S. CLI 1.0"
    )
    subparsers = parser.add_subparsers(dest="command")

    subparsers.add_parser("menu", help="Buka menu interaktif")
    subparsers.add_parser("status", help="Status server, crawler, dan dashboard")

    server_parser = subparsers.add_parser(
        "server", help="Kontrol server J.A.R.V.I.S."
    )
    server_sub = server_parser.add_subparsers(dest="action", required=True)
    for action in ("run", "restart"):
        action_parser = server_sub.add_parser(action)
        action_parser.add_argument(
            "--kiosk", action="store_true", help="Buka HUD mode layar penuh"
        )
    server_sub.add_parser("stop")
    server_sub.add_parser("status")

    crawler_parser = subparsers.add_parser(
        "crawler", help="Kontrol crawler daemon dan dashboard"
    )
    crawler_sub = crawler_parser.add_subparsers(dest="action", required=True)

    run_parser = crawler_sub.add_parser(
        "run", help="Jalankan crawler sebagai daemon di latar belakang"
    )
    _add_crawler_options(run_parser, include_interval=True)

    once_parser = crawler_sub.add_parser(
        "once", help="Jalankan satu siklus crawler lalu keluar"
    )
    _add_crawler_options(once_parser)

    crawler_sub.add_parser("restart", help="Restart crawler daemon")
    crawler_sub.add_parser("stop", help="Stop crawler daemon")
    crawler_sub.add_parser("status", help="Status crawler daemon")

    dashboard_parser = crawler_sub.add_parser(
        "dashboard", help="Start dashboard bila perlu lalu buka browser"
    )
    dashboard_parser.add_argument(
        "--no-browser", action="store_true", help="Jangan buka browser otomatis"
    )
    dashboard_restart_parser = crawler_sub.add_parser(
        "dashboard-restart", help="Restart dashboard crawler"
    )
    dashboard_restart_parser.add_argument(
        "--no-browser", action="store_true", help="Jangan buka browser otomatis"
    )
    crawler_sub.add_parser("dashboard-stop", help="Stop dashboard crawler")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command in (None, "menu"):
        return interactive_menu()
    if args.command == "status":
        print_all_status()
        return 0

    if args.command == "server":
        if args.action == "run":
            return server_run(kiosk=bool(args.kiosk))
        if args.action == "restart":
            return server_restart(kiosk=bool(args.kiosk))
        if args.action == "stop":
            return server_stop()
        if args.action == "status":
            server_status()
            return 0
        parser.error(f"Aksi server tidak dikenal: {args.action}")

    if args.command == "crawler":
        if args.action == "run":
            if args.interval is not None and args.interval <= 0:
                print("Interval harus lebih besar dari 0.", file=sys.stderr)
                return 2
            extra: list[str] = []
            if args.interval is not None:
                extra.extend(["--interval", format_interval_arg(args.interval)])
            extra.extend(_crawler_extra_args(args))
            return crawler_start(extra)
        if args.action == "once":
            return crawler_once(_crawler_extra_args(args))
        if args.action == "restart":
            return crawler_restart()
        if args.action == "stop":
            return crawler_stop()
        if args.action == "status":
            crawler_status()
            return 0
        if args.action == "dashboard":
            return dashboard_start(open_browser=not bool(args.no_browser))
        if args.action == "dashboard-restart":
            return dashboard_restart(open_browser=not bool(args.no_browser))
        if args.action == "dashboard-stop":
            return dashboard_stop()
        parser.error(f"Aksi crawler tidak dikenal: {args.action}")

    parser.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
