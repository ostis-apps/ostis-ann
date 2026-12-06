import re
from typing import Any
from openai import OpenAI
from app.domain.interfaces import ILLMProvider
from app.domain.schemas import (
    AssistantProjectRequest,
    ClarificationQuestion,
    HardwareProfile,
    LLMRequirementExtraction,
)


class OpenAICompatibleRequirementsAdapter(ILLMProvider):
    def __init__(
        self,
        api_key: str,
        base_url: str,
        model: str,
        use_mock: bool = True,
        timeout_seconds: float = 30.0,
    ) -> None:
        self._api_key = api_key
        self._base_url = base_url
        self._model = model
        self._use_mock = use_mock
        self._timeout_seconds = timeout_seconds

    def extract_requirements(
        self,
        request: AssistantProjectRequest,
        hardware: HardwareProfile,
        rules: dict[str, Any],
    ) -> LLMRequirementExtraction:
        if self._use_mock:
            return self._heuristic_structured_extraction(request, hardware, rules)

        client = OpenAI(
            api_key=self._api_key,
            base_url=self._base_url,
            timeout=self._timeout_seconds,
        )
        system_prompt = (
            "Вы — Агент 1 (Аналитик требований) интеллектуальной среды проектирования ИИ-ассистентов. "
            "Проанализируйте весь диалог с пользователем и профиль оборудования. "
            "Извлеките из текста задачи и сообщений пользователя: "
            "language (ISO 639-1: ru, en, de и т.д.), domain (general, code, technical, medical), "
            "privacy_required (bool), max_context_length (int > 0), parallel_sessions (1..64), "
            "priority_quality, priority_speed, priority_memory (1..5), allow_cpu_offload (bool), "
            "а также параметры оборудования из текста: gpu_name, gpu_count, vram_gb, ram_gb, cpu, os, cpu_only (bool). "
            "Если пользователь в более позднем сообщении изменил оборудование (например, перенос на RTX 4090), "
            "используйте актуальные значения из последнего сообщения. "
            "Если язык, домен, GPU/CPU-режим или объём RAM не указаны ни в одном сообщении, добавьте "
            "критичные вопросы в missing_critical_info."
        )
        history_block = (
            "\n".join(f"- {msg}" for msg in request.chat_history)
            if request.chat_history
            else request.task_description
        )
        user_content = (
            f"История сообщений пользователя:\n{history_block}\n"
            f"Уточнения: {request.user_clarifications}\n"
            f"Текущий профиль оборудования: {hardware.model_dump_json()}"
        )
        completion = client.beta.chat.completions.parse(
            model=self._model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_content},
            ],
            response_format=LLMRequirementExtraction,
            temperature=0.0,
        )
        parsed = completion.choices[0].message.parsed
        if parsed is None:
            raise ValueError("LLM не вернула валидный Structured Output")
        return parsed

    def _parse_single_message(
        self,
        text: str,
        rules: dict[str, Any],
    ) -> dict[str, Any]:
        low = f" {text.lower()} "
        parsed: dict[str, Any] = {}

        if any(w in low for w in ["русск", "русскоязыч", " ru ", "на ru", "по-русски"]):
            parsed["language"] = "ru"
        elif any(w in low for w in ["англ", "english", " en ", "на en", "по-английски"]):
            parsed["language"] = "en"
        elif any(w in low for w in ["немецк", "german", " de "]):
            parsed["language"] = "de"
        elif any(w in low for w in ["мультиязыч", "multilingual"]):
            parsed["language"] = "multilingual"

        for dom_name in ["code", "technical", "medical", "general"]:
            keywords = rules.get("domain_keywords", {}).get(dom_name, [])
            if any(kw in low for kw in keywords):
                parsed["domain"] = dom_name
                break

        if any(
            w in low
            for w in ["внешние api разрешены", "допускаются облачные", "облачный api", "не строго"]
        ):
            parsed["privacy_required"] = False
        elif any(
            w in low
            for w in ["локальн", "нельзя передавать", "приватн", "закрыт", "внутренн"]
        ):
            parsed["privacy_required"] = True

        word_numbers = {
            "один": 1,
            "одной": 1,
            "одного": 1,
            "два": 2,
            "двух": 2,
            "три": 3,
            "трех": 3,
            "трёх": 3,
            "четыре": 4,
            "четырех": 4,
            "четырёх": 4,
            "пять": 5,
            "пяти": 5,
            "десять": 10,
            "десяти": 10,
        }
        for word, val in word_numbers.items():
            if word in low and any(k in low for k in ["параллельн", "сесси", "пользовател"]):
                parsed["parallel_sessions"] = val
                break
        digit_match = re.search(r"(\d+)\s*(?:параллельн|сесси|пользовател)", low)
        if digit_match:
            parsed["parallel_sessions"] = int(digit_match.group(1))
        if "снижение параллелизма" in low:
            parsed["reduce_parallelism"] = True

        ctx_m_match = re.search(r"\b(\d+)\s*[mм]\s*(?:токен|контекст)", low)
        ctx_k_match = re.search(r"\b(\d+)\s*[kк]\b", low)
        ctx_exact = re.search(
            r"\b(512|1024|2048|4096|8192|16384|32768|65536|131072|262144|1048576)\b",
            low,
        )
        if ctx_m_match:
            parsed["max_context_length"] = int(ctx_m_match.group(1)) * 1024 * 1024
        elif ctx_k_match:
            parsed["max_context_length"] = int(ctx_k_match.group(1)) * 1024
        elif ctx_exact:
            parsed["max_context_length"] = int(ctx_exact.group(1))

        if "приоритет качество" in low or "качество ответа" in low:
            parsed["priority_quality"] = 5
        if "интерактивной скорости" in low or "быстр" in low:
            parsed["priority_speed"] = 4

        if any(
            phrase in low
            for phrase in ["без cpu", "без использования cpu", "только gpu", "не использовать cpu"]
        ):
            parsed["allow_cpu_offload"] = False
        elif any(
            phrase in low
            for phrase in [
                "использование cpu",
                "перенос на cpu",
                "cpu для embedding",
                "cpu для reranker",
                "cpu offload",
                "допускается cpu",
                "разрешить cpu",
                "вынести embedding",
                "вынести reranker",
                "на cpu",
            ]
        ):
            parsed["allow_cpu_offload"] = True

        if any(
            phrase in low
            for phrase in [
                "без видеокарты",
                "видеокарта отсутствует",
                "нет видеокарты",
                "без gpu",
                "нет gpu",
                "только на cpu",
                "только cpu",
                "cpu-only",
                "cpu only",
            ]
        ):
            parsed["cpu_only"] = True
            parsed["gpu_name"] = None
            parsed["gpu_count"] = 0
            parsed["vram_gb"] = 0.0
            parsed["allow_cpu_offload"] = True
        else:
            gpu_match = re.search(
                r"\b((?:nvidia\s+(?:geforce\s+)?)?(?:rtx\s*\d{4}(?:\s*(?:ti|super|ada))?|gtx\s*\d{4}(?:\s*ti)?|a100|h100|h200|l40s?|l4|t4|v100|a6000|a5000|a4000|rx\s*\d{4}(?:\s*xt)?))\b",
                text,
                re.IGNORECASE,
            )
            if gpu_match:
                raw_gpu = re.sub(r"\s+", " ", gpu_match.group(1)).strip()
                parsed["cpu_only"] = False
                parsed["gpu_name"] = raw_gpu
                parsed["gpu_count"] = 1

                cnt_match = re.search(
                    r"(\d+)\s*(?:x|х|шт\.?)?\s*(?:gpu|видеокарт|rtx|a100|h100|l40)",
                    low,
                )
                if cnt_match:
                    parsed["gpu_count"] = max(1, int(cnt_match.group(1)))

        vram_match = re.search(
            r"(\d+(?:[.,]\d+)?)\s*(?:гб|gb|гигабайт\w*)\s*(?:vram|видеопамят\w*)",
            low,
        ) or re.search(
            r"(?:vram|видеопамят\w*)\s*[:=-]?\s*(\d+(?:[.,]\d+)?)\s*(?:гб|gb)?",
            low,
        )
        if not vram_match and parsed.get("gpu_name"):
            gpu_inline_vram = re.search(
                r"(?:rtx|gtx|a100|h100|h200|l40s?|l4|t4|v100|a\d{4}|rx)\s*[a-z0-9\s-]{1,15}?(?:на\s+|с\s+|,\s*|\(\s*)(\d+(?:[.,]\d+)?)\s*(?:гб|gb)\b(?!\s*(?:ram|озу|оператив))",
                low,
            )
            if gpu_inline_vram:
                vram_match = gpu_inline_vram

        if vram_match:
            parsed["vram_gb"] = float(vram_match.group(1).replace(",", "."))
        elif parsed.get("gpu_name"):
            known_gpus = rules.get("known_gpus", {})
            for known_name, expected_vram in known_gpus.items():
                if known_name.lower() in parsed["gpu_name"].lower():
                    parsed["vram_gb"] = float(expected_vram)
                    break

        ram_match = re.search(
            r"(\d+(?:[.,]\d+)?)\s*(?:гб|gb|гигабайт\w*)\s*(?:ram|озу|оперативн\w*\s*памят\w*|системн\w*\s*памят\w*)",
            low,
        ) or re.search(
            r"(?:ram|озу|оперативн\w*\s*памят\w*)\s*[:=-]?\s*(\d+(?:[.,]\d+)?)\s*(?:гб|gb)?",
            low,
        )
        if ram_match:
            parsed["ram_gb"] = float(ram_match.group(1).replace(",", "."))

        if any(w in low for w in ["ubuntu", "debian", "centos", "linux", "линукс"]):
            parsed["os"] = "Linux"
        elif any(w in low for w in ["windows", "виндовс", "win11", "win10"]):
            parsed["os"] = "Windows"
        elif any(w in low for w in ["macos", "mac os"]):
            parsed["os"] = "macOS"

        cpu_match = re.search(
            r"\b((?:amd\s+)?ryzen\s+\d(?:\s+\w+)?|(?:intel\s+)?core\s+i\d(?:-\w+)?|(?:amd\s+)?epyc(?:\s+\w+)?|(?:intel\s+)?xeon(?:\s+\w+)?|apple\s+m\d(?:\s+\w+)?)\b",
            text,
            re.IGNORECASE,
        )
        if cpu_match:
            parsed["cpu"] = re.sub(r"\s+", " ", cpu_match.group(1)).strip()

        return parsed

    def _heuristic_structured_extraction(
        self,
        request: AssistantProjectRequest,
        hardware: HardwareProfile,
        rules: dict[str, Any],
    ) -> LLMRequirementExtraction:
        messages = (
            list(request.chat_history)
            if request.chat_history
            else [request.task_description]
        )

        merged: dict[str, Any] = {}
        for msg in messages:
            if not msg or not msg.strip():
                continue
            step_data = self._parse_single_message(msg, rules)
            reduce_par = step_data.pop("reduce_parallelism", False)
            if step_data.get("gpu_name") and "vram_gb" not in step_data:
                merged["vram_gb"] = 0.0
            merged.update(step_data)
            if reduce_par:
                cur_sess = merged.get("parallel_sessions", rules["defaults"]["parallel_sessions"])
                if cur_sess > 2:
                    merged["parallel_sessions"] = max(1, cur_sess // 2)

        clar = request.user_clarifications or {}
        if clar.get("language"):
            merged["language"] = clar["language"].strip().lower()
        if clar.get("domain"):
            merged["domain"] = clar["domain"].strip().lower()
        if "privacy_required" in clar:
            val = clar["privacy_required"].strip().lower()
            merged["privacy_required"] = val not in {"false", "0", "no", "нет"}
        if "parallel_sessions" in clar:
            m_sess = re.search(r"\d+", clar["parallel_sessions"])
            if m_sess:
                merged["parallel_sessions"] = int(m_sess.group(0))
        if "max_context_length" in clar:
            m_ctx = re.search(r"\d+", clar["max_context_length"])
            if m_ctx:
                merged["max_context_length"] = int(m_ctx.group(0))

        language = merged.get("language")
        domain = merged.get("domain")
        privacy_required = merged.get("privacy_required", True)
        sessions = merged.get("parallel_sessions", rules["defaults"]["parallel_sessions"])
        context_len = merged.get("max_context_length", rules["defaults"]["max_context_length"])
        p_quality = merged.get("priority_quality", rules["defaults"]["priority_quality"])
        p_speed = merged.get("priority_speed", rules["defaults"]["priority_speed"])
        p_memory = merged.get("priority_memory", rules["defaults"]["priority_memory"])

        effective_vram = merged.get("vram_gb", hardware.vram_gb)
        if 0 < effective_vram <= 24:
            p_memory = max(p_memory, 4)

        allow_cpu_offload = merged.get("allow_cpu_offload")
        if allow_cpu_offload is None:
            allow_cpu_offload = hardware.allow_cpu_offload

        missing: list[ClarificationQuestion] = []
        if not language:
            missing.append(
                ClarificationQuestion(
                    field_name="language",
                    question="Уточните целевой язык документов и ответов ассистента (например: русский или английский).",
                    importance="critical",
                    reason_rule_id="RULE_MISSING_LANGUAGE",
                )
            )
        if not domain:
            missing.append(
                ClarificationQuestion(
                    field_name="domain",
                    question="Укажите предметную область документов (общая, техническая документация, разработка кода или медицина).",
                    importance="critical",
                    reason_rule_id="RULE_MISSING_DOMAIN",
                )
            )

        return LLMRequirementExtraction(
            language=language,
            domain=domain,
            privacy_required=privacy_required,
            max_context_length=context_len,
            parallel_sessions=sessions,
            priority_quality=p_quality,
            priority_speed=p_speed,
            priority_memory=p_memory,
            allow_cpu_offload=allow_cpu_offload,
            gpu_name=merged.get("gpu_name"),
            gpu_count=merged.get("gpu_count"),
            vram_gb=merged.get("vram_gb"),
            ram_gb=merged.get("ram_gb"),
            cpu=merged.get("cpu"),
            os=merged.get("os"),
            cpu_only=merged.get("cpu_only"),
            missing_critical_info=missing,
            extraction_rationale=(
                f"Извлечены параметры: language={language}, domain={domain}, "
                f"sessions={sessions}, max_context_length={context_len}, "
                f"gpu={merged.get('gpu_name')}, vram={merged.get('vram_gb')}, ram={merged.get('ram_gb')}."
            ),
        )