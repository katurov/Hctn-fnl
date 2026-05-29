import os
import sys
import logging

# Add current directory to sys.path to allow importing from lib
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from lib import BaseProcessor
from dotenv import load_dotenv

load_dotenv()

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

def main():
    # Process both sources using the common logic
    for source in ["Make", "Zapier"]:
        logger.info(f"Starting processing for source: {source}")
        processor = BaseProcessor(source=source)
        processor.run(limit=10)

if __name__ == "__main__":
    main()
