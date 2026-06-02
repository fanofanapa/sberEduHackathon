## Описание и архитектуру смотреть в ARCHITECTURE\.md


### Инструкции по запуску
Скрипт по настройке окружения:
# выдать права на запуск
```bash
chmod +x ./run_dev.sh
```
# Запустить
```bash
./run_dev.sh
```
или
```bash
./run_dev.sh local
```
для открытия в локальной сети
Если не заработало: перейти к инструкции ниже

## Запуск backend части

Перейти в папку backend:

```bash
cd backend
```

Создать виртуальное окружение:

```bash
python3 -m venv venv
```

Активировать окружение:

```bash
source venv/bin/activate
```

Установить зависимости:

```bash
pip install -r requirements.txt
```

Создать `.env` из примера:

```bash
cp .env.example .env
```

Запустить FastAPI:

```bash
uvicorn app.main:app --reload
```

Backend будет доступен по адресу:

```text
http://localhost:8000
```

Проверка health endpoint:

```bash
curl http://localhost:8000/api/health
```

Ожидаемый ответ:

```json
{"status":"ok"}
```

# При необходимости, устнановить tesseract OCR. Создать файл для БД.

## Запуск frontend части

В новом терминале перейти в папку frontend:

```bash
cd frontend
```

Установить зависимости:

```bash
npm install
```

Запустить dev-сервер:

```bash
npm run dev
```

Frontend будет доступен по адресу:

```text
http://localhost:5173
```

## Настройка .env

Файл настроек находится здесь:

```text
backend/.env
```
