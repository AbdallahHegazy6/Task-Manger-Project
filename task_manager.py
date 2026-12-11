"""Simple Task Manager - terminal version (list, refresh, kill).

Setup:  pip install -r requirements.txt
Run:    python task_manager.py
Stop:   Ctrl+C, then optionally type a PID to kill (or press Enter to resume).
"""
import os
import time

import psutil

from tm_core import collect_processes, end_process, protection_reason

REFRESH_SECONDS = 2
TOP_N = 20

RESULTS = {
    "ok": "Terminated {pid}",
    "gone": "No such process",
    "denied": "Access denied (try running as Administrator)",
    "stuck": "Process did not exit even after a force kill",
}


def show(procs):
    os.system("cls" if os.name == "nt" else "clear")
    print(f"CPU: {psutil.cpu_percent()}%   RAM: {psutil.virtual_memory().percent}%")
    print(f"{'PID':>7}  {'NAME':<30} {'CPU %':>6}  {'MEM (MB)':>9}")
    print("-" * 58)
    for p in sorted(procs, key=lambda x: x["mem"], reverse=True)[:TOP_N]:
        print(f"{p['pid']:>7}  {p['name'][:30]:<30} {p['cpu']:>6.1f}  {p['mem']:>9.1f}")
    print("\nCtrl+C to pause / kill a process")


def kill(pid, procs):
    name = next((p["name"] for p in procs if p["pid"] == pid), "?")
    reason = protection_reason(pid, name)
    if reason:
        print(reason)
    else:
        print(RESULTS[end_process(pid)].format(pid=pid))
    time.sleep(1.5)


def main():
    collect_processes()  # first call primes the CPU % counters
    time.sleep(1)
    procs = []
    while True:
        try:
            procs = collect_processes()
            show(procs)
            time.sleep(REFRESH_SECONDS)
        except KeyboardInterrupt:
            try:
                choice = input("\nPID to kill (Enter to resume, q to quit): ").strip()
            except (EOFError, KeyboardInterrupt):
                break
            if choice.lower() == "q":
                break
            if choice.isdigit():
                kill(int(choice), procs)


if __name__ == "__main__":
    main()
