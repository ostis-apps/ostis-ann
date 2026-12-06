from typing import Any, Literal
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import PlainTextResponse
from services.rag_architect_service import RagArchitectService

router = APIRouter(prefix="/api/v1/rag-designer", tags=["RAG Assistant Designer"])
_service = RagArchitectService()


@router.get("/health")
async def rag_designer_health() -> dict[str, Any]:
    sync_info = _service.sync_catalog()
    return {"status": "ok", "module": "rag-designer-5agents", "catalog_sync": sync_info}


@router.post("/sync-catalog")
async def trigger_catalog_sync() -> dict[str, Any]:
    return {"status": "ok", "catalog_sync": _service.sync_catalog()}


@router.get("/projects/{project_id}/export")
async def export_project(
    project_id: str,
    format: Literal["json", "yaml"] = Query(default="json"),
):
    if not project_id or "/" in project_id or "\\" in project_id or ".." in project_id:
        raise HTTPException(status_code=400, detail="Некорректный идентификатор проекта")
    exported = _service.export_project(project_id, fmt=format)
    if exported is None:
        raise HTTPException(status_code=404, detail="Проект не найден")
    if format == "yaml":
        return PlainTextResponse(content=str(exported), media_type="application/x-yaml")
    return exported


@router.get("/ostis/cases")
async def list_ostis_cases() -> list[dict[str, Any]]:
    return await _service.list_ostis_cases()
