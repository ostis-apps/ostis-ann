import json
import logging
import os
import sys
import tempfile
from pathlib import Path
from typing import Any, Optional

import yaml

RAG_AGENTS_DIR = Path(__file__).resolve().parent.parent / "rag_agents"
AGENT1_DIR = RAG_AGENTS_DIR / "agent1"

for path_entry in (str(RAG_AGENTS_DIR), str(AGENT1_DIR)):
    if path_entry not in sys.path:
        sys.path.insert(0, path_entry)

from agent5.ostis_ontology import (
    AbstractOstisGateway,
    HttpOstisGateway,
    LocalDictionaryOstisGateway,
)
from app.infrastructure.project_repo import FileProjectRepository
from config import settings as unified_settings
from orchestrator.graph import build_master_workflow
from services.kb_bridge import sync_unified_db_to_agent2

logger = logging.getLogger(__name__)

RUNTIME_DIR = Path(tempfile.gettempdir()) / "ostis_rag_designer_runtime"
PROJECTS_DIR = RUNTIME_DIR / "projects"
OSTIS_KB_DIR = RUNTIME_DIR / "ostis_kb"

_FIELD_META: dict[str, dict[str, str]] = {
    "language": {
        "label": "Язык ассистента",
        "placeholder": "Например: ru (русский) или en (английский)",
    },
    "domain": {
        "label": "Предметная область",
        "placeholder": "technical (техдокументация), code, medical или general",
    },
    "gpu_name": {
        "label": "Графический ускоритель (GPU)",
        "placeholder": "Например: NVIDIA GeForce RTX 5090 или CPU",
    },
    "vram_gb": {
        "label": "Объём видеопамяти VRAM (ГБ)",
        "placeholder": "Например: 32",
    },
    "ram_gb": {
        "label": "Объём оперативной памяти RAM (ГБ)",
        "placeholder": "Например: 64",
    },
    "task_description": {
        "label": "Описание задачи",
        "placeholder": "Опишите назначение RAG-ассистента, язык и требования",
    },
}


class ConfigurableOstisGateway(AbstractOstisGateway):
    def __init__(
        self,
        http_base_url: Optional[str],
        local_dir: Path,
        timeout: float = 10.0,
    ) -> None:
        self._local = LocalDictionaryOstisGateway(base_dir=local_dir)
        self._http = (
            HttpOstisGateway(base_url=http_base_url, timeout=timeout)
            if http_base_url and http_base_url.strip()
            else None
        )

    async def get_by_hash(self, deduplication_hash: str) -> dict[str, Any] | None:
        if self._http is not None:
            try:
                return await self._http.get_by_hash(deduplication_hash)
            except Exception as exc:
                logger.warning("HttpOstisGateway.get_by_hash fallback to local: %s", exc)
        return await self._local.get_by_hash(deduplication_hash)

    async def find_similar(self, language: str, domain: str) -> dict[str, Any] | None:
        if self._http is not None:
            try:
                return await self._http.find_similar(language, domain)
            except Exception as exc:
                logger.warning("HttpOstisGateway.find_similar fallback to local: %s", exc)
        return await self._local.find_similar(language, domain)

    async def store(self, record_dict: dict[str, Any], scs_text: str) -> str:
        if self._http is not None:
            try:
                sc_addr = await self._http.store(record_dict, scs_text)
                # await self._local.store(record_dict, scs_text)
                return sc_addr
            except Exception as exc:
                logger.warning("HttpOstisGateway.store fallback to local: %s", exc)
        return await self._local.store(record_dict, scs_text)

    async def list_all(self) -> list[dict[str, Any]]:
        if self._http is not None:
            try:
                return await self._http.list_all()
            except Exception as exc:
                logger.warning("HttpOstisGateway.list_all fallback to local: %s", exc)
        return await self._local.list_all()


class RagArchitectService:
    def __init__(self) -> None:
        self._workflow = None
        self._ostis_gateway: Optional[ConfigurableOstisGateway] = None
        self._project_repo = FileProjectRepository(PROJECTS_DIR)
        self._catalog_sync_info: Optional[dict[str, Any]] = None

    def _ensure_runtime(self):
        if self._workflow is None or self._ostis_gateway is None:
            self._catalog_sync_info = sync_unified_db_to_agent2()
            ostis_url = os.getenv("OSTIS_HTTP_URL") or os.getenv("OSTIS_SERVICE_URL")
            self._ostis_gateway = ConfigurableOstisGateway(
                http_base_url=ostis_url,
                local_dir=OSTIS_KB_DIR,
            )
            self._workflow, _ = build_master_workflow(
                agent3_llm=self._build_agent3_llm(),
                ostis_gateway=self._ostis_gateway,
                enable_hf_background_sync=False,
            )
        return self._workflow, self._ostis_gateway

    @staticmethod
    def _build_agent3_llm() -> Any:
        mode = os.getenv("RAG_DESIGNER_AGENT3_LLM", "none").strip().lower()
        if mode == "ollama":
            from langchain_community.chat_models import ChatOllama

            return ChatOllama(
                model=os.getenv("RAG_DESIGNER_OLLAMA_MODEL", unified_settings.llm_model),
                base_url=unified_settings.ollama_base_url,
                temperature=0.0,
            )
        if mode == "openai":
            from langchain_openai import ChatOpenAI

            api_key = os.getenv("OPENROUTER_API_KEY") or os.getenv("OPENAI_API_KEY") or ""
            if not api_key.strip():
                return None
            return ChatOpenAI(
                base_url=os.getenv("LLM_BASE_URL", "https://openrouter.ai/api/v1"),
                api_key=api_key.strip(),
                model=os.getenv("LLM_MODEL", "gpt-4o-mini"),
                temperature=0.0,
                timeout=60.0,
            )
        return None

    def sync_catalog(self) -> dict[str, Any]:
        self._catalog_sync_info = sync_unified_db_to_agent2()
        return self._catalog_sync_info

    @staticmethod
    def resolve_status(state: dict[str, Any]) -> str:
        if state.get("clarification_questions"):
            return "needs_clarification"
        plan = state.get("deployment_plan") or {}
        if plan.get("primary") and state.get("reflection"):
            return "completed"
        if state.get("errors"):
            return "failed"
        return "completed"

    @staticmethod
    def build_form_fields(questions: list[dict[str, Any]]) -> list[dict[str, Any]]:
        fields: list[dict[str, Any]] = []
        for q in questions:
            fname = str(q.get("field_name", "param"))
            meta = _FIELD_META.get(fname, {})
            fields.append(
                {
                    "name": fname,
                    "label": meta.get("label", fname),
                    "description": str(q.get("question", "")),
                    "placeholder": meta.get("placeholder", ""),
                    "value": "",
                    "required": q.get("importance", "critical") == "critical",
                }
            )
        return fields

    @staticmethod
    def compute_hardware_diff(
        prev_state: dict[str, Any],
        new_state: dict[str, Any],
    ) -> dict[str, Any]:
        prev_hw = prev_state.get("hardware") or {}
        new_hw = new_state.get("hardware") or {}
        prev_primary = (prev_state.get("deployment_plan") or {}).get("primary") or {}
        new_primary = (new_state.get("deployment_plan") or {}).get("primary") or {}

        changes: list[dict[str, Any]] = []

        def add_change(field: str, label: str, before: Any, after: Any) -> None:
            if before != after:
                changes.append(
                    {
                        "field": field,
                        "label": label,
                        "before": before,
                        "after": after,
                    }
                )

        add_change("hardware.gpu_name", "GPU", prev_hw.get("gpu_name"), new_hw.get("gpu_name"))
        add_change("hardware.vram_gb", "VRAM (ГБ)", prev_hw.get("vram_gb"), new_hw.get("vram_gb"))
        add_change("hardware.ram_gb", "RAM (ГБ)", prev_hw.get("ram_gb"), new_hw.get("ram_gb"))
        add_change(
            "hardware.allow_cpu_offload",
            "CPU offload",
            prev_hw.get("allow_cpu_offload"),
            new_hw.get("allow_cpu_offload"),
        )

        if prev_primary and new_primary:
            for role, title in (
                ("llm", "LLM"),
                ("embedding", "Embedding"),
                ("reranker", "Reranker"),
            ):
                p_comp = prev_primary.get(role) or {}
                n_comp = new_primary.get(role) or {}
                add_change(f"{role}.model_id", f"{title}: модель", p_comp.get("model_id"), n_comp.get("model_id"))
                add_change(f"{role}.engine", f"{title}: engine", p_comp.get("engine"), n_comp.get("engine"))
                add_change(
                    f"{role}.quantization",
                    f"{title}: квантизация",
                    p_comp.get("quantization"),
                    n_comp.get("quantization"),
                )
                add_change(f"{role}.device", f"{title}: устройство", p_comp.get("device"), n_comp.get("device"))

            add_change(
                "context_length",
                "Контекст (токены)",
                prev_primary.get("context_length"),
                new_primary.get("context_length"),
            )
            add_change(
                "parallel_sessions",
                "Параллельные сессии",
                prev_primary.get("parallel_sessions"),
                new_primary.get("parallel_sessions"),
            )
            add_change(
                "memory.required_vram_gb",
                "Расчётная VRAM (GiB)",
                (prev_primary.get("memory") or {}).get("required_vram_gb"),
                (new_primary.get("memory") or {}).get("required_vram_gb"),
            )
            add_change(
                "memory.required_ram_gb",
                "Расчётная RAM (GiB)",
                (prev_primary.get("memory") or {}).get("required_ram_gb"),
                (new_primary.get("memory") or {}).get("required_ram_gb"),
            )

        return {
            "previous_hardware": prev_hw,
            "current_hardware": new_hw,
            "previous_primary_id": prev_primary.get("id"),
            "current_primary_id": new_primary.get("id"),
            "changes": changes,
        }

    def format_assistant_message(
        self,
        state: dict[str, Any],
        hardware_diff: Optional[dict[str, Any]] = None,
    ) -> str:
        status = self.resolve_status(state)
        questions = state.get("clarification_questions") or []
        if status == "needs_clarification" and questions:
            lines = [
                "Чтобы подобрать согласованный комплект моделей (LLM + Embedding + Reranker) и рассчитать совместное размещение в памяти, уточните параметры:"
            ]
            for idx, q in enumerate(questions, 1):
                lines.append(f"{idx}. {q.get('question', '')}")
            lines.append("\nОтветьте одним сообщением в чате или заполните форму параметров ниже.")
            return "\n".join(lines)

        plan = state.get("deployment_plan") or {}
        primary = plan.get("primary")
        if primary:
            llm_cfg = primary.get("llm") or {}
            emb_cfg = primary.get("embedding") or {}
            rerank_cfg = primary.get("reranker") or {}
            mem = primary.get("memory") or {}
            hw = state.get("hardware") or {}

            header = (
                "Конфигурация пересчитана под новое оборудование:"
                if hardware_diff and hardware_diff.get("changes")
                else "Проектирование RAG-ассистента завершено (Агенты 1–5):"
            )
            lines = [
                header,
                f"• LLM: {llm_cfg.get('model_id')} ({llm_cfg.get('engine')}, {llm_cfg.get('quantization')}, {str(llm_cfg.get('device', 'gpu')).upper()})",
                f"• Embedding: {emb_cfg.get('model_id')} ({emb_cfg.get('engine')}, {str(emb_cfg.get('device', 'gpu')).upper()})",
                f"• Reranker: {rerank_cfg.get('model_id')} ({rerank_cfg.get('engine')}, {str(rerank_cfg.get('device', 'gpu')).upper()})",
                f"• Память: VRAM {mem.get('required_vram_gb')} / {mem.get('available_vram_gb')} GiB | RAM {mem.get('required_ram_gb')} / {mem.get('available_ram_gb')} GiB ({hw.get('gpu_name') or 'CPU'}, {hw.get('ram_gb')} ГБ RAM)",
            ]
            if hardware_diff and hardware_diff.get("changes"):
                lines.append(
                    f"• Изменений при переносе: {len(hardware_diff['changes'])} (подробное сравнение во вкладке «Оборудование» ниже)."
                )
            lines.append(
                "\nДетальный отчёт по всем 7 разделам, команды запуска, SCs-код OSTIS и экспорт JSON/YAML доступны в карточке ниже. Для переноса на другую видеокарту напишите новые параметры сервера в чат."
            )
            return "\n".join(lines)

        errors = state.get("errors") or []
        if errors:
            return "Не удалось сформировать допустимую конфигурацию:\n" + "\n".join(
                f"• {err}" for err in errors
            )
        return "Анализ выполнен."

    def build_design_payload(
        self,
        state: dict[str, Any],
        hardware_diff: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "project_id": state["project_id"],
            "status": self.resolve_status(state),
            "request": state.get("request"),
            "hardware": state.get("hardware"),
            "requirements": state.get("requirements"),
            "clarification_questions": state.get("clarification_questions", []),
            "is_pipeline_viable": state.get("is_pipeline_viable"),
            "candidates_count": len(state.get("candidates", [])),
            "model_sets": state.get("model_sets", []),
            "rejected_reasons": state.get("rejected_reasons", []),
            "deployment_plan": state.get("deployment_plan"),
            "reflection": state.get("reflection"),
            "scs_code": state.get("scs_code"),
            "warnings": state.get("warnings", []),
            "trace": state.get("trace", []),
            "errors": state.get("errors", []),
        }
        if hardware_diff is not None:
            payload["hardware_diff"] = hardware_diff
        return payload

    async def process_turn(
        self,
        session_id: str,
        user_text: str,
        form_data: Optional[dict[str, str]] = None,
        existing_state: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        workflow, _ = self._ensure_runtime()

        prev_state = existing_state or self._project_repo.load(session_id)
        prev_plan_exists = bool(
            prev_state and (prev_state.get("deployment_plan") or {}).get("primary")
        )

        if prev_state:
            req_dict = dict(prev_state.get("request") or {})
            history = list(req_dict.get("chat_history") or [])
            if not history and req_dict.get("task_description"):
                history.append(str(req_dict["task_description"]))
            if user_text and user_text.strip():
                history.append(user_text.strip())

            clarifications = dict(req_dict.get("user_clarifications") or {})
            if form_data:
                for k, v in form_data.items():
                    if v and str(v).strip():
                        clarifications[k] = str(v).strip()
                        history.append(f"{k}: {str(v).strip()}")

            req_dict["task_description"] = str(req_dict.get("task_description") or user_text)
            req_dict["chat_history"] = history
            req_dict["user_clarifications"] = clarifications

            hw_dict = dict(
                prev_state.get("hardware")
                or {
                    "cpu": "Generic x86_64",
                    "ram_gb": 0.0,
                    "gpu_name": None,
                    "gpu_count": 0,
                    "vram_gb": 0.0,
                    "os": "Linux",
                    "allow_cpu_offload": False,
                }
            )
            base_trace = list(prev_state.get("trace") or [])
        else:
            clarifications = {
                k: str(v).strip()
                for k, v in (form_data or {}).items()
                if v and str(v).strip()
            }
            history = [user_text.strip()] if user_text and user_text.strip() else []
            for k, v in clarifications.items():
                history.append(f"{k}: {v}")

            req_dict = {
                "task_description": user_text.strip(),
                "user_clarifications": clarifications,
                "chat_history": history,
            }
            hw_dict = {
                "cpu": "Generic x86_64",
                "ram_gb": 0.0,
                "gpu_name": None,
                "gpu_count": 0,
                "vram_gb": 0.0,
                "os": "Linux",
                "allow_cpu_offload": False,
            }
            base_trace = []

        run_state: dict[str, Any] = {
            "project_id": session_id,
            "request": req_dict,
            "hardware": hw_dict,
            "requirements": None,
            "clarification_questions": [],
            "candidates": [],
            "is_pipeline_viable": None,
            "model_sets": [],
            "rejected_reasons": [],
            "deployment_plan": None,
            "reflection": None,
            "scs_code": None,
            "warnings": [],
            "trace": base_trace,
            "errors": [],
        }

        config = {"configurable": {"thread_id": session_id}}
        result = await workflow.ainvoke(run_state, config=config)
        self._project_repo.save(session_id, dict(result))

        hardware_diff = (
            self.compute_hardware_diff(prev_state, result)
            if prev_plan_exists and prev_state is not None
            else None
        )
        status = self.resolve_status(result)
        questions = result.get("clarification_questions") or []
        form_fields = self.build_form_fields(questions) if status == "needs_clarification" else None
        assistant_message = self.format_assistant_message(result, hardware_diff=hardware_diff)
        design_payload = self.build_design_payload(result, hardware_diff=hardware_diff)

        return {
            "status": status,
            "assistant_message": assistant_message,
            "form_fields": form_fields,
            "rag_design": design_payload,
            "raw_state": dict(result),
        }

    def export_project(self, project_id: str, fmt: str = "json") -> str | dict[str, Any] | None:
        saved = self._project_repo.load(project_id)
        if not saved:
            return None
        if fmt == "yaml":
            return yaml.safe_dump(saved, allow_unicode=True, sort_keys=False)
        return saved

    async def list_ostis_cases(self) -> list[dict[str, Any]]:
        _, gateway = self._ensure_runtime()
        in_memory = await gateway.list_all()
        by_id: dict[str, dict[str, Any]] = {
            str(item["project_id"]): item for item in in_memory if item.get("project_id")
        }
        if PROJECTS_DIR.exists():
            for file_path in sorted(
                PROJECTS_DIR.glob("*.json"),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            ):
                try:
                    data = json.loads(file_path.read_text(encoding="utf-8"))
                except Exception:
                    continue
                refl = data.get("reflection")
                pid = data.get("project_id")
                if isinstance(refl, dict) and pid and pid not in by_id:
                    entry = dict(refl)
                    entry["scs_code"] = data.get("scs_code", "")
                    by_id[pid] = entry
        return list(by_id.values())
