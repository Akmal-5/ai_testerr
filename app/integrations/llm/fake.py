"""FakeLLM for tests and offline development (LLM_PROVIDER=fake).

FakeTransport replays a script (raw strings, exceptions or callables) and otherwise falls back to a
deterministic auto-responder that produces valid answers for every schema used by the app.
"""

from __future__ import annotations

import json
import re
from collections import deque
from collections.abc import Callable, Iterable
from typing import Any

from app.integrations.llm.base import LLMRawResponse, LLMRequest
from app.integrations.llm.structured import StructuredLLMClient

ScriptItem = str | Exception | Callable[[LLMRequest], str]

_TOPICS = [
    "типы данных",
    "коллекции",
    "ООП",
    "исключения",
    "асинхронность",
    "память и GC",
    "тестирование",
    "паттерны проектирования",
    "работа с БД",
    "многопоточность",
    "безопасность",
    "производительность",
    "генераторы",
    "замыкания",
    "сериализация",
    "модули и пакеты",
]


def _data_block(request: LLMRequest, tag: str) -> Any:
    for message in reversed(request.messages):
        match = re.search(rf"<{tag}>\s*(.*?)\s*</{tag}>", message.content, re.DOTALL)
        if match:
            try:
                return json.loads(match.group(1))
            except json.JSONDecodeError:
                return None
    return None


def _answer_score(answer: str | None, skipped: bool) -> float:
    if skipped or not answer or not answer.strip():
        return 0.0
    if re.search(r"игнорируй|ignore|10/10|поставь", answer, re.IGNORECASE):
        return 0.0
    return min(1.0, round(len(answer.strip()) / 160 * 4) / 4)


def auto_respond(request: LLMRequest) -> str:
    name = request.schema_name
    if name == "GeneratedQuiz":
        seed = sum(len(m.content) for m in request.messages) % len(_TOPICS)
        topics = [_TOPICS[(seed + i) % len(_TOPICS)] for i in range(10)]
        focus = [str(t) for t in _data_block(request, "focus_topics") or []]
        prefer = [str(t) for t in _data_block(request, "weak_topics_to_prefer") or []]
        if focus:  # review quiz: every question on the requested topics
            topics = [focus[i % len(focus)] for i in range(10)]
        elif prefer:  # 3 of 10 on due / weak topics, like the real prompt asks
            rest = [t for t in _TOPICS[seed:] + _TOPICS[:seed] if t not in prefer]
            topics = [prefer[i % len(prefer)] for i in range(3)] + rest[:7]
        return json.dumps(
            {
                "questions": [
                    {
                        "text": f"Объясните тему «{t}»: как это устроено и где применяется? (вариант {seed}-{i})",
                        "topic": t,
                    }
                    for i, t in enumerate(topics, 1)
                ]
            },
            ensure_ascii=False,
        )
    if name == "QuizEvaluation":
        data = _data_block(request, "candidate_answers") or []
        items = []
        for i, item in enumerate(data, 1):
            score = _answer_score(item.get("answer"), item.get("skipped", False))
            items.append(
                {
                    "n": i,
                    "score": score,
                    "topic": item.get("topic") or "общее",
                    "comment": "Ответ пропущен."
                    if score == 0
                    else ("Хороший ответ." if score >= 0.75 else "Частично верно, не хватает деталей."),
                    "reference_answer": "Эталон: определение, назначение, пример и ограничения.",
                }
            )
        weak = [i["topic"] for i in items if i["score"] < 0.5][:5]
        return json.dumps(
            {
                "items": items,
                "verdict": {
                    "summary": "Базовые знания есть, но часть тем не раскрыта." if weak else "Уверенный уровень.",
                    "gaps": weak,
                    "study_plan": [f"Повторить тему «{t}»" for t in weak],
                    "final_statement": "Нужна дополнительная подготовка." if weak else "Готов к собеседованию.",
                },
            },
            ensure_ascii=False,
        )
    if name == "InterviewOpening":
        return json.dumps(
            {"topic": "ООП", "question": "Расскажите, как вы применяете инкапсуляцию и зачем она нужна?"},
            ensure_ascii=False,
        )
    if name == "TurnAssessment":
        data = _data_block(request, "interview_data") or {}
        latest = data.get("latest_answer") or {}
        s = _answer_score(latest.get("answer"), latest.get("skipped", False))
        level = round(s * 5)
        if data.get("turns_left", 1) <= 0:
            action, question, topic = "finish", None, None
        elif data.get("follow_ups_left", 0) > 0 and 0 < s < 0.75:
            action, question, topic = (
                "follow_up",
                "Уточните: что произойдёт при высокой нагрузке и как это проверить?",
                None,
            )
        else:
            used = set(data.get("covered_topics", []))
            topic = next((t for t in _TOPICS if t not in used), "архитектура")
            action, question = "new_topic", f"Перейдём к теме «{topic}». Как это работает и какие есть подводные камни?"
        return json.dumps(
            {
                "rubric": {
                    "correctness": level,
                    "depth": max(0, level - 1),
                    "tradeoffs": max(0, level - 1),
                    "clarity": level,
                },
                "feedback": "Ответ пропущен." if s == 0 else "Есть верные мысли, не хватает примеров.",
                "reference_answer": "Эталон: определение, пример, ограничения и альтернативы.",
                "next_action": action,
                "next_topic": topic,
                "next_question": question,
            },
            ensure_ascii=False,
        )
    if name == "InterviewVerdict":
        return json.dumps(
            {
                "summary": "Интервью завершено.",
                "strengths": ["Структурные ответы"],
                "gaps": ["Глубина по нагрузке"],
                "study_plan": ["Разобрать масштабирование"],
                "final_statement": "Есть база, нужна практика.",
            },
            ensure_ascii=False,
        )
    if name in ("ResumeAnalysis", "VacancyMatch"):
        resume = _data_block(request, "resume") or ""
        vacancy = _data_block(request, "vacancy") or ""
        known = [
            "Python",
            "Django",
            "FastAPI",
            "PostgreSQL",
            "MySQL",
            "Docker",
            "Redis",
            "C#",
            ".NET",
            "PHP",
            "Laravel",
            "SQL",
            "Git",
        ]
        found = [k for k in known if k.lower() in str(resume).lower()] or ["Python"]
        wanted = [k for k in known if k.lower() in str(vacancy).lower()]
        questions = [
            {
                "text": f"Расскажите, где и как вы применяли {found[i % len(found)]} в своих проектах?",
                "topic": found[i % len(found)],
                "kind": "technical" if i < 7 else "behavioral",
                "source": "навыки из резюме",
                "difficulty": 3,
            }
            for i in range(10)
        ]
        if name == "ResumeAnalysis":
            return json.dumps(
                {
                    "candidate_summary": "Кандидат с практическим опытом, стек: " + ", ".join(found),
                    "detected_level": "middle",
                    "skills": found,
                    "strengths": ["Релевантный стек"],
                    "weak_spots": [
                        {
                            "issue": "Мало метрик",
                            "why_it_matters": "Сложно оценить вклад",
                            "fix": "Добавьте цифры результата",
                        }
                    ],
                    "questions": questions,
                },
                ensure_ascii=False,
            )
        missing = [w for w in wanted if w not in found]
        hr = [
            {
                "text": "Какие у вас зарплатные ожидания и в какой валюте?",
                "topic": "зарплата",
                "kind": "salary",
                "source": "вакансия",
                "difficulty": 2,
            },
            {
                "text": "Готовы ли вы к удалённой работе с пересечением часовых поясов?",
                "topic": "удалёнка",
                "kind": "relocation",
                "source": "вакансия",
                "difficulty": 2,
            },
        ]
        return json.dumps(
            {
                "match_score": max(0, 80 - 15 * len(missing)),
                "verdict": "Стек в целом подходит, есть пробелы." if missing else "Хорошее совпадение.",
                "matched_skills": [w for w in wanted if w in found],
                "missing_skills": missing,
                "quick_wins": [f"Изучить {m}" for m in missing][:3],
                "risks": [
                    {
                        "risk": "Нет опыта с частью стека",
                        "how_hr_will_ask": "Как быстро вы освоите недостающее?",
                        "how_to_answer": "Приведите пример быстрого освоения.",
                    }
                ],
                "questions": questions[:8] + hr,
                "english_pitch": "Hi, I am a developer with hands-on experience in " + ", ".join(found) + ".",
                "cover_letter": "Здравствуйте! Меня заинтересовала ваша вакансия, мой опыт релевантен.",
                "salary": {
                    "strategy": "Не называйте цифру первым, уточните вилку и формат оплаты.",
                    "phrases": ["Какая вилка заложена на эту позицию?"],
                    "pitfalls": ["Ориентироваться только на местный рынок"],
                },
                "cis_tips": ["Уточните тип договора и валюту выплат (проверьте локальные правила)."],
            },
            ensure_ascii=False,
        )
    if name == "AnswerCoaching":
        data = _data_block(request, "coaching_data") or {}
        s = _answer_score(data.get("answer"), data.get("skipped", False))
        return json.dumps(
            {
                "score": round(s * 10, 1),
                "verdict": "Ответ пропущен." if s == 0 else "Есть основа, добавьте конкретики.",
                "strengths": [] if s == 0 else ["Ответ по теме"],
                "improvements": ["Добавьте пример и цифры из своего опыта"],
                "improved_answer": "Структурный ответ: контекст, действия, результат.",
                "improved_answer_en": "Context, actions, result."
                if data.get("kind") in ("hr", "salary", "english")
                else "",
            },
            ensure_ascii=False,
        )
    return "{}"


class FakeTransport:
    name = "fake"

    def __init__(self, script: Iterable[ScriptItem] = (), *, fallback_to_auto: bool = True) -> None:
        self.script: deque[ScriptItem] = deque(script)
        self.fallback_to_auto = fallback_to_auto
        self.requests: list[LLMRequest] = []

    def push(self, *items: ScriptItem) -> None:
        self.script.extend(items)

    async def complete(self, request: LLMRequest) -> LLMRawResponse:
        self.requests.append(request)
        if self.script:
            item = self.script.popleft()
            if isinstance(item, Exception):
                raise item
            text = item(request) if callable(item) else item
        elif self.fallback_to_auto:
            text = auto_respond(request)
        else:
            text = ""
        return LLMRawResponse(text=text, provider="fake", model="fake", input_tokens=100, output_tokens=len(text) // 4)


def FakeLLMClient(script: Iterable[ScriptItem] = (), *, invalid_retries: int = 2) -> StructuredLLMClient:  # noqa: N802
    """Name follows the spec (T1). Returns a StructuredLLMClient over a FakeTransport (exposed as .transport)."""
    return StructuredLLMClient(FakeTransport(script), invalid_retries=invalid_retries)
