"""Simple Task Manager - modern GUI (customtkinter + psutil).

Setup:  pip install -r requirements.txt
Run:    python task_manager_gui.py

Features: live process list, CPU / memory cards, click a column header to sort,
search box, end selected process (button or Delete key), pause updates.
Process data is collected in a background thread so the window never freezes.
"""
import queue
import sys
import threading
import tkinter as tk
from tkinter import ttk

import customtkinter as ctk
import psutil

from tm_core import CPU_COUNT, collect_processes, end_process, protection_reason

REFRESH_MS = 2000
POLL_MS = 100

# Pick a font that exists on the current OS (Segoe UI is Windows-only)
if sys.platform.startswith("win"):
    FONT = "Segoe UI"
elif sys.platform == "darwin":
    FONT = "Helvetica Neue"
else:
    FONT = "DejaVu Sans"

# Palette
BG = "#0e1116"
CARD = "#171b22"
CARD_ALT = "#1b2029"
BORDER = "#262c36"
TEXT = "#e6e9ef"
MUTED = "#8b94a3"
ACCENT = "#4f8cff"
DANGER = "#ef4444"
DANGER_HOVER = "#dc2626"
WARN = "#f59e0b"

# column id -> (heading text, width, min width)
COLUMNS = {
    "pid": ("PID", 90, 70),
    "name": ("Name", 340, 160),
    "cpu": ("CPU %", 110, 80),
    "mem": ("Memory (MB)", 140, 100),
}

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")


def font(size, weight="normal"):
    return ctk.CTkFont(family=FONT, size=size, weight=weight)


class ConfirmDialog(ctk.CTkToplevel):
    """Small modern confirmation popup. Read .result after wait_window()."""

    def __init__(self, parent, title, message, confirm_text="Kill process"):
        super().__init__(parent)
        self.result = False
        self.title(title)
        self.configure(fg_color=BG)
        self.resizable(False, False)

        w, h = 420, 200
        x = parent.winfo_rootx() + (parent.winfo_width() - w) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - h) // 2
        self.geometry(f"{w}x{h}+{x}+{y}")
        self.transient(parent)

        card = ctk.CTkFrame(self, fg_color=CARD, corner_radius=14,
                            border_width=1, border_color=BORDER)
        card.pack(fill="both", expand=True, padx=12, pady=12)

        ctk.CTkLabel(card, text=title, font=font(18, "bold"),
                     text_color=TEXT).pack(anchor="w", padx=22, pady=(18, 4))
        ctk.CTkLabel(card, text=message, font=font(13), text_color=MUTED,
                     justify="left", wraplength=360).pack(anchor="w", padx=22)

        row = ctk.CTkFrame(card, fg_color="transparent")
        row.pack(side="bottom", fill="x", padx=22, pady=18)
        ctk.CTkButton(row, text=confirm_text, width=130, height=36, corner_radius=10,
                      fg_color=DANGER, hover_color=DANGER_HOVER, font=font(13, "bold"),
                      command=self._confirm).pack(side="right")
        ctk.CTkButton(row, text="Cancel", width=100, height=36, corner_radius=10,
                      fg_color=CARD_ALT, hover_color=BORDER, text_color=TEXT,
                      font=font(13), command=self.destroy).pack(side="right", padx=(0, 10))

        self.bind("<Escape>", lambda e: self.destroy())
        self.after(150, self._grab)

    def _grab(self):
        try:
            self.grab_set()
            self.focus()
        except tk.TclError:
            pass

    def _confirm(self):
        self.result = True
        self.destroy()


class TaskManagerApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("Task Manager")
        self.geometry("940x680")
        self.minsize(760, 500)
        self.configure(fg_color=BG)

        self.sort_col = "mem"
        self.sort_desc = True
        self.flash_job = None

        self.procs = []              # latest snapshot from the worker thread
        self.hovering = False        # mouse is over the table -> keep rows in place
        self.collecting = False      # a worker thread is running
        self.closing = False
        self.results = queue.Queue()  # callables sent from worker threads to the UI thread

        self.setup_style()
        self.build_ui()
        self.protocol("WM_DELETE_WINDOW", self.on_close)

        psutil.cpu_percent(interval=None)  # prime the system CPU counter
        self.after(POLL_MS, self.drain_results)
        self.request_refresh()
        self.after(REFRESH_MS, self.refresh)

    # ---------- Styling ----------
    def setup_style(self):
        style = ttk.Style()
        style.theme_use("clam")

        # Workaround so row tag colors work on older Tk versions
        def fixed_map(option):
            return [e for e in style.map("Treeview", query_opt=option)
                    if e[:2] != ("!disabled", "!selected")]

        style.configure("Treeview", background=CARD, fieldbackground=CARD,
                        foreground=TEXT, borderwidth=0, rowheight=36,
                        font=(FONT, 10))
        style.configure("Treeview.Heading", background=CARD_ALT, foreground=MUTED,
                        relief="flat", borderwidth=0, padding=(10, 10),
                        font=(FONT, 10, "bold"))
        style.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
        style.map("Treeview",
                  background=[("selected", ACCENT)] + fixed_map("background"),
                  foreground=[("selected", "#ffffff")] + fixed_map("foreground"))
        style.map("Treeview.Heading",
                  background=[("active", BORDER)],
                  foreground=[("active", TEXT)])

    # ---------- UI ----------
    def build_ui(self):
        pad = 26

        # Header
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=pad, pady=(22, 10))
        ctk.CTkLabel(header, text="Task Manager", font=font(26, "bold"),
                     text_color=TEXT).pack(anchor="w")
        ctk.CTkLabel(header, text="Live view of everything running on your PC",
                     font=font(13), text_color=MUTED).pack(anchor="w")

        # Stat cards
        stats = ctk.CTkFrame(self, fg_color="transparent")
        stats.pack(fill="x", padx=pad, pady=(6, 10))
        for c in range(3):
            stats.grid_columnconfigure(c, weight=1, uniform="stat")

        self.cpu_card = self.make_stat_card(stats, "CPU USAGE", 0, bar=True)
        self.mem_card = self.make_stat_card(stats, "MEMORY", 1, bar=True)
        self.proc_card = self.make_stat_card(stats, "PROCESSES", 2, bar=False)

        # Toolbar
        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.pack(fill="x", padx=pad, pady=(6, 10))

        self.search_entry = ctk.CTkEntry(
            bar, placeholder_text="Search by name or PID...", width=320, height=40,
            corner_radius=10, fg_color=CARD, border_color=BORDER, border_width=1,
            text_color=TEXT, font=font(13))
        self.search_entry.pack(side="left")
        self.search_entry.bind("<KeyRelease>", lambda e: self.render(force_order=True))

        self.pause_switch = ctk.CTkSwitch(
            bar, text="Pause updates", progress_color=ACCENT, font=font(13),
            text_color=MUTED)
        self.pause_switch.pack(side="left", padx=22)

        ctk.CTkButton(bar, text="End task", width=120, height=40, corner_radius=10,
                      fg_color=DANGER, hover_color=DANGER_HOVER, font=font(13, "bold"),
                      command=self.kill_selected).pack(side="right")
        ctk.CTkButton(bar, text="Refresh", width=100, height=40, corner_radius=10,
                      fg_color=CARD, hover_color=BORDER, border_width=1,
                      border_color=BORDER, text_color=TEXT, font=font(13),
                      command=self.request_refresh).pack(side="right", padx=10)

        # Table card
        table_card = ctk.CTkFrame(self, fg_color=CARD, corner_radius=14,
                                  border_width=1, border_color=BORDER)
        table_card.pack(fill="both", expand=True, padx=pad, pady=(0, 8))

        inner = ctk.CTkFrame(table_card, fg_color="transparent")
        inner.pack(fill="both", expand=True, padx=8, pady=8)

        # small default height: the table stretches to fill the window, but the
        # status line below it is never pushed out of view at the default size
        self.tree = ttk.Treeview(inner, columns=list(COLUMNS), show="headings",
                                 selectmode="browse", height=5)
        for col, (text, width, minw) in COLUMNS.items():
            self.tree.heading(col, text=text, anchor="center" if col != "name" else "w",
                              command=lambda c=col: self.sort_by(c))
            self.tree.column(col, width=width, minwidth=minw,
                             anchor="center" if col != "name" else "w",
                             stretch=(col == "name"))

        scroll = ctk.CTkScrollbar(inner, command=self.tree.yview,
                                  fg_color=CARD, button_color=BORDER,
                                  button_hover_color=MUTED)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y", padx=(6, 0))

        # Row colors: zebra stripes, then CPU load colors (later tags win)
        self.tree.tag_configure("odd", background=CARD)
        self.tree.tag_configure("even", background=CARD_ALT)
        self.tree.tag_configure("hot", foreground=WARN)
        self.tree.tag_configure("very_hot", foreground=DANGER)

        self.tree.bind("<Delete>", lambda e: self.kill_selected())
        # While the pointer is over the table, rows stay where they are so a
        # row can't jump away right before you click it.
        self.tree.bind("<Enter>", lambda e: setattr(self, "hovering", True))
        self.tree.bind("<Leave>", lambda e: setattr(self, "hovering", False))

        # Status line
        self.status = ctk.CTkLabel(self, text="", font=font(12), text_color=MUTED,
                                   anchor="w")
        self.status.pack(fill="x", padx=pad, pady=(0, 14))

        self.refresh_headings()

    def make_stat_card(self, parent, title, column, bar):
        card = ctk.CTkFrame(parent, fg_color=CARD, corner_radius=14,
                            border_width=1, border_color=BORDER)
        card.grid(row=0, column=column, sticky="nsew",
                  padx=(0 if column == 0 else 8, 0 if column == 2 else 8))
        card.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(card, text=title, font=font(11, "bold"),
                     text_color=MUTED).grid(row=0, column=0, sticky="w", padx=18, pady=(14, 0))
        value = ctk.CTkLabel(card, text="0", font=font(30, "bold"), text_color=TEXT)
        value.grid(row=1, column=0, sticky="w", padx=18)
        sub = ctk.CTkLabel(card, text=" ", font=font(12), text_color=MUTED)
        sub.grid(row=2, column=0, sticky="w", padx=18)

        progress = None
        if bar:
            progress = ctk.CTkProgressBar(card, height=8, corner_radius=4,
                                          fg_color=BORDER, progress_color=ACCENT)
            progress.set(0)
            progress.grid(row=3, column=0, sticky="ew", padx=18, pady=(8, 16))
        else:
            sub.grid_configure(pady=(0, 16))
        return {"value": value, "sub": sub, "bar": progress}

    def refresh_headings(self):
        arrow = "  ▼" if self.sort_desc else "  ▲"
        for col, (text, _, _) in COLUMNS.items():
            self.tree.heading(col, text=text + (arrow if col == self.sort_col else ""))

    @staticmethod
    def load_color(percent):
        if percent >= 80:
            return DANGER
        if percent >= 50:
            return WARN
        return ACCENT

    # ---------- Background work ----------
    def run_in_thread(self, work, done):
        """Run work() off the UI thread, then done(result) on the UI thread."""
        def target():
            result = work()
            self.results.put(lambda: done(result))
        threading.Thread(target=target, daemon=True).start()

    def drain_results(self):
        if self.closing:
            return
        try:
            while True:
                self.results.get_nowait()()
        except queue.Empty:
            pass
        self.after(POLL_MS, self.drain_results)

    def request_refresh(self):
        if self.collecting:
            return
        self.collecting = True
        self.run_in_thread(collect_processes, self.on_collected)

    def on_collected(self, procs):
        self.collecting = False
        self.procs = procs
        self.render()

    def refresh(self):
        if self.closing:
            return
        if not self.pause_switch.get():
            self.request_refresh()
        self.after(REFRESH_MS, self.refresh)

    # ---------- Rendering ----------
    def render(self, force_order=False):
        procs = self.procs
        total = len(procs)

        selection = self.tree.selection()
        selected = selection[0] if selection else None

        query = self.search_entry.get().strip().lower()
        if query:
            # keep the selected row visible even if it doesn't match the search
            procs = [p for p in procs
                     if query in p["name"].lower() or query in str(p["pid"])
                     or str(p["pid"]) == selected]

        if self.sort_col == "name":
            procs = sorted(procs, key=lambda p: p["name"].lower(), reverse=self.sort_desc)
        else:
            procs = sorted(procs, key=lambda p: p[self.sort_col], reverse=self.sort_desc)

        by_iid = {str(p["pid"]): p for p in procs}
        existing = list(self.tree.get_children())

        for iid in existing:
            if iid not in by_iid:
                self.tree.delete(iid)
        current = [iid for iid in existing if iid in by_iid]
        known = set(current)
        for p in procs:
            iid = str(p["pid"])
            if iid not in known:
                self.tree.insert("", "end", iid=iid, values=())
                current.append(iid)

        frozen = self.hovering and not force_order
        order = current if frozen else [str(p["pid"]) for p in procs]
        if order != current:
            self.tree.set_children("", *order)  # one reorder instead of N moves

        for index, iid in enumerate(order):
            p = by_iid[iid]
            tags = ["even" if index % 2 else "odd"]
            if p["cpu"] >= 50:
                tags.append("very_hot")
            elif p["cpu"] >= 20:
                tags.append("hot")
            self.tree.item(iid, tags=tags,
                           values=(p["pid"], "  " + p["name"],
                                   f"{p['cpu']:.1f}", f"{p['mem']:.1f}"))

        self.update_cards(total, len(procs), bool(query))

    def update_cards(self, total, shown, filtered):
        cpu = psutil.cpu_percent(interval=None)
        vm = psutil.virtual_memory()

        self.cpu_card["value"].configure(text=f"{cpu:.0f}%")
        self.cpu_card["sub"].configure(text=f"{CPU_COUNT} logical cores")
        self.cpu_card["bar"].set(cpu / 100)
        self.cpu_card["bar"].configure(progress_color=self.load_color(cpu))

        used = vm.used / 1024 ** 3
        full = vm.total / 1024 ** 3
        self.mem_card["value"].configure(text=f"{vm.percent:.0f}%")
        self.mem_card["sub"].configure(text=f"{used:.1f} of {full:.1f} GB in use")
        self.mem_card["bar"].set(vm.percent / 100)
        self.mem_card["bar"].configure(progress_color=self.load_color(vm.percent))

        self.proc_card["value"].configure(text=str(total))
        self.proc_card["sub"].configure(
            text=f"{shown} matching your search" if filtered else "running right now")

    # ---------- Actions ----------
    def sort_by(self, col):
        if col == self.sort_col:
            self.sort_desc = not self.sort_desc
        else:
            self.sort_col = col
            self.sort_desc = col != "name"  # numbers high-to-low, names A-Z
        self.refresh_headings()
        self.render(force_order=True)

    def flash(self, text, color=MUTED):
        self.status.configure(text=text, text_color=color)
        if self.flash_job:
            self.after_cancel(self.flash_job)
        self.flash_job = self.after(4000, lambda: self.status.configure(text=""))

    def kill_selected(self):
        selected = self.tree.selection()
        if not selected:
            self.flash("Select a process in the list first.", WARN)
            return

        pid = int(selected[0])
        name = self.tree.set(selected[0], "name").strip()

        reason = protection_reason(pid, name)
        if reason:
            self.flash(reason, WARN)
            return

        dialog = ConfirmDialog(self, "End this task?",
                               f"{name} (PID {pid}) will be terminated. "
                               "Unsaved work in it may be lost.",
                               confirm_text="End task")
        self.wait_window(dialog)
        if not dialog.result:
            return

        self.flash(f"Ending {name} (PID {pid})...")
        self.run_in_thread(lambda: end_process(pid),
                           lambda status: self.on_ended(status, name, pid))

    def on_ended(self, status, name, pid):
        messages = {
            "ok": (f"Terminated {name} (PID {pid}).", ACCENT),
            "gone": ("That process is already gone.", MUTED),
            "denied": ("Access denied. Try running as Administrator.", DANGER),
            "stuck": (f"{name} did not exit even after a force kill.", DANGER),
        }
        self.flash(*messages[status])
        self.request_refresh()

    def on_close(self):
        self.closing = True
        self.destroy()


def main():
    TaskManagerApp().mainloop()


if __name__ == "__main__":
    main()
