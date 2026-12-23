# AI Interview Prep — backend v2

Сервис подготовки к техническим собеседованиям. Пользователь регистрируется по коду из email, выбирает язык (Python / C# / PHP) и уровень (Junior / Middle / Senior). Дальше два режима:

- **Квиз** — ИИ генерирует 10 вопросов, оценивает ответы (0–10), даёт разбор по каждому вопросу и вердикт.
- **Живой интервьюер** — диалог: после каждого ответа ИИ оценивает его по рубрике (корректность, глубина, trade-offs, ясность), задаёт уточнение или меняет тему, подстраивает сложность.

По результатам строятся карта навыков, Readiness Score, список тем на повторение и лидерборд среди подписок.

Стек: FastAPI, SQLAlchemy 2.0 async, PostgreSQL, Alembic, PyJWT, bcrypt, httpx. LLM — любой OpenAI-совместимый провайдер (Groq, OpenRouter, Together, OpenAI) или Anthropic.

## Быстрый старт без ключей

Режим `fake` работает без LLM и без почты: вопросы и оценки генерирует детерминированная заглушка, код подтверждения пишется в лог.

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env
# в .env: LLM_PROVIDER=fake, EMAIL_PROVIDER=console, SECRET_KEY=<32+ символов>, DATABASE_URL=<ваш PostgreSQL>
alembic upgrade head                                     # схема + языки и уровни
uvicorn app.main:create_app --factory --reload
```

Документация API: http://localhost:8000/docs. Проверка: `GET /health`.

## Docker

```bash
cp .env.example .env    # заполнить SECRET_KEY, LLM_*, BREVO_* (или fake / console)
docker compose up --build
```
Контейнер `app` сам применяет миграции (`alembic upgrade head`) и стартует uvicorn на порту 8000. `DATABASE_URL` для контейнера задаётся в `docker-compose.yml`.

## Настоящий LLM

Провайдер и модель задаются только в `.env`, в коде названий моделей нет:

```env
LLM_PROVIDER=openai_compat
LLM_BASE_URL=https://api.groq.com/openai/v1
LLM_MODEL=openai/gpt-oss-120b
LLM_API_KEY=gsk_...

# запасной провайдер (необязательно)
LLM_FALLBACK_PROVIDER=anthropic
LLM_FALLBACK_MODEL=claude-haiku-5-5
LLM_FALLBACK_API_KEY=sk-ant-...
```
Для OpenRouter: `LLM_BASE_URL=https://openrouter.ai/api/v1` и модель из их каталога. Если провайдер не поддерживает `response_format`, поставьте `LLM_JSON_MODE=json_object` или `none`: ответ всё равно разбирается парсером и валидируется. Почему выбраны эти значения — в [DECISIONS.md](DECISIONS.md).

## Голосовые сообщения

Пользователь может отвечать голосом, а ИИ-интервьюер говорит живым нейроголосом. Ключей дополнительно не нужно:

- распознавание речи: Whisper (`whisper-large-v3-turbo`) через тот же Groq-ключ, что и LLM (`LLM_API_KEY`);
- озвучка: нейроголоса Microsoft через `edge-tts` (бесплатно, без ключа, нужен интернет на сервере): по-русски Светлана и Дмитрий, по-английски Ava и Andrew.

Роуты: `GET /api/v1/voice/config`, `POST /api/v1/voice/transcribe` (аудио → текст), `POST /api/v1/voice/speak` (текст → MP3). Настройки: блок `VOICE_*` в `.env.example`. С `LLM_PROVIDER=fake` голос тоже работает в тестовом режиме (тишина вместо речи, текст-заглушка вместо распознавания).

## Тесты

```bash
pytest                                                    # SQLite, ~40 секунд
TEST_DATABASE_URL=postgresql+asyncpg://user:pass@localhost:5432/test_db pytest   # PostgreSQL (база будет очищена)
ruff check . && ruff format --check .
```
124 теста: парсинг ответов модели (JSON в блоке кода, текст вокруг, 9 вопросов, пустой ответ, таймаут, fallback), auth и JWT, подписки, квиз (повторная отправка, чужая сессия, prompt injection), живое интервью, карта навыков, голос (форматы, лимиты, фильтр «галлюцинаций» Whisper, очистка текста перед озвучкой). Все сценарии работают на `FakeLLMClient`.

## Тестовый клиент

`client/index.html` — одностраничный клиент для ручной проверки API и автоматических QA-сценариев:

```bash
cd client && python -m http.server 5500     # затем http://localhost:5500
```
Добавьте `http://localhost:5500` в `CORS_ORIGINS`. Во вкладке «QA-сценарии» есть кнопка «Запустить все» и экспорт отчёта в Markdown.

## Структура

```
app/
  main.py              create_app(), lifespan, обработчики ошибок, /health
  core/                settings, exceptions, errors (handlers + request id), logging, security, rate_limit, container (DI), deps
  api/v1/              тонкие роутеры: auth, reference, users, quiz, interviews, skills
  schemas/             Pydantic DTO запросов и ответов
  domain/              state machine квиза, правила интервью, события, SM-2, Readiness
  services/            сценарии: auth, users, quiz, interview, skills, progress (обработчики событий)
  repositories/        доступ к БД; db/uow.py — Unit of Work
  models/              SQLAlchemy 2.0
  integrations/llm/    base, openai_compat, anthropic, fake, decorators (retry / logging / fallback), factory, parser, schemas, prompts/
  integrations/email/  base, brevo, console
migrations/            Alembic: 0001 схема, 0002 справочники
tests/                 pytest
client/                тестовый фронт
docs/                  чек-лист багов раздела 2, отчёт по старому коду
```

## Документы

- [CHANGELOG_API.md](CHANGELOG_API.md) — что поменялось в API для клиента
- [DECISIONS.md](DECISIONS.md) — принятые решения и их причины
- [docs/BUGS_CHECKLIST.md](docs/BUGS_CHECKLIST.md) — все 29 пунктов раздела 2: что было, что стало, каким тестом проверено
- [docs/STAGE0_LEGACY_REPORT.md](docs/STAGE0_LEGACY_REPORT.md) — прогон старого кода до рефакторинга (5 PASS / 51 FAIL)
