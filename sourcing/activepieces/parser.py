import requests
import json
import time
import logging
import os
import sqlite3

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

class ActivepiecesCommunityParser:
    BASE_URL = "https://community.activepieces.com"
    # Discourse category URL with .json suffix
    # Using 'Questions & Help' category as an example (let's find it or use top-level)
    START_URL = "https://community.activepieces.com/c/questions-help/5.json"
    DB_PATH = os.path.abspath("sourcing/sourcing.db")
    
    HEADERS = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Accept": "application/json",
    }

    def __init__(self, max_pages=5, delay=3):
        self.max_pages = max_pages
        self.delay = delay
        self.order_index = 1
        self._init_db()

    def _init_db(self):
        """Initializes the SQLite database with the required schema."""
        os.makedirs(os.path.dirname(self.DB_PATH), exist_ok=True)
        conn = sqlite3.connect(self.DB_PATH)
        cursor = conn.cursor()
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS topics (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source TEXT,
                order_index INTEGER,
                title TEXT,
                link TEXT UNIQUE,
                author_name TEXT,
                author_badge TEXT,
                downloaded BOOLEAN DEFAULT NULL,
                verified BOOLEAN DEFAULT NULL,
                subject TEXT DEFAULT NULL,
                class TEXT DEFAULT NULL,
                no_coding BOOLEAN DEFAULT NULL,
                contractor TEXT DEFAULT NULL,
                no_solution BOOLEAN DEFAULT NULL,
                task TEXT DEFAULT NULL,
                proposal TEXT DEFAULT NULL,
                price INTEGER,
                sent BOOLEAN DEFAULT 0
            )
        ''')
        conn.commit()
        conn.close()
        logger.info(f"Database initialized at {self.DB_PATH}")

    def save_to_db(self, data_list):
        """Saves or updates topic data in the SQLite database."""
        conn = sqlite3.connect(self.DB_PATH)
        cursor = conn.cursor()
        for item in data_list:
            try:
                cursor.execute('''
                    INSERT INTO topics (
                        source, order_index, title, link, author_name, author_badge
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(link) DO UPDATE SET
                        order_index = excluded.order_index,
                        title = excluded.title,
                        author_name = excluded.author_name,
                        author_badge = excluded.author_badge
                ''', (
                    'Activepieces', item['order_index'], item['title'], 
                    item['link'], item['author_name'], item['author_badge']
                ))
            except Exception as e:
                logger.error(f"Error saving to DB: {e}")
        conn.commit()
        conn.close()

    def fetch_json(self, url):
        """Fetches the JSON content with error handling."""
        try:
            logger.info(f"Fetching: {url}")
            response = requests.get(url, headers=self.HEADERS, timeout=15)
            if response.status_code == 429:
                logger.warning("Rate limit hit (429). Waiting longer...")
                time.sleep(self.delay * 2)
                return self.fetch_json(url)
            response.raise_for_status()
            return response.json()
        except Exception as e:
            logger.error(f"Failed to fetch {url}: {e}")
            return None

    def run(self):
        """Main loop to crawl pages via Discourse API."""
        page_count = 0

        while page_count < self.max_pages:
            current_url = f"{self.START_URL}?page={page_count}"
            
            data = self.fetch_json(current_url)
            if not data or 'topic_list' not in data:
                logger.info("No more topics or error fetching data.")
                break

            users_manifest = {u['id']: u for u in data.get('users', [])}
            topics = data['topic_list'].get('topics', [])
            
            if not topics:
                logger.info("No topics found on this page.")
                break

            logger.info(f"Found {len(topics)} topics on page {page_count + 1}")

            page_data = []
            for topic in topics:
                if topic.get('pinned'): continue
                
                posters = topic.get('posters', [])
                author_user_id = None
                for poster in posters:
                    if 'Original Poster' in poster.get('description', ''):
                        author_user_id = poster.get('user_id')
                        break
                
                if author_user_id is None:
                    continue

                user_info = users_manifest.get(author_user_id, {})
                
                title = topic['title']
                link = f"{self.BASE_URL}/t/{topic['slug']}/{topic['id']}"
                author_name = user_info.get('username', 'Unknown')
                author_badge = user_info.get('title', 'User')

                page_data.append({
                    "order_index": self.order_index,
                    "title": title,
                    "link": link,
                    "author_name": author_name,
                    "author_badge": author_badge
                })
                self.order_index += 1
            
            if page_data:
                self.save_to_db(page_data)

            page_count += 1
            if not data['topic_list'].get('more_topics_url'):
                break

            time.sleep(self.delay)

if __name__ == "__main__":
    parser = ActivepiecesCommunityParser(max_pages=1, delay=2)
    parser.run()
