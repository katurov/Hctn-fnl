"""
Generate the shared fee-receiver wallet and save it to fee_receiver.keys.

Run ONCE before using create_contract.py:
    python contracts/generate_fee_receiver.py

The file fee_receiver.keys must NOT be committed to version control.
It contains the private key of the system's fee-collection wallet.
"""
import json
import logging
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from solders.keypair import Keypair

from common import FEE_RECEIVER_PATH, setup_logging

log = logging.getLogger(__name__)


def generate_fee_receiver(force: bool = False) -> dict:
    """
    Generate a new fee-receiver keypair and save it to fee_receiver.keys.

    If the file already exists, aborts unless force=True.
    Returns a dict with pubkey and file path.
    """
    setup_logging()

    log.info("=" * 64)
    log.info("GENERATE FEE RECEIVER WALLET")
    log.info("=" * 64)

    if FEE_RECEIVER_PATH.exists() and not force:
        existing = json.loads(FEE_RECEIVER_PATH.read_text())
        log.warning("[SKIP] fee_receiver.keys already exists.")
        log.warning("       pubkey : %s", existing["pubkey"])
        log.warning("       path   : %s", FEE_RECEIVER_PATH)
        log.warning("       Use --force to overwrite (THIS WILL LOSE THE OLD KEY).")
        return {"pubkey": existing["pubkey"], "path": str(FEE_RECEIVER_PATH), "created": False}

    if FEE_RECEIVER_PATH.exists() and force:
        log.warning("[WARN] Overwriting existing fee_receiver.keys (--force)!")

    kp = Keypair()
    pubkey = str(kp.pubkey())

    data = {
        "pubkey":        pubkey,
        "keypair_bytes": list(bytes(kp)),
        "note": (
            "Shared system fee-collection wallet. "
            "Keep this file SECRET and do NOT commit it to version control."
        ),
    }

    FEE_RECEIVER_PATH.write_text(json.dumps(data, indent=2))
    log.info("[OK] Keypair generated and saved.")
    log.info("     pubkey : %s", pubkey)
    log.info("     path   : %s", FEE_RECEIVER_PATH)
    log.info("")
    log.info("[!] IMPORTANT: Add fee_receiver.keys to .gitignore")
    log.info("               This file contains a PRIVATE KEY.")
    log.info("=" * 64)

    _ensure_gitignore()

    return {"pubkey": pubkey, "path": str(FEE_RECEIVER_PATH), "created": True}


def _ensure_gitignore() -> None:
    """Add fee_receiver.keys to .gitignore inside contracts/ if not already there."""
    gitignore = FEE_RECEIVER_PATH.parent / ".gitignore"
    entry = "fee_receiver.keys\n"
    if gitignore.exists():
        content = gitignore.read_text()
        if "fee_receiver.keys" in content:
            return
        gitignore.write_text(content.rstrip("\n") + "\n" + entry)
    else:
        gitignore.write_text(entry)
    log.info("[GIT] fee_receiver.keys added to contracts/.gitignore")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="Generate the shared fee-receiver keypair for the payroll system."
    )
    parser.add_argument(
        "--force", action="store_true",
        help="Overwrite existing fee_receiver.keys (WARNING: old private key will be lost!)",
    )
    args = parser.parse_args()
    generate_fee_receiver(force=args.force)
