"""Freeze and thaw a running child process so a long conversion can wait while the user records.

Windows uses NtSuspendProcess/NtResumeProcess, macOS/Linux use SIGSTOP/SIGCONT. Nothing is
killed and nothing is restarted: the encoder continues from the same frame after resuming.
"""
import os
import signal
import sys


def _nt(name, pid):
    import ctypes
    from ctypes import wintypes
    kernel, ntdll = ctypes.windll.kernel32, ctypes.windll.ntdll
    kernel.OpenProcess.restype = wintypes.HANDLE
    handle = kernel.OpenProcess(0x0800, False, int(pid))  # PROCESS_SUSPEND_RESUME
    if not handle:
        return False
    try:
        return getattr(ntdll, name)(handle) == 0
    finally:
        kernel.CloseHandle(handle)


def suspend_process(pid):
    try:
        if sys.platform == 'win32':
            return _nt('NtSuspendProcess', pid)
        os.kill(int(pid), signal.SIGSTOP)
        return True
    except (OSError, ProcessLookupError):
        return False


def resume_process(pid):
    try:
        if sys.platform == 'win32':
            return _nt('NtResumeProcess', pid)
        os.kill(int(pid), signal.SIGCONT)
        return True
    except (OSError, ProcessLookupError):
        return False


def running_names():
    """Lower-cased executable names of running processes (for the optional recording watcher)."""
    import subprocess
    try:
        if sys.platform == 'win32':
            out = subprocess.run(['tasklist', '/fo', 'csv', '/nh'], capture_output=True, text=True, timeout=10,
                                 creationflags=subprocess.CREATE_NO_WINDOW).stdout
            return {line.split('","')[0].strip('"').lower() for line in out.splitlines() if line}
        out = subprocess.run(['ps', '-A', '-o', 'comm='], capture_output=True, text=True, timeout=10).stdout
        return {os.path.basename(line.strip()).lower() for line in out.splitlines() if line.strip()}
    except (OSError, subprocess.SubprocessError):
        return set()
