from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from pathlib import Path
from typing import Any

import websockets
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/ostis", tags=["OSTIS HTTP Gateway"])

STORE_DIR = Path("/app/data/ostis_http_cases")
SCS_DIR = STORE_DIR / "scs"


class StoreCaseRequest(BaseModel):
    record: dict[str, Any]
    scs: str = ""


def _ensure_dirs() -> None:
    STORE_DIR.mkdir(parents=True, exist_ok=True)
    SCS_DIR.mkdir(parents=True, exist_ok=True)


def _load_cases() -> list[dict[str, Any]]:
    _ensure_dirs()
    cases: list[dict[str, Any]] = []
    for path in sorted(STORE_DIR.glob("*.json")):
        try:
            cases.append(json.loads(path.read_text(encoding="utf-8")))
        except Exception:
            continue
    return cases


def _extract_root_idtf(scs_text: str, safe_id: str) -> str:
    match = re.search(
        r"^\s*([A-Za-z0-9_]+)\s*<-\s*concept_ai_assistant_design_case",
        scs_text,
        re.MULTILINE,
    )
    if match:
        return match.group(1)
    return f"design_case_{safe_id.replace('-', '_')}"


def _scs_ok(resp: dict[str, Any]) -> bool:
    if not resp.get("status"):
        return False
    payload = resp.get("payload")
    if isinstance(payload, list) and payload:
        return all(bool(item) for item in payload)
    return True


async def _ws_call(ws: Any, req_id: int, req_type: str, payload: Any) -> dict[str, Any]:
    await ws.send(
        json.dumps({"id": req_id, "type": req_type, "payload": payload}, ensure_ascii=False)
    )
    while True:
        raw = await ws.recv()
        data = json.loads(raw)
        if data.get("id") == req_id and not data.get("event"):
            return data


async def _push_to_sc_machine(scs_text: str, root_idtf: str) -> tuple[int | None, str | None]:
    if not scs_text.strip():
        return None, "Empty SCs text"

    url = os.getenv("SC_MACHINE_URL", "ws://problem-solver:8090/ws_json").strip()
    try:
        async with websockets.connect(
            url,
            open_timeout=5,
            close_timeout=5,
            max_size=16 * 1024 * 1024,
        ) as ws:
            resp = await _ws_call(ws, 1, "generate_elements_by_scs", [scs_text])
            if not _scs_ok(resp):
                resp_legacy = await _ws_call(ws, 2, "create_elements_by_scs", [scs_text])
                if _scs_ok(resp_legacy):
                    resp = resp_legacy

            if not _scs_ok(resp):
                return None, f"sc-machine rejected SCs: {resp.get('errors') or resp}"

            key_resp = await _ws_call(
                ws,
                3,
                "keynodes",
                [{"command": "find", "idtf": root_idtf}],
            )
            addrs = key_resp.get("payload") or []
            addr = int(addrs[0]) if addrs and int(addrs[0]) > 0 else None
            if addr is None:
                return None, f"SCs loaded, but keynode '{root_idtf}' was not resolved: {key_resp}"
            return addr, None
    except Exception as exc:
        return None, str(exc)


@router.get("/hash/{deduplication_hash}")
async def get_case_by_hash(deduplication_hash: str) -> dict[str, Any]:
    for item in _load_cases():
        if item.get("deduplication_hash") == deduplication_hash:
            return item
    raise HTTPException(status_code=404, detail="Case not found")


@router.get("/similar")
async def find_similar_case(
    language: str = Query(default=""),
    domain: str = Query(default=""),
) -> dict[str, Any]:
    for item in reversed(_load_cases()):
        req = item.get("requirements") or {}
        cat = item.get("category") or {}
        item_lang = req.get("language") or cat.get("language_category") or ""
        item_dom = req.get("domain") or cat.get("domain_category") or ""
        if (not language or item_lang == language) and (not domain or item_dom == domain):
            return item
    raise HTTPException(status_code=404, detail="Similar case not found")


@router.post("/cases")
async def store_case(payload: StoreCaseRequest) -> dict[str, Any]:
    _ensure_dirs()
    record = dict(payload.record or {})
    project_id = str(record.get("project_id") or record.get("reflection_id") or "case")
    safe_id = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in project_id)
    dedup_hash = str(record.get("deduplication_hash") or "")
    file_key = f"{safe_id}_{dedup_hash[:12]}" if dedup_hash else safe_id
    root_idtf = _extract_root_idtf(payload.scs, safe_id)

    sc_machine_addr, sc_error = await _push_to_sc_machine(payload.scs, root_idtf)
    if sc_machine_addr is not None:
        sc_addr = f"sc_machine:{sc_machine_addr}"
        record["stored_in_sc_machine"] = True
        record["sc_machine_addr"] = sc_machine_addr
        record["sc_node_idtf"] = root_idtf
        record.pop("sc_machine_error", None)
        logger.info(
            "Stored case %s in sc-machine: idtf=%s addr=%s",
            project_id,
            root_idtf,
            sc_machine_addr,
        )
    else:
        sc_addr = f"http_ostis://{file_key}"
        record["stored_in_sc_machine"] = False
        record["sc_node_idtf"] = root_idtf
        record["sc_machine_error"] = sc_error
        logger.warning("Failed to store case %s in sc-machine: %s", project_id, sc_error)

    record["sc_addr"] = sc_addr
    if payload.scs:
        record["scs_code"] = payload.scs
        (SCS_DIR / f"{file_key}.scs").write_text(payload.scs, encoding="utf-8")

    (STORE_DIR / f"{file_key}.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return {
        "sc_addr": sc_addr,
        "project_id": project_id,
        "stored_in_sc_machine": sc_machine_addr is not None,
        "sc_machine_addr": sc_machine_addr,
        "sc_node_idtf": root_idtf,
        "sc_machine_error": sc_error,
    }


@router.get("/cases")
async def list_cases() -> dict[str, list[dict[str, Any]]]:
    return {"items": _load_cases()}


async def _find_node_addr(root_idtf: str) -> int | None:
    url = os.getenv("SC_MACHINE_URL", "ws://problem-solver:8090/ws_json").strip()
    async with websockets.connect(url, open_timeout=5, close_timeout=5) as ws:
        resp = await _ws_call(
            ws,
            1,
            "keynodes",
            [{"command": "find", "idtf": root_idtf}],
        )
        addrs = resp.get("payload") or []
        return int(addrs[0]) if addrs and int(addrs[0]) > 0 else None


async def _wait_for_sc_machine(max_wait_seconds: int = 240, retry_interval: int = 5) -> bool:
    url = os.getenv("SC_MACHINE_URL", "ws://problem-solver:8090/ws_json").strip()
    elapsed = 0
    while elapsed <= max_wait_seconds:
        try:
            async with websockets.connect(url, open_timeout=3, close_timeout=3):
                return True
        except asyncio.CancelledError:
            raise
        except Exception:
            if elapsed >= max_wait_seconds:
                return False
            await asyncio.sleep(retry_interval)
            elapsed += retry_interval
    return False


async def sync_cases_to_sc_machine(
    max_wait_seconds: int = 240,
    retry_interval: int = 5,
) -> dict[str, Any]:
    _ensure_dirs()
    files = sorted(STORE_DIR.glob("*.json"))
    if not files:
        return {"total": 0, "already_present": 0, "restored": 0, "failed": 0}

    ready = await _wait_for_sc_machine(
        max_wait_seconds=max_wait_seconds,
        retry_interval=retry_interval,
    )
    if not ready:
        logger.warning("sc-machine did not become ready in %ss; skipping case sync", max_wait_seconds)
        return {"total": len(files), "already_present": 0, "restored": 0, "failed": len(files)}

    already_present = 0
    restored = 0
    failed = 0

    for path in files:
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            failed += 1
            continue

        safe_id = path.stem
        scs_text = str(record.get("scs_code") or "")
        if not scs_text:
            scs_file = SCS_DIR / f"{safe_id}.scs"
            if scs_file.exists():
                scs_text = scs_file.read_text(encoding="utf-8")
        if not scs_text.strip():
            continue

        root_idtf = str(record.get("sc_node_idtf") or _extract_root_idtf(scs_text, safe_id))

        try:
            existing_addr = await _find_node_addr(root_idtf)
        except Exception:
            existing_addr = None

        if existing_addr is not None:
            already_present += 1
            if record.get("sc_machine_addr") != existing_addr or not record.get("stored_in_sc_machine"):
                record["sc_addr"] = f"sc_machine:{existing_addr}"
                record["sc_machine_addr"] = existing_addr
                record["stored_in_sc_machine"] = True
                record["sc_node_idtf"] = root_idtf
                record.pop("sc_machine_error", None)
                path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
            continue

        sc_addr_num, sc_error = await _push_to_sc_machine(scs_text, root_idtf)
        if sc_addr_num is not None:
            record["sc_addr"] = f"sc_machine:{sc_addr_num}"
            record["sc_machine_addr"] = sc_addr_num
            record["stored_in_sc_machine"] = True
            record["sc_node_idtf"] = root_idtf
            record.pop("sc_machine_error", None)
            path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
            restored += 1
        else:
            record["stored_in_sc_machine"] = False
            record["sc_machine_error"] = sc_error
            path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
            logger.warning("Failed to restore case %s to sc-machine: %s", safe_id, sc_error)
            failed += 1

    summary = {
        "total": len(files),
        "already_present": already_present,
        "restored": restored,
        "failed": failed,
    }
    logger.info("OSTIS case sync finished: %s", summary)
    return summary


@router.post("/sync")
async def trigger_sync() -> dict[str, Any]:
    return await sync_cases_to_sc_machine(max_wait_seconds=10, retry_interval=2)