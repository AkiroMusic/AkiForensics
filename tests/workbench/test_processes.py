"""Owned process-tree tests (Task 3): cancel kills only what we started."""

from __future__ import annotations

import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))


def _alive(pid: int) -> bool:
    if sys.platform == "win32":
        import ctypes
        SYNCHRONIZE = 0x00100000
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(SYNCHRONIZE, False, pid)
        if not handle:
            return False
        try:
            return kernel32.WaitForSingleObject(handle, 0) == 0x102  # WAIT_TIMEOUT
        finally:
            kernel32.CloseHandle(handle)
    import os
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


class OwnedProcessTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_cancel_kills_only_owned_worker_and_children(self):
        from akiforensics.workbench.processes import OwnedProcess
        script = (
            "import subprocess,sys,time,pathlib\n"
            "child = subprocess.Popen([sys.executable,'-c',"
            "'import time; time.sleep(120)'])\n"
            f"pathlib.Path({str(self.dir / 'child.pid')!r}).write_text(str(child.pid))\n"
            f"pathlib.Path({str(self.dir / 'parent.pid')!r}).write_text(str(__import__('os').getpid()))\n"
            "time.sleep(120)\n")
        proc = OwnedProcess([sys.executable, "-c", script])
        proc.start()
        child_file = self.dir / "child.pid"
        parent_file = self.dir / "parent.pid"
        deadline = time.time() + 30
        while time.time() < deadline and not (child_file.exists() and parent_file.exists()):
            time.sleep(0.1)
        self.assertTrue(child_file.exists() and parent_file.exists())
        child_pid = int(child_file.read_text())
        parent_pid = int(parent_file.read_text())
        self.assertTrue(_alive(parent_pid))

        proc.terminate_tree(timeout=15)
        deadline = time.time() + 20
        while time.time() < deadline and (_alive(parent_pid) or _alive(child_pid)):
            time.sleep(0.2)
        self.assertFalse(_alive(parent_pid), "owned worker must be stopped")
        self.assertFalse(_alive(child_pid), "owned child must be stopped by tree kill")


if __name__ == "__main__":
    unittest.main()
