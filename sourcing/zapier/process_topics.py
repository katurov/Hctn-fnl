import sys
import os
import logging

# Add the parent directory to sys.path to allow importing from lib
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from lib import BaseProcessor
from dotenv import load_dotenv

load_dotenv()

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')

class ZapierProcessor(BaseProcessor):
    def __init__(self):
        super().__init__(source="Zapier")

if __name__ == "__main__":
    processor = ZapierProcessor()
    processor.run(limit=5)
