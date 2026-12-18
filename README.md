# HomeOS — Phases 1–5

A local smart-home simulator with virtual devices and sensors.

## Start on Windows

Extract this ZIP into a new folder and open PowerShell in SmartHomeMerged, where requirements.txt is located.

    & "C:\Users\pappu\AppData\Local\Python\bin\python.exe" -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -r requirements.txt
    .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload

If Python is installed elsewhere, use its full path or replace the first command with python -m venv .venv if python is available.

Open http://127.0.0.1:8000. On first visit, create the administrator with a password of at least 12 characters. There are no default credentials. Keep PowerShell open. Stop with Ctrl+C.

## Existing installation

Stop the old server first. Back up its smart_home.db, then copy that database into the extracted project folder before starting Phase 4 if you want to retain your latest devices, tariff, events and routines. The included database is the original supplied snapshot. Startup adds security tables automatically. Keep a separate backup.

## Features

- Phase 1 — device control, simulated sensors, built-in automation and activity history.
- Phase 2 — filters, estimated energy analytics, tariff, CSV export and recommendations.
- Phase 3 — daily schedules, IF/THEN routines, temperature preset and multiple conditions.
- Phase 4 — administrator setup, login and logout, admin/user roles, user creation, security audit and API validation.
- Phase 5 — colorful dashboard, light/dark themes, multicolor charts, and customizable home scenes.

Admins manage users, routines, sensors, settings and reset. Users can view the dashboard and control devices. Both roles can view energy and activity data. Security audit records mutation attempts and response status without storing passwords.

## Security notes

Passwords use salted scrypt hashes. Sessions use random tokens stored as hashes, expire after eight hours and use HttpOnly, SameSite=Strict cookies. Mutating requests require the X-HomeOS-Request: 1 header and reject cross-origin browser requests. Login attempts are rate limited per client in the running process. Host names default to localhost, 127.0.0.1 and ::1.

Keep this demo on localhost. For an HTTPS deployment, configure HOMEOS_SECURE_COOKIE=1 and HOMEOS_ALLOWED_HOSTS with comma-separated hostnames. Use a properly configured HTTPS reverse proxy and a single worker. This project has no production deployment hardening.

If an administrator forgets the password, stop the server and run:

    .\.venv\Scripts\python.exe -m app.reset_admin

This requires local access to the database and revokes that administrator's sessions.

## Automation and data

Schedules use server local time and run during the matching minute. Missed schedules are not replayed. Sensor routines trigger when the combined condition becomes true, including on startup or enable. Create a separate OFF routine when needed. Built-in rules run on sensor or switch updates. Avoid competing routines for the same device. Reset disables saved routines and turns devices off.

Device states, events, tariff, routines and accounts persist in SQLite. Sensor readings and built-in switches reset on restart. Energy and bill figures are estimates. Charts require internet access for Chart.js.

## Tests

    .\.venv\Scripts\python.exe -m unittest discover -s tests -v

Tests use temporary databases and do not modify the included database.

## Scenes and themes

Use Home scenes to apply Evening glow, Focus time or Lights out. Administrators can create, edit and delete scenes. Users can apply saved scenes. Each device can be left unchanged, switched on or switched off. Scenes persist in SQLite. The theme button saves your light/dark preference in the browser.

