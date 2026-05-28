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
| **LLM-клиент** | httpx (async) + OpenAI-compatible API / GigaChat | — |
| **БД** | SQLite (файл `app.db`) | — |
| **Экспорт** | python-docx (DOCX), reportlab (PDF) | — |
| **Парсинг файлов** | PyPDF2, zipfile, pytesseract + Pillow (OCR) | — |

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
│   │   ├── main.py              ← FastAPI app, все эндпоинты (~450 строк)
│   │   ├── config.py            ← pydantic-settings, .env
│   │   ├── database.py          ← SQLite: init, CRUD, миграции
│   │   ├── schemas.py           ← Pydantic-модели (запросы/ответы)
│   │   ├── prompts.py           ← SYSTEM_PROMPT, шаблоны промптов
│   │   ├── llm_client.py        ← LLM вызовы (mock / OpenAI / GigaChat)
│   │   ├── gigachat_client.py   ← OAuth-клиент для GigaChat
│   │   ├── file_parser.py       ← Парсинг PDF, DOCX, TXT, OCR-изображений
│   │   ├── validator.py         ← Эвристическая + LLM-валидация качества
│   │   ├── comparison.py        ← Попарное сравнение вариантов (матрица)
│   │   ├── math_checker.py      ← Пост-проверка арифметических ответов
│   │   ├── export_service.py    ← Генерация DOCX и PDF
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
│           ├── TaskForm.vue     ← Ввод задания + загрузка файлов (drag & drop)
│           ├── ResultView.vue   ← Отображение вариантов + экспорт + валидация
│           ├── SettingsPanel.vue← Панель настроек (предмет, класс, типы вариации)
│           └── LibraryPanel.vue ← Боковая панель библиотеки заданий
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

## 5. Backend: 

### 5.1. Точка входа — `main.py`

FastAPI-приложение с lifespan-хуком для инициализации БД. Все эндпоинты находятся в одном файле (монолитный подход для MVP). CORS настроен на `localhost:5173`.

**Группы эндпоинтов:**

| Группа | Метод | Путь | Описание |
|--------|-------|------|----------|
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
| Сравнение | GET | `/api/generations/{id}/comparison-matrix` | Матрица различий |
| Библиотека | GET/POST/DELETE | `/api/library/*` | CRUD библиотеки |

### 5.2. Конфигурация — `config.py`

Настройки через `pydantic-settings`, загружаются из `.env`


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

**Таблица `library_tasks`:**
- `id`, `created_at`, `subject`, `title`, `grade_level`, `source_task`, `with_answers`

Миграции выполняются при старте через `PRAGMA table_info` + `ALTER TABLE ADD COLUMN`.

### 5.4. Pydantic-модели — `schemas.py`

Ключевые модели:
- `GenerateRequest` — валидация входных данных (2–10 вариантов, валидация типов вариации)
- `GenerateResponse` — ответ с analysis, variants, token_usage
- `TaskVariant` — number, task, answer
- `VARIATION_TYPES` — константа из 6 допустимых типов вариации
- `ValidationResponse`, `ComparisonMatrixResponse` — для проверки и сравнения
- `ParseFileResponse`, `UpdateVariantRequest/Response` — для файлов и редактирования

### 5.5. Промпты — `prompts.py`

Архитектура промптинга:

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
    7. JSON-формат ответа
```

`VARIATION_INSTRUCTIONS` — словарь из 6 специфичных инструкций для каждого типа вариации.

### 5.6. LLM-клиент — `llm_client.py`

Три режима работы:

1. **Mock** (`LLM_PROVIDER=mock`) — генерирует шаблонные варианты без LLM
2. **OpenAI-compatible** — прямой HTTP-запрос к `{LLM_BASE_URL}/v1/chat/completions`
3. **GigaChat** — через OAuth-клиент `gigachat_client.py`

Ключевые особенности:
- Устойчивый парсинг JSON (`_extract_json`): обработка markdown-обёрток, невалидных escape-последовательностей (GigaChat генерирует `\d`, `\$`), обрезанного вывода, незакрытых скобок
- Пост-обработка ответов через `math_checker.py`

### 5.7. Парсер файлов — `file_parser.py`

| Формат | Метод | Зависимость |
|--------|-------|------------|
| PDF | `PyPDF2.PdfReader` | pypdf2 |
| DOCX | `zipfile` + regex `<w:t>` (с fallback на python-docx) | встроенные |
| TXT | UTF-8 / CP1251 / KOI8-R с fallback | встроенные |
| PNG/JPG/WEBP/BMP | `pytesseract.image_to_string` (rus+eng) | pytesseract + Pillow |

Ограничения: 10 МБ на файл, таймаут 15 секунд, ThreadPoolExecutor для синхронных операций.

Автоопределение предмета (`_detect_subject_hint`): подсчёт совпадений с ключевыми словами по 11 предметам (Математика, Русский язык, Физика и т.д.), порог ≥ 3 совпадений.

### 5.8. Валидатор — `validator.py`

**Эвристический режим:**

| Проверка | Что делает | Штраф |
|----------|-----------|-------|
| `has_task_text` | Все варианты содержат текст | -30 |
| `has_task_structure` | Есть вопросительные конструкции | -20 |
| `similar_length` | Длины вариантов сопоставимы (×2 tolerance) | -15 |
| `similar_complexity` | Кол-во слов/чисел/мат. символов ≈ исходному | -15 |
| `unique_variants` | Попарная уникальность (SequenceMatcher < 85%) | -20 |
| `valid_latex` | Нет сломанного LaTeX (${}$) | -10 |
| `valid_answers` | Ответы не пустые и не совпадают | -10 |
| `all_answers_present` | Ответы присутствуют | -10 |

Score ≥ 60 = пройдено.

**LLM-режим:** отправка вариантов модели для экспертной оценки (решаемость, сложность, тип, разнообразие, правильность ответов).

### 5.9. Математический пост-процессор — `math_checker.py`

Исправляет ошибки LLM в арифметических ответах:

| Паттерн | Пример |
|---------|--------|
| Арифметика | `252 ÷ 7 + 18 × 12 - 200` |
| Линейные уравнения | `3x + 5 = 20` |
| Площадь прямоугольника | `сторонами 6 см и 9 см` |
| Проценты | `25% от числа 200` |
| Расстояние | `3 часа со скоростью 60 км/ч` |

### 5.10. Сравнение вариантов — `comparison.py`

Попарное сравнение всех вариантов через `difflib.SequenceMatcher`:
- Similarity score (0–1)
- Word/char diff
- Определение изменённых концепций (числа, имена, контекст, порядок, синонимы)
- Сравнение каждого варианта с исходным заданием
- Агрегированная статистика (среднее/мин/макс сходство)

### 5.11. Экспорт — `export_service.py`

**DOCX (python-docx):**
- Шрифт DejaVu Sans (явно задан через rFonts для Unicode)
- Режим «student»: варианты без ответов
- Режим «teacher»: + исходное задание, анализ, ответы, таблица ключей

**PDF (reportlab):**
- DejaVu Sans (зарегистрирован через TTFont)
- Аналогичная структура, KeepTogether для вариантов
- Таблица ключей с TableStyle

---

## 6. Frontend:

### 6.1. Архитектура компонентов

```
App.vue (корневой, управление состоянием)
├── LibraryPanel.vue     — боковая панель: предметы → задания → выбор
├── TaskForm.vue         — textarea + drag-and-drop файлов + превью формул
├── SettingsPanel.vue    — предмет, класс, кол-во вариантов, типы вариации, кнопка генерации
└── ResultView.vue       — варианты, редактирование, перегенерация, экспорт,
                           валидация, сравнение, матрица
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
   → Редактирование / Перегенерация / Экспорт / Валидация / Сравнение
```

### 6.3. Ключевые возможности UI

- **Загрузка файлов:** drag-and-drop до 5 файлов (PDF, DOCX, TXT, изображения), мультивыбор, прогресс, автоопределение предмета
- **Превью формул:** KaTeX-рендеринг математических выражений в textarea
- **Типы вариации:** 6 чипов с иконками и описаниями (number_replace, order_change, synonym_replace, context_change, name_unit_change, step_reorder)
- **Результат:** карточки вариантов с inline-редактированием, копирование в буфер
- **Экспорт:** DOCX/PDF с переключателем student/teacher
- **Валидация:** круговая оценка (0–100), детали проверок, рекомендации
- **Сравнение:** подсветка различий (LCS-алгоритм), матрица попарного сравнения

### 6.4. API-слой — `api.js`

Все fetch-обёртки с унифицированной обработкой ошибок (Pydantic validation errors, массивы, объекты). Экспорт через blob → `<a download>`.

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
  │                           │                         │  build prompt        │
  │                           │                         │─────────────────────>│
  │                           │                         │  JSON response       │
  │                           │                         │<─────────────────────│
  │                           │                         │  _extract_json()     │
  │                           │                         │  postprocess_variants│
  │                           │                         │  save_generation()   │
  │                           │                         │  save_library_task() │
  │                           │<────────────────────────│                      │
  │  Видит варианты           │                         │                      │
  │<──────────────────────────│                         │                      │
  │                           │                         │                      │
  │  (Опционально)            │                         │                      │
  │  Редактирует / Валидирует │                         │                      │
  │  Экспортирует PDF/DOCX    │                         │                      │
  │──────────────────────────>│  PUT / validate / export│                      │
  │                           │────────────────────────>│                      │
  │                           │<────────────────────────│                      │
  │<──────────────────────────│                         │                      │
```

---

## 8. Схема базы данных

```sql
CREATE TABLE generations (
    id                   INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at           TEXT NOT NULL,                    -- ISO 8601
    source_task          TEXT NOT NULL,                    -- эталонное задание
    subject              TEXT NOT NULL,                    -- предмет
    grade_level           TEXT NOT NULL,                    -- "1-4" | "5-9" | "10-11"
    variants_count       INTEGER NOT NULL,                 -- 2-10
    with_answers         INTEGER NOT NULL,                 -- 0 | 1
    variation_types_json TEXT NOT NULL DEFAULT '[]',        -- JSON: ["number_replace", ...]
    result_json          TEXT NOT NULL,                    -- JSON: {analysis, variants[]}
    raw_text             TEXT,                             -- сырой ответ LLM
    model_name           TEXT NOT NULL,                    -- "mock" | "gigachat" | ...
    token_usage_json     TEXT                              -- JSON: {prompt, completion, total}
);

CREATE TABLE library_tasks (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at   TEXT NOT NULL,
    subject      TEXT NOT NULL,
    title        TEXT NOT NULL,                            -- первые 60 символов задания
    grade_level  TEXT NOT NULL,
    source_task  TEXT NOT NULL,
    with_answers INTEGER NOT NULL DEFAULT 1
);
```

---

## 9. Ключевые решения и trade-off

| Решение | Обоснование |
|---------|------------|
| Монолитный `main.py` (~450 строк) | Ускорение разработки для хакатона; при масштабировании — выделить роутеры |
| SQLite | Нулевая инфраструктура, файловая БД, достаточна для MVP |
| Mock-режим по умолчанию | Демонстрация без API-ключа; полный пользовательский сценарий |
| zipfile-парсинг DOCX (вместо python-docx) | В 5–10 раз быстрее, не требует lxml, устойчив к сломанным метаданным |
| Пост-обработка математических ответов | LLM часто ошибается в арифметике; Python `eval()` безопаснее для простых выражений |
| DejaVu Sans для экспорта | Полное покрытие Unicode (кириллица + математические символы ∠, ≤, ≥, π) |
| Pydantic v2 | Строгая валидация входных данных, автоматическая OpenAPI-документация |
| Два режима валидации | Эвристический + LLM (точно) — гибкость для разных сценариев |

---
