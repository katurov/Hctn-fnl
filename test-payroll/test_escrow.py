import os
import json
import pytest
import asyncio
from pathlib import Path
from solana.rpc.async_api import AsyncClient
from solana.rpc.commitment import Confirmed
from solders.keypair import Keypair
from solders.pubkey import Pubkey
from solders.system_program import ID as SYS_PROGRAM_ID
from anchorpy import Program, Provider, Wallet, Context, Idl

PROGRAM_ID = Pubkey.from_string("Ad7D2EsEqpQAbrzhXDqNoUybiurBHa8chYHnokpBY5Do")

@pytest.fixture(scope="module")
def event_loop():
    loop = asyncio.get_event_loop()
    yield loop
    loop.close()

import pytest_asyncio

@pytest_asyncio.fixture(scope="module")
async def provider():
    client = AsyncClient("http://127.0.0.1:8899", commitment=Confirmed)
    wallet = Wallet.local()
    provider = Provider(client, wallet)
    yield provider
    await client.close()

@pytest_asyncio.fixture(scope="module")
async def program(provider):
    idl_path = Path(__file__).parent.parent / "payroll" / "target" / "idl" / "payroll.json"
    with open(idl_path, "r") as f:
        idl_dict = json.load(f)
        
    def fix_accounts(accounts):
        for acc in accounts:
            acc["isMut"] = acc.pop("writable", False)
            acc["isSigner"] = acc.pop("signer", False)
            acc.pop("pda", None)
            acc.pop("address", None)

    for ix in idl_dict.get("instructions", []):
        fix_accounts(ix.get("accounts", []))
        
    def fix_types(obj):
        if isinstance(obj, dict):
            # Fix Anchor v1 "defined" {"name": "..."} to just "..."
            if "defined" in obj and isinstance(obj["defined"], dict) and "name" in obj["defined"]:
                obj["defined"] = obj["defined"]["name"]

            for k, v in list(obj.items()):
                if v == "pubkey":
                    obj[k] = "publicKey"
                else:
                    fix_types(v)
        elif isinstance(obj, list):
            for i in range(len(obj)):
                if obj[i] == "pubkey":
                    obj[i] = "publicKey"
                else:
                    fix_types(obj[i])

    fix_types(idl_dict)
    
    types_map = {t["name"]: t["type"] for t in idl_dict.get("types", [])}
    for acc in idl_dict.get("accounts", []):
        if "type" not in acc and acc["name"] in types_map:
            acc["type"] = types_map[acc["name"]]
            
    if "version" not in idl_dict and "metadata" in idl_dict and "version" in idl_dict["metadata"]:
        idl_dict["version"] = idl_dict["metadata"]["version"]
    idl_dict["name"] = idl_dict.get("name", idl_dict.get("metadata", {}).get("name", "payroll"))

    idl = Idl.from_json(json.dumps(idl_dict))
    program = Program(idl, PROGRAM_ID, provider)
    return program

async def airdrop(client: AsyncClient, pubkey: Pubkey, amount: int = 10_000_000_000):
    resp = await client.request_airdrop(pubkey, amount)
    await client.confirm_transaction(resp.value, Confirmed)

@pytest_asyncio.fixture
async def setup_actors(provider):
    performer = Keypair()
    client_keypair = Keypair()
    vault_authority = Keypair()
    fee_receiver = Keypair()

    for kp in [performer, client_keypair, vault_authority]:
        await airdrop(provider.connection, kp.pubkey())
    
    return {
        "performer": performer,
        "client": client_keypair,
        "vault_authority": vault_authority,
        "fee_receiver": fee_receiver.pubkey(),
    }

async def get_pda(task_id: int):
    contract_pda, bump = Pubkey.find_program_address(
        [b"contract", task_id.to_bytes(8, "little")],
        PROGRAM_ID
    )
    vault_pda, vault_bump = Pubkey.find_program_address(
        [b"vault", bytes(contract_pda)],
        PROGRAM_ID
    )
    return contract_pda, vault_pda

@pytest.mark.asyncio
async def test_happy_path(program, setup_actors):
    actors = setup_actors
    import random
    task_id = random.randint(1000, 999999)
    amount = 1_000_000_000 # 1 SOL

    contract_pda, vault_pda = await get_pda(task_id)

    # 1. init_contract
    await program.rpc["init_contract"](
        task_id,
        "https://example.com/task/1",
        amount,
        actors["vault_authority"].pubkey(),
        actors["fee_receiver"],
        ctx=Context(
            accounts={
                "contract_state": contract_pda,
                "performer": actors["performer"].pubkey(),
                "system_program": SYS_PROGRAM_ID,
            },
            signers=[actors["performer"]]
        )
    )

    state = await program.account["ContractState"].fetch(contract_pda)
    assert hasattr(state.status, "Created")

    # 2. fund_contract
    await program.rpc["fund_contract"](
        ctx=Context(
            accounts={
                "contract_state": contract_pda,
                "vault": vault_pda,
                "client": actors["client"].pubkey(),
                "system_program": SYS_PROGRAM_ID,
            },
            signers=[actors["client"]]
        )
    )
    state = await program.account["ContractState"].fetch(contract_pda)
    assert hasattr(state.status, "Funded")

    # 3. start_work
    await program.rpc["start_work"](
        ctx=Context(
            accounts={
                "contract_state": contract_pda,
                "vault": vault_pda,
                "vault_authority": actors["vault_authority"].pubkey(),
                "performer": actors["performer"].pubkey(),
                "system_program": SYS_PROGRAM_ID,
            },
            signers=[actors["vault_authority"]]
        )
    )
    state = await program.account["ContractState"].fetch(contract_pda)
    assert hasattr(state.status, "Active")

    # 4. submit_work
    await program.rpc["submit_work"](
        ctx=Context(
            accounts={
                "contract_state": contract_pda,
                "performer": actors["performer"].pubkey(),
            },
            signers=[actors["performer"]]
        )
    )
    state = await program.account["ContractState"].fetch(contract_pda)
    assert hasattr(state.status, "PendingApproval")

    # 5. approve_contract
    await program.rpc["approve_contract"](
        ctx=Context(
            accounts={
                "contract_state": contract_pda,
                "vault": vault_pda,
                "client": actors["client"].pubkey(),
                "performer": actors["performer"].pubkey(),
                "fee_receiver": actors["fee_receiver"],
                "system_program": SYS_PROGRAM_ID,
                },
            signers=[actors["client"]]
        )
    )
    
    # Contract should be closed
    account_info = await program.provider.connection.get_account_info(contract_pda)
    assert account_info.value is None

@pytest.mark.asyncio
async def test_premature_timeout(program, setup_actors):
    actors = setup_actors
    import random
    task_id = random.randint(1000000, 1999999)
    amount = 1_000_000_000

    contract_pda, vault_pda = await get_pda(task_id)

    await program.rpc["init_contract"](task_id, "url", amount, actors["vault_authority"].pubkey(), actors["fee_receiver"], ctx=Context(accounts={"contract_state": contract_pda, "performer": actors["performer"].pubkey(), "system_program": SYS_PROGRAM_ID}, signers=[actors["performer"]]))
    await program.rpc["fund_contract"](ctx=Context(accounts={"contract_state": contract_pda, "vault": vault_pda, "client": actors["client"].pubkey(), "system_program": SYS_PROGRAM_ID}, signers=[actors["client"]]))
    await program.rpc["start_work"](ctx=Context(accounts={"contract_state": contract_pda, "vault": vault_pda, "vault_authority": actors["vault_authority"].pubkey(), "performer": actors["performer"].pubkey(), "system_program": SYS_PROGRAM_ID}, signers=[actors["vault_authority"]]))
    await program.rpc["submit_work"](ctx=Context(accounts={"contract_state": contract_pda, "performer": actors["performer"].pubkey()}, signers=[actors["performer"]]))

    with pytest.raises(Exception) as exc:
        await program.rpc["claim_timeout"](
            ctx=Context(
                accounts={
                    "contract_state": contract_pda,
                    "vault": vault_pda,
                    "performer": actors["performer"].pubkey(),
                    "fee_receiver": actors["fee_receiver"],
                    "system_program": SYS_PROGRAM_ID,
                    },
                signers=[actors["performer"]]
            )
        )
    assert "TimeoutNotReached" in str(exc.value) or "1773" in str(exc.value) or "6003" in str(exc.value)

@pytest.mark.asyncio
async def test_unauthorized_dispute(program, setup_actors):
    actors = setup_actors
    import random
    task_id = random.randint(2000000, 2999999)
    amount = 1_000_000_000

    contract_pda, vault_pda = await get_pda(task_id)
    stranger = Keypair()
    await airdrop(program.provider.connection, stranger.pubkey())

    await program.rpc["init_contract"](task_id, "url", amount, actors["vault_authority"].pubkey(), actors["fee_receiver"], ctx=Context(accounts={"contract_state": contract_pda, "performer": actors["performer"].pubkey(), "system_program": SYS_PROGRAM_ID}, signers=[actors["performer"]]))
    await program.rpc["fund_contract"](ctx=Context(accounts={"contract_state": contract_pda, "vault": vault_pda, "client": actors["client"].pubkey(), "system_program": SYS_PROGRAM_ID}, signers=[actors["client"]]))
    await program.rpc["start_work"](ctx=Context(accounts={"contract_state": contract_pda, "vault": vault_pda, "vault_authority": actors["vault_authority"].pubkey(), "performer": actors["performer"].pubkey(), "system_program": SYS_PROGRAM_ID}, signers=[actors["vault_authority"]]))
    await program.rpc["submit_work"](ctx=Context(accounts={"contract_state": contract_pda, "performer": actors["performer"].pubkey()}, signers=[actors["performer"]]))

    # Dispute from wrong client
    with pytest.raises(Exception) as exc:
        await program.rpc["open_dispute"](
            ctx=Context(
                accounts={
                    "contract_state": contract_pda,
                    "client": stranger.pubkey(),
                },
                signers=[stranger]
            )
        )
    assert "Unauthorized" in str(exc.value) or "1772" in str(exc.value) or "6002" in str(exc.value)

@pytest.mark.asyncio
async def test_open_and_resolve_dispute(program, setup_actors):
    actors = setup_actors
    import random
    task_id = random.randint(3000000, 3999999)
    amount = 1_000_000_000

    contract_pda, vault_pda = await get_pda(task_id)

    await program.rpc["init_contract"](task_id, "url", amount, actors["vault_authority"].pubkey(), actors["fee_receiver"], ctx=Context(accounts={"contract_state": contract_pda, "performer": actors["performer"].pubkey(), "system_program": SYS_PROGRAM_ID}, signers=[actors["performer"]]))
    await program.rpc["fund_contract"](ctx=Context(accounts={"contract_state": contract_pda, "vault": vault_pda, "client": actors["client"].pubkey(), "system_program": SYS_PROGRAM_ID}, signers=[actors["client"]]))
    await program.rpc["start_work"](ctx=Context(accounts={"contract_state": contract_pda, "vault": vault_pda, "vault_authority": actors["vault_authority"].pubkey(), "performer": actors["performer"].pubkey(), "system_program": SYS_PROGRAM_ID}, signers=[actors["vault_authority"]]))
    await program.rpc["submit_work"](ctx=Context(accounts={"contract_state": contract_pda, "performer": actors["performer"].pubkey()}, signers=[actors["performer"]]))

    await program.rpc["open_dispute"](
        ctx=Context(
            accounts={
                "contract_state": contract_pda,
                "client": actors["client"].pubkey(),
            },
            signers=[actors["client"]]
        )
    )

    state = await program.account["ContractState"].fetch(contract_pda)
    assert hasattr(state.status, "Disputed")

    client_amount = 500_000_000
    performer_amount = 200_000_000
    await program.rpc["resolve_dispute"](
        client_amount,
        performer_amount,
        ctx=Context(
            accounts={
                "contract_state": contract_pda,
                "vault": vault_pda,
                "vault_authority": actors["vault_authority"].pubkey(),
                "client": actors["client"].pubkey(),
                "performer": actors["performer"].pubkey(),
                "system_program": SYS_PROGRAM_ID,
            },
            signers=[actors["vault_authority"]]
        )
    )

    account_info = await program.provider.connection.get_account_info(contract_pda)
    assert account_info.value is None

@pytest.mark.asyncio
async def test_cancel_contract(program, setup_actors):
    actors = setup_actors
    import random
    task_id = random.randint(4000000, 4999999)
    amount = 1_000_000_000

    contract_pda, vault_pda = await get_pda(task_id)

    await program.rpc["init_contract"](task_id, "url", amount, actors["vault_authority"].pubkey(), actors["fee_receiver"], ctx=Context(accounts={"contract_state": contract_pda, "performer": actors["performer"].pubkey(), "system_program": SYS_PROGRAM_ID}, signers=[actors["performer"]]))
    await program.rpc["fund_contract"](ctx=Context(accounts={"contract_state": contract_pda, "vault": vault_pda, "client": actors["client"].pubkey(), "system_program": SYS_PROGRAM_ID}, signers=[actors["client"]]))

    await program.rpc["cancel_contract"](
        ctx=Context(
            accounts={
                "contract_state": contract_pda,
                "vault": vault_pda,
                "vault_authority": actors["vault_authority"].pubkey(),
                "client": actors["client"].pubkey(),
                "system_program": SYS_PROGRAM_ID,
            },
            signers=[actors["vault_authority"]]
        )
    )

    account_info = await program.provider.connection.get_account_info(contract_pda)
    assert account_info.value is None
