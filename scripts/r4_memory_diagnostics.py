"""Bounded, read-only Windows memory diagnostics for synthetic R4 recovery runs.

This module never enumerates process names, reads command lines or environment
blocks, or terminates processes. PostgreSQL memory is sampled only for PIDs
returned by the current isolated database and only after an exact process
handle proves the PostgreSQL image, creation time, and postmaster parent link.
"""
from __future__ import annotations

import ctypes
import os
import stat
from ctypes import wintypes
from datetime import datetime, timezone
from pathlib import Path

SCHEMA_VERSION = "r4-memory-diagnostics/v1"
MAX_POSTMASTER_PID_FILE_BYTES = 4096
MAX_BACKEND_PIDS = 80
POSTMASTER_START_TIME_TOLERANCE_SECONDS = 5.0
FILETIME_UNIX_EPOCH_TICKS = 116_444_736_000_000_000
PROCESS_QUERY_INFORMATION = 0x0400
PROCESS_VM_READ = 0x0010
PROCESS_SYNCHRONIZE = 0x00100000
WAIT_OBJECT_0 = 0
WAIT_TIMEOUT = 0x00000102
FILE_ATTRIBUTE_REPARSE_POINT = 0x0400


class DiagnosticsError(RuntimeError):
    """A fail-closed diagnostic binding or measurement error."""


def _is_reparse(info) -> bool:
    return bool(getattr(info, "st_file_attributes", 0) & FILE_ATTRIBUTE_REPARSE_POINT)


def _ordinary_contained_path(path: Path, root: Path, *, allow_missing_final: bool = False) -> Path:
    """Resolve a path under an existing root while rejecting links/reparse points."""
    raw_path = Path(os.path.abspath(path))
    raw_root = Path(os.path.abspath(root))
    try:
        root_text = os.path.normcase(str(raw_root))
        path_text = os.path.normcase(str(raw_path))
        if os.path.commonpath((root_text, path_text)) != root_text:
            raise DiagnosticsError("diagnostic path is outside its approved run root")
        relative = raw_path.relative_to(raw_root)
        # Check every existing component from the volume root, including the
        # approved root itself. This avoids relying on final-path resolution,
        # which can spuriously fail on Windows when another reader holds an
        # ordinary file open, while still rejecting reparse traversal.
        current = Path(raw_path.anchor)
        for piece in raw_root.parts[1:]:
            current = current / piece
            info = current.lstat()
            if stat.S_ISLNK(info.st_mode) or _is_reparse(info):
                raise DiagnosticsError("approved run root contains a symlink or reparse point")
        root_info = raw_root.lstat()
        if not stat.S_ISDIR(root_info.st_mode):
            raise DiagnosticsError("approved run root is not an ordinary directory")
        current = raw_root
        pieces = relative.parts
        for index, piece in enumerate(pieces):
            current = current / piece
            is_final = index == len(pieces) - 1
            try:
                info = current.lstat()
            except FileNotFoundError:
                if allow_missing_final and is_final:
                    break
                raise
            if stat.S_ISLNK(info.st_mode) or _is_reparse(info):
                raise DiagnosticsError("diagnostic path contains a symlink or reparse point")
        return raw_path
    except DiagnosticsError:
        raise
    except (OSError, RuntimeError, ValueError) as exc:
        raise DiagnosticsError("diagnostic path could not be proven ordinary and contained") from exc


def _stable_file_signature(info) -> tuple[int, int, int, int]:
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", FILE_ATTRIBUTE_REPARSE_POINT)
    if (not stat.S_ISREG(info.st_mode) or stat.S_ISLNK(info.st_mode) or _is_reparse(info)
            or getattr(info, "st_file_attributes", 0) & reparse_flag):
        raise DiagnosticsError("identity file is not an ordinary file")
    device, inode = int(info.st_dev), int(info.st_ino)
    size = int(info.st_size)
    mtime_ns = int(getattr(info, "st_mtime_ns", -1))
    if inode <= 0 or size < 0 or mtime_ns < 0:
        raise DiagnosticsError("identity file metadata is insufficient to prove a stable file handle")
    # Windows path stat and fstat expose different ctime semantics; file ID,
    # exact size, and modification time provide the cross-handle comparison.
    return device, inode, size, mtime_ns


def validate_stable_file_snapshots(before, opened, after, *, content_size: int, maximum_size: int) -> tuple[int, int, int, int]:
    """Require the path and opened handle to name one unchanged bounded file."""
    signatures = tuple(_stable_file_signature(item) for item in (before, opened, after))
    if signatures[0] != signatures[1] or signatures[1] != signatures[2]:
        raise DiagnosticsError("identity file was replaced or changed during the bounded read")
    signature = signatures[0]
    if signature[2] > maximum_size or content_size != signature[2]:
        raise DiagnosticsError("identity file size differs from its bounded stable snapshot")
    return signature


def filetime_to_unix_seconds(filetime_hex: str) -> float:
    if type(filetime_hex) is not str or len(filetime_hex) != 16:
        raise DiagnosticsError("process creation FILETIME is missing or malformed")
    try:
        ticks = int(filetime_hex, 16)
    except ValueError as exc:
        raise DiagnosticsError("process creation FILETIME is malformed") from exc
    unix_ticks = ticks - FILETIME_UNIX_EPOCH_TICKS
    if unix_ticks < 0:
        raise DiagnosticsError("process creation FILETIME predates the Unix epoch")
    return unix_ticks / 10_000_000


def validate_postmaster_start_binding(start_time_unix_seconds: int, process_creation_filetime: str,
                                      *, tolerance_seconds: float = POSTMASTER_START_TIME_TOLERANCE_SECONDS) -> dict:
    if type(start_time_unix_seconds) is not int or start_time_unix_seconds <= 0:
        raise DiagnosticsError("PostgreSQL PID-file startup time is invalid")
    if type(tolerance_seconds) not in {int, float} or tolerance_seconds <= 0 or tolerance_seconds > 30:
        raise DiagnosticsError("PostgreSQL startup-time tolerance is outside its bounded contract")
    created_unix = filetime_to_unix_seconds(process_creation_filetime)
    delta = abs(created_unix - start_time_unix_seconds)
    if delta > tolerance_seconds:
        raise DiagnosticsError("postmaster OS creation time does not match its PID-file startup timestamp")
    return {"status": "PASS", "pidfile_start_time_unix_seconds": start_time_unix_seconds,
            "process_creation_unix_seconds": created_unix, "delta_seconds": delta,
            "tolerance_seconds": tolerance_seconds}


def bind_stable_postmaster_identity(previous: dict | None, current: dict) -> dict:
    required = {"pid", "creation_filetime"}
    if (type(current) is not dict or not required.issubset(current)
            or type(current.get("pid")) is not int or current["pid"] <= 0
            or type(current.get("creation_filetime")) is not str
            or len(current["creation_filetime"]) != 16):
        raise DiagnosticsError("current owned postmaster PID/creation identity is incomplete")
    identity = {key: current[key] for key in required}
    if previous is not None and previous != identity:
        raise DiagnosticsError("owned postmaster PID/creation identity changed during the recovery run")
    return identity


def parse_postmaster_pid_file(
    content: str,
    *,
    expected_data_directory: Path,
    expected_port: int,
) -> dict:
    """Parse and validate only the stable data-directory and port fields."""
    if type(content) is not str or len(content.encode("utf-8")) > MAX_POSTMASTER_PID_FILE_BYTES:
        raise DiagnosticsError("PostgreSQL identity file is malformed or oversized")
    lines = content.splitlines()
    if len(lines) < 4:
        raise DiagnosticsError("PostgreSQL identity file lacks PID, data-directory, or port")
    try:
        pid = int(lines[0].strip())
        data_directory = Path(lines[1].strip())
        start_time = int(lines[2].strip())
        port = int(lines[3].strip())
    except (OSError, TypeError, ValueError) as exc:
        raise DiagnosticsError("PostgreSQL identity file has invalid identity fields") from exc
    if pid <= 0 or pid > 0x7FFFFFFF:
        raise DiagnosticsError("PostgreSQL postmaster PID is outside the supported range")
    if start_time <= 0:
        raise DiagnosticsError("PostgreSQL PID-file startup time is invalid")
    if not data_directory.is_absolute() or not Path(expected_data_directory).is_absolute():
        raise DiagnosticsError("PostgreSQL data-directory identity must be absolute")
    actual_directory = os.path.normcase(os.path.normpath(os.path.abspath(data_directory)))
    expected = os.path.normcase(os.path.normpath(os.path.abspath(expected_data_directory)))
    if actual_directory != expected:
        raise DiagnosticsError("PostgreSQL identity file points at another data directory")
    if port != expected_port or not 1 <= port <= 65535:
        raise DiagnosticsError("PostgreSQL identity file port differs from the owned loopback port")
    return {"pid": pid, "data_directory": os.path.normpath(os.path.abspath(data_directory)),
            "start_time_unix_seconds": start_time, "port": port}


def validate_postgres_process_identities(
    *,
    postmaster: dict,
    backend_processes: list[dict],
    expected_image: Path,
    minimum_creation_filetime: str | None = None,
) -> dict:
    """Validate the exact postmaster/backend tree before accepting its metrics."""
    if type(postmaster) is not dict or type(backend_processes) is not list:
        raise DiagnosticsError("owned PostgreSQL process identity records are malformed")
    postmaster_pid = postmaster.get("pid")
    if type(postmaster_pid) is not int or postmaster_pid <= 0:
        raise DiagnosticsError("owned PostgreSQL postmaster PID is unknown")
    expected_image_text = os.path.normcase(os.path.abspath(os.fspath(expected_image)))
    records = [postmaster, *backend_processes]
    seen = set()
    postmaster_creation_value = None
    for index, record in enumerate(records):
        if type(record) is not dict:
            raise DiagnosticsError("owned PostgreSQL process record is malformed")
        pid = record.get("pid")
        if type(pid) is not int or pid <= 0 or pid in seen:
            raise DiagnosticsError("owned PostgreSQL process PID is missing, invalid, or duplicated")
        seen.add(pid)
        image = record.get("image_path")
        if type(image) is not str:
            raise DiagnosticsError("owned PostgreSQL image identity is unknown")
        image_text = image.removeprefix("\\\\?\\")
        if os.path.normcase(os.path.abspath(image_text)) != expected_image_text:
            raise DiagnosticsError("owned PostgreSQL process image does not match the approved executable")
        creation = record.get("creation_filetime")
        if type(creation) is not str or len(creation) != 16:
            raise DiagnosticsError("owned PostgreSQL process creation identity is unknown")
        try:
            creation_value = int(creation, 16)
        except ValueError as exc:
            raise DiagnosticsError("owned PostgreSQL process creation identity is malformed") from exc
        if (minimum_creation_filetime is not None
                and (type(minimum_creation_filetime) is not str or len(minimum_creation_filetime) != 16
                     or creation_value < int(minimum_creation_filetime, 16))):
            raise DiagnosticsError("owned PostgreSQL process predates this recovery run")
        if index == 0:
            if record.get("parent_pid") is not None:
                raise DiagnosticsError("postmaster record unexpectedly claims a parent binding")
            postmaster_creation_value = creation_value
        elif record.get("parent_pid") != postmaster_pid:
            raise DiagnosticsError("backend PID is not a direct child of the owned postmaster")
        elif creation_value < postmaster_creation_value:
            raise DiagnosticsError("backend process predates its bound owned postmaster")
    return {"status": "PASS", "postmaster_pid": postmaster_pid,
            "backend_pids": sorted(seen - {postmaster_pid}),
            "process_count": len(seen), "image_path": expected_image_text}


def summarize_process_memory(records: list[dict]) -> dict:
    """Sum process memory only after all component measurements are proven."""
    if type(records) is not list or not records:
        return {"status": "UNKNOWN", "process_count": 0,
                "working_set_bytes": None, "private_bytes": None, "pagefile_bytes": None}
    fields = ("working_set_bytes", "private_bytes", "pagefile_bytes")
    values = {field: [] for field in fields}
    for record in records:
        if type(record) is not dict or record.get("status") != "PASS":
            return {"status": "UNKNOWN", "process_count": len(records),
                    "working_set_bytes": None, "private_bytes": None, "pagefile_bytes": None}
        for field in fields:
            value = record.get(field)
            if type(value) is not int or value < 0:
                return {"status": "UNKNOWN", "process_count": len(records),
                        "working_set_bytes": None, "private_bytes": None, "pagefile_bytes": None}
            values[field].append(value)
    return {"status": "PASS", "process_count": len(records),
            **{field: sum(items) for field, items in values.items()}}


def _unknown_process(pid: int, error_code: int | None = None) -> dict:
    row = {"pid": pid, "status": "UNKNOWN", "working_set_bytes": None,
           "private_bytes": None, "pagefile_bytes": None}
    if error_code is not None:
        row["win32_error_code"] = int(error_code)
    return row


def _filetime_hex(handle) -> str:
    class FILETIME(ctypes.Structure):
        _fields_ = [("low", wintypes.DWORD), ("high", wintypes.DWORD)]

    created, exited, kernel, user = FILETIME(), FILETIME(), FILETIME(), FILETIME()
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.GetProcessTimes.argtypes = [
        wintypes.HANDLE, ctypes.POINTER(FILETIME), ctypes.POINTER(FILETIME),
        ctypes.POINTER(FILETIME), ctypes.POINTER(FILETIME),
    ]
    kernel32.GetProcessTimes.restype = wintypes.BOOL
    if not kernel32.GetProcessTimes(handle, ctypes.byref(created), ctypes.byref(exited),
                                    ctypes.byref(kernel), ctypes.byref(user)):
        raise ctypes.WinError(ctypes.get_last_error())
    value = (int(created.high) << 32) | int(created.low)
    return f"{value:016x}"


def utc_to_filetime_hex(value: datetime) -> str:
    """Convert an aware UTC timestamp to the Windows FILETIME comparison form."""
    if value.tzinfo is None or value.utcoffset() is None:
        raise DiagnosticsError("minimum process creation time must be timezone-aware")
    epoch = datetime(1601, 1, 1, tzinfo=timezone.utc)
    delta = value.astimezone(timezone.utc) - epoch
    ticks = ((delta.days * 86400 + delta.seconds) * 10_000_000) + delta.microseconds * 10
    if ticks < 0:
        raise DiagnosticsError("minimum process creation time predates the Windows epoch")
    return f"{ticks:016x}"


def _identity_from_handle(handle) -> dict:
    class PROCESS_BASIC_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("ExitStatus", wintypes.LONG), ("PebBaseAddress", wintypes.LPVOID),
            ("AffinityMask", ctypes.c_size_t), ("BasePriority", wintypes.LONG),
            ("UniqueProcessId", ctypes.c_size_t), ("InheritedFromUniqueProcessId", ctypes.c_size_t),
        ]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD),
    ]
    kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
    image_buffer = ctypes.create_unicode_buffer(32768)
    image_length = wintypes.DWORD(len(image_buffer))
    if not kernel32.QueryFullProcessImageNameW(handle, 0, image_buffer, ctypes.byref(image_length)):
        raise ctypes.WinError(ctypes.get_last_error())

    ntdll = ctypes.WinDLL("ntdll")
    query = ntdll.NtQueryInformationProcess
    query.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p,
                      wintypes.ULONG, ctypes.POINTER(wintypes.ULONG)]
    query.restype = ctypes.c_long
    returned = wintypes.ULONG()
    basic = PROCESS_BASIC_INFORMATION()
    status = int(query(handle, 0, ctypes.byref(basic), ctypes.sizeof(basic), ctypes.byref(returned)))
    if status < 0:
        raise DiagnosticsError("exact process parent identity query failed")
    return {"pid": int(basic.UniqueProcessId), "parent_pid": int(basic.InheritedFromUniqueProcessId),
            "image_path": image_buffer.value[:image_length.value],
            "creation_filetime": _filetime_hex(handle)}


def _memory_from_handle(handle) -> dict:
    class PROCESS_MEMORY_COUNTERS_EX(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
            ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t),
            ("PrivateUsage", ctypes.c_size_t),
        ]

    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    psapi.GetProcessMemoryInfo.argtypes = [
        wintypes.HANDLE, ctypes.POINTER(PROCESS_MEMORY_COUNTERS_EX), wintypes.DWORD,
    ]
    psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
    counters = PROCESS_MEMORY_COUNTERS_EX()
    counters.cb = ctypes.sizeof(counters)
    if not psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
        raise ctypes.WinError(ctypes.get_last_error())
    return {"working_set_bytes": int(counters.WorkingSetSize),
            "private_bytes": int(counters.PrivateUsage),
            "pagefile_bytes": int(counters.PagefileUsage)}


def current_process_memory() -> dict:
    """Measure only this controller through its own pseudo-handle."""
    if os.name != "nt":
        return {"status": "UNKNOWN", "working_set_bytes": None,
                "private_bytes": None, "pagefile_bytes": None}
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.GetCurrentProcess.argtypes = []
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        handle = kernel32.GetCurrentProcess()
        return {"status": "PASS", **_memory_from_handle(handle)}
    except (OSError, DiagnosticsError, ValueError, TypeError):
        return {"status": "UNKNOWN", "working_set_bytes": None,
                "private_bytes": None, "pagefile_bytes": None}


def system_memory_snapshot() -> dict:
    """Read physical/pagefile counters and the system commit charge/limit."""
    result = {
        "status": "UNKNOWN", "physical_available_bytes": None, "physical_total_bytes": None,
        "physical_load_percent": None, "pagefile_available_bytes": None,
        "pagefile_total_bytes": None, "commit_bytes": None,
        "commit_limit_bytes": None, "commit_headroom_bytes": None,
    }
    if os.name != "nt":
        result["error"] = "Windows memory APIs are unavailable"
        return result

    class MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [
            ("dwLength", wintypes.DWORD), ("dwMemoryLoad", wintypes.DWORD),
            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
            ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
        ]

    class PERFORMANCE_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD), ("CommitTotal", ctypes.c_size_t),
            ("CommitLimit", ctypes.c_size_t), ("CommitPeak", ctypes.c_size_t),
            ("PhysicalTotal", ctypes.c_size_t), ("PhysicalAvailable", ctypes.c_size_t),
            ("SystemCache", ctypes.c_size_t), ("KernelTotal", ctypes.c_size_t),
            ("KernelPaged", ctypes.c_size_t), ("KernelNonpaged", ctypes.c_size_t),
            ("PageSize", ctypes.c_size_t), ("HandleCount", wintypes.DWORD),
            ("ProcessCount", wintypes.DWORD), ("ThreadCount", wintypes.DWORD),
        ]

    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.GlobalMemoryStatusEx.argtypes = [ctypes.POINTER(MEMORYSTATUSEX)]
        kernel32.GlobalMemoryStatusEx.restype = wintypes.BOOL
        memory = MEMORYSTATUSEX()
        memory.dwLength = ctypes.sizeof(memory)
        if not kernel32.GlobalMemoryStatusEx(ctypes.byref(memory)):
            result["win32_global_memory_error"] = ctypes.get_last_error()
            return result

        psapi = ctypes.WinDLL("psapi", use_last_error=True)
        psapi.GetPerformanceInfo.argtypes = [ctypes.POINTER(PERFORMANCE_INFORMATION), wintypes.DWORD]
        psapi.GetPerformanceInfo.restype = wintypes.BOOL
        perf = PERFORMANCE_INFORMATION()
        perf.cb = ctypes.sizeof(perf)
        if not psapi.GetPerformanceInfo(ctypes.byref(perf), perf.cb):
            result.update({
                "physical_available_bytes": int(memory.ullAvailPhys),
                "physical_total_bytes": int(memory.ullTotalPhys),
                "physical_load_percent": int(memory.dwMemoryLoad),
                "pagefile_available_bytes": int(memory.ullAvailPageFile),
                "pagefile_total_bytes": int(memory.ullTotalPageFile),
                "win32_performance_info_error": ctypes.get_last_error(),
            })
            return result
        page_size = int(perf.PageSize)
        if page_size <= 0:
            result["error"] = "Windows reported an invalid memory page size"
            return result
        commit_bytes = int(perf.CommitTotal) * page_size
        commit_limit = int(perf.CommitLimit) * page_size
        values = {
            "physical_available_bytes": int(memory.ullAvailPhys),
            "physical_total_bytes": int(memory.ullTotalPhys),
            "physical_load_percent": int(memory.dwMemoryLoad),
            "pagefile_available_bytes": int(memory.ullAvailPageFile),
            "pagefile_total_bytes": int(memory.ullTotalPageFile),
            "commit_bytes": commit_bytes,
            "commit_limit_bytes": commit_limit,
            "commit_headroom_bytes": max(0, commit_limit - commit_bytes),
            "page_size_bytes": page_size,
            "status": "PASS",
        }
        if any(type(value) is not int or value < 0 for key, value in values.items()
               if key.endswith("_bytes")) or commit_bytes > commit_limit:
            result.update(values)
            result["status"] = "UNKNOWN"
            result["error"] = "Windows returned inconsistent memory counters"
            return result
        return values
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        result["error_type"] = type(exc).__name__
        return result


def _read_postmaster_identity(*, run_dir: Path, runs_root: Path, expected_port: int) -> dict:
    run_path = _ordinary_contained_path(run_dir, runs_root)
    pgdata = _ordinary_contained_path(run_path / "pgdata", runs_root)
    if pgdata.parent != run_path:
        raise DiagnosticsError("owned PostgreSQL data directory is not the run's direct child")
    pid_file = _ordinary_contained_path(pgdata / "postmaster.pid", runs_root)
    before = pid_file.lstat()
    _stable_file_signature(before)
    if before.st_size > MAX_POSTMASTER_PID_FILE_BYTES:
        raise DiagnosticsError("PostgreSQL PID file exceeds its bounded byte limit")
    descriptor = os.open(pid_file, os.O_RDONLY | getattr(os, "O_BINARY", 0)
                         | getattr(os, "O_NOINHERIT", 0))
    try:
        opened = os.fstat(descriptor)
        _stable_file_signature(opened)
        if _stable_file_signature(before) != _stable_file_signature(opened):
            raise DiagnosticsError("PostgreSQL PID file changed before its handle was opened")
        chunks = []
        size = 0
        while size <= MAX_POSTMASTER_PID_FILE_BYTES:
            chunk = os.read(descriptor, MAX_POSTMASTER_PID_FILE_BYTES + 1 - size)
            if not chunk:
                break
            chunks.append(chunk)
            size += len(chunk)
        raw = b"".join(chunks)
        if len(raw) > MAX_POSTMASTER_PID_FILE_BYTES:
            raise DiagnosticsError("PostgreSQL PID file grew beyond its bounded byte limit")
        after_handle = os.fstat(descriptor)
    finally:
        os.close(descriptor)
    after_path = pid_file.lstat()
    validate_stable_file_snapshots(before, opened, after_handle,
                                   content_size=len(raw), maximum_size=MAX_POSTMASTER_PID_FILE_BYTES)
    if _stable_file_signature(before) != _stable_file_signature(after_path):
        raise DiagnosticsError("PostgreSQL PID file path changed during the bounded read")
    try:
        content = raw.decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        raise DiagnosticsError("PostgreSQL PID file is not valid UTF-8") from exc
    return parse_postmaster_pid_file(content, expected_data_directory=pgdata,
                                     expected_port=expected_port)


def _probe_exact_process(pid: int) -> dict:
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL
    kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel32.WaitForSingleObject.restype = wintypes.DWORD
    handle = kernel32.OpenProcess(
        PROCESS_QUERY_INFORMATION | PROCESS_VM_READ | PROCESS_SYNCHRONIZE, False, pid,
    )
    if not handle:
        return _unknown_process(pid, ctypes.get_last_error())
    result = _unknown_process(pid)
    close_ok = False
    try:
        if kernel32.WaitForSingleObject(handle, 0) != WAIT_TIMEOUT:
            result = _unknown_process(pid)
        else:
            identity = _identity_from_handle(handle)
            if identity["pid"] == pid:
                memory = _memory_from_handle(handle)
                result = {**identity, **memory, "status": "PASS"}
    except (OSError, DiagnosticsError, ValueError, TypeError, OverflowError):
        result = _unknown_process(pid, ctypes.get_last_error())
    finally:
        close_ok = bool(kernel32.CloseHandle(handle))
    if not close_ok:
        # The caller receives a closed-handle uncertainty rather than a
        # passing memory sample; no retry or alternate PID lookup occurs.
        return _unknown_process(pid, ctypes.get_last_error())
    return result


def capture_sample(
    *,
    run_dir: Path,
    runs_root: Path,
    expected_port: int,
    postgres_activity: dict,
    expected_postgres_image: Path,
    minimum_creation_filetime: str | None = None,
    expected_postmaster_identity: dict | None = None,
) -> dict:
    """Capture one bounded sample for the controller and this run's PostgreSQL."""
    system = system_memory_snapshot()
    controller = current_process_memory()
    postgres = {"status": "NOT_RUN", "postmaster": None, "backends": [],
                "memory_totals": {"status": "NOT_RUN", "process_count": 0,
                                  "working_set_bytes": None, "private_bytes": None,
                                  "pagefile_bytes": None}}
    errors = []
    if type(postgres_activity) is dict and postgres_activity.get("status") == "PASS":
        try:
            if (postgres_activity.get("database") != "r4_isolated"
                    or postgres_activity.get("port") != expected_port
                    or postgres_activity.get("max_connections") != 80):
                raise DiagnosticsError("database activity is not the exact isolated PostgreSQL instance")
            backend_pids = postgres_activity.get("backend_pids")
            if (type(backend_pids) is not list or not backend_pids or len(backend_pids) > MAX_BACKEND_PIDS
                    or any(type(pid) is not int or pid <= 0 for pid in backend_pids)
                    or len(backend_pids) != len(set(backend_pids))):
                raise DiagnosticsError("database activity PID set is empty, malformed, or exceeds its bound")
            postmaster_id = _read_postmaster_identity(
                run_dir=run_dir, runs_root=runs_root, expected_port=expected_port,
            )
            if postmaster_id["pid"] in backend_pids:
                raise DiagnosticsError("database backend PID set unexpectedly includes the postmaster")
            postmaster = _probe_exact_process(postmaster_id["pid"])
            backends = [_probe_exact_process(pid) for pid in backend_pids]
            if postmaster.get("status") != "PASS" or any(item.get("status") != "PASS" for item in backends):
                raise DiagnosticsError("one or more exact PostgreSQL process measurements are unknown")
            startup_binding = validate_postmaster_start_binding(
                postmaster_id["start_time_unix_seconds"], postmaster["creation_filetime"],
            )
            postmaster_identity = bind_stable_postmaster_identity(
                expected_postmaster_identity,
                {"pid": postmaster["pid"], "creation_filetime": postmaster["creation_filetime"]},
            )
            identity = validate_postgres_process_identities(
                postmaster={**postmaster, "parent_pid": None}, backend_processes=backends,
                expected_image=expected_postgres_image,
                minimum_creation_filetime=minimum_creation_filetime,
            )
            postgres = {
                "status": "PASS", "data_directory": postmaster_id["data_directory"],
                "port": postmaster_id["port"], "identity": identity,
                "postmaster_identity": postmaster_identity,
                "startup_binding": startup_binding,
                "postmaster": postmaster, "backends": backends,
                "memory_totals": summarize_process_memory([postmaster, *backends]),
            }
        except (OSError, DiagnosticsError, ValueError, TypeError) as exc:
            errors.append({"component": "owned_postgres", "error_type": type(exc).__name__,
                           "error": str(exc)})
            postgres = {"status": "UNKNOWN", "postmaster": None, "backends": [],
                        "memory_totals": {"status": "UNKNOWN", "process_count": None,
                                          "working_set_bytes": None, "private_bytes": None,
                                          "pagefile_bytes": None}}
    elif type(postgres_activity) is dict and postgres_activity.get("status") == "NOT_RUN":
        postgres = {**postgres, "status": "NOT_RUN"}
    else:
        errors.append({"component": "owned_postgres_activity", "error_type": "UnknownActivity",
                       "error": "isolated database activity identity was not proven"})
        postgres["status"] = "UNKNOWN"

    status = "PASS" if system.get("status") == "PASS" and controller.get("status") == "PASS" else "UNKNOWN"
    if postgres["status"] == "UNKNOWN":
        status = "UNKNOWN"
    return {"schema_version": SCHEMA_VERSION, "status": status,
            "captured_at_utc": datetime.now(timezone.utc).isoformat(),
            "system": system, "controller": controller, "owned_postgres": postgres,
            "errors": errors}
