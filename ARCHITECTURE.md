# Архитектура проекта «Вариантик» — ИИ-генератор вариантов заданий

## 1. Обзор

Проект представляет собой веб-сервис для учителей, позволяющий автоматически генерировать множественные варианты школьных заданий с сохранением типа, сложности и дидактической цели. Учитель загружает эталонное задание, настраивает параметры вариации — и получает готовый комплект из 2–10 вариантов с возможностью экспорта в PDF/DOCX.

---

## 2. Технологический стек

| Уровень | Технология | Версия |
|---------|-----------|--------|
| **Frontend** | Vue 3 (Composition API, `<script setup>`) | 3.5+ |
| **Сборка** | Vite | 6.0+ |
| **Математика** | KaTeX | 0.17 |
| **Backend** | Python / FastAPI | 3.12 |
| **Сервер** | Uvicorn (ASGI) | — |
| **Валидация** | Pydantic v2 + pydantic-settings | — |
| **LLM-клиент** | httpx (async) + LangChain structured output / OpenAI-compatible API / GigaChat | — |
| **БД** | SQLite (файл `app.db`) | — |
| **Экспорт** | python-docx (DOCX), reportlab (PDF) | — |
| **Парсинг файлов** | PyPDF2, zipfile, pytesseract + Pillow (OCR) | — |
| **Авторизация** | JWT (python-jose + passlib[bcrypt]) | — |
| **Structured output** | langchain + langchain-openai | — |

---

## 3. Высокоуровневая архитектура

```
┌─────────────────────────────────────────────────────────────┐
│                      Браузер учителя                         │
│  ┌──────────────┐  ┌──────────────┐  ┌────────────────────┐ │
│  │  TaskForm     │  │  ResultView   │  │  SettingsPanel     │ │
│  │  (ввод/файлы) │  │  (варианты)   │  │  (параметры)       │ │
│  └──────┬───────┘  └──────┬───────┘  └────────┬───────────┘ │
│         │                 │                    │              │
│  ┌──────┴─────────────────┴────────────────────┴───────────┐ │
│  │                    App.vue (корень)                      │ │
│  │                    api.js (fetch-обёртки)                │ │
│  └──────────────────────────┬──────────────────────────────┘ │
└─────────────────────────────┼────────────────────────────────┘
                              │ HTTP (CORS localhost:5173 ↔ :8000)
┌─────────────────────────────┼────────────────────────────────┐
│                      FastAPI Backend                          │
│  ┌──────────────────────────┴──────────────────────────────┐ │
│  │                    main.py (роутинг)                     │ │
│  ├────────────┬────────────┬────────────┬──────────────────┤ │
│  │ llm_client │ file_parser│ validator  │ export_service   │ │
│  │ (LLM/mock) │ (PDF/DOCX/ │ (проверка │ (DOCX/PDF)       │ │
│  │            │  TXT/OCR)  │  качества) │                  │ │
│  ├────────────┼────────────┼────────────┼──────────────────┤ │
│  │ prompts.py │ comparison │ math_check │ gigachat_client  │ │
│  │ (промпты)  │ (матрица   │ (проверка  │ (OAuth GigaChat) │ │
│  │            │  сравнения)│  ответов)  │                  │ │
│  ├────────────┼────────────┼────────────┼──────────────────┤ │
│  │ json_parser│ semantic_  │ auth.py    │ auth_schemas.py  │ │
│  │ (Pydantic  │ diff.py    │ (JWT)      │ (login/reg)      │ │
│  │  fallback) │            │            │                  │ │
│  ├────────────┴────────────┴────────────┴──────────────────┤ │
│  │               database.py (SQLite CRUD)                 │ │
│  │               schemas.py  (Pydantic модели)             │ │
│  │               config.py   (настройки из .env)           │ │
│  └─────────────────────────────────────────────────────────┘ │
└──────────────────────────────────────────────────────────────┘
                              │
                   ┌──────────┴──────────┐
                   │   SQLite (app.db)    │
                   │  generations         │
                   │  library_tasks       │
                   │  users               │
                   │  daily_token_usage   │
                   └─────────────────────┘
                              │
                   ┌──────────┴──────────┐
                   │   LLM Provider       │
                   │  • mock (default)    │
                   │  • OpenAI-compat.    │
                   │  • GigaChat (OAuth)  │
                   └─────────────────────┘
```

---

## 4. Структура каталогов

```
hackathon_SberEducation/
├── backend/
│   ├── app/
│   │   ├── __init__.py
│   │   ├── main.py              ← FastAPI app, все эндпоинты (~650 строк)
│   │   ├── config.py            ← pydantic-settings, .env
│   │   ├── database.py          ← SQLite: init, CRUD, миграции
│   │   ├── schemas.py           ← Pydantic-модели (запросы/ответы + LLM-схемы)
│   │   ├── prompts.py           ← SYSTEM_PROMPT + шаблоны с JSON-схемами
│   │   ├── llm_client.py        ← LLM вызовы (mock / OpenAI / GigaChat) + Pydantic-парсинг
│   │   ├── json_parser.py       ← Устойчивый парсинг JSON + валидация Pydantic
│   │   ├── gigachat_client.py   ← OAuth-клиент для GigaChat
│   │   ├── file_parser.py       ← Парсинг PDF, DOCX, TXT, OCR-изображений
│   │   ├── validator.py         ← Эвристическая + LLM-валидация качества
│   │   ├── comparison.py        ← Попарное сравнение вариантов (матрица)
│   │   ├── semantic_diff.py     ← Семантический diff: блоковый анализ изменений
│   │   ├── math_checker.py      ← Пост-проверка арифметических ответов
│   │   ├── export_service.py    ← Генерация DOCX и PDF
│   │   ├── auth.py              ← JWT: create_access_token, get_current_user
│   │   ├── auth_schemas.py      ← Pydantic-модели: RegisterRequest, LoginRequest, TokenResponse
│   │   └── routes/
│   │       └── generation.py    ← (пустой файл, не используется)
│   ├── requirements.txt
│   └── .env.example
│
├── frontend/
│   ├── index.html
│   ├── vite.config.js
│   ├── package.json
│   └── src/
│       ├── main.js              ← Точка входа Vue
│       ├── App.vue              ← Корневой компонент
│       ├── api.js               ← Fetch-обёртки ко всем эндпоинтам
│       ├── style.css            ← Глобальные стили
│       ├── mathParser.js        ← Детекция и рендеринг формул (KaTeX)
│       └── components/
│           ├── TaskForm.vue         ← Ввод задания + загрузка файлов
│           ├── ResultView.vue       ← Отображение вариантов + экспорт + сравнение
│           ├── SettingsPanel.vue    ← Панель настроек (предмет, класс, типы вариации)
│           ├── LibraryPanel.vue     ← Боковая панель библиотеки заданий
│           ├── AuthPanel.vue        ← Форма входа/регистрации
│           ├── ComparisonDashboard.vue ← Универсальная панель сравнения (3 таба)
│           └── VariantComparisonModal.vue ← Модальное окно с side-by-side diff
│
├── frontend/dist/               ← Production-сборка
├── app.db                       ← SQLite база данных
├── run_dev.sh                   ← Скрипт запуска dev-окружения
├── README.md                    ← Документация
├── context.md                   ← Краткий контекст проекта
├── general_todo.md              ← Roadmap с фичами и статусами
├── official_case_description.md ← Официальное описание кейса
└── ARCHITECTURE.md              ← Этот файл
```

---

## 5. Backend: детальное описание

### 5.1. Точка входа — `main.py`

FastAPI-приложение с lifespan-хуком для инициализации БД. Все эндпоинты в одном файле (монолитный подход для MVP). CORS настроен на `localhost:5173` и `127.0.0.1:5173`.

**Группы эндпоинтов:**

| Группа | Метод | Путь | Описание |
|--------|-------|------|----------|
| Auth | POST | `/api/auth/register` | Регистрация |
| Auth | POST | `/api/auth/login` | Вход |
| Auth | GET | `/api/auth/me` | Текущий пользователь |
| Auth | GET | `/api/auth/usage` | Дневной лимит токенов |
| Health | GET | `/api/health` | Проверка работоспособности |
| OCR | GET | `/api/ocr-status` | Доступность Tesseract |
| Парсинг | POST | `/api/parse-file` | Загрузка одного файла |
| Парсинг | POST | `/api/parse-files` | Пакетная загрузка (до 5 файлов) |
| Генерация | POST | `/api/generate` | Основной эндпоинт генерации |
| История | GET | `/api/generations` | Список с фильтрацией |
| История | GET | `/api/generations/{id}` | Детали генерации |
| История | DELETE | `/api/generations/{id}` | Удаление |
| Варианты | POST | `/api/generations/{id}/variants/{n}/regenerate` | Перегенерация одного |
| Варианты | PUT | `/api/generations/{id}/variants/{n}` | Редактирование |
| Экспорт | GET | `/api/generations/{id}/export/docx` | Экспорт DOCX |
| Экспорт | GET | `/api/generations/{id}/export/pdf` | Экспорт PDF |
| Валидация | POST | `/api/generations/{id}/validate` | Проверка качества |
| Сравнение | GET | `/api/generations/{id}/compare` | Универсальный dashboard (3 таба) |
| Сравнение | GET | `/api/generations/{id}/comparison-matrix` | Матрица различий (legacy) |
| Библиотека | GET/POST/DELETE | `/api/library/*` | CRUD библиотеки |
| Библиотека | POST | `/api/library/tasks/{id}/regenerate` | Перегенерация из библиотеки |
| Библиотека | POST | `/api/library/tasks/{id}/favorite` | Toggle favorite |

### 5.2. Конфигурация — `config.py`

Настройки через `pydantic-settings`, загружаются из `.env`:

```
LLM_PROVIDER=mock | openai | gigachat
LLM_API_KEY=...
LLM_BASE_URL=...
LLM_MODEL=...
LLM_VERIFY_SSL_CERTS=true/false
LLM_GIGACHAT_SCOPE=GIGACHAT_API_PERS
LLM_GIGACHAT_AUTH_URL=https://ngw.devices.sberbank.ru:9443/api/v2/oauth
DATABASE_PATH=./app.db
DAILY_TOKEN_LIMIT=20000
```

### 5.3. База данных — `database.py`

**Таблица `generations`:**
- `id` (INTEGER PK AUTOINCREMENT)
- `created_at` (TEXT, ISO 8601)
- `source_task` (TEXT) — эталонное задание
- `subject` (TEXT) — предмет
- `grade_level` (TEXT) — «1-4», «5-9», «10-11»
- `variants_count` (INTEGER)
- `with_answers` (INTEGER 0/1)
- `variation_types_json` (TEXT, JSON-массив)
- `result_json` (TEXT, JSON с analysis + variants)
- `raw_text` (TEXT, сырой ответ LLM)
- `model_name` (TEXT)
- `token_usage_json` (TEXT, JSON со статистикой токенов)
- `user_id` (INTEGER) — FK на users

**Таблица `library_tasks`:**
- `id`, `created_at`, `subject`, `title`, `grade_level`, `source_task`, `with_answers`
- `user_id` (INTEGER) — FK на users
- `generation_id` (INTEGER) — FK на generations
- `last_generated_at` (TEXT)
- `is_favorite` (INTEGER 0/1)
- `note` (TEXT)
- `tags` (TEXT, JSON-массив)
- `updated_at` (TEXT)

**Таблица `users`:**
- `id` (INTEGER PK AUTOINCREMENT)
- `created_at` (TEXT)
- `email` (TEXT, UNIQUE)
- `password_hash` (TEXT)

**Таблица `daily_token_usage`:**
- `id` (INTEGER PK AUTOINCREMENT)
- `user_id` (INTEGER) — FK на users
- `date` (TEXT, YYYY-MM-DD)
- `prompt_tokens` (INTEGER)
- `completion_tokens` (INTEGER)
- `total_tokens` (INTEGER)

Миграции выполняются при старте через `PRAGMA table_info` + `ALTER TABLE ADD COLUMN`.

### 5.4. Pydantic-модели — `schemas.py`

**Ключевые модели:**
- `GenerateRequest` — валидация входных данных (2–10 вариантов, валидация типов вариации)
- `GenerateResponse` — ответ с analysis, variants, token_usage
- `TaskVariant` — number, task, answer (с нормализацией "null" → None)
- `LLMGenerationResponse`, `LLMRegenerationResponse` — схемы для валидации LLM-ответов
- `LLMValidationResponse`, `LLMValidationCheck` — схема для LLM-валидации
- `ValidationResponse`, `ComparisonDashboardResponse` — для проверки и сравнения
- `ParseFileResponse`, `UpdateVariantRequest/Response` — для файлов и редактирования

**Типы вариации:**
```python
VARIATION_TYPES = [
    "number_replace",        # замена числовых данных
    "order_change",          # изменение порядка перечисления
    "synonym_replace",       # синонимическая замена
    "context_change",        # замена контекста
    "name_unit_change",      # изменение имён/единиц
    "step_reorder",          # перестановка шагов
]
```

### 5.5. Промпты — `prompts.py`

**Ключевое изменение:** вместо ручного JSON в тексте промпта используются **Pydantic-схемы**, внедряемые в промпт как конкретные JSON-примеры с placeholder-значениями (`"..."`, `0`, `true`, `[]`). Это существенно снижает частоту структурных ошибок в ответах LLM.

**Архитектура промптинга:**

```
SYSTEM_PROMPT (роль + формат + критические правила)
    ↓
build_generation_prompt() → структурированный промпт:
    1. Исходное задание
    2. Предмет + класс
    3. Правила (тип, сложность, самостоятельность)
    4. Блок вариации (динамический по variation_types)
    5. Блок ответов (с решением / null)
    6. Алгоритм (скопировать → варьировать → решить → проверить → записать)
    7. JSON-схема ответа (LLMGenerationResponse)

build_single_variant_regeneration_prompt() → LLMRegenerationResponse
build_validation_prompt() → LLMValidationResponse
```

`VARIATION_INSTRUCTIONS` — словарь из 6 специфичных инструкций для каждого типа вариации.

### 5.6. LLM-клиент — `llm_client.py`

Три режима работы:

1. **Mock** (`LLM_PROVIDER=mock`) — генерирует шаблонные варианты без LLM
2. **OpenAI-compatible** — прямой HTTP-запрос к `{LLM_BASE_URL}/v1/chat/completions`
3. **GigaChat** — через OAuth-клиент `gigachat_client.py`

**Ключевые изменения:**
- **Pydantic-валидация ответов:** `parse_json_robust(content, LLMGenerationResponse)` или `LLMRegenerationResponse`
- **Удалён ручной `_extract_json`** — вся логика вынесена в `json_parser.py`
- **При ошибке парсинга:** возвращает `GenerateResponse` с `variants=[]`, `analysis="Не удалось распарсить..."`, `raw_text` для отладки
- **Пост-обработка ответов** через `math_checker.py`

### 5.7. Устойчивый парсер JSON — `json_parser.py`

Централизованный модуль для парсинга LLM-ответов:

| Шаг | Что делает |
|-----|-----------|
| 1. Clean markdown | Убирает ` ```json ... ``` ` |
| 2. Fix escapes | Удаляет невалидные escape (`\$`, `\d`, `\x` — типичные для GigaChat) |
| 3. Extract JSON | Извлекает внешний `{...}` |
| 4. Balance braces | Добавляет недостающие `}` / `]` через стек вложенности |
| 5. Progressive fallback | Пробует укорачивать до сбалансированного префикса |
| 6. Pydantic validate | `model.model_validate(data)` — типизация + defaults |

### 5.8. Парсер файлов — `file_parser.py`

| Формат | Метод | Зависимость |
|--------|-------|------------|
| PDF | `PyPDF2.PdfReader` | pypdf2 |
| DOCX | `zipfile` + regex `<w:t>` (с fallback на python-docx) | встроенные |
| TXT | UTF-8 / CP1251 / KOI8-R с fallback | встроенные |
| PNG/JPG/WEBP/BMP | `pytesseract.image_to_string` (rus+eng) | pytesseract + Pillow |

Ограничения: 10 МБ на файл, таймаут 15 секунд, ThreadPoolExecutor для синхронных операций.

Автоопределение предмета (`_detect_subject_hint`): подсчёт совпадений с ключевыми словами по 11 предметам, порог ≥ 3 совпадений.

### 5.9. Валидатор — `validator.py`

**Эвристический режим (быстрый, без LLM):**

| Проверка | Что делает | Штраф |
|----------|-----------|-------|
| `has_task_text` | Все варианты содержат текст | -30 |
| `has_task_structure` | Есть вопросительные конструкции | -20 |
| `similar_length` | Длины вариантов сопоставимы (×2 tolerance) | -15 |
| `similar_complexity` | Кол-во слов/чисел/мат. символов ≈ исходному | -15 |
| `unique_variants` | Попарная уникальность (SequenceMatcher < 85%) | -20 |
| `valid_latex` | Нет сломанного LaTeX | -10 |
| `valid_answers` | Ответы не пустые и не совпадают | -10 |
| `all_answers_present` | Ответы присутствуют | -10 |

Score ≥ 60 = пройдено.

**LLM-режим:** отправка вариантов модели для экспертной оценки с использованием `LLMValidationResponse` схемы.

### 5.10. Математический пост-процессор — `math_checker.py`

Исправляет ошибки LLM в арифметических ответах:

| Паттерн | Пример |
|---------|--------|
| Арифметика | `252 ÷ 7 + 18 × 12 - 200` |
| Линейные уравнения | `3x + 5 = 20` |
| Квадратные уравнения | `3y² - 11 = 0` |
| Площадь прямоугольника | `сторонами 6 см и 9 см` |
| Проценты | `25% от числа 200` |
| Расстояние | `3 часа со скоростью 60 км/ч` |

### 5.11. Сравнение вариантов — `comparison.py` + `semantic_diff.py`

**`comparison.py` — попарная матрица:**
- `difflib.SequenceMatcher` для similarity score (0–1)
- Word/char diff, changed concepts (числа, имена, контекст, порядок, синонимы)
- Сравнение с исходным заданием
- Агрегированная статистика (среднее/мин/макс сходство)

**`semantic_diff.py` — семантический блоковый diff:**
- Категоризация изменений: `numbers`, `names`, `context`, `instructions`, `order`, `synonyms`
- Проверка соответствия запрошенным типам вариации (`check_variation_compliance`)
- Подробное сравнение пары вариантов (`compare_two_variants`)

### 5.12. Экспорт — `export_service.py`

**DOCX (python-docx):**
- Шрифт DejaVu Sans (явно задан через rFonts для Unicode)
- Режим «student»: варианты без ответов
- Режим «teacher»: + исходное задание, анализ, ответы, таблица ключей

**PDF (reportlab):**
- DejaVu Sans (зарегистрирован через TTFont)
- Аналогичная структура, KeepTogether для вариантов
- Таблица ключей с TableStyle

### 5.13. Авторизация — `auth.py` + `auth_schemas.py`

- **JWT** через `python-jose` + `passlib[bcrypt]`
- **Endpoints:** `/api/auth/register`, `/api/auth/login`, `/api/auth/me`, `/api/auth/usage`
- **HTTPBearer** dependency — проверка токена на всех защищённых эндпоинтах
- **Изоляция данных:** все CRUD-операции фильтруют по `user_id`
- **Rate limiting:** ежедневный лимит токенов (20 000/пользователь), проверка перед `/api/generate`

---

## 6. Frontend: детальное описание

### 6.1. Архитектура компонентов

```
App.vue (корневой, управление состоянием)
├── AuthPanel.vue            — форма входа/регистрации
├── LibraryPanel.vue         — боковая панель: предметы → задания → выбор
├── TaskForm.vue             — textarea + drag-and-drop файлов + превью формул
├── SettingsPanel.vue        — предмет, класс, кол-во вариантов, типы вариации, кнопка генерации
└── ResultView.vue           — варианты, редактирование, перегенерация, экспорт,
                               сравнение (modal)
    └── VariantComparisonModal.vue  — side-by-side diff с подсветкой
    └── ComparisonDashboard.vue     — универсальная панель (3 таба)
```

### 6.2. Поток данных

```
1. Пользователь вводит текст ИЛИ загружает файлы (TaskForm)
   → emit("textChange") → App.sourceTask

2. Пользователь настраивает параметры (SettingsPanel)
   → emit("update") → App.settings

3. Нажатие «Сгенерировать» (SettingsPanel)
   → emit("submit") → App.handleSubmit()
   → POST /api/generate → result

4. Результат отображается (ResultView)
   → Редактирование / Перегенерация / Экспорт / Сравнение (modal)
```

### 6.3. Ключевые возможности UI

- **Загрузка файлов:** drag-and-drop до 5 файлов (PDF, DOCX, TXT, изображения), мультивыбор, прогресс, автоопределение предмета
- **Превью формул:** KaTeX-рендеринг математических выражений в textarea
- **Типы вариации:** 6 чипов с иконками и описаниями (number_replace, order_change, synonym_replace, context_change, name_unit_change, step_reorder)
- **Результат:** карточки вариантов с inline-редактированием, копирование в буфер
- **Экспорт:** DOCX/PDF с переключателем student/teacher
- **Сравнение (modal):** side-by-side diff, оригинал слева / вариант справа, переключатель вариантов, подсветка добавлений (светло-зелёный) и удалений (светло-красный)
- **Сравнение (dashboard):** 3 таба — исходное vs варианты, попарная матрица, проверка compliance типов вариации
- **Валидация:** круговая оценка (0–100), детали проверок, рекомендации

### 6.4. API-слой — `api.js`

Все fetch-обёртки с унифицированной обработкой ошибок (Pydantic validation errors, массивы, объекты). JWT-токен прикрепляется к каждому запросу. Экспорт через blob → `<a download>`.

---

## 7. Поток генерации (end-to-end)

```
Учитель                    Frontend                  Backend                  LLM
  │                           │                         │                      │
  │  Вводит задание           │                         │                      │
  │  или загружает файл       │                         │                      │
  │──────────────────────────>│                         │                      │
  │                           │  POST /api/parse-file   │                      │
  │                           │────────────────────────>│                      │
  │                           │                         │  PDF/DOCX/OCR → text │
  │                           │<────────────────────────│                      │
  │  Настраивает параметры    │                         │                      │
  │──────────────────────────>│                         │                      │
  │                           │  POST /api/generate     │                      │
  │                           │────────────────────────>│                      │
  │                           │                         │  build prompt + schema │
  │                           │                         │─────────────────────>│
  │                           │                         │  JSON response       │
  │                           │                         │<─────────────────────│
  │                           │                         │  parse_json_robust() │
  │                           │                         │  Pydantic validate   │
  │                           │                         │  math_checker fix    │
  │                           │                         │  save_generation()   │
  │                           │<────────────────────────│                      │
  │  Видит варианты           │                         │                      │
  │<──────────────────────────│                         │                      │
  │                           │                         │                      │
  │  (Опционально)            │                         │                      │
  │  Редактирует / Сравнивает│                         │                      │
  │  Валидирует / Экспортирует│                         │                      │
  │──────────────────────────>│  PUT / validate / export│                      │
  │                           │────────────────────────>│                      │
  │                           │<────────────────────────│                      │
  │<──────────────────────────│                         │                      │
```

---

## 8. Схема базы данных

```sql
CREATE TABLE users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at    TEXT NOT NULL,
    email         TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL
);

CREATE TABLE generations (
    id                   INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at           TEXT NOT NULL,
    source_task          TEXT NOT NULL,
    subject              TEXT NOT NULL,
    grade_level          TEXT NOT NULL,
    variants_count       INTEGER NOT NULL,
    with_answers         INTEGER NOT NULL,
    variation_types_json TEXT NOT NULL DEFAULT '[]',
    result_json          TEXT NOT NULL,
    raw_text             TEXT,
    model_name           TEXT NOT NULL,
    token_usage_json     TEXT,
    user_id              INTEGER NOT NULL
);

CREATE TABLE library_tasks (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at       TEXT NOT NULL,
    updated_at       TEXT,
    subject          TEXT NOT NULL,
    title            TEXT NOT NULL,
    grade_level      TEXT NOT NULL,
    source_task      TEXT NOT NULL,
    with_answers     INTEGER NOT NULL DEFAULT 1,
    user_id          INTEGER NOT NULL,
    generation_id    INTEGER,
    last_generated_at TEXT,
    is_favorite      INTEGER NOT NULL DEFAULT 0,
    note             TEXT,
    tags             TEXT DEFAULT '[]'
);

CREATE TABLE daily_token_usage (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id            INTEGER NOT NULL,
    date               TEXT NOT NULL,
    prompt_tokens      INTEGER NOT NULL DEFAULT 0,
    completion_tokens  INTEGER NOT NULL DEFAULT 0,
    total_tokens       INTEGER NOT NULL DEFAULT 0
);
```

---

## 9. Ключевые решения и trade-off

| Решение | Обоснование |
|---------|------------|
| Монолитный `main.py` (~650 строк) | Ускорение разработки для хакатона; при масштабировании — выделить роутеры |
| SQLite | Нулевая инфраструктура, файловая БД, достаточна для MVP |
| Mock-режим по умолчанию | Демонстрация без API-ключа; полный пользовательский сценарий |
| zipfile-парсинг DOCX (вместо python-docx) | В 5–10 раз быстрее, не требует lxml, устойчив к сломанным метаданным |
| Пост-обработка математических ответов | LLM часто ошибается в арифметике; Python `eval()` безопаснее для простых выражений |
| Pydantic-схемы в промптах | Вместо ручного JSON — автоматические схемы с placeholder-примерами. Снижает ошибки структуры в LLM-ответах |
| `json_parser.py` — централизованный парсер | Унифицированная логика: markdown, invalid escapes, truncated braces, Pydantic validate. Не дублируется в каждом модуле |
| DejaVu Sans для экспорта | Полное покрытие Unicode (кириллица + математические символы ∠, ≤, ≥, π) |
| Pydantic v2 | Строгая валидация входных данных, автоматическая OpenAPI-документация, валидация LLM-ответов |
| Два режима валидации | Эвристический (мгновенно) + LLM (точно) — гибкость для разных сценариев |
| JWT + bcrypt | Стандартная безопасная авторизация, токены в localStorage, изоляция по user_id |
| Ежедневный лимит токенов | Защита от злоупотребления LLM-запросами, настраивается через env |

---

## 10. Известные ограничения

1. **Монолитный main.py** — все эндпоинты в одном файле
2. **SQLite** — не подходит для многопользовательского режима (нужен PostgreSQL)
3. **OCR опционален** — требует системного `tesseract-ocr` и `tesseract-ocr-rus`
4. **`routes/generation.py`** — пустой файл-артефакт
5. **CORS** — только localhost (для production нужна настройка домена)
