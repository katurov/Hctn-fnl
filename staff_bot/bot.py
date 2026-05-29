"""
staff_bot/bot.py

On startup:
  - If DB does not exist → create it
  - If DB exists        → print list of known subscribers
  - Reset project #162 staff_notified_at → NULL (for testing)
  - Start background thread that checks for paid+unnotified projects

On /start message:
  - Save chat_id + first_name to DB
  - Reply "Oh, hi!"

Background loop (every 30 s):
  - Find topics where sent=1, contract_funded_at IS NOT NULL, staff_notified_at IS NULL
  - Broadcast to all subscribers
  - Stamp staff_notified_at

Run:
    venv/bin/python staff_bot/bot.py
"""

import logging
import os
import sqlite3
import sys
import threading
import time
from pathlib import Path

import requests
from dotenv import load_dotenv

# ── Paths ──────────────────────────────────────────────────────────────────────
ROOT    = Path(__file__).resolve().parent.parent
BOT_DIR = Path(__file__).resolve().parent
DB_PATH = BOT_DIR / "staff_bot.db"

load_dotenv(ROOT / ".env")

TOKEN          = os.getenv("TELEGRAM_BOT", "")
API            = f"https://api.telegram.org/bot{TOKEN}"
TIMEOUT        = 30   # long-poll timeout in seconds
CHECK_INTERVAL = 30   # seconds between paid-project scans
SOURCING_DB    = ROOT / "sourcing" / "sourcing.db"

# ── Logging ────────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger(__name__)


# ── Database ───────────────────────────────────────────────────────────────────

def init_db() -> None:
    db_existed = DB_PATH.exists()
    conn = sqlite3.connect(str(DB_PATH))
    conn.execute("""
        CREATE TABLE IF NOT EXISTS subscribers (
            chat_id    INTEGER PRIMARY KEY,
            first_name TEXT,
            username   TEXT,
            added_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.commit()

    if not db_existed:
        log.info("[DB] Database created: %s", DB_PATH)
    else:
        cur = conn.execute("SELECT chat_id, first_name, username, added_at FROM subscribers ORDER BY added_at")
        rows = cur.fetchall()
        if rows:
            log.info("[DB] Known subscribers (%d):", len(rows))
            for chat_id, first_name, username, added_at in rows:
                log.info("     chat_id=%-12d  name=%-20s  @%s  (since %s)",
                         chat_id, first_name or "—", username or "—", added_at[:16])
        else:
            log.info("[DB] Database exists but no subscribers yet")

    conn.close()


def save_subscriber(chat_id: int, first_name: str | None, username: str | None) -> bool:
    """Insert subscriber. Returns True if new, False if already known."""
    conn = sqlite3.connect(str(DB_PATH))
    cur = conn.execute("SELECT 1 FROM subscribers WHERE chat_id = ?", (chat_id,))
    exists = cur.fetchone() is not None
    if not exists:
        conn.execute(
            "INSERT INTO subscribers (chat_id, first_name, username) VALUES (?, ?, ?)",
            (chat_id, first_name, username),
        )
        conn.commit()
    conn.close()
    return not exists


# ── Sourcing DB helpers ────────────────────────────────────────────────────────

def ensure_staff_notified_column() -> None:
    """Add staff_notified_at to topics table if missing."""
    conn = sqlite3.connect(str(SOURCING_DB))
    try:
        conn.execute(
            "ALTER TABLE topics ADD COLUMN staff_notified_at TEXT DEFAULT NULL"
        )
        conn.commit()
        log.info("[SOURCING] Column 'staff_notified_at' added to topics")
    except sqlite3.OperationalError:
        pass  # already exists
    finally:
        conn.close()


def reset_project_for_test(project_id: int) -> None:
    """Clear staff_notified_at for a project so it triggers a notification on next check."""
    conn = sqlite3.connect(str(SOURCING_DB))
    conn.execute(
        "UPDATE topics SET staff_notified_at = NULL WHERE id = ?", (project_id,)
    )
    conn.commit()
    conn.close()
    log.info("[TEST] Project #%d: staff_notified_at reset to NULL", project_id)


def get_pending_projects() -> list[dict]:
    """
    Return projects that need staff notification:
      sent = 1
      AND contract_funded_at IS NOT NULL
      AND staff_notified_at IS NULL
    """
    conn = sqlite3.connect(str(SOURCING_DB))
    conn.row_factory = sqlite3.Row
    cur = conn.execute("""
        SELECT id, subject, tl_description, tl_cost_usd, contract_amount_usd, contract_funded_at
        FROM   topics
        WHERE  sent = 1
          AND  contract_funded_at IS NOT NULL
          AND  staff_notified_at IS NULL
        ORDER  BY id ASC
    """)
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    return rows


def mark_notified(project_id: int) -> None:
    conn = sqlite3.connect(str(SOURCING_DB))
    conn.execute(
        "UPDATE topics SET staff_notified_at = CURRENT_TIMESTAMP WHERE id = ?",
        (project_id,),
    )
    conn.commit()
    conn.close()


def get_all_subscribers() -> list[int]:
    conn = sqlite3.connect(str(DB_PATH))
    cur = conn.execute("SELECT chat_id FROM subscribers")
    ids = [r[0] for r in cur.fetchall()]
    conn.close()
    return ids


def build_message(p: dict) -> str:
    cost = p.get("tl_cost_usd") or p.get("contract_amount_usd")
    cost_str = f"${cost:.0f} USD" if cost else "not specified"
    description = (p.get("tl_description") or p.get("subject") or "—").strip()
    if len(description) > 900:
        description = description[:900] + "…"
    paid_at = (p.get("contract_funded_at") or "")[:19].replace("T", " ")
    return (
        f"New paid project #{p['id']}\n\n"
        f"{description}\n\n"
        f"Budget: {cost_str}\n"
        f"Paid at: {paid_at} UTC"
    )


# ── Background notification loop ───────────────────────────────────────────────

def notification_loop() -> None:
    log.info("[LOOP] Started (interval=%ds)", CHECK_INTERVAL)
    while True:
        time.sleep(CHECK_INTERVAL)
        try:
            projects = get_pending_projects()
            if not projects:
                log.debug("[LOOP] No pending projects")
                continue

            subscribers = get_all_subscribers()
            log.info("[LOOP] %d project(s) to notify → %d subscriber(s)",
                     len(projects), len(subscribers))

            if not subscribers:
                log.warning("[LOOP] No subscribers yet — skipping send")
                continue

            for p in projects:
                text = build_message(p)
                ok = fail = 0
                for chat_id in subscribers:
                    try:
                        requests.post(
                            f"{API}/sendMessage",
                            json={"chat_id": chat_id, "text": text},
                            timeout=10,
                        ).raise_for_status()
                        ok += 1
                    except Exception as e:
                        log.warning("[LOOP] Failed to send to %d: %s", chat_id, e)
                        fail += 1

                mark_notified(p["id"])
                log.info("[LOOP] Project #%d notified: %d sent, %d failed",
                         p["id"], ok, fail)

        except Exception as e:
            log.error("[LOOP] Error: %s", e, exc_info=True)


# ── Telegram helpers ───────────────────────────────────────────────────────────

def send(chat_id: int, text: str) -> None:
    requests.post(
        f"{API}/sendMessage",
        json={"chat_id": chat_id, "text": text},
        timeout=10,
    )


def get_updates(offset: int) -> list[dict]:
    try:
        r = requests.get(
            f"{API}/getUpdates",
            params={"offset": offset, "timeout": TIMEOUT},
            timeout=TIMEOUT + 5,
        )
        data = r.json()
        return data.get("result", []) if data.get("ok") else []
    except requests.exceptions.ReadTimeout:
        return []
    except Exception as e:
        log.error("[TG] getUpdates error: %s", e)
        time.sleep(3)
        return []


# ── Update handler ─────────────────────────────────────────────────────────────

def handle(update: dict) -> None:
    msg = update.get("message")
    if not msg:
        return

    chat_id    = msg["chat"]["id"]
    text       = (msg.get("text") or "").strip()
    user       = msg.get("from", {})
    first_name = user.get("first_name")
    username   = user.get("username")

    if text != "/start":
        return

    is_new = save_subscriber(chat_id, first_name, username)
    send(chat_id, "Oh, hi!")

    if is_new:
        log.info("[BOT] New subscriber: chat_id=%d  name=%s  @%s",
                 chat_id, first_name or "—", username or "—")
    else:
        log.info("[BOT] Existing subscriber said /start: chat_id=%d", chat_id)


# ── Main ───────────────────────────────────────────────────────────────────────

def main() -> None:
    if not TOKEN:
        log.error("TELEGRAM_BOT not set in .env")
        sys.exit(1)

    log.info("=" * 50)
    log.info("Staff Bot starting")
    log.info("=" * 50)

    # Subscribers DB
    init_db()

    # Sourcing DB: ensure column exists
    ensure_staff_notified_column()

    # Reset project #162 for testing (clears staff_notified_at → will fire on next check)
    reset_project_for_test(162)

    # Background notification thread
    t = threading.Thread(target=notification_loop, daemon=True, name="notif-loop")
    t.start()

    offset = 0
    log.info("[BOT] Waiting for messages …")

    while True:
        updates = get_updates(offset)
        for upd in updates:
            handle(upd)
            offset = upd["update_id"] + 1


if __name__ == "__main__":
    main()
