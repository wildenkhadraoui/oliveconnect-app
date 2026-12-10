import sqlite3
from contextlib import contextmanager
from pathlib import Path
from . import config

SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS users (
 id INTEGER PRIMARY KEY, name TEXT NOT NULL, email TEXT NOT NULL UNIQUE,
 password_hash TEXT NOT NULL, salt TEXT NOT NULL, role TEXT NOT NULL,
 active INTEGER NOT NULL DEFAULT 1, failed_attempts INTEGER NOT NULL DEFAULT 0,
 locked_until TEXT, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS sessions (
 token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 csrf_token TEXT NOT NULL, expires_at TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS registration_requests (
 id INTEGER PRIMARY KEY, name TEXT NOT NULL, email TEXT NOT NULL, phone TEXT NOT NULL DEFAULT '',
 orchard_summary TEXT NOT NULL DEFAULT '', role TEXT NOT NULL DEFAULT 'farmer', status TEXT NOT NULL DEFAULT 'pending',
 reviewed_by INTEGER REFERENCES users(id), created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 reviewed_at TEXT, note TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS orchards (
 id INTEGER PRIMARY KEY, owner_id INTEGER NOT NULL REFERENCES users(id), name TEXT NOT NULL,
 latitude REAL NOT NULL, longitude REAL NOT NULL, area_ha REAL NOT NULL CHECK(area_ha > 0),
 variety TEXT NOT NULL, tree_count INTEGER NOT NULL DEFAULT 0 CHECK(tree_count >= 0),
 status TEXT NOT NULL DEFAULT 'available', maturity_score REAL, publicly_visible INTEGER NOT NULL DEFAULT 0,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS plots (
 id INTEGER PRIMARY KEY, orchard_id INTEGER NOT NULL REFERENCES orchards(id) ON DELETE CASCADE,
 code TEXT NOT NULL, area_ha REAL NOT NULL CHECK(area_ha > 0), variety TEXT NOT NULL,
 tree_count INTEGER NOT NULL DEFAULT 0 CHECK(tree_count >= 0), geometry_json TEXT,
 UNIQUE(orchard_id,code)
);
CREATE TABLE IF NOT EXISTS olive_varieties (
 name TEXT PRIMARY KEY, optimal_maturity REAL NOT NULL CHECK(optimal_maturity BETWEEN 0 AND 1),
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS harvest_requests (
 id INTEGER PRIMARY KEY, orchard_id INTEGER NOT NULL REFERENCES orchards(id), owner_id INTEGER NOT NULL REFERENCES users(id),
 harvest_type TEXT NOT NULL CHECK(harvest_type IN ('planned','urgent')),
 desired_date TEXT NOT NULL, estimated_kg REAL NOT NULL CHECK(estimated_kg > 0),
 status TEXT NOT NULL DEFAULT 'pending_review', decision_note TEXT DEFAULT '',
 reviewed_by INTEGER REFERENCES users(id), reviewed_at TEXT, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS harvest_history (
 id INTEGER PRIMARY KEY, harvest_id INTEGER NOT NULL REFERENCES harvest_requests(id) ON DELETE CASCADE,
 actor_id INTEGER REFERENCES users(id) ON DELETE SET NULL, status TEXT NOT NULL, note TEXT DEFAULT '',
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS alerts (
 id INTEGER PRIMARY KEY, orchard_id INTEGER NOT NULL REFERENCES orchards(id), owner_id INTEGER NOT NULL REFERENCES users(id),
 alert_type TEXT NOT NULL, description TEXT NOT NULL, latitude REAL NOT NULL, longitude REAL NOT NULL,
 status TEXT NOT NULL DEFAULT 'new', action TEXT DEFAULT '', created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS alert_history (
 id INTEGER PRIMARY KEY, alert_id INTEGER NOT NULL REFERENCES alerts(id) ON DELETE CASCADE,
 actor_id INTEGER REFERENCES users(id), status TEXT NOT NULL, note TEXT DEFAULT '',
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS tours (
 id INTEGER PRIMARY KEY, scheduled_date TEXT NOT NULL, lead_user_id INTEGER REFERENCES users(id),
 manager_id INTEGER NOT NULL REFERENCES users(id), status TEXT NOT NULL DEFAULT 'planned',
 notes TEXT DEFAULT '', started_at TEXT, completed_at TEXT,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS tour_harvests (
 tour_id INTEGER NOT NULL REFERENCES tours(id) ON DELETE CASCADE,
 harvest_id INTEGER NOT NULL REFERENCES harvest_requests(id), PRIMARY KEY(tour_id,harvest_id), UNIQUE(harvest_id)
);
CREATE TABLE IF NOT EXISTS resources (
 id INTEGER PRIMARY KEY, kind TEXT NOT NULL CHECK(kind IN ('worker','tractor','bin','equipment')),
 code TEXT NOT NULL UNIQUE, name TEXT NOT NULL, specialty TEXT DEFAULT '', plate TEXT DEFAULT '',
 capacity_kg REAL DEFAULT 0 CHECK(capacity_kg >= 0), quantity INTEGER NOT NULL DEFAULT 1 CHECK(quantity >= 0),
 state TEXT NOT NULL DEFAULT 'available', active INTEGER NOT NULL DEFAULT 1, notes TEXT DEFAULT '',
 availability_start TEXT, availability_end TEXT,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS assignments (
 id INTEGER PRIMARY KEY, tour_id INTEGER NOT NULL REFERENCES tours(id) ON DELETE CASCADE,
 resource_id INTEGER NOT NULL REFERENCES resources(id), quantity INTEGER NOT NULL DEFAULT 1 CHECK(quantity > 0),
 UNIQUE(tour_id,resource_id)
);
CREATE TABLE IF NOT EXISTS resource_blocks (
 id INTEGER PRIMARY KEY, resource_id INTEGER NOT NULL REFERENCES resources(id) ON DELETE CASCADE,
 start_date TEXT NOT NULL, end_date TEXT NOT NULL, reason TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS harvest_entries (
 id INTEGER PRIMARY KEY, tour_id INTEGER NOT NULL REFERENCES tours(id), harvest_id INTEGER NOT NULL REFERENCES harvest_requests(id),
 orchard_id INTEGER NOT NULL REFERENCES orchards(id), bin_id INTEGER REFERENCES resources(id),
 quantity_kg REAL NOT NULL CHECK(quantity_kg > 0), recorded_by INTEGER NOT NULL REFERENCES users(id),
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS deliveries (
 id INTEGER PRIMARY KEY, tour_id INTEGER NOT NULL REFERENCES tours(id), bin_id INTEGER NOT NULL REFERENCES resources(id),
 status TEXT NOT NULL DEFAULT 'in_transit', arrived_at TEXT, weight_kg REAL, quality TEXT DEFAULT '',
 received_by INTEGER REFERENCES users(id), notes TEXT DEFAULT '', created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS mill_capacities (
 id INTEGER PRIMARY KEY, mill_name TEXT NOT NULL, capacity_kg REAL NOT NULL CHECK(capacity_kg >= 0),
 period_start TEXT NOT NULL, period_end TEXT NOT NULL, source TEXT NOT NULL DEFAULT 'manual',
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS maturity_measurements (
 id INTEGER PRIMARY KEY, orchard_id INTEGER NOT NULL REFERENCES orchards(id), score REAL NOT NULL CHECK(score BETWEEN 0 AND 1),
 observed_at TEXT NOT NULL, source TEXT NOT NULL DEFAULT 'manual'
);
CREATE TABLE IF NOT EXISTS weather_measurements (
 id INTEGER PRIMARY KEY, orchard_id INTEGER NOT NULL REFERENCES orchards(id), rain_mm REAL NOT NULL,
 temperature_c REAL NOT NULL, observed_at TEXT NOT NULL, source TEXT NOT NULL DEFAULT 'manual'
);
CREATE TABLE IF NOT EXISTS notifications (
 id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 title TEXT NOT NULL, body TEXT NOT NULL, link TEXT DEFAULT '', read_at TEXT,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS xml_exchanges (
 id INTEGER PRIMARY KEY, direction TEXT NOT NULL, kind TEXT NOT NULL, filename TEXT DEFAULT '',
 status TEXT NOT NULL, message TEXT DEFAULT '', actor_id INTEGER REFERENCES users(id),
 payload TEXT, retry_of INTEGER REFERENCES xml_exchanges(id),
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS settings (
 key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_by INTEGER REFERENCES users(id),
 updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS audit_log (
 id INTEGER PRIMARY KEY, actor_id INTEGER REFERENCES users(id), action TEXT NOT NULL,
 entity TEXT NOT NULL, entity_id INTEGER, detail TEXT DEFAULT '', created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS ai_conversations (
 id TEXT PRIMARY KEY, user_id INTEGER REFERENCES users(id), visitor_key TEXT DEFAULT '',
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS ai_messages (
 id INTEGER PRIMARY KEY, conversation_id TEXT NOT NULL REFERENCES ai_conversations(id) ON DELETE CASCADE,
 role TEXT NOT NULL CHECK(role IN ('user','model')), content TEXT NOT NULL,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_orchards_owner ON orchards(owner_id);
CREATE INDEX IF NOT EXISTS idx_harvest_owner_status ON harvest_requests(owner_id,status);
CREATE INDEX IF NOT EXISTS idx_alert_owner_status ON alerts(owner_id,status);
CREATE INDEX IF NOT EXISTS idx_notification_user ON notifications(user_id,read_at);
CREATE INDEX IF NOT EXISTS idx_assignment_resource ON assignments(resource_id);
"""


@contextmanager
def connect():
    Path(config.DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(config.DB_PATH, timeout=15)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    db.execute("PRAGMA journal_mode = WAL")
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def initialize():
    if config.STORAGE_BACKEND == "basex":
        from .basex_db import BaseXDB
        BaseXDB.initialize()
        return
    with connect() as db:
        db.executescript(SCHEMA)
        migrations = {
            "tours": {"started_at": "TEXT", "completed_at": "TEXT"},
            "resources": {"availability_start": "TEXT", "availability_end": "TEXT"},
            "plots": {"geometry_json": "TEXT"},
            "registration_requests": {"role": "TEXT NOT NULL DEFAULT 'farmer'"},
            "xml_exchanges": {"payload": "TEXT", "retry_of": "INTEGER REFERENCES xml_exchanges(id)"},
        }
        for table, columns in migrations.items():
            present = {row["name"] for row in db.execute(f"PRAGMA table_info({table})")}
            for name, declaration in columns.items():
                if name not in present:
                    db.execute(f"ALTER TABLE {table} ADD COLUMN {name} {declaration}")
        defaults = {
            "maturity_threshold": "0.72",
            "max_login_attempts": "5",
            "login_lock_minutes": "10",
            "notification_retention_days": "365",
            "import_frequency_minutes": "60",
            "alert_types": '["maturité optimale","pluie","ravageurs","autre"]',
        }
        db.executemany("INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)", defaults.items())
