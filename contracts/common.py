"""
contracts/common.py
Shared utilities: DB helpers, Solana/anchorpy setup, PDA derivation, IDL patching.
"""
import json
import logging
import os
import sqlite3
from pathlib import Path

from anchorpy import Idl, Program, Provider, Wallet
from solana.rpc.async_api import AsyncClient
from solana.rpc.commitment import Confirmed
from solders.keypair import Keypair
from solders.pubkey import Pubkey

# ── Constants ─────────────────────────────────────────────────────────────────
PROGRAM_ID       = Pubkey.from_string("Ad7D2EsEqpQAbrzhXDqNoUybiurBHa8chYHnokpBY5Do")
RPC_URL          = "http://127.0.0.1:8899"
SOL_USD_RATE     = 81.62          # 1 SOL = $81.62 USD (fixed rate)
LAMPORTS_PER_SOL = 1_000_000_000

_ROOT            = Path(__file__).resolve().parent.parent
_CONTRACTS_DIR   = Path(__file__).resolve().parent
DB_PATH          = _ROOT / "sourcing" / "sourcing.db"
IDL_PATH         = _ROOT / "payroll" / "target" / "idl" / "payroll.json"
FEE_RECEIVER_PATH = _CONTRACTS_DIR / "fee_receiver.keys"

CONTRACT_STATUSES = [
    "Created", "Funded", "Active",
    "PendingApproval", "Disputed", "Completed", "Cancelled",
]

# ── Logging ───────────────────────────────────────────────────────────────────
def setup_logging():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s  %(levelname)-8s  %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )


# ── Database ──────────────────────────────────────────────────────────────────
def get_conn() -> sqlite3.Connection:
    return sqlite3.connect(str(DB_PATH))


# Columns added once to the topics table.
CONTRACT_COLUMNS = [
    ("contract_task_id",                "INTEGER"),  # on-chain u64 seed
    ("contract_pda",                    "TEXT"),     # contract state PDA
    ("contract_vault_pda",              "TEXT"),     # vault PDA
    ("contract_performer_wallet",       "TEXT"),     # JSON bytes of performer Keypair
    ("contract_vault_authority_wallet", "TEXT"),     # JSON bytes of vault_authority Keypair
    ("contract_fee_receiver",           "TEXT"),     # fee receiver pubkey str
    ("contract_amount_usd",             "REAL"),     # amount in USD
    ("contract_amount_sol",             "REAL"),     # amount in SOL
    ("contract_amount_lamports",        "INTEGER"),  # amount in lamports
    ("contract_created_at",             "TEXT"),     # ISO-8601 UTC
    ("contract_status",                 "TEXT"),     # local status mirror
    ("contract_client_wallet",          "TEXT"),     # JSON bytes of client Keypair
    ("contract_funded_at",              "TEXT"),     # ISO-8601 UTC
]


def ensure_columns() -> None:
    """Add contract columns to topics table if they don't exist yet."""
    log = logging.getLogger(__name__)
    conn = get_conn()
    cursor = conn.cursor()
    added = []
    for col, col_type in CONTRACT_COLUMNS:
        try:
            cursor.execute(
                f"ALTER TABLE topics ADD COLUMN {col} {col_type} DEFAULT NULL"
            )
            added.append(col)
        except sqlite3.OperationalError:
            pass  # column already exists
    conn.commit()
    conn.close()
    if added:
        log.info("[DB] New columns added: %s", ", ".join(added))
    else:
        log.info("[DB] All contract columns already present")


def load_topic(project_id: int) -> dict:
    """Return a dict with all columns for the given topic ID."""
    conn = get_conn()
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM topics WHERE id = ?", (project_id,))
    row = cursor.fetchone()
    conn.close()
    if not row:
        raise ValueError(f"Project ID {project_id} not found in topics table")
    return dict(row)


def update_topic(project_id: int, **kwargs) -> None:
    """Update arbitrary columns for the given topic ID."""
    if not kwargs:
        return
    sets   = ", ".join(f"{k} = ?" for k in kwargs)
    values = list(kwargs.values()) + [project_id]
    conn = get_conn()
    conn.execute(f"UPDATE topics SET {sets} WHERE id = ?", values)
    conn.commit()
    conn.close()


# ── Amount helpers ────────────────────────────────────────────────────────────
def usd_to_lamports(usd: float) -> int:
    return int((usd / SOL_USD_RATE) * LAMPORTS_PER_SOL)


def lamports_to_sol(lamports: int) -> float:
    return lamports / LAMPORTS_PER_SOL


def sol_to_usd(sol: float) -> float:
    return sol * SOL_USD_RATE


# ── Keypair serialization ─────────────────────────────────────────────────────
def keypair_to_json(kp: Keypair) -> str:
    """Serialize a Keypair to a JSON string (64-byte array)."""
    return json.dumps(list(bytes(kp)))


def keypair_from_json(s: str) -> Keypair:
    """Restore a Keypair from the JSON string produced by keypair_to_json."""
    return Keypair.from_bytes(bytes(json.loads(s)))


# ── PDA derivation ────────────────────────────────────────────────────────────
def get_pda_sync(task_id: int):
    contract_pda, _ = Pubkey.find_program_address(
        [b"contract", task_id.to_bytes(8, "little")], PROGRAM_ID
    )
    vault_pda, _ = Pubkey.find_program_address(
        [b"vault", bytes(contract_pda)], PROGRAM_ID
    )
    return contract_pda, vault_pda


# ── Solana helpers ────────────────────────────────────────────────────────────
async def airdrop(client: AsyncClient, pubkey: Pubkey, amount_lamports: int) -> None:
    log = logging.getLogger(__name__)
    log.info("[RPC] Airdrop %.4f SOL → %s …",
             amount_lamports / LAMPORTS_PER_SOL, pubkey)
    resp = await client.request_airdrop(pubkey, amount_lamports)
    await client.confirm_transaction(resp.value, Confirmed)
    log.info("[RPC] Airdrop confirmed")


def _patch_idl(idl_dict: dict) -> dict:
    """
    Patch Anchor v1 IDL format to be compatible with anchorpy's parser:
      - rename writable/signer → isMut/isSigner
      - strip pda/address fields from accounts
      - replace nested defined.name with plain string
      - replace 'pubkey' with 'publicKey'
      - inject missing type/version/name fields
    """
    def fix_accounts(accounts):
        for acc in accounts:
            acc["isMut"]    = acc.pop("writable", False)
            acc["isSigner"] = acc.pop("signer", False)
            acc.pop("pda", None)
            acc.pop("address", None)

    for ix in idl_dict.get("instructions", []):
        fix_accounts(ix.get("accounts", []))

    def fix_types(obj):
        if isinstance(obj, dict):
            if (
                "defined" in obj
                and isinstance(obj["defined"], dict)
                and "name" in obj["defined"]
            ):
                obj["defined"] = obj["defined"]["name"]
            for k, v in list(obj.items()):
                if v == "pubkey":
                    obj[k] = "publicKey"
                else:
                    fix_types(v)
        elif isinstance(obj, list):
            for i, item in enumerate(obj):
                if item == "pubkey":
                    obj[i] = "publicKey"
                else:
                    fix_types(item)

    fix_types(idl_dict)

    types_map = {t["name"]: t["type"] for t in idl_dict.get("types", [])}
    for acc in idl_dict.get("accounts", []):
        if "type" not in acc and acc["name"] in types_map:
            acc["type"] = types_map[acc["name"]]

    meta = idl_dict.get("metadata", {})
    if "version" not in idl_dict:
        idl_dict["version"] = meta.get("version", "0.0.0")
    idl_dict["name"] = idl_dict.get("name") or meta.get("name", "payroll")
    return idl_dict


async def get_program(provider: Provider) -> Program:
    """Load and return the patched Anchor program."""
    with open(IDL_PATH, "r") as f:
        idl_dict = json.load(f)
    idl_dict = _patch_idl(idl_dict)
    idl = Idl.from_json(json.dumps(idl_dict))
    return Program(idl, PROGRAM_ID, provider)


async def make_client_and_provider(
    wallet_kp: Keypair | None = None,
) -> tuple[AsyncClient, Provider]:
    """Open an RPC client and build an anchorpy Provider."""
    client = AsyncClient(RPC_URL, commitment=Confirmed)
    if wallet_kp is None:
        wallet_kp = Keypair()
    provider = Provider(client, Wallet(wallet_kp))
    return client, provider


# ── Contract-state helpers ────────────────────────────────────────────────────
def parse_status(status_obj) -> str:
    """Convert anchorpy's enum-style status object to a plain string."""
    for name in CONTRACT_STATUSES:
        if hasattr(status_obj, name):
            return name
    return repr(status_obj)


# ── Fee receiver wallet ────────────────────────────────────────────────────────
def load_fee_receiver() -> Keypair:
    """
    Load the shared fee-receiver keypair from fee_receiver.keys.
    Raises FileNotFoundError if the file doesn't exist yet.
    Run generate_fee_receiver.py once to create it.
    """
    if not FEE_RECEIVER_PATH.exists():
        raise FileNotFoundError(
            f"fee_receiver.keys not found at {FEE_RECEIVER_PATH}\n"
            "Run:  python contracts/generate_fee_receiver.py"
        )
    data = json.loads(FEE_RECEIVER_PATH.read_text())
    return Keypair.from_bytes(bytes(data["keypair_bytes"]))
