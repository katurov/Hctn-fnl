import os
import sys
import json
import sqlite3
import logging
import time

from dotenv import load_dotenv
import google.generativeai as genai

load_dotenv(dotenv_path=os.path.join(os.path.dirname(__file__), '..', '.env'))

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

DB_PATH = os.path.abspath(os.path.join(os.path.dirname(__file__), 'sourcing.db'))
PROMPTS_PATH = os.path.join(os.path.dirname(__file__), 'lib', 'prompts')


def get_connection():
    return sqlite3.connect(DB_PATH)


def ensure_columns():
    """Add team lead columns to topics table if they don't exist yet."""
    conn = get_connection()
    cursor = conn.cursor()
    for col, col_type in [
        ('tl_description', 'TEXT'),
        ('tl_hours',       'INTEGER'),
        ('tl_cost_usd',    'INTEGER'),
    ]:
        try:
            cursor.execute(f'ALTER TABLE topics ADD COLUMN {col} {col_type} DEFAULT NULL')
            logger.info(f"Added column: {col}")
        except sqlite3.OperationalError:
            pass  # Column already exists
    conn.commit()
    conn.close()


def get_pending_tasks(limit=20):
    """Fetch tasks with class in ('task', 'problem'), no_coding=0, contractor='no solution' that haven't been processed yet."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT id, subject, task, proposal
        FROM topics
        WHERE class IN ('task', 'problem')
          AND no_coding = 0
          AND contractor = 'no solution'
          AND tl_description IS NULL
        ORDER BY id ASC
        LIMIT ?
    """, (limit,))
    rows = cursor.fetchall()
    conn.close()
    return rows


def save_tl_post(topic_id, description, hours, cost):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        UPDATE topics
        SET tl_description = ?, tl_hours = ?, tl_cost_usd = ?
        WHERE id = ?
    """, (description, hours, cost, topic_id))
    conn.commit()
    conn.close()


def load_prompt_template():
    path = os.path.join(PROMPTS_PATH, 'team_lead.txt')
    with open(path, 'r', encoding='utf-8') as f:
        return f.read()


def build_input_text(subject, task, proposal):
    parts = []
    if subject:
        parts.append(f"Title: {subject}")
    if task:
        parts.append(f"Problem description:\n{task}")
    if proposal:
        parts.append(f"Proposed solution:\n{proposal}")
    return "\n\n".join(parts)


def call_gemini(model, prompt_template, subject, task, proposal):
    input_text = build_input_text(subject, task, proposal)
    prompt = prompt_template.replace('{text}', input_text)

    try:
        response = model.generate_content(prompt)
        raw = response.text.strip()

        # Strip markdown code fences if the model adds them despite instructions
        if raw.startswith('```'):
            raw = raw.split('\n', 1)[1] if '\n' in raw else raw[3:]
        if raw.endswith('```'):
            raw = raw.rsplit('```', 1)[0].strip()

        return json.loads(raw)
    except json.JSONDecodeError as e:
        logger.error(f"JSON parse error: {e}\nRaw: {response.text[:500]}")
        return None
    except Exception as e:
        logger.error(f"Gemini error: {e}")
        return None


def main():
    gemini_key = os.getenv('GEMINI_KEY')
    if not gemini_key:
        logger.error("GEMINI_KEY not set in .env")
        sys.exit(1)

    genai.configure(api_key=gemini_key)
    model = genai.GenerativeModel('gemini-3.1-pro-preview')

    prompt_template = load_prompt_template()
    ensure_columns()

    tasks = get_pending_tasks(limit=100)
    if not tasks:
        logger.info("No pending tasks found (class=task, no_coding=0, contractor=no solution).")
        return

    logger.info(f"Found {len(tasks)} task(s) to process.")

    for topic_id, subject, task, proposal in tasks:
        logger.info(f"[{topic_id}] Processing: {subject!r}")

        result = call_gemini(model, prompt_template, subject, task, proposal)
        if not result:
            logger.warning(f"[{topic_id}] Skipped — generation failed.")
            continue

        description = result.get('description', '')
        hours = result.get('estimated_hours')
        cost = result.get('estimated_cost_usd')

        save_tl_post(topic_id, description, hours, cost)
        logger.info(f"[{topic_id}] Saved — {hours}h / ${cost}")

        time.sleep(1)

    logger.info("All done.")


if __name__ == '__main__':
    main()
