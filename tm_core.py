"""Shared logic for the terminal and GUI task managers (no UI code here)."""
import os

import psutil

CPU_COUNT = psutil.cpu_count() or 1
MB = 1024 * 1024

# Processes that should never be ended from this tool (the OS depends on them).
PROTECTED_PIDS = {0, 1, 4}
PROTECTED_NAMES = {
    "system", "registry", "smss.exe", "csrss.exe", "wininit.exe", "winlogon.exe",
    "services.exe", "lsass.exe", "init", "systemd", "launchd", "kernel_task",
}


def collect_processes():
    """Return a list of dicts: pid, name, mem (MB, RSS), cpu (0-100, per whole machine).

    Processes we are not allowed to inspect are still listed (with 0 values)
    instead of being dropped or crashing. Call it repeatedly: CPU % is measured
    between calls, so the very first call reports 0 for everything.
    """
    procs = []
    for p in psutil.process_iter(["pid", "name", "memory_info"]):
        try:
            pid = p.info["pid"]
            if pid == 0:  # "System Idle Process" on Windows: not a real process
                continue
            mem_info = p.info["memory_info"]  # None when access is denied
            try:
                cpu = p.cpu_percent(interval=None) / CPU_COUNT
            except psutil.AccessDenied:
                cpu = 0.0
            procs.append({
                "pid": pid,
                "name": p.info["name"] or "?",
                "mem": mem_info.rss / MB if mem_info else 0.0,
                "cpu": cpu,
            })
        except (psutil.NoSuchProcess, psutil.ZombieProcess):
            continue
    return procs


def protection_reason(pid, name):
    """Return a message if this process must not be ended, otherwise None."""
    if pid == os.getpid():
        return "That's this task manager. Close the window instead."
    if pid in PROTECTED_PIDS or name.strip().lower() in PROTECTED_NAMES:
        return f"{name} is a critical system process and can't be ended here."
    return None


def end_process(pid, timeout=3.0):
    """Ask the process to stop; force-kill it if it ignores us for `timeout` seconds.

    Returns one of: "ok", "gone", "denied", "stuck".
    """
    try:
        p = psutil.Process(pid)
        p.terminate()
        try:
            p.wait(timeout)
        except psutil.TimeoutExpired:
            p.kill()
            p.wait(timeout)
        return "ok"
    except psutil.NoSuchProcess:
        return "gone"
    except psutil.AccessDenied:
        return "denied"
    except psutil.TimeoutExpired:
        return "stuck"
