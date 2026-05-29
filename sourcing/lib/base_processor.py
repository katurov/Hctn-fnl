import os
import sqlite3
import requests
import time
import logging
from .ai_processor import AIProcessor

logger = logging.getLogger(__name__)

class BaseProcessor:
    def __init__(self, source):
        self.source = source
        self.ai = AIProcessor()
        self.db_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "sourcing.db"))

    def get_unprocessed_topics(self, limit=10):
        """Fetches topics for this source that haven't been downloaded/analyzed."""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute("""
            SELECT id, link FROM topics 
            WHERE source = ? AND (downloaded IS NULL OR downloaded = 0) 
            ORDER BY id ASC 
            LIMIT ?
        """, (self.source, limit))
        topics = cursor.fetchall()
        conn.close()
        return topics

    def download_markdown(self, url):
        """Downloads page content as markdown."""
        try:
            md_url = f"https://markdown.new/{url}"
            logger.info(f"[{self.source}] Downloading: {md_url}")
            response = requests.get(md_url, timeout=30)
            response.raise_for_status()
            return response.text
        except Exception as e:
            logger.error(f"[{self.source}] Download error for {url}: {e}")
            return None

    def update_db(self, topic_id, analysis, proposal):
        """Updates the database with analysis and proposal."""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        try:
            cursor.execute('''
                UPDATE topics SET 
                    downloaded = 1,
                    subject = ?,
                    task = ?,
                    class = ?,
                    no_coding = ?,
                    contractor = ?,
                    proposal = ?,
                    verified = 1
                WHERE id = ?
            ''', (
                analysis.get('subject'),
                analysis.get('task'),
                analysis.get('class'),
                1 if analysis.get('no-coding solution found') else 0,
                analysis.get('coding solution'),
                proposal,
                topic_id
            ))
            conn.commit()
            logger.info(f"[{self.source}] Topic {topic_id} updated.")
        except Exception as e:
            logger.error(f"[{self.source}] DB update error for {topic_id}: {e}")
        finally:
            conn.close()

    def process_topic(self, topic_id, link):
        """Standard processing flow for a single topic."""
        markdown = self.download_markdown(link)
        if not markdown:
            return

        analysis = self.ai.analyze_task(markdown)
        if not analysis:
            return

        proposal = None
        if not analysis.get('no-coding solution found'):
            logger.info(f"[{self.source}] Generating proposal...")
            proposal = self.ai.generate_proposal(analysis)
        
        self.update_db(topic_id, analysis, proposal)

    def run(self, limit=10):
        """Runs the processing loop."""
        topics = self.get_unprocessed_topics(limit)
        if not topics:
            logger.info(f"[{self.source}] No topics to process.")
            return

        for topic_id, link in topics:
            self.process_topic(topic_id, link)
            time.sleep(1)
