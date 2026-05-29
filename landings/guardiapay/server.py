import os
import sqlite3
import io
from urllib.parse import urlencode
from fastapi import FastAPI, Request, HTTPException, Response
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
import uvicorn
import qrcode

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
            """SELECT 
                task, proposal, tl_cost_usd, 
                contract_pda, contract_amount_sol 
               FROM topics WHERE id = ?""", 
            (topic_id,)
        )
        row = cursor.fetchone()
        conn.close()
        return row
    except Exception as e:
        print(f"Database error: {e}")
        return None

@app.get("/{topic_id}/qr")
async def get_qr(topic_id: int):
    data = get_topic_data(topic_id)
    if not data:
        raise HTTPException(status_code=404, detail="Topic not found")

    # Real Contract Data from DB
    recipient = data['contract_pda'] or "GP11111111111111111111111111111111111111111"
    amount = str(data['contract_amount_sol']) if data['contract_amount_sol'] else "0.0"
    
    params = {
        "amount": amount,
        "label": "GuardiaPay",
        "message": f"Project-{topic_id}"
    }

    # Build URI
    solana_uri = f"solana:{recipient}?{urlencode(params)}"

    # Generate QR code
    qr = qrcode.QRCode(
        version=1,
        error_correction=qrcode.constants.ERROR_CORRECT_L,
        box_size=10,
        border=4,
    )
    qr.add_data(solana_uri)
    qr.make(fit=True)

    img = qr.make_image(fill_color="black", back_color="white")
    
    # Save to buffer
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    
    return Response(content=buf.getvalue(), media_type="image/png")

@app.get("/{topic_id}", response_class=HTMLResponse)
async def serve_promo(request: Request, topic_id: int):
    data = get_topic_data(topic_id)
    
    if not data:
        raise HTTPException(status_code=404, detail="Topic not found")

    # Prepare context for Jinja2
    context = {
        "request": request,
        "amount_usd": str(data['tl_cost_usd']) if data['tl_cost_usd'] else "0",
        "amount_sol": str(data['contract_amount_sol']) if data['contract_amount_sol'] else "0.0",
        "task_description": data['task'] or "No description provided",
        "solution_description": data['proposal'] or "No solution details yet",
        "escrow_wallet": data['contract_pda'] or "Wallet not generated yet",
    }
    
    return templates.TemplateResponse(
        request=request, name="index.html", context=context
    )

if __name__ == "__main__":
    print("Starting GuardiaPay server on http://localhost:3333")
    print("Try: http://localhost:3333/162")
    print("QR Code: http://localhost:3333/162/qr")
    uvicorn.run(app, host="0.0.0.0", port=3333)
