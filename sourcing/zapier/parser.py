import requests
from bs4 import BeautifulSoup
import time
import logging
import os
import re
import sqlite3

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

class ZapierCommunityParser:
    BASE_URL = "https://community.zapier.com"
    START_URL = "https://community.zapier.com/how-do-i-3"
    DB_PATH = os.path.abspath("sourcing/sourcing.db")
    
    HEADERS = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7",
        "Accept-Language": "en-US,en;q=0.9",
    }

    def __init__(self, max_pages=5, delay=2):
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
                no_solution BOOLEAN DEFAULT NULL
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
                    'Zapier', item['order_index'], item['title'], 
                    item['link'], item['author_name'], item['author_badge']
                ))
            except Exception as e:
                logger.error(f"Error saving to DB: {e}")
        conn.commit()
        conn.close()

    def fetch_page(self, url):
        """Fetches the page content with error handling."""
        try:
            logger.info(f"Fetching: {url}")
            response = requests.get(url, headers=self.HEADERS, timeout=15)
            response.raise_for_status()
            return response.text
        except requests.exceptions.RequestException as e:
            logger.error(f"Failed to fetch {url}: {e}")
            return None

    def parse_topic_item(self, container):
        """Extracts fields from a single topic container."""
        try:
            # Title and Link
            title_link_el = container.select_one('.qa-topic-title')
            if not title_link_el:
                return None
            
            title_text_el = title_link_el.select_one('.thread-list-block__title-link')
            title = title_text_el.text.strip() if title_text_el else title_link_el.text.strip()
            
            link = title_link_el.get('href', '')
            if link and not link.startswith('http'):
                link = self.BASE_URL + link

            # Author Name
            author_el = container.select_one('.qa-username')
            author_name = author_el.text.strip() if author_el else "Unknown"

            # Author Badge/Role
            badge_el = container.select_one('.user-title')
            author_badge = badge_el.text.strip() if badge_el else "None"
            # Clean internal newlines and multiple spaces
            author_badge = re.sub(r'\s+', ' ', author_badge)

            return {
                "order_index": self.order_index,
                "title": title,
                "link": link,
                "author_name": author_name,
                "author_badge": author_badge
            }
        except Exception as e:
            logger.warning(f"Error parsing topic item: {e}")
            return None

    def run(self):
        """Main loop to crawl pages."""
        current_url = self.START_URL
        page_count = 0

        while current_url and page_count < self.max_pages:
            html = self.fetch_page(current_url)
            if not html:
                break

            soup = BeautifulSoup(html, 'html.parser')
            
            # Find all topic containers
            topics = soup.select('.qa-topic-block')
            if not topics:
                topics = soup.select('.topic-list-item')

            logger.info(f"Found {len(topics)} topics on page {page_count + 1}")

            page_data = []
            for topic in topics:
                data = self.parse_topic_item(topic)
                if data:
                    page_data.append(data)
                    self.order_index += 1
            
            if page_data:
                self.save_to_db(page_data)

            # Handle Pagination
            next_page_el = soup.select_one('link[rel="next"]')
            if next_page_el:
                current_url = next_page_el.get('href')
                if current_url and not current_url.startswith('http'):
                    current_url = self.BASE_URL + current_url
            else:
                next_btn = soup.select_one('.pagination__item--next a')
                if next_btn:
                    current_url = self.BASE_URL + next_btn.get('href')
                else:
                    current_url = None

            page_count += 1
            if current_url and page_count < self.max_pages:
                logger.info(f"Throttling: waiting {self.delay} seconds...")
                time.sleep(self.delay)

if __name__ == "__main__":
    parser = ZapierCommunityParser(max_pages=2, delay=1)
    parser.run()

if __name__ == "__main__":
    # Example usage: parse first 2 pages for demonstration
    parser = ZapierCommunityParser(max_pages=2, delay=1)
    parser.run()
