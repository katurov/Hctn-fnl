#!/bin/bash

# Exit immediately if a command exits with a non-zero status
set -e

echo "==========================================="
echo "   Starting Community Sourcing Workflow"
echo "==========================================="

# Check and activate virtual environment
if [ -f "venv/bin/activate" ]; then
    source venv/bin/activate
    echo "[+] Virtual environment activated."
else
    echo "[-] Error: Virtual environment 'venv' not found."
    exit 1
fi

echo ""
echo "--- Phase 1: Parsing (Fetching new topics) ---"

echo "-> Running Make Parser..."
python sourcing/make/parser.py

echo "-> Running Zapier Parser..."
python sourcing/zapier/parser.py

echo "-> Running Activepieces Parser..."
python sourcing/activepieces/parser.py

echo ""
echo "--- Phase 2: Processing (AI Analysis & Proposals) ---"
echo "-> Running AI Processor (OpenAI + Gemini)..."
python sourcing/process_topics.py

echo ""
echo "--- Phase 3: Responding (Filling Proposal Forms) ---"
echo "-> Running Proposal Sender (Browser Automation)..."
# We run with --action to generate screenshots and mark as sent
python sourcing/send_proposals.py --action

echo ""
echo "==========================================="
echo "   Workflow Complete! Check sourcing.db and sourcing/screenshots"
echo "==========================================="
