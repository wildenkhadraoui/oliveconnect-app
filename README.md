# OliveConnect

OliveConnect is a responsive web application for an olive cooperative. It uses Python's standard HTTP server, BaseX XML persistence, server-side role checks, and XSD-validated XML exchanges.

## Run locally

1. Install Python 3.11 or newer, Java 17 or newer, and BaseX.
2. From this folder run `python -m venv .venv`, then activate the environment.
3. Install dependencies with `python -m pip install -r requirements.txt`.
4. Copy `.env.example` to `.env`; set the local BaseX password and Gemini API key.
5. If `data/oliveconnect.sqlite3` contains the existing project data, start the project-local BaseX server and run `python scripts/migrate_sqlite_to_basex.py --source data/oliveconnect.sqlite3 --database oliveconnect` once. The migration preserves the SQLite source.
6. Create the first administrator in BaseX with `python -m backend.bootstrap`.
7. Start BaseX and OliveConnect with `scripts/start_demo.bat` on Windows, then open http://127.0.0.1:8080. Alternatively, start BaseX first and run `python -m backend.server`.

BaseX stores OliveConnect data in the project-local `data/basex-instance` directory and the `oliveconnect` database. `STORAGE_BACKEND=basex` is the default. SQLite remains available for migration and legacy tests; no SQLite database is created by the BaseX server startup. No default account or password is shipped. Use HTTPS and set `COOKIE_SECURE=1` when deploying behind a TLS terminator. Keep `.env`, the BaseX data directory, and any SQLite source file out of shared public backups.

For a local preview as a visitor, leave DEMO_MODE=0 in .env; visitors can use public pages without signing in. Set DEMO_MODE=1 only for a local demo that opens automatically as the demo administrator. The server refuses demo mode on non-localhost hosts. Set DEMO_MODE=0 for account-based sign-in or before deploying.

## Gemini assistant

The backend calls Google's Gemini Developer API at `generativelanguage.googleapis.com`. The default model is `gemini-3.5-flash-lite`; set `GEMINI_MODEL` to another model available to your key if needed. Create a key in [Google AI Studio](https://aistudio.google.com/app/apikey), then set `GEMINI_API_KEY` in the server-side `.env`. The browser never receives the key. If it is missing or the provider returns an error or quota limit, the interface points to written help instead of inventing a response.

Google lists Gemini 3.8 Flash with free-tier input and output tokens, subject to account eligibility, rate limits, and change. Google's free-tier pricing page says submitted content may be used to improve Google products. The assistant therefore sends only role-level and aggregate OliveConnect context; users should avoid entering personal or confidential information in chat. See [Gemini pricing](https://ai.google.dev/gemini-api/docs/pricing) and [Gemini API quickstart](https://ai.google.dev/gemini-api/docs/get-started).

## Architecture

- `backend/server.py`: HTTP server, cookies, CSRF checks, static UI delivery.
- `backend/api.py`: API routes and workflow rules.
- `backend/database.py`: legacy SQLite source schema and BaseX-aware storage initialization.
- `backend/basex_db.py`, `backend/basex_domain.py`, `backend/basex_identity.py`: XSD-checked BaseX access and domain workflows.
- `backend/security.py`: salted PBKDF2 password hashes, sessions, roles, audit.
- `backend/xml_service.py`: safe XML parsing and XSD validation.
- `frontend/`: responsive UI and client-side navigation.
- `schemas/` and `samples/`: XML schemas and valid sample documents.
- `docs/use-case-traceability.md`: mapping of all 41 modeled use cases to screens and API logic.

See `docs/implementation-notes.md` for setup assumptions and known external-service requirements.

## Tests

Install dependencies first, start the project-local BaseX server, then run `python -m unittest discover -s tests -v`. BaseX integration tests use isolated temporary databases, legacy workflow tests use temporary SQLite databases, and Gemini responses are mocked; tests do not send questions to Google.
