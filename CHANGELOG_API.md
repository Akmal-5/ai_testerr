# CHANGELOG_API — изменения контракта для клиента

Версия 2.0.0. Все пути теперь под префиксом `/api/v1`. Тестовый клиент `client/index.html` уже переведён на новый контракт (профиль «backend v2»).

## Общее

- **Ошибки** всегда в одном формате, HTTP-статус соответствует смыслу:
  ```json
  {"error": {"code": "CONFLICT", "message": "Ответы на эту сессию уже приняты и оценены", "request_id": "3f9c…", "details": {...}}}
  ```
  Коды: `VALIDATION_ERROR` (422), `AUTHENTICATION_ERROR` (401), `PERMISSION_DENIED` (403), `NOT_FOUND` (404), `CONFLICT` (409), `RATE_LIMIT` (429, есть заголовок `Retry-After`), `LLM_ERROR` / `LLM_INVALID_RESPONSE` / `EMAIL_DELIVERY_FAILED` (502), `INTERNAL_ERROR` (500). Было: `{"detail": "..."}` или текст.
- **Списки** всегда `{"items": [...], "total": N, "limit": 20, "offset": 0}`, пустой список — `items: []`. Параметры `?limit=1..100&offset=`. Было: `{"user_followers": [...]}`, `{"found_users": [...]}`, `{"message": "..."}`, 404.
- **Заголовок `X-Request-ID`** приходит в каждом ответе; можно передать свой.
- **Даты** в ISO 8601 с часовым поясом UTC.
- Новый эндпоинт `GET /health`.

## Auth

| Было | Стало | Изменения |
|---|---|---|
| `POST /auth/register/` → 201 `{message}` | `POST /api/v1/auth/register` → **202** `{message, expires_in}` | Ник: 3–32 символа `[A-Za-z0-9_.-]`; пароль 8–72 байта; конфликты — 409 |
| `POST /auth/checkode_mail/` → `{message}` | `POST /api/v1/auth/verify` → **201** `{access_token, refresh_token, token_type, expires_in}` | Сразу выдаёт токены; код — 6 цифр |
| — | `POST /api/v1/auth/resend-code` `{email}` | Новый |
| `POST /auth/login/` → `{token}` | `POST /api/v1/auth/login` `{username, password}` → `{access_token, refresh_token, token_type, expires_in}` | `username` — ник или email; ошибка всегда «Неверный логин или пароль» |
| — | `POST /api/v1/auth/refresh` `{refresh_token}` | Новый, ротация: старый refresh больше не работает |
| — | `POST /api/v1/auth/logout` `{refresh_token}` | Новый |

Access-токен живёт 30 минут (было 2 недели). В нём только `sub` (id), `type`, `iat`, `exp`; ника больше нет.

## Справочники

| Было | Стало |
|---|---|
| `GET /all/languages/` → `[{language_id, language_name}]` | `GET /api/v1/reference/languages` → `[{id, name}]` |
| `GET /all/levels/` → `[{level_id, level_name}]` | `GET /api/v1/reference/levels` → `[{id, name}]` |

## Пользователи

| Было | Стало |
|---|---|
| `GET /user/profile/` → `{user_data: {user_name, user_email, user_follower_count, user_following_count, user_progress}}` | `GET /api/v1/users/me` → `{id, username, email, created_at, followers_count, following_count, progress}` |
| `GET /user/{id}` (с email) | `GET /api/v1/users/{id}` → то же **без email** + `is_following` |
| `GET /user/search/{nickname}` | `GET /api/v1/users/search?q=…` (минимум 2 символа, `%` и `_` ищутся буквально) |
| `POST /user/{id}/follow` | `POST /api/v1/users/{id}/follow` → 201 `{message}`; на себя — 422, на несуществующего — 404, повтор — 409 |
| `DELETE /user/{id}/follow` | `DELETE /api/v1/users/{id}/follow` → **204**; если не подписаны — 404 |
| `GET /user/followers` (только свои) | `GET /api/v1/users/{id}/followers` (любого пользователя) |
| `GET /user/following` | `GET /api/v1/users/{id}/following` |

Элемент прогресса: `{language_id, language, level_id, level, sessions_count, best_score, avg_score, last_score}`. Было: `{prog_lang, level, points, comleted_teste}`.
Элемент списка пользователей: `{id, username}` (было `{user_id, username}`).

## Квиз

| Было | Стало |
|---|---|
| `POST /quiz/question_ai/` → `{quiz_session_id, quiz_question: [{question_id, question}]}` | `POST /api/v1/quiz/sessions` → 201 `{session_id, status, language, level, created_at, questions: [{id, position, text, topic}]}` |
| `POST /quiz/answer_user/` `{session_id, answers: [{question_id, question, answer}]}` → `null` | `POST /api/v1/quiz/sessions/{id}/answers` `{answers: [{question_id, answer, skipped}]}` → результат (ниже) |
| — | `GET /api/v1/quiz/sessions/{id}` — сессия и результат |
| `GET /quiz/get_allsessions/` (404 если пусто) | `GET /api/v1/quiz/history` → `Page` из `{session_id, language, level, total_score, status, created_at, evaluated_at}` |

Результат ответов:
```json
{
  "session_id": 12, "status": "EVALUATED", "language": "Python", "level": "Junior",
  "total_score": 6.75, "max_score": 10,
  "items": [{"question_id": 101, "position": 1, "question": "...", "topic": "asyncio", "answer": "...",
             "skipped": false, "score": 0.75, "comment": "...", "reference_answer": "..."}],
  "verdict": {"summary": "...", "gaps": ["..."], "study_plan": ["..."], "final_statement": "..."},
  "created_at": "...", "evaluated_at": "..."
}
```
- Нужны ответы ровно на 10 вопросов этой сессии без дублей, иначе 422 с `details: {missing, foreign, duplicates}`.
- Ответы принимаются один раз: повтор — 409. Чужая сессия — 403. Истёкшая — 409.
- Пустой ответ или `skipped: true` — честный 0. Поле `question` в элементах ответа больше не нужно (если прислать, оно игнорируется).
- Дневной лимит квизов — 429.

## Новое: живой интервьюер

- `POST /api/v1/interviews` `{language_id, level_id, mode: "training"|"exam", policy: "adaptive"|"steady", max_turns: 3..15}` → 201 шаг интервью
- `POST /api/v1/interviews/{id}/answer` `{answer, skipped}` → шаг: `{interview_id, status, mode, turns_used, max_turns, feedback, next_question, finished, result}`
- `POST /api/v1/interviews/{id}/finish` — досрочное завершение → результат
- `GET /api/v1/interviews/{id}/result` — результат: `overall_score` 0–10, `rubric_avg` по осям `correctness / depth / tradeoffs / clarity` (0–5), ходы с оценками и эталонами, вердикт `{summary, strengths, gaps, study_plan, final_statement}`
- `GET /api/v1/interviews` — мои интервью (`Page`)

В режиме `exam` `feedback` равен `null`, а оценки в `result` появляются только после завершения.

## Новое: навыки

- `GET /api/v1/me/skills?language_id=` — темы от слабых к сильным: `{language_id, topic, mastery (0–100), attempts, last_score, next_review_at, due}`
- `GET /api/v1/me/readiness?language_id=&level_id=` — `{percent, label, components, best_score, avg_score, sessions, topics_known, weakest_topics, ...}`
- `GET /api/v1/drill/today?language_id=` — темы, которые пора повторить сегодня
- `GET /api/v1/leaderboard?language_id=` — я и мои подписки: `{rank, user_id, username, best_score, mastery, is_me}`

## Новое: голос

- `GET /api/v1/voice/config` (без входа) → `{stt_enabled, tts_enabled, tts_languages: ["ru","en"], voices: ["female","male"], max_audio_seconds, max_audio_bytes, max_tts_chars}`. Если `stt_enabled`/`tts_enabled` = false, клиент прячет кнопки голоса.
- `POST /api/v1/voice/transcribe` (multipart): `file` (m4a/aac/mp3/wav/ogg/opus/webm/flac, до 10 МБ и 180 с), `language` = `ru | en | auto`, `hint` (необязательно, до 1000 символов: текст вопроса, помогает распознать термины) → `{text, language, duration}`. Пустая или слишком тихая запись → 422.
- `POST /api/v1/voice/speak` JSON `{text (1..8000), language: "ru"|"en", voice: "female"|"male"}` → `audio/mpeg` (MP3). Блоки кода в тексте не зачитываются. Одинаковый текст кешируется на сервере.
- Ошибка внешнего голосового сервиса: 502 `VOICE_ERROR`. Лимиты: 120 распознаваний и 400 озвучек в час на пользователя (429 `RATE_LIMIT`).

## Изменено: повторение тем (spaced repetition)

Все изменения обратно совместимы: новые поля необязательные, старые вызовы работают как раньше.

- `POST /api/v1/quiz/sessions` принимает необязательное поле `topics: list[str]` (до 5 тем, каждая 1–120 символов,
  пробелы по краям обрезаются, повторы убираются). Это квиз-повторение: **все 10 вопросов** только по этим темам,
  поровну между ними и с разных сторон (определение, устройство, подводные камни, сравнение, практика).
  Если тема уже есть на карте навыков пользователя в другом написании («замыкания в python»), берётся его метка («Замыкания»).
  Дневной лимит `QUIZ_DAILY_LIMIT` действует как обычно. Без `topics` поведение прежнее.
- Обычный квиз теперь знает карту навыков: 3 из 10 вопросов по темам, которые пора повторить
  (если таких нет, по 3 самым слабым), остальные разнообразные. Метки известных тем повторяются символ в символ.
- `GET /api/v1/drill/today`: новое поле `weakest: SkillOut[]` (по умолчанию `[]`). Заполняется, только когда `due_count == 0`:
  до 5 самых слабых тем, чтобы предложить «потренировать слабое». Текст `tip` обновлён.
- Интервалы повторения: плохой ответ (оценка < 0.6) возвращает тему через **6 часов** (было: через 1 день).
  Первый хороший ответ: 1 день, дальше 6 дней и `interval × ease`, как раньше.
- Ключ темы устойчивее: регистр, лишние пробелы, знаки препинания, «ё/е» и название языка («… в Python») не создают новую тему.
  Старые строки `topic_key` подхватываются и переводятся на новый ключ при следующей попытке; миграция БД не нужна.
- Интервью: первый и следующие вопросы предпочитают темы, которые пора повторить, затем самые слабые
  (раньше слабые темы передавались, но промпт их не учитывал).
- Промпты: `quiz_generate.v2`, `interview_start.v2`, `interview_turn.v2` (v1 оставлены в репозитории). Квиз хранит `prompt_version = "v2"`.

