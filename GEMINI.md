# Zapier & Make Community Sourcing Project

This project contains tools for parsing and automating interactions with the Zapier and Make communities.

## Core Workflow: `run_sourcing.sh`
This is the main entry point that executes the entire pipeline:
1.  **Parsing**: Fetches new topics from Make (JSON API) and Zapier (Scraping).
2.  **Processing**: Analyzes tasks via OpenAI (English) and generates proposals via Gemini (User's language).
3.  **Responding**: Prepares browser-based replies/PMs with price information and saves screenshots.

```bash
./run_sourcing.sh
```

## Directory Structure: `sourcing/`

### 1. Shared Library (`sourcing/lib/`)
- **`ai_processor.py`**: Handles all LLM logic (GPT-4o for analysis, Gemini for proposals).
- **`base_processor.py`**: Orchestrates the downloading and database update workflow.
- **`responder.py`**: Playwright-based automation for filling forms on Make and Zapier.
- **`prompts/`**: External text files for AI instructions (System/User analysis and Proposals).

### 2. Main Scripts
- **`process_topics.py`**: Entry point for AI processing of downloaded topics.
- **`send_proposals.py`**: Manages the sending of proposals with price logic.
- **`sourcing.db`**: SQLite database for tracking topics, analysis, proposals, and delivery status.
- **`screenshots/`**: Directory where automated reply screenshots are saved (named by topic ID).

### 3. Source-Specific Modules (`make/` & `zapier/`)
- **`parser.py`**: Scripts to fetch new topics from respective platforms.
- **`chrome_profile/`**: Dedicated persistent browser profiles for session management.
- **`launch_browser.py`**: Helper scripts to launch visible Chrome for manual login.

## Usage Examples

### Process only specific topics with price
To send a proposal for a specific topic (once you've set a price in the DB):
```bash
python sourcing/send_proposals.py --id 162 --action
```

### Dry-run (Print to console, no browser action)
```bash
python sourcing/send_proposals.py --id 162
```

### Technical Details
- **Data Extraction**: Forcefully translated to English for consistent internal DB storage.
- **Proposals**: Generated in the original language detected in the post for better engagement.
- **Automation**: Uses Playwright with persistent profiles. Manual login via `launch_browser.py` is required if sessions expire.
- **Anti-Duplication**: Uses a `sent` flag in the `topics` table to ensure each proposal is only prepared once.

---
*Updated on 2026-05-29*
