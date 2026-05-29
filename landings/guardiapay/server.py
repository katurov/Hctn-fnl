import os
import sqlite3
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
import uvicorn

app = FastAPI()

# Database path
DB_PATH = os.path.join(os.path.dirname(__file__), "../../sourcing/sourcing.db")
TEMPLATE_DIR = os.path.dirname(__file__)

# Setup templates
templates = Jinja2Templates(directory=TEMPLATE_DIR)

# Mount static files (style.css)
app.mount("/static", StaticFiles(directory=TEMPLATE_DIR), name="static")

def get_topic_data(topic_id: int):
    try:
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        cursor.execute(
            "SELECT task, proposal, tl_cost_usd FROM topics WHERE id = ?", 
            (topic_id,)
        )
        row = cursor.fetchone()
        conn.close()
        return row
    except Exception as e:
        print(f"Database error: {e}")
        return None

@app.get("/{topic_id}", response_class=HTMLResponse)
async def serve_promo(request: Request, topic_id: int):
    data = get_topic_data(topic_id)
    
    if not data:
        raise HTTPException(status_code=404, detail="Topic not found")

    # Prepare context for Jinja2
    context = {
        "request": request,
        "amount_usd": str(data['tl_cost_usd']) if data['tl_cost_usd'] else "0",
        "amount_sol": "0.35", # Default or calculated if needed
        "task_description": data['task'] or "No description provided",
        "solution_description": data['proposal'] or "No solution details yet",
        "escrow_wallet": "GP11111111111111111111111111111111111111111", # Placeholder
    }
    
    return templates.TemplateResponse(
        request=request, name="index.html", context=context
    )

if __name__ == "__main__":
    print("Starting GuardiaPay server on http://localhost:3333")
    print("Try: http://localhost:3333/162")
    uvicorn.run(app, host="0.0.0.0", port=3333)
