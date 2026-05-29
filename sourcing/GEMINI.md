# Sourcing Database Documentation

This directory contains the SQLite database used for tracking community topics and their processing status.

## Language Consistency Rules
To maintain a unified database while ensuring effective communication with community members:
1. **Data Extraction (OpenAI):** All analytical fields (`subject`, `task`) are forcefully translated to **English**, regardless of the original post's language. The original language is detected and temporarily stored during processing.
2. **Proposal Generation (Gemini):** The commercial proposal (`proposal`) is generated in the **Original Language** of the user's post. This ensures the outreach is natural and personalized.


### Table: `topics`

| Column | Type | Description |
| :--- | :--- | :--- |
| **id** | INTEGER | Primary Key, autoincrement. |
| **source** | TEXT | Source of the data: `Zapier` (Gainsight) or `Make` (Discourse). |
| **order_index** | INTEGER | Original order of appearance on the source page. |
| **title** | TEXT | Title of the topic. |
| **link** | TEXT | Absolute URL to the topic (Unique). |
| **author_name** | TEXT | Username of the creator. |
| **author_badge** | TEXT | Badge or role of the author. |
| **downloaded** | BOOLEAN | (Workflow) Indicates if full content has been downloaded. Defaults to NULL. |
| **verified** | BOOLEAN | (Workflow) Manual or automated verification status. Defaults to NULL. |
| **subject** | TEXT | (Workflow) Extracted subject/summary of the user's needs. Defaults to NULL. |
| **class** | TEXT | (Workflow) Type of request: `not a task`, `task`, or `problem`. Defaults to NULL. |
| **no_coding** | BOOLEAN | (Workflow) True if a solution was found without coding. Defaults to NULL. |
| **contractor** | TEXT | (Workflow) Type of developer/solution source: `internal`, `external`, or `no solution`. Defaults to NULL. |
| **no_solution** | BOOLEAN | (Workflow) True if no solution was identified. Defaults to NULL. |
| **task** | TEXT | (Workflow) Detailed technical description of the user's request extracted by LLM. |
| **proposal** | TEXT | (Workflow) Generated commercial proposal based on the analysis. |
