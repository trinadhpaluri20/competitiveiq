"""Stage 1 Connectivity & Hindsight Retain/Recall/Reflect Verification Script.

Safely validates backend/.env without ever printing secret values, then verifies:
1. MySQL 8 connectivity
2. Groq API connectivity
3. Hindsight Cloud connectivity + official Retain, Recall, and Reflect workflow
"""

import asyncio
import sys
import uuid

from ai_engine.groq_client import GroqService
from ai_engine.hindsight_service import HindsightService
from backend.config import ENV_FILE_PATH, get_settings
from backend.database import check_mysql_connectivity


def _scrub_secrets(message: str, secrets: list[str]) -> str:
    """Ensure secret values never appear in terminal output or tracebacks."""
    cleaned = message
    for secret in secrets:
        if secret and len(secret) >= 4:
            cleaned = cleaned.replace(secret, "***REDACTED***")
    return cleaned


async def run_verification() -> int:
    settings = get_settings()
    secret_values = [
        settings.mysql_password.get_secret_value(),
        settings.groq_api_key.get_secret_value(),
        settings.hindsight_api_key.get_secret_value(),
    ]

    print("=== CompetitorIQ Stage 1 Verification ===")
    print(f"Env file: {ENV_FILE_PATH}")

    if not ENV_FILE_PATH.exists():
        print("[FAIL] backend/.env not found. Copy backend/.env.example to backend/.env first.")
        return 1

    missing = settings.missing_required_secrets()
    if missing:
        print(f"[FAIL] Please replace placeholder values in backend/.env for: {', '.join(missing)}")
        return 1

    all_passed = True

    # 1. MySQL Verification
    mysql_ok, mysql_msg = check_mysql_connectivity()
    if mysql_ok:
        print(f"[PASS] MySQL: {mysql_msg}")
    else:
        all_passed = False
        print(f"[FAIL] MySQL: {_scrub_secrets(mysql_msg, secret_values)}")
        print("       Hint: Run database/init.sql in MySQL 8 to create the 'competitoriq' database.")

    # 2. Groq Verification
    groq_service = GroqService()
    try:
        groq_res = await groq_service.check_connectivity()
        if groq_res.get("ok"):
            print(f"[PASS] Groq API: Connected (model={groq_res.get('model')})")
        else:
            all_passed = False
            print(f"[FAIL] Groq API: Unexpected response {groq_res}")
    except Exception as exc:
        all_passed = False
        print(f"[FAIL] Groq API: {_scrub_secrets(str(exc), secret_values)}")

    # 3. Hindsight Cloud Verification (Version + Bank + Retain + Recall + Reflect)
    hindsight = HindsightService()
    smoke_bank_id = f"competitoriq-stage1-smoke-{uuid.uuid4().hex[:8]}"
    bank_created = False

    try:
        version_info = await hindsight.get_version()
        print(f"[PASS] Hindsight Cloud Version: {version_info.api_version} ({hindsight.base_url})")

        bank_profile = await hindsight.ensure_bank(
            bank_id=smoke_bank_id,
            name="CompetitorIQ Stage 1 Connectivity Smoke Test",
            reflect_mission="Synthesize technical verification facts accurately.",
        )
        bank_created = True
        print(f"[PASS] Hindsight Create Bank: bank_id={bank_profile.bank_id}")

        retain_res = await hindsight.retain_memory(
            bank_id=smoke_bank_id,
            content=(
                "Stage 1 connectivity check: CompetitorIQ backend uses MySQL 8 for relational "
                "storage, Groq for structured extraction, and Hindsight Cloud for persistent memory."
            ),
            context="Stage 1 system connectivity smoke test",
            document_id="stage1-smoke-doc-1",
            tags=["stage1", "connectivity-check"],
            retain_async=False,
        )
        print(
            f"[PASS] Hindsight Retain: success={retain_res.success}, "
            f"items_count={retain_res.items_count}, bank_id={retain_res.bank_id}"
        )

        recall_res = await hindsight.recall_memories(
            bank_id=smoke_bank_id,
            query="What database and memory system does CompetitorIQ backend use?",
            tags=["stage1"],
            tags_match="any",
        )
        recall_count = len(recall_res.results) if recall_res.results else 0
        print(f"[PASS] Hindsight Recall: retrieved {recall_count} memory item(s)")
        if recall_count > 0:
            top_item = recall_res.results[0]
            preview = top_item.text[:120] + ("..." if len(top_item.text) > 120 else "")
            print(f"       Top RecallResult [{top_item.type}]: {preview}")

        reflect_res = await hindsight.reflect_on_memories(
            bank_id=smoke_bank_id,
            query="Summarize the storage and AI memory architecture stored in this bank.",
            tags=["stage1"],
            tags_match="any",
            include_facts=True,
        )
        reflect_preview = reflect_res.text[:160].replace("\n", " ")
        fact_count = (
            len(reflect_res.based_on.memories)
            if reflect_res.based_on and reflect_res.based_on.memories
            else 0
        )
        print(f"[PASS] Hindsight Reflect: synthesized response (based_on memories={fact_count})")
        print(f"       Preview: {reflect_preview}...")

    except Exception as exc:
        all_passed = False
        print(f"[FAIL] Hindsight Cloud: {_scrub_secrets(str(exc), secret_values)}")
    finally:
        if bank_created:
            try:
                await hindsight.delete_bank(smoke_bank_id)
                print(f"[INFO] Cleaned up temporary smoke-test bank: {smoke_bank_id}")
            except Exception as cleanup_exc:
                print(
                    f"[WARN] Could not delete temporary smoke-test bank {smoke_bank_id}: "
                    f"{_scrub_secrets(str(cleanup_exc), secret_values)}"
                )

    if all_passed:
        print("\nAll Stage 1 connectivity checks PASSED.")
        return 0

    print("\nOne or more Stage 1 checks FAILED. Review messages above.")
    return 1


if __name__ == "__main__":
    sys.exit(asyncio.run(run_verification()))
