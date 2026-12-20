"""Owned child processes: cancellation kills only this process tree."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from pathlib import Path


class ProcessError(RuntimeError):
    pass


class _WindowsJob:
    """Kill-on-close job object: every descendant dies with the job."""

    def __init__(self) -> None:
        import ctypes
        from ctypes import wintypes

        class IO_COUNTERS(ctypes.Structure):
            _fields_ = [("ReadOperationCount", ctypes.c_ulonglong),
                        ("WriteOperationCount", ctypes.c_ulonglong),
                        ("OtherOperationCount", ctypes.c_ulonglong),
                        ("ReadTransferCount", ctypes.c_ulonglong),
                        ("WriteTransferCount", ctypes.c_ulonglong),
                        ("OtherTransferCount", ctypes.c_ulonglong)]

        class JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
            _fields_ = [("PerProcessUserTimeLimit", wintypes.LARGE_INTEGER),
                        ("PerJobUserTimeLimit", wintypes.LARGE_INTEGER),
                        ("LimitFlags", wintypes.DWORD),
                        ("MinimumWorkingSetSize", ctypes.c_size_t),
                        ("MaximumWorkingSetSize", ctypes.c_size_t),
                        ("ActiveProcessLimit", wintypes.DWORD),
                        ("Affinity", ctypes.c_size_t),
                        ("PriorityClass", wintypes.DWORD),
                        ("SchedulingClass", wintypes.DWORD)]

        class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
            _fields_ = [("BasicLimitInformation",
                         JOBOBJECT_BASIC_LIMIT_INFORMATION),
                        ("IoInfo", IO_COUNTERS),
                        ("ProcessMemoryLimit", ctypes.c_size_t),
                        ("JobMemoryLimit", ctypes.c_size_t),
                        ("PeakProcessMemoryUsed", ctypes.c_size_t),
                        ("PeakJobMemoryUsed", ctypes.c_size_t)]

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self._kernel32 = kernel32
        self._handle = kernel32.CreateJobObjectW(None, None)
        if not self._handle:
            raise ProcessError("CreateJobObjectW failed")
        info = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
        info.BasicLimitInformation.LimitFlags = 0x00002000  # KILL_ON_JOB_CLOSE
        kernel32.SetInformationJobObject(
            self._handle, 9, ctypes.byref(info), ctypes.sizeof(info))

    def assign(self, pid: int) -> None:
        import ctypes
        proc = self._kernel32.OpenProcess(0x0001 | 0x0100 | 0x0200, False, pid)  # TERMINATE|SET_QUOTA|SET_INFORMATION
        if not proc:
            raise ProcessError(f"OpenProcess({pid}) failed")
        try:
            if not self._kernel32.AssignProcessToJobObject(self._handle, proc):
                raise ProcessError("AssignProcessToJobObject failed")
        finally:
            self._kernel32.CloseHandle(proc)

    def terminate(self) -> None:
        if self._handle:
            self._kernel32.TerminateJobObject(self._handle, 1)
            self._kernel32.CloseHandle(self._handle)
            self._handle = None


class OwnedProcess:
    """One child process tree whose lifetime this app owns."""

    def __init__(self, argv: list[str], cwd: str | Path | None = None,
                 env: dict | None = None):
        self.argv = list(argv)
        self.cwd = str(cwd) if cwd else None
        self.env = env
        self._proc: subprocess.Popen | None = None
        self._job: _WindowsJob | None = None

    def start(self) -> int:
        if self._proc is not None:
            raise ProcessError("already started")
        kwargs: dict = {"cwd": self.cwd, "env": self.env}
        if sys.platform == "win32":
            kwargs["creationflags"] = getattr(
                subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        else:
            kwargs["start_new_session"] = True
        self._proc = subprocess.Popen(self.argv, **kwargs)
        if sys.platform == "win32":
            try:
                self._job = _WindowsJob()
                self._job.assign(self._proc.pid)
            except Exception:
                self._terminate_plain()
                raise
        return self._proc.pid

    @property
    def pid(self) -> int:
        if self._proc is None:
            raise ProcessError("not started")
        return self._proc.pid

    def poll(self) -> int | None:
        if self._proc is None:
            return None
        return self._proc.poll()

    def terminate_tree(self, timeout: float = 10.0) -> None:
        if self._proc is None:
            return
        try:
            if self._job is not None:
                self._job.terminate()
            else:
                self._terminate_plain()
        finally:
            self._job = None
        try:
            self._proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            self._proc.kill()
            self._proc.wait(timeout=5)

    def _terminate_plain(self) -> None:
        if self._proc is None or self._proc.poll() is not None:
            return
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/PID", str(self._proc.pid), "/T", "/F"],
                           capture_output=True)
        else:
            try:
                os.killpg(os.getpgid(self._proc.pid), signal.SIGTERM)
            except ProcessLookupError:
                pass
            time.sleep(0.2)
            if self._proc.poll() is None:
                try:
                    os.killpg(os.getpgid(self._proc.pid), signal.SIGKILL)
                except ProcessLookupError:
                    pass
