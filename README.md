# OliveConnect

OliveConnect is a responsive web application for an olive cooperative. It uses Python's standard HTTP server, SQLite persistence, server-side role checks, and XSD-validated XML exchanges.

## Run locally

1. Install Python 3.11 or newer.
2. From this folder run `python -m venv .venv`, then activate the environment.
3. Install the single dependency with `python -m pip install -r requirements.txt`.
4. Copy `.env.example` to `.env` and place your Gemini API key there.
5. Create the first administrator: `python -m backend.bootstrap`.
6. Start the app with `python -m backend.server`, then open http://127.0.0.1:8080.

The SQLite database is created in `data/oliveconnect.sqlite3`. No default account or password is shipped. Use HTTPS and set `COOKIE_SECURE=1` when deploying behind a TLS terminator. Keep `.env` and the SQLite file out of source control and backups that are shared publicly.

For a local preview as a visitor, leave DEMO_MODE=0 in .env; visitors can use public pages without signing in. Set DEMO_MODE=1 only for a local demo that opens automatically as the demo administrator. The server refuses demo mode on non-localhost hosts. Set DEMO_MODE=0 for account-based sign-in or before deploying.

## Gemini assistant

The backend calls Google's Gemini Developer API at `generativelanguage.googleapis.com`. The default model is `gemini-3.5-flash-lite`; set `GEMINI_MODEL` to another model available to your key if needed. Create a key in [Google AI Studio](https://aistudio.google.com/app/apikey), then set `GEMINI_API_KEY` in the server-side `.env`. The browser never receives the key. If it is missing or the provider returns an error or quota limit, the interface points to written help instead of inventing a response.

Google lists Gemini 3.8 Flash with free-tier input and output tokens, subject to account eligibility, rate limits, and change. Google's free-tier pricing page says submitted content may be used to improve Google products. The assistant therefore sends only role-level and aggregate OliveConnect context; users should avoid entering personal or confidential information in chat. See [Gemini pricing](https://ai.google.dev/gemini-api/docs/pricing) and [Gemini API quickstart](https://ai.google.dev/gemini-api/docs/get-started).

## Architecture

- `backend/server.py`: HTTP server, cookies, CSRF checks, static UI delivery.
- `backend/api.py`: API routes and workflow rules.
- `backend/database.py`: SQLite schema and indexes.
- `backend/security.py`: salted PBKDF2 password hashes, sessions, roles, audit.
- `backend/xml_service.py`: safe XML parsing and XSD validation.
- `frontend/`: responsive UI and client-side navigation.
- `schemas/` and `samples/`: XML schemas and valid sample documents.
- `docs/use-case-traceability.md`: mapping of all 41 modeled use cases to screens and API logic.

See `docs/implementation-notes.md` for setup assumptions and known external-service requirements.

## Tests

Install dependencies first, then run python -m unittest discover -s tests -v. The suite uses a temporary SQLite database and mocks Gemini responses, including quota exhaustion; it does not send test questions to Google.
