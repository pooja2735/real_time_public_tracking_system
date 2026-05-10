Project: Smart City Real-Time Bus Tracker (mini-project snapshot)

Summary
- Implemented a local demo real-time bus tracker with simulated GPS movement, ETA calculations, timeline per-stop progress, search-by-stop, map controls (fit all, center on a bus), KPIs, and a history persistence feature.
- Added a small history UI that fetches `/api/history/<bus_id>/` and draws the recent path on the map.

Files changed / added (high level)
- `templates/index.html`  — many client-side enhancements: WebSocket client, polling fallback, smooth marker animation, timeline UI, search results, temp stop marker, history UI and helpers.
- `tracker/models.py`     — new `BusPosition` model for stored positions.
- `tracker/migrations/0002_busposition.py` — migration for `BusPosition`.
- `tracker/views.py`     — persisted positions in poll-based updates; added `bus_history` API view (`GET /api/history/<bus_id>/`).
- `tracker/consumers.py` — persisted positions when simulator advances in websocket consumer.
- `tracker/urls.py`      — added `history/<int:bus_id>/` route.

Important notes before running
- Dependencies: make sure your virtualenv has required packages. If you modified `requirements.txt`, install them:

```cmd
python -m pip install -r requirements.txt
```

- Migrations: I included `tracker/migrations/0002_busposition.py`. Apply migrations before running the server:

```cmd
python manage.py migrate
```

- Database growth: positions are persisted at every simulated update. For long-running tests consider pruning older rows or sampling less frequently.
 - Database growth: positions are now sampled and persisted at most once every 5 seconds by default to limit DB size. You can change the interval by editing the `HISTORY_SAVE_INTERVAL` constant in `tracker/consumers.py` and `tracker/views.py`.

Run / Resume (Windows `cmd.exe`)
1. Activate your virtualenv (if used) and install deps.
2. Apply migrations:

```cmd
python manage.py migrate
```

3. Start the dev server:

```cmd
python manage.py runserver
```

4. Open `http://127.0.0.1:8000/` in your browser. Open the Dashboard to start the simulator, then the History page to view saved positions.

Pause / Stop
- Stop server with Ctrl+C in the `runserver` terminal.
- Deactivate virtualenv:

```cmd
deactivate
```

- Optional: backup DB

```cmd
copy db.sqlite3 db.sqlite3.bak
```

Git (recommended)
- I recommend committing these changes to a branch before pausing:

```cmd
git checkout -b feature/history-persistence
git add .
git commit -m "WIP: add history persistence, history UI, temp-stop UI improvements"
git push -u origin feature/history-persistence
```

Extras / future improvements
- Reduce write frequency for `BusPosition` (sample every N seconds) to avoid large DB size.
- Add a `ContactMessage` model / API to handle the contact form and store or email submissions.
- Add pruning management command to delete history older than X days.
- Enhance history UI with playback controls and time range filters.

If you'd like, I can create a git commit for you (I added the README file here). Otherwise you can commit locally using the commands above.
