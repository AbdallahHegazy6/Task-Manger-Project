# Task Manager

A task manager written in Python. It lists every running process with live CPU and
memory figures and lets you end a process. Two versions share one core module:

- `task_manager_gui.py` - modern desktop GUI (customtkinter)
- `task_manager.py` - terminal version
- `tm_core.py` - shared logic (collecting processes, protection list, ending a process)

## Features
- Live process list (PID, name, CPU %, memory MB), refreshed every 2 seconds
- CPU, memory and process-count cards
- Sort by any column, search by name or PID
- End task (button or Delete key) with confirmation; terminate first, force kill after 3 s
- Pause updates; rows stay in place while the mouse is over the table
- Critical system processes and the app itself are protected
- Data is collected in a background thread, so the window never freezes

## Run
```
pip install -r requirements.txt
python task_manager_gui.py     # GUI
python task_manager.py         # terminal
```
Python 3.9+ required. On Windows, run as Administrator to end processes of other users.

## Deliverables
- Demo video: `demo/demo.mp4`
- Report: `report/Task Manager Report.docx` (includes team members' names and IDs)

## Team
Course: Operating Systems (OS) - Instructor: Dr. Fatma Sakr - Egyptian Chinese University

| Name | ID |
|---|---|
| Abdelrahman Hisham Ahmed | 192400348 |
| Abdallah Mahmoud Taha | 192400606 |
| Mohand Hosam Mohamed | 192400180 |
| Youssef Ehab Fathy | 192400276 |
| Abdulrahman Hussein Abdelwhab | 192400790 |
| Ahmed Amin | 192400171 |
| Mahmoud Amjed Mahmoud | 192400327 |
