# Smart City Bus Tracker — Demo Simulation

This is a minimal Django project that integrates your provided frontend and a simple polling-based simulation backend.

Quick setup (Windows `cmd.exe`):

1. Create and activate a virtual environment (optional but recommended):

```bat
python -m venv .venv
.venv\Scripts\activate
```

2. Install dependencies:

```bat
pip install -r requirements.txt
```

3. Apply migrations and run the server:

```bat
python manage.py migrate
python manage.py runserver
```

4. Open `http://127.0.0.1:8000/` in your browser. Click "Open Live Bus Map" and login with any non-empty credentials.

Notes:
- The backend simulates bus movement when `/api/buses/` is polled. On the first poll it creates two demo buses.
- This demo uses polling (every 2s) from the frontend. For real-time updates, you can add WebSockets via Django Channels later.
