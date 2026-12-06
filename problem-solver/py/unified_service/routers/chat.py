import json
import uuid
import logging
from fastapi import APIRouter
from models import (
    ChatRequest,
    ChatResponse,
    TaskCategory,
    AgentStatus,
    FormField,
    ChatMode
)
from services import (
    TaskClassifier,
    RAGService,
    DataCollector,
    DesignerService,
    CodeSearchService
)
from services.rag_architect_service import RagArchitectService
from database import (
    insert_chat_log,
    get_chat_history,
    get_structured_chat_history,
    create_session,
    get_session,
    update_session
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1", tags=["chat"])

classifier = TaskClassifier()
rag_service = RAGService()
data_collector = DataCollector()
designer_service = DesignerService()
code_search_service = CodeSearchService()
rag_architect_service = RagArchitectService()


def _derive_title(text: str, default: str = "Новый диалог") -> str:
    if not text:
        return default
    stripped = text.strip()
    return (stripped[:60] + "…") if len(stripped) > 60 else stripped


def _to_form_models(raw_fields):
    if not raw_fields:
        return None
    return [FormField(**field) for field in raw_fields]


def _summarize_form_data(form_data: dict) -> str:
    if not form_data:
        return ""
    lines = [f"{key}: {value}" for key, value in form_data.items() if value]
    return "Обновлены параметры:\n" + "\n".join(lines)


def _build_agent_meta(status: AgentStatus, **extra):
    meta = {"status": status.value}
    for key, value in extra.items():
        if value is not None:
            meta[key] = value
    return meta


@router.post("/chat", response_model=ChatResponse)
async def chat(request: ChatRequest):
    session_id = request.session_id or str(uuid.uuid4())
    logger.info(f"Chat request - Session: {session_id}, Query: {request.query[:100]}...")
    
    try:
        session_data = get_session(session_id)

        if session_data and session_data.get("category") == TaskCategory.RAG_DESIGN.value:
            return await _handle_rag_design(session_id, request, session_data)
        
        if session_data and session_data.get("category") == TaskCategory.BUILD_MODEL.value:
            workflow_completed = False
            try:
                structured_history = get_structured_chat_history(session_id)
                if structured_history:
                    for msg in reversed(structured_history):
                        if msg.get("role") == "assistant":
                            meta = msg.get("meta", {})
                            if meta and meta.get("recommended_model"):
                                workflow_completed = True
                                break
                            response = msg.get("content", "")
                            if "[BUILD_MODEL_COMPLETE]" in response or "Рекомендуемая модель:" in response:
                                workflow_completed = True
                                break
                            break
            except Exception as e:
                logger.warning(f"Could not check workflow completion status: {e}")
            
            if not workflow_completed:
                if request.user_response or request.form_data:
                    return await _handle_build_model_continuation(
                        session_id,
                        request,
                        session_data
                    )
            else:
                return await _handle_informational(session_id, request)
        
        if request.chat_mode == ChatMode.CONSULTANT:
            category = TaskCategory.INFORMATIONAL
        elif request.chat_mode == ChatMode.DESIGNER:
            category = TaskCategory.BUILD_MODEL
        elif request.chat_mode == ChatMode.RAG_DESIGNER:
            category = TaskCategory.RAG_DESIGN
        else:
            category = await classifier.classify(request.query)
        
        chat_mode_value = None
        if request.chat_mode:
            chat_mode_value = request.chat_mode.value
        elif session_data and session_data.get("chat_mode"):
            chat_mode_value = session_data.get("chat_mode")
        else:
            chat_mode_value = "auto"
        
        create_session(
            session_id=session_id,
            category=category.value,
            original_query=request.query,
            title=_derive_title(request.query),
            chat_mode=chat_mode_value
        )
        
        if category == TaskCategory.INFORMATIONAL:
            return await _handle_informational(session_id, request)
        
        elif category == TaskCategory.BUILD_MODEL:
            return await _handle_build_model_start(session_id, request)

        elif category == TaskCategory.RAG_DESIGN:
            return await _handle_rag_design(session_id, request, None)
        
        else:
            return await _handle_unclear(session_id, request)
    
    except Exception as e:
        logger.error(f"Error in chat endpoint: {e}", exc_info=True)
        try:
            insert_chat_log(
                session_id=session_id,
                user_query=request.query,
                agent_response=f"Error: {str(e)}",
                category="error"
            )
        except Exception:
            pass
        
        return ChatResponse(
            status=AgentStatus.ERROR,
            message=f"Произошла ошибка при обработке запроса: {str(e)}",
            session_id=session_id
        )


async def _handle_rag_design(
    session_id: str,
    request: ChatRequest,
    session_data: dict | None = None,
) -> ChatResponse:
    prev_state = None
    if session_data and session_data.get("collected_data"):
        try:
            prev_state = json.loads(session_data["collected_data"])
        except Exception:
            prev_state = None

    form_updates = {k: v for k, v in (request.form_data or {}).items() if v}
    user_text = request.user_response or request.query
    if form_updates and (not user_text or user_text == "Отправлены параметры формы"):
        user_log_text = _summarize_form_data(form_updates)
    else:
        user_log_text = user_text

    outcome = await rag_architect_service.process_turn(
        session_id=session_id,
        user_text=user_text if not form_updates else (request.user_response or ""),
        form_data=form_updates or None,
        existing_state=prev_state,
    )

    agent_status = (
        AgentStatus.QUESTION
        if outcome["status"] == "needs_clarification"
        else (AgentStatus.ERROR if outcome["status"] == "failed" else AgentStatus.COMPLETE)
    )
    form_fields = _to_form_models(outcome.get("form_fields"))
    rag_design_payload = outcome.get("rag_design")

    update_session(
        session_id=session_id,
        category=TaskCategory.RAG_DESIGN.value,
        collected_data=json.dumps(outcome["raw_state"], ensure_ascii=False, default=str),
    )

    agent_meta = _build_agent_meta(
        agent_status,
        category=TaskCategory.RAG_DESIGN.value,
        form_fields=outcome.get("form_fields"),
        rag_design=rag_design_payload,
    )
    insert_chat_log(
        session_id=session_id,
        user_query=user_log_text,
        agent_response=outcome["assistant_message"],
        category=TaskCategory.RAG_DESIGN.value,
        agent_meta=agent_meta,
    )

    return ChatResponse(
        status=agent_status,
        message=outcome["assistant_message"],
        session_id=session_id,
        category=TaskCategory.RAG_DESIGN,
        form_fields=form_fields,
        rag_design=rag_design_payload,
    )


async def _handle_informational(session_id: str, request: ChatRequest) -> ChatResponse:
    logger.info(f"Handling informational query for session {session_id}")
    chat_history = get_chat_history(session_id)
    answer = await rag_service.answer_query(
        query=request.query,
        chat_history=chat_history
    )
    insert_chat_log(
        session_id=session_id,
        user_query=request.query,
        agent_response=answer,
        category=TaskCategory.INFORMATIONAL.value,
        agent_meta=_build_agent_meta(
            AgentStatus.COMPLETE,
            category=TaskCategory.INFORMATIONAL.value
        )
    )
    return ChatResponse(
        status=AgentStatus.COMPLETE,
        message=answer,
        session_id=session_id,
        category=TaskCategory.INFORMATIONAL
    )


async def _handle_build_model_start(session_id: str, request: ChatRequest) -> ChatResponse:
    logger.info(f"Starting build_model workflow for session {session_id}")
    submitted_form = request.form_data or {}
    updated_data, form_field_defs, is_complete, guidance = await data_collector.collect_data(
        collected_data=submitted_form
    )
    public_data = data_collector.sanitize_data(updated_data)
    form_fields = _to_form_models(form_field_defs)
    
    update_session(
        session_id=session_id,
        category=TaskCategory.BUILD_MODEL.value,
        collected_data=json.dumps(public_data)
    )
    
    agent_meta = _build_agent_meta(
        AgentStatus.QUESTION if not is_complete else AgentStatus.COMPLETE,
        category=TaskCategory.BUILD_MODEL.value,
        collected_data=public_data,
        form_fields=form_field_defs
    )
    insert_chat_log(
        session_id=session_id,
        user_query=request.query,
        agent_response=guidance,
        category=TaskCategory.BUILD_MODEL.value,
        agent_meta=agent_meta
    )
    
    if is_complete:
        return await _complete_build_model_workflow(
            session_id=session_id,
            original_query=request.query,
            collected_data=public_data
        )
    else:
        return ChatResponse(
            status=AgentStatus.QUESTION,
            message=guidance,
            session_id=session_id,
            category=TaskCategory.BUILD_MODEL,
            collected_data=public_data,
            form_fields=form_fields
        )


async def _handle_build_model_continuation(
    session_id: str,
    request: ChatRequest,
    session_data: dict
) -> ChatResponse:
    logger.info(f"Continuing build_model workflow for session {session_id}")
    collected_data_str = session_data.get("collected_data", "{}")
    collected_data = json.loads(collected_data_str) if collected_data_str else {}
    
    form_updates = {k: v for k, v in (request.form_data or {}).items() if v}
    if form_updates:
        collected_data.update(form_updates)
    
    text_response = request.user_response or (request.query if not form_updates else None)
    
    updated_data, form_field_defs, is_complete, guidance = await data_collector.collect_data(
        collected_data=collected_data,
        text_response=text_response
    )
    public_data = data_collector.sanitize_data(updated_data)
    form_fields = _to_form_models(form_field_defs)
    
    update_session(
        session_id=session_id,
        collected_data=json.dumps(public_data)
    )
    
    user_message = text_response or request.query
    if form_updates:
        user_message = _summarize_form_data(form_updates)
    
    agent_meta = _build_agent_meta(
        AgentStatus.QUESTION if not is_complete else AgentStatus.COMPLETE,
        category=TaskCategory.BUILD_MODEL.value,
        collected_data=public_data,
        form_fields=form_field_defs
    )
    insert_chat_log(
        session_id=session_id,
        user_query=user_message,
        agent_response=guidance,
        category=TaskCategory.BUILD_MODEL.value,
        agent_meta=agent_meta
    )
    
    if is_complete:
        original_query = session_data.get("original_query", request.query)
        return await _complete_build_model_workflow(
            session_id=session_id,
            original_query=original_query,
            collected_data=public_data
        )
    else:
        return ChatResponse(
            status=AgentStatus.QUESTION,
            message=guidance,
            session_id=session_id,
            category=TaskCategory.BUILD_MODEL,
            collected_data=public_data,
            form_fields=form_fields
        )


async def _complete_build_model_workflow(
    session_id: str,
    original_query: str,
    collected_data: dict
) -> ChatResponse:
    logger.info(f"Completing build_model workflow for session {session_id}")
    task_description = f"{original_query}\nДанные: {collected_data.get('data', '')}\nПризнаки: {collected_data.get('features', '')}\nЦель: {collected_data.get('output', '')}\nМетрика: {collected_data.get('metric_goal', '')}"
    
    recommendation = await designer_service.analyze_task(task_description)
    search_results = await code_search_service.search_for_model(
        recommendation=recommendation,
        task_description=task_description
    )
    
    final_message = (
        f"Данные собраны!\n\n"
        f"Рекомендуемая модель: {recommendation.recommended_model.value}\n"
        f"Уверенность: {recommendation.confidence:.0%}\n"
        f"Обоснование: {recommendation.reasoning}\n\n"
    )
    
    if recommendation.alternative_models:
        alt_models = ", ".join([m.value for m in recommendation.alternative_models])
        final_message += f"Альтернативы: {alt_models}\n\n"
    
    if search_results.get("best_link"):
        final_message += f"Лучшая реализация: {search_results['best_link']}\n"
    
    if search_results.get("other_links"):
        final_message += f"\nДругие варианты:\n"
        for link in search_results['other_links'][:3]:
            final_message += f"  • {link}\n"
    
    agent_meta = _build_agent_meta(
        AgentStatus.COMPLETE,
        category=TaskCategory.BUILD_MODEL.value,
        collected_data=collected_data,
        recommended_model=recommendation.recommended_model.value,
        confidence=recommendation.confidence,
        best_link=search_results.get("best_link"),
        other_links=search_results.get("other_links")
    )
    insert_chat_log(
        session_id=session_id,
        user_query="[BUILD_MODEL_COMPLETE]",
        agent_response=final_message,
        category=TaskCategory.BUILD_MODEL.value,
        agent_meta=agent_meta
    )
    
    return ChatResponse(
        status=AgentStatus.COMPLETE,
        message=final_message,
        session_id=session_id,
        category=TaskCategory.BUILD_MODEL,
        collected_data=collected_data,
        recommended_model=recommendation.recommended_model,
        confidence=recommendation.confidence,
        reasoning=recommendation.reasoning,
        alternative_models=recommendation.alternative_models,
        best_link=search_results.get("best_link"),
        other_links=search_results.get("other_links", [])
    )


async def _handle_unclear(session_id: str, request: ChatRequest) -> ChatResponse:
    logger.info(f"Handling unclear query for session {session_id}, defaulting to RAG")
    chat_history = get_chat_history(session_id)
    answer = await rag_service.answer_query(
        query=request.query,
        chat_history=chat_history
    )
    insert_chat_log(
        session_id=session_id,
        user_query=request.query,
        agent_response=answer,
        category=TaskCategory.UNCLEAR.value,
        agent_meta=_build_agent_meta(
            AgentStatus.COMPLETE,
            category=TaskCategory.UNCLEAR.value
        )
    )
    return ChatResponse(
        status=AgentStatus.COMPLETE,
        message=answer,
        session_id=session_id,
        category=TaskCategory.UNCLEAR
    )