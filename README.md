# Интеллектуальная среда проектирования локальных RAG-ассистентов (`ostis-ann`)

## 1. Общее описание системы

**«Нейро Мастер» (`ostis-ann`)** — веб-платформа для проектирования нейросетевых моделей, работы с каталогом моделей ИИ и диалогового консультирования пользователей с интеграцией в семантическую базу знаний **OSTIS**.

### Базовая платформа
* **Frontend (`problem-solver/py/app/frontend`, порт `8080`):** SPA-приложение на React, TypeScript, Vite, Tailwind CSS и shadcn/ui. Навигация включает разделы *«Панель управления»* (`/`), *«Конструктор ИНС»* (`/create`), *«Библиотека моделей»* (`/models`), *«Проекты»* (`/projects`), *«Сравнение моделей»* (`/compare`), *«ИИ-ассистент»* (`/assistant`) и *«Документация»* (`/docs`). Авторизация и проксирование API-запросов выполняются через Keycloak (`8081`) и API Gateway (`8001`, `VITE_GATEWAY_BASE`).
* **Backend (`problem-solver/py/unified_service`, порт `8000`):** REST-сервис на Python и FastAPI. Хранит метаданные моделей (категории `LLM`, `Embedding`, `OCR`, `VL`, синхронизируемые из Excel-таблиц скриптами `sync_*.py`), историю диалогов и загруженные документы в SQLite (`unified_rag_app.db`), а векторные индексы пользовательских файлов — в ChromaDB.
* **Шлюз и реестр кейсов OSTIS (`unified_service/routers/ostis_http_router.py`, порт `8000`):** REST-прослойка на FastAPI, принимающая SCs-описания проектных решений, сохраняющая их в персистентном локальном реестре (`/app/data/ostis_http_cases`) и синхронизирующая узлы с `sc-machine` (`problem-solver:8090`) по WebSocket (`SC_MACHINE_URL=ws://problem-solver:8090/ws_json`), включая автоматическое восстановление кейсов при перезапуске контейнеров (`sync_cases_to_sc_machine`).
* **Исходные режимы чата (`POST /api/v1/chat`):**
  1. `auto` (*Автоматически*) — автоматическая маршрутизация запроса через `TaskClassifier`.
  2. `consultant` (*Консультант*) — ответы по загруженным документам (`PDF`, `DOCX`, `HTML`) через `RAGService` и локальную LLM в Ollama.
  3. `designer` (*Проектировщик*) — пошаговый сбор параметров через `DataCollector` и подбор классических ML-архитектур (`RF`, `LR`, `GRB`, `NN`, `SVM`, `DT`, `KNN`, `LinR`).

### Цель расширения
Платформа дополнена **сквозным 5-агентным конвейером проектирования локальных RAG-ассистентов (`rag-designer-5agents`)** на базе `LangGraph` и базы знаний `OSTIS`. Интеграция выполнена **строго аддитивно внутри существующей вкладки «ИИ-ассистент» (`/assistant`)** — без создания отдельных страниц в левом меню и без нарушения работы прежних режимов (`auto`, `consultant`, `designer`).

---

## 2. Архитектура 5-агентного конвейера (`LangGraph`)

Оркестратор `build_master_workflow` управляет общим состоянием `SharedDesignState` (`StateGraph` + `MemorySaver`) и последовательно проводит запрос пользователя через пять специализированных агентов:

1. **Агент 1 — Аналитик требований (`rag_agents/agent1/`):**
   * Извлекает из свободного диалога на естественном языке параметры задачи (`language`, `domain`, `max_context_length`, `privacy_required`, `parallel_sessions`, приоритеты качества, скорости и памяти) и аппаратную конфигурацию сервера (`gpu_name`, `gpu_count`, `vram_gb`, `ram_gb`, `cpu`, `os`, `allow_cpu_offload`).
   * Поддерживает многошаговый контекст диалога (`chat_history`): при нехватке критичных сведений приостанавливает граф (`needs_clarification`) и возвращает уточняющие вопросы в чат и форму параметров.
   * При повторном обращении в том же диалоге (например, при переносе проекта на другую видеокарту) объединяет новые ограничения с исходной задачей.

2. **Агент 2 — Исследователь моделей (`rag_agents/agent2/`):**
   * Выполняет поиск и фильтрацию кандидатов по трём обязательным ролям RAG-контура: **LLM**, **Embedding** и **Reranker**.
   * Использует локальную SQLite-базу знаний (`knowledge_base.sqlite3`) и мост синхронизации `services/kb_bridge.py`, импортирующий записи из таблиц `llm_knowledge_base` и `embedding_knowledge_base` основной БД `unified_rag_app.db`.
   * Каждая характеристика модели сопровождается объектом доказательности `EvidenceItem` (`value`, `source`, `status`: `catalog`, `declared`, `benchmark`, `estimated` или `unknown`).

3. **Агент 3 — Селектор комплектов (`rag_agents/agent3/`):**
   * Формирует согласованные тройки `LLM + Embedding + Reranker`.
   * Ранжирует комплекты с учётом пользовательских приоритетов, формирует основной (`Primary_Quality`) и экономичный (`Economic_Memory`) варианты и фиксирует причины отклонения альтернатив (`rejected_reasons`).

4. **Агент 4 — Конфигуратор инференса (`rag_agents/agent4/`):**
   * Выполняет расчёт совместного потребления видеопамяти (VRAM) и системной памяти (RAM) с детализацией по факторам (`Evidence`): веса LLM с учётом квантизации (`AWQ`, `GPTQ`, `FP8`, `Q4_K_M`, `FP16`), KV-кэш под заданный контекст и число параллельных сессий, веса Embedding и Reranker, накладные расходы среды выполнения.
   * Определяет распределение компонентов между `GPU` и `CPU` (при разрешённом `allow_cpu_offload`), подбирает движки (`vLLM`, `llama.cpp`, `Ollama`, `TEI`) и генерирует готовые CLI-команды запуска для каждого сервиса.
   * При смене оборудования в рамках проекта вычисляет таблицу различий (`hardware_diff`: *Было → Стало*).

5. **Агент 5 — Рефлексивный агент и шлюз OSTIS (`rag_agents/agent5/`):**
   * Проводит эпистемическую классификацию утверждений итогового решения (`confirmed_fact`, `hypothesis`, `requires_verification`), выделяя расчётные допущения.
   * Генерирует SCs-описание проектного решения для семантической памяти OSTIS, проверяет дедупликацию по хэшу (`deduplication_hash`) и связывает новый кейс с похожими проектами (`similar_project_id`).
   * Взаимодействует с реестром OSTIS через `ConfigurableOstisGateway`: при заданной переменной `OSTIS_HTTP_URL` (по умолчанию `http://127.0.0.1:8000`) обращается через `HttpOstisGateway` к эндпоинтам `/api/ostis/hash/{hash}`, `/api/ostis/similar`, `/api/ostis/cases`, а при недоступности HTTP-шлюза переключается на локальное хранилище `LocalDictionaryOstisGateway`.

---

## 3. Структура созданных и изменённых компонентов

### Созданные модули
* `problem-solver/py/unified_service/rag_agents/agent1/` — извлечение и валидация требований и профиля оборудования из естественного языка (`schemas.py`, `llm_adapter.py`, `validator.py`, `requirements_agent.py`, тесты в `tests/`).
* `problem-solver/py/unified_service/rag_agents/agent2/` — каталог и поиск моделей-кандидатов с доказательной базой (`agent.py`, `catalog_adapter.py`, `kb_storage.py`, `hf_adapter.py`, `schemas.py`, тесты в `tests/`).
* `problem-solver/py/unified_service/rag_agents/agent3/` — комбинаторный подбор и ранжирование троек `LLM + Embedding + Reranker` (`agent3_selector.py`, `schemas.py`, `test_agent3.py`).
* `problem-solver/py/unified_service/rag_agents/agent4/` — расчёт совместной VRAM/RAM, подбор движков инференса, генерация CLI-команд и экспорт (`inference_agent/`, тесты в `tests/`).
* `problem-solver/py/unified_service/rag_agents/agent5/` — эпистемическая рефлексия, генерация SCs-кода и шлюзы OSTIS (`agent.py`, `ostis_ontology.py`, `schemas.py`).
* `problem-solver/py/unified_service/rag_agents/orchestrator/` — сквозной граф состояний `LangGraph` и адаптеры схем (`graph.py`, `state.py`, `adapters.py`).
* `problem-solver/py/unified_service/routers/ostis_http_router.py` — HTTP-эндпоинты `/api/ostis/*` и WebSocket-синхронизация SCs-кейсов с `sc-machine`.
* `problem-solver/py/unified_service/routers/rag_designer_router.py` — REST-эндпоинты `/api/v1/rag-designer/health`, `/sync-catalog`, `/projects/{project_id}/export` (`JSON` и `YAML`) и `/ostis/cases`.
* `problem-solver/py/unified_service/services/kb_bridge.py` — мост синхронизации моделей из таблиц Excel/SQLite (`unified_rag_app.db`) в базу знаний Агента 2.
* `problem-solver/py/unified_service/services/rag_architect_service.py` — сервис интеграции 5-агентного графа в чат, генерации уточняющих полей формы и расчёта различий оборудования (`hardware_diff`).
* `problem-solver/py/app/frontend/src/components/assistant/RagDesignResultCard.tsx` — встроенная карточка результата проектирования в чате с 7 вкладками (**Задача**, **Оборудование**, **Модели**, **Размещение**, **Инференс**, **Объяснение**, **Trace**) и экспортом спецификации.

### Изменённые файлы существующей системы
* `docker-compose.yml` — настроены переменные `SC_MACHINE_URL=ws://problem-solver:8090/ws_json`, `OSTIS_KB_DIR` и `OSTIS_HTTP_URL=http://127.0.0.1:8000` для `unified-api`.
* `problem-solver/py/unified_service/requirements.txt` — добавлены `langgraph>=0.2.0`, `pyyaml`, `huggingface-hub`, `openai`.
* `problem-solver/py/unified_service/main.py` — подключены роутеры `rag_designer_router` и `ostis_http_router`, а также фоновая синхронизация кейсов с `sc-machine` при старте.
* `problem-solver/py/unified_service/models.py` — добавлены `TaskCategory.RAG_DESIGN`, `ChatMode.RAG_DESIGNER` и поле `rag_design` в `ChatResponse`.
* `problem-solver/py/unified_service/services/classifier.py` — добавлено распознавание запросов на проектирование RAG-ассистентов (`_is_rag_design_query`).
* `problem-solver/py/unified_service/routers/chat.py` — добавлен обработчик `_handle_rag_design` с сохранением прежней логики для `INFORMATIONAL`, `BUILD_MODEL` и `UNCLEAR`.
* `problem-solver/py/app/frontend/src/library/utils.ts` — расширены типы чата и добавлены методы `api.exportRagProject()` и `api.listOstisCases()`.
* `problem-solver/py/app/frontend/src/components/assistant/ChatInterface.tsx` — добавлен режим создания диалога *«Проектировщик RAG»*, рендер `RagDesignResultCard` и авто-растягиваемое поле ввода.
* `problem-solver/py/app/frontend/src/pages/Assistant.tsx` — в правый блок *«Подсказки»* добавлена вкладка **RAG** с готовыми сценариями для проверки.

---

## 4. Базовые сценарии работы во вкладке «ИИ-ассистент»

1. **Проектирование с нуля (RTX 5090):** пользователь описывает задачу и сервер в одном сообщении (*локальный русскоязычный RAG по технической документации, 5 сессий, NVIDIA GeForce RTX 5090, 64 ГБ RAM, Linux*). Система подбирает комплект `LLM + Embedding + Reranker`, рассчитывает размещение в 32 ГБ VRAM, формирует CLI-команды запуска и записывает SCs-кейс в OSTIS через `HttpOstisGateway` и `ostis_http_router`.
2. **Перенос на другое оборудование (RTX 4090):** в том же диалоге пользователь просит перенести решение на RTX 4090 (24 ГБ VRAM) с выносом embedding/reranker на CPU. Система пересчитывает план, открывает вкладку **«Оборудование»** с таблицей изменений (*Было → Стало*) и связывает новый кейс с исходным проектом в OSTIS.
3. **Уточняющий диалог и дедупликация:** при отправке неполного запроса Агент 1 приостанавливает конвейер и запрашивает недостающие параметры в чате и форме; при повторном запуске идентичной задачи Агент 5 предотвращает дублирование записи по хэшу в OSTIS (`prevent_duplication`).

---

## 5. Инструкция по развёртыванию и проверке

Откройте терминал в корневой папке репозитория (`ostis-ann`) и выполните следующие шаги:

### Шаг 1. Соберите и запустите контейнеры
```bash
docker compose up -d --build
```

Дождитесь завершения запуска бэкенда (`INFO: Application startup complete.` или `OSTIS ANN Unified Service is ready!`):
```bash
docker logs -f ostis-ann-unified-api
```
*(При первом запуске контейнер загружает модель эмбеддингов `all-MiniLM-L6-v2` для ChromaDB; после появления сообщения о готовности нажмите `Ctrl + C`.)*

### Шаг 2. Загрузите модели из Excel-таблиц в базы данных
После пересборки образа база `unified_rag_app.db` внутри контейнера создаётся заново. Выполните импорт таблиц `LLM`, `Embedding`, `OCR` и `VL`, а затем синхронизируйте каталог с базой знаний Агента 2:

```bash
docker exec -it ostis-ann-unified-api sh -c "pip install openpyxl pandas && python sync_llm_db.py && python sync_embedding_db.py && python sync_ocr_db.py && python sync_vl_db.py"
```

```powershell
# PowerShell:
Invoke-RestMethod -Method Post -Uri "[http://127.0.0.1:8000/api/v1/rag-designer/sync-catalog](http://127.0.0.1:8000/api/v1/rag-designer/sync-catalog)"

# Linux / macOS / Git Bash:
# curl -X POST [http://127.0.0.1:8000/api/v1/rag-designer/sync-catalog](http://127.0.0.1:8000/api/v1/rag-designer/sync-catalog)
```

### Шаг 3. Проверка работоспособности
1. **Проверка реестра кейсов OSTIS:**
   ```powershell
   Invoke-RestMethod -Uri "[http://127.0.0.1:8000/api/ostis/cases](http://127.0.0.1:8000/api/ostis/cases)"
   ```
2. **Проверка в веб-интерфейсе:**
   * Откройте `http://localhost:8080/models` и `http://localhost:8080/compare`, нажмите `Ctrl + F5` и убедитесь, что карточки моделей отображаются.
   * Откройте вкладку **«ИИ-ассистент»** (`http://localhost:8080/assistant`), нажмите `Ctrl + F5`, выберите в правой карточке *«Подсказки» → вкладка `RAG` → «Сценарий 1: RAG-ассистент на RTX 5090»* и отправьте запрос. В ответе появится карточка с 7 вкладками, а в `http://127.0.0.1:8000/api/ostis/cases` — сохранённый кейс с присвоенным `sc_addr`.