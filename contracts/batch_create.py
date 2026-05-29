import sqlite3
import subprocess
import os

DB_PATH = "sourcing/sourcing.db"
PYTHON_BIN = "venv/bin/python"
SCRIPT_PATH = "contracts/create_contract.py"

def run_batch():
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    # Check if columns exist (create_contract.py calls ensure_columns internally, 
    # but we need to query them, so let's make sure they are there)
    # Actually, create_contract.py handles it.
    
    cursor.execute("""
        SELECT id, tl_cost_usd 
        FROM topics 
        WHERE tl_cost_usd IS NOT NULL 
          AND (contract_pda IS NULL OR contract_pda = '')
    """)
    rows = cursor.fetchall()
    conn.close()
    
    if not rows:
        print("No projects pending contract creation.")
        return

    print(f"Found {len(rows)} projects to process.")
    
    for project_id, amount in rows:
        print(f"\n>>> Creating contract for Project ID: {project_id}, Amount: ${amount}")
        cmd = [PYTHON_BIN, SCRIPT_PATH, "--project-id", str(project_id), "--amount-usd", str(amount)]
        try:
            result = subprocess.run(cmd, capture_output=True, text=True)
            if result.returncode == 0:
                print(f"SUCCESS: Project {project_id}")
                # Optional: print summary from stdout if needed
            else:
                print(f"FAILED: Project {project_id}")
                print(result.stderr)
        except Exception as e:
            print(f"ERROR executing command for project {project_id}: {e}")

if __name__ == "__main__":
    run_batch()
