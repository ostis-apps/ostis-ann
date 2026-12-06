import logging
import sys
from pathlib import Path
from typing import Any

RAG_AGENTS_DIR = Path(__file__).resolve().parent.parent / "rag_agents"
if str(RAG_AGENTS_DIR) not in sys.path:
    sys.path.insert(0, str(RAG_AGENTS_DIR))

from agent2.src.catalog_adapter import CatalogAdapter
from agent2.src.kb_storage import UnifiedKBStorage
from agent2.src.schemas import ModelCandidate
from database.db_utils import get_all_embedding_models, get_all_llm_models

logger = logging.getLogger(__name__)


def _map_unified_llm_row(row: dict[str, Any]) -> dict[str, Any]:
    raw_id = str(row.get("id") or row.get("name") or "llm-model").strip().replace(" ", "-")
    raw_link = str(row.get("link") or "").strip()
    source_url = raw_link if raw_link.startswith(("http://", "https://")) else None
    return {
        "id": raw_id,
        "name": str(row.get("name") or raw_id).strip(),
        "developer": str(row.get("family") or "Unknown").strip(),
        "size": str(row.get("parameterCount") or "—").strip(),
        "context": str(row.get("contextWindow") or "8192").strip(),
        "license": str(row.get("license") or "Проприетарная").strip(),
        "elo": str(row.get("rating") or "").strip(),
        "specialization": str(row.get("description") or "").strip(),
        "hardware": str(row.get("hardwareRequirements") or "").strip(),
        "languages": str(row.get("multilingual") or "").strip(),
        "sourceUrl": source_url,
    }


def _map_unified_embedding_row(row: dict[str, Any]) -> dict[str, Any]:
    mapped = dict(row)
    raw_link = str(mapped.get("link") or "").strip()
    if not raw_link.startswith(("http://", "https://")):
        safe_id = str(mapped.get("id") or mapped.get("name") or "emb-model").strip().replace(" ", "-")
        mapped["link"] = f"https://huggingface.co/{safe_id}"
    return mapped


def sync_unified_db_to_agent2(db_path: str | None = None) -> dict[str, Any]:
    storage = UnifiedKBStorage(db_path) if db_path else UnifiedKBStorage()
    adapter = CatalogAdapter()
    normalized: list[ModelCandidate] = []
    llm_count = 0
    emb_count = 0

    try:
        llm_rows = get_all_llm_models()
    except Exception as exc:
        logger.warning("Не удалось прочитать llm_knowledge_base из unified_rag_app.db: %s", exc)
        llm_rows = []

    for row in llm_rows:
        try:
            candidate = adapter.normalize_llm(_map_unified_llm_row(row))
            normalized.append(candidate)
            llm_count += 1
        except Exception as exc:
            logger.debug("Пропущена LLM при синхронизации (%s): %s", row.get("name"), exc)

    try:
        emb_rows = get_all_embedding_models()
    except Exception as exc:
        logger.warning("Не удалось прочитать embedding_knowledge_base из unified_rag_app.db: %s", exc)
        emb_rows = []

    for row in emb_rows:
        try:
            candidate = adapter.normalize_embedding(_map_unified_embedding_row(row))
            normalized.append(candidate)
            emb_count += 1
        except Exception as exc:
            logger.debug("Пропущена Embedding-модель при синхронизации (%s): %s", row.get("name"), exc)

    upserted = storage.upsert_models(normalized) if normalized else 0
    counts_by_role = storage.count_by_role()
    logger.info(
        "Синхронизация каталога завершена: LLM=%d, Embedding=%d, обновлено=%d, всего в БЗ=%s",
        llm_count,
        emb_count,
        upserted,
        counts_by_role,
    )
    return {
        "llm_imported": llm_count,
        "embedding_imported": emb_count,
        "upserted": upserted,
        "kb_counts_by_role": counts_by_role,
    }