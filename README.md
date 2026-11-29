# Klaxon

**Error tracking that collapses volume into signal: a thousand crashes, one issue, one alert.**

Add the SDK to your app and every crash reports itself. Klaxon groups identical crashes into one issue by their stack trace, ignores retried duplicates, flags regressions, and sends one alert, however many events arrive. It can also use an LLM to explain the likely root cause.

```
SDK ──► Ingest (202, queued) ──► Worker: fingerprint + group ──► Alert (with cooldown)
```

**Stack:** FastAPI · SQLModel (Postgres or SQLite) · React + Vite + Tailwind · vanilla JS SDK

## Quick start

```bash
# Backend: http://localhost:8000
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env              # all keys are optional locally
python -m uvicorn backend.main:app --reload

# Frontend: http://localhost:5173
cd frontend && npm install && npm run dev
```

Sign up in the dashboard, create a project, and paste the snippet from the **Setup** page into your app.

## Configuration

Everything is optional for local development. See `.env.example`.

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | Postgres connection string (SQLite is used if unset) |
| `GEMINI_API_KEY` / `GROQ_API_KEY` / `MISTRAL_API_KEY` | Enables AI root-cause explanations |
| `STRIPE_*` | Enables billing |

## License

MIT
