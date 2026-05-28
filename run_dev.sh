#!/usr/bin/env bash

set -e

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_DIR="$ROOT_DIR/backend"
FRONTEND_DIR="$ROOT_DIR/frontend"

BACKEND_PORT=8000
FRONTEND_PORT=5173

PIDS=()

cleanup() {
  echo ""
  echo "Останавливаю приложение..."

  for pid in "${PIDS[@]}"; do
    if kill -0 "$pid" 2>/dev/null; then
      kill "$pid" 2>/dev/null || true
    fi
  done

  wait 2>/dev/null || true
  echo "Готово."
}

trap cleanup EXIT INT TERM

echo "Корень проекта: $ROOT_DIR"

if [ ! -d "$BACKEND_DIR" ]; then
  echo "Ошибка: папка backend не найдена"
  exit 1
fi

if [ ! -d "$FRONTEND_DIR" ]; then
  echo "Ошибка: папка frontend не найдена"
  exit 1
fi

echo ""
echo "Проверяю backend..."

cd "$BACKEND_DIR"

if [ ! -d "venv" ]; then
  echo "Создаю Python venv..."
  python3 -m venv venv
fi

source venv/bin/activate

echo "Устанавливаю backend-зависимости..."
pip install -r requirements.txt

if [ ! -f ".env" ] && [ -f ".env.example" ]; then
  echo "Создаю backend/.env из .env.example..."
  cp .env.example .env
fi

echo ""
echo "Проверяю frontend..."

cd "$FRONTEND_DIR"

if [ ! -f "vite.config.js" ]; then
  echo "Создаю vite.config.js..."
  cat > vite.config.js <<'EOF'
import { defineConfig } from "vite";
import vue from "@vitejs/plugin-vue";

export default defineConfig({
  plugins: [vue()],
});
EOF
fi

if [ ! -d "node_modules" ]; then
  echo "Устанавливаю frontend-зависимости..."
  npm install
fi

echo ""
echo "Запускаю backend: http://localhost:$BACKEND_PORT"
cd "$BACKEND_DIR"
source venv/bin/activate
uvicorn app.main:app --reload --host 127.0.0.1 --port "$BACKEND_PORT" &
PIDS+=("$!")

echo "Запускаю frontend: http://localhost:$FRONTEND_PORT"
cd "$FRONTEND_DIR"
npm run dev -- --host 127.0.0.1 --port "$FRONTEND_PORT" &
PIDS+=("$!")

echo ""
echo "Приложение запущено."
echo "Backend:  http://localhost:$BACKEND_PORT"
echo "Frontend: http://localhost:$FRONTEND_PORT"
echo ""
echo "Для остановки нажми Ctrl+C"

wait -n