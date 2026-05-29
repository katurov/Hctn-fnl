import sqlite3
import os
import asyncio
import logging
import argparse
from lib.responder import Responder

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

class ProposalSender:
    DB_PATH = os.path.abspath("sourcing/sourcing.db")

    def __init__(self, dry_run=True):
        self.dry_run = dry_run
        self.responder = Responder()

    def get_proposals_to_send(self, topic_id=None):
        conn = sqlite3.connect(self.DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        
        if topic_id:
            cursor.execute("SELECT * FROM topics WHERE id = ?", (topic_id,))
        else:
            # Select topics where price is set, proposal exists, and NOT yet sent
            cursor.execute("""
                SELECT * FROM topics 
                WHERE (price IS NOT NULL OR tl_cost_usd IS NOT NULL) 
                AND proposal IS NOT NULL
                AND (sent IS NULL OR sent = 0)
            """)
        
        rows = cursor.fetchall()
        conn.close()
        return rows

    def mark_as_sent(self, topic_id):
        conn = sqlite3.connect(self.DB_PATH)
        cursor = conn.cursor()
        cursor.execute("UPDATE topics SET sent = 1 WHERE id = ?", (topic_id,))
        conn.commit()
        conn.close()
        logger.info(f"Topic {topic_id} marked as sent in database.")

    def format_message(self, row):
        proposal_base = row['proposal']
        price = row['price'] if row['price'] is not None else row['tl_cost_usd']
        topic_id = row['id']
        details_link = f"http://localhost:3333/{topic_id}"
        
        price_paragraph = f"\n\nWe have the solution, it will cost you just ${price}, check the datails here: {details_link}"
        return f"{proposal_base}{price_paragraph}"

    async def run(self, topic_id=None):
        rows = self.get_proposals_to_send(topic_id)
        if not rows:
            logger.info("No unsent proposals with price found to send.")
            return

        for row in rows:
            topic_id = row['id']
            message = self.format_message(row)
            source = row['source']
            link = row['link']
            
            success = False
            if source == 'Make':
                success, screenshot = await self.responder.reply_make(topic_id, link, message, dry_run=self.dry_run)
            elif source == 'Zapier':
                success, screenshot = await self.responder.pm_zapier(topic_id, link, message, dry_run=self.dry_run)
            elif source == 'Activepieces':
                success, screenshot = await self.responder.reply_activepieces(topic_id, link, message, dry_run=self.dry_run)
            else:
                logger.warning(f"Unknown source '{source}' for ID {topic_id}")
                continue

            if success and not self.dry_run:
                self.mark_as_sent(topic_id)
                logger.info(f"Successfully processed topic {topic_id}")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Send proposals with price info.")
    parser.add_argument("--id", type=int, help="Specific topic ID to process")
    parser.add_argument("--action", action="store_true", help="Perform real action (not dry-run)")
    args = parser.parse_args()

    sender = ProposalSender(dry_run=not args.action)
    asyncio.run(sender.run(topic_id=args.id))
