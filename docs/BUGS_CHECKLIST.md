# Чек-лист раздела 2: статус каждого пункта

Все 29 пунктов закрыты. Колонка «Тест» указывает, где поведение проверяется (`pytest`, 92 теста, зелёные на SQLite и PostgreSQL 16).
Исходное поведение каждого бага зафиксировано в [STAGE0_LEGACY_REPORT.md](STAGE0_LEGACY_REPORT.md).

## Блокеры

| № | Было | Стало | Тест |
|---|---|---|---|
| B1 | Модель `llama-3.3-70b-versatile` отключена, `AsyncGroq` создавался при импорте | Интерфейс `LLMClient`, адаптеры `openai_compat` и `anthropic`, `FakeLLMClient`; провайдер и модель только из `.env`; клиент создаётся лениво в `Container`; таймаут, ретраи, fallback | `test_llm.py`, `test_app.py::test_no_llm_model_names_in_code` |
| B2 | `strip("`")` оставлял слово `json`, генерация без try/except | `ResponseParser`: JSON из ```json, из текста вокруг, со скобками в строках; Pydantic-валидация; 2 повтора с подсказкой; `LLMInvalidResponseError` → 502 | `test_extract_json_*`, `test_llm_reply_in_markdown_fence`, `test_llm_reply_with_text_around_json` |
| B3 | `KeyError`, `UnboundLocalError: q`, 9 вопросов нельзя завершить | Схема `GeneratedQuiz`: ровно 10 уникальных; при несоответствии повтор генерации; id сессии берётся из объекта | `test_nine_questions_trigger_regeneration`, `test_empty_and_invalid_model_replies_give_clean_502` |
| B4 | Эндпоинт ответов возвращал `null`, `score` всегда 0 | Возвращается `QuizResultOut`: оценка, разбор по каждому вопросу, эталон, структурный вердикт; `total_score` и статус сохраняются | `test_submit_returns_result_and_backend_computes_total` |
| B5 | `requirements.txt` в UTF-16, ~70 пакетов | UTF-8, 11 прямых зависимостей, `pyproject.toml`, `requirements.lock` | `pip install -r requirements.txt` в чистом venv |
| B6 | `UnboundLocalError` и 500 для несуществующего id | Один `UserService`, читает `User` напрямую, `NotFoundError` → 404 | `test_public_profile_has_no_email_and_404` |
| B7 | Прогресс по (user, language), очки в чужой уровень, «пустая» строка | Ключ (user, language, level), race-safe upsert, без пустой строки; лучший / средний / последний результат | `test_progress_per_level_best_and_average`, `test_full_registration_flow` |
| B8 | bcrypt 5 падал на >72 байт, минимума нет | Валидатор 8–72 **байта** (кириллица = 2 байта), понятное сообщение | `test_password_length_in_bytes`, `test_password_exactly_72_bytes_works` |

## Высокий приоритет

| № | Было | Стало | Тест |
|---|---|---|---|
| H1 | Ответы в чужую сессию (IDOR) | `PermissionDeniedError` → 403 для квиза и интервью | `test_foreign_session_is_forbidden`, `test_owner_only_and_early_finish_without_answers` |
| H2 | Повторы накручивали очки, чужие id игнорировались | State machine `CREATED → IN_PROGRESS → EVALUATING → EVALUATED / EXPIRED / FAILED`; приём один раз (409); ровно 10 id этой сессии без дублей (422); блокировка строки на PostgreSQL | `test_answers_accepted_only_once`, `test_answers_must_match_the_session_questions`, `test_expired_session_cannot_be_answered` |
| H3 | Нет rate limit | Регистрация: по IP и по email; повтор кода: по email; логин: блокировка после 5 ошибок и лимит по IP; квиз и интервью: дневные квоты в БД | `test_register_rate_limit_per_email`, `test_login_lockout_after_failures`, `test_daily_quota`, `test_interview_daily_limit` |
| H4 | Ответы в system prompt, `total_score` от модели | Ответы — JSON-данные в user-сообщении внутри `<candidate_answers>`, `</` экранируется; сумму считает backend, пропуск всегда 0; оценка при temperature ≤ 0.2 | `test_answers_go_to_user_message_as_data_not_system_prompt`, `test_skipped_answers_get_zero_even_if_model_gives_points` |
| H5 | `SECRET_KEY` мог быть None, CORS `*`, токен 2 недели, пользователь не проверялся, python-jose | pydantic-settings с проверкой на старте (ключ ≥ 32 символов, `*` запрещён); PyJWT; access 30 мин + refresh с ротацией и отзывом; существование пользователя проверяется | `test_settings_are_validated_on_startup`, `test_tokens_are_checked`, `test_refresh_rotation_and_reuse`, `test_cors_whitelist` |
| H6 | Ник не резервировался в черновиках, `random`, 400 вместо 409 | Ник и email уникальны и в черновиках; `IntegrityError` → 409; код через `secrets`, хранится HMAC-хеш; фоновая очистка просроченных | `test_username_reserved_between_pending_registrations`, `test_code_is_random_and_stored_hashed` |
| H7 | Ответ Brevo не проверялся | `EmailSender` (adapter): общий `httpx` клиент, таймаут, проверка статуса, `EmailDeliveryError` → 502 с честным сообщением; отправитель в настройках | `test_email_failure_is_reported_honestly` |
| H8 | Разные сообщения при логине, синхронный bcrypt, нет защиты от перебора | Одно сообщение «Неверный логин или пароль»; одинаковое время (dummy hash); bcrypt в threadpool; временная блокировка | `test_login_errors_do_not_reveal_which_part_is_wrong`, `test_login_lockout_after_failures` |
| H9 | Чужой профиль отдавал email | DTO `MyProfile` (с email) и `PublicProfile` (без) | `test_public_profile_has_no_email_and_404` |
| H10 | `IntegrityError` при подписке на несуществующего, нет уникальности | Проверка существования (404), `UniqueConstraint` + индекс + `CHECK` «не на себя», `IntegrityError` → 409 | `test_follow_rules` |

## Средний приоритет

| № | Было | Стало | Тест |
|---|---|---|---|
| M1 | `HTTPException` в сервисах, разные форматы ошибок | Иерархия `AppError`; handlers в одном месте; `{"error": {code, message, request_id}}` для всех ошибок, включая 404/405/422 и необработанные 500; детали 5xx только в логах | `test_error_format_and_request_id`, `test_unhandled_exception_is_hidden` |
| M2 | Нет слоёв и паттернов | api → services → repositories → models; Repository + Unit of Work, Strategy + Factory (LLM, Readiness, сложность интервью), Adapter (LLM, Brevo), Decorator (retry, логирование, fallback), State (квиз, интервью), Observer (события `QuizCompleted`, `InterviewFinished`), DI через `Depends` | структура `app/` |
| M3 | `create_all` на старте, `on_event`, `String(10)`, naive datetime, транзакция во время LLM | Alembic (схема + сиды отдельной миграцией), `lifespan`, `String(100)`, `UTCDateTime` (naive запрещён), commit до и после вызова модели | `alembic upgrade/downgrade/check` на PostgreSQL |
| M4 | N+1, нет ORDER BY (сессии дублировались), 404 на пустой список, нет пагинации | Один запрос + `selectinload`, `ORDER BY evaluated_at DESC, id DESC`, `limit/offset`, только `EVALUATED`, пустой список — `[]` | `test_history_only_evaluated_sorted_paginated` |
| M5 | Ключ `user_followers`, `{message}` вместо списка, дубли схем | `Page[T]`: `{items, total, limit, offset}` для всех списков; дубли схем удалены | `test_lists_are_uniform_and_paginated` |
| M6 | Опечатки и PascalCase | `QuizQuestion`, `Subscription`, `PendingRegistration`, `language`, `sessions_count`, `verdict`; snake_case; `ruff check` и `ruff format` чистые | `ruff check app tests migrations` |
| M7 | Нет логов, тестов, Docker, health, README, версий API | JSON-логи с `request_id` и заголовок `X-Request-ID`; 92 теста; Dockerfile + compose; `/health` (503 при недоступной БД); префикс `/api/v1`; README | `test_health`, `test_error_format_and_request_id` |
| M8 | `ilike` принимал `%` и `_`, нет лимита | Экранирование wildcard, минимум 2 символа, `limit/offset`, сортировка, себя не показывает | `test_search_escapes_wildcards` |
| M9 | temperature 0.5 при оценке, `max_tokens=2048`, повторы вопросов, вердикт строкой | Оценка 0.1, `max_tokens` 8000 (настраивается), недавние вопросы пользователя передаются модели, вердикт — структура `summary / gaps / study_plan / final_statement` | `test_recent_questions_are_sent_to_avoid_repeats` |
| M10 | Лишнее поле `question`, дефолтная фраза вместо пустого ответа | Явный `skipped: bool`; пустой ответ нормализуется в `skipped=true`, `answer=null`; лишние поля игнорируются | `test_empty_answer_is_normalised_to_skipped` |
| M11 | online / offline | В присланном коде этих полей не было ни в БД, ни в схемах, ни в эндпоинтах; в новых моделях и DTO их нет, тест проверяет отсутствие в публичном профиле | `test_public_profile_has_no_email_and_404` |
