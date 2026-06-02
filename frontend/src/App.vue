<script setup>
import { ref, computed, onMounted } from "vue";

import {
  generateVariants,
  regenerateVariant,
  logout,
  getMe,
  getUser,
  isLoggedIn,
  getUsage,
  getGenerationById,
} from "./api";
import AuthPanel from "./components/AuthPanel.vue";
import LibraryPanel from "./components/LibraryPanel.vue";
import TaskForm from "./components/TaskForm.vue";
import SettingsPanel from "./components/SettingsPanel.vue";
import ResultView from "./components/ResultView.vue";

const loading = ref(false);
const error = ref("");
const result = ref(null);
const libraryTask = ref(null);
const lastPayload = ref(null);
const authenticated = ref(false);
const currentUser = ref(null);
const tokenUsage = ref({ used: 0, limit: 20000, remaining: 20000 });

const tokenPercent = computed(() => {
  const { remaining, limit } = tokenUsage.value;
  return Math.max(0, Math.min(100, (remaining / limit) * 100));
});

// Settings state
const settings = ref({
  subject: "",
  grade_level: "Средняя",
  variants_count: 3,
  with_answers: true,
  variation_types: [],
});

// Text content from TaskForm (synced via emit)
const sourceTask = ref("");

// Check auth on mount
onMounted(async () => {
  if (isLoggedIn()) {
    const user = getUser();
    if (user) {
      authenticated.value = true;
      currentUser.value = user;
      await fetchUsage();
    } else {
      // Validate token with server
      try {
        const user = await getMe();
        if (user) {
          authenticated.value = true;
          currentUser.value = user;
          await fetchUsage();
        }
      } catch {
        // Token invalid, stay on login
      }
    }
  }
});

async function fetchUsage() {
  try {
    const usage = await getUsage();
    if (usage) {
      tokenUsage.value = usage;
    }
  } catch {
    // Ignore — usage is not critical
  }
}

async function handleAuthSuccess(user) {
  authenticated.value = true;
  currentUser.value = user;
}

function handleLogout() {
  logout();
  authenticated.value = false;
  currentUser.value = null;
  result.value = null;
  sourceTask.value = "";
  libraryTask.value = null;
  error.value = "";
}

const isReadyToSubmit = computed(() => {
  return sourceTask.value.trim().length > 0 && !loading.value;
});

async function handleSubmit() {
  if (!sourceTask.value.trim()) {
    error.value = "Введите текст задания или загрузите файл.";
    return;
  }

  loading.value = true;
  error.value = "";
  result.value = null;
  lastPayload.value = sourceTask.value;

  const payload = {
    source_task: sourceTask.value.trim(),
    subject: settings.value.subject,
    grade_level: gradeLevelValue(settings.value.grade_level),
    variants_count: settings.value.variants_count,
    with_answers: settings.value.with_answers,
    variation_types: settings.value.variation_types,
  };

    try {
    result.value = await generateVariants(payload);
    // Refresh usage counter after generation
    await fetchUsage();
  } catch (err) {
    if (err.message.includes("Сессия истекла")) {
      handleLogout();
      return;
    }
    error.value = err.message || "Не удалось сгенерировать варианты.";
  } finally {
    loading.value = false;
  }
}

function gradeLevelValue(label) {
  const map = { "Младшая": "1-4", "Средняя": "5-9", "Старшая": "10-11" };
  return map[label] || "5-9";
}

async function handleRegenerate(variantNumber) {
  if (!result.value?.id) return;

  loading.value = true;
  error.value = "";

  try {
    const response = await regenerateVariant(result.value.id, variantNumber);
    const variantIndex = result.value.variants.findIndex(
      (v) => v.number === variantNumber,
    );
    if (variantIndex !== -1) {
      result.value.variants[variantIndex] = response.variant;
    }
  } catch (err) {
    if (err.message.includes("Сессия истекла")) {
      handleLogout();
      return;
    }
    error.value = err.message || "Не удалось перегенерировать вариант.";
  } finally {
    loading.value = false;
  }
}

async function handleLibrarySelect(task) {
  libraryTask.value = task;
  result.value = null;
  error.value = "";
}

async function handleLoadGeneration(generationId) {
  loading.value = true;
  error.value = "";
  try {
    const generation = await getGenerationById(generationId);
    if (generation) {
      result.value = generation.result;
      result.value.id = generation.id;
      lastPayload.value = generation.source_task;
    }
  } catch (err) {
    if (err.message.includes("Сессия истекла")) {
      handleLogout();
      return;
    }
    error.value = err.message || "Не удалось загрузить генерацию.";
  } finally {
    loading.value = false;
  }
}

function handleTextChange(text) {
  sourceTask.value = text;
}

function handleSettingsUpdate(newSettings) {
  Object.assign(settings.value, newSettings);
}
</script>

<template>
  <!-- Auth screen -->
  <AuthPanel
    v-if="!authenticated"
    @authSuccess="handleAuthSuccess"
  />

  <!-- Main app (after auth) -->
  <main v-else class="app">
    <!-- Top bar with user info -->
    <header class="top-bar">
      <h1 class="top-bar-title">Вариантик</h1>
      <div class="top-bar-right">
        <div class="token-counter" :class="{ 'token-warning': tokenUsage.remaining < tokenUsage.limit * 0.2, 'token-empty': tokenUsage.remaining <= 0 }">
          <span class="token-icon">⚡</span>
          <div class="token-bar-wrap">
            <div class="token-bar">
              <div class="token-bar-fill" :style="{ width: tokenPercent + '%' }"></div>
            </div>
          </div>
          <span class="token-value">{{ tokenUsage.remaining.toLocaleString('ru-RU') }}</span>
        </div>
        <span class="user-email">{{ currentUser?.email }}</span>
        <button class="logout-btn" @click="handleLogout">
          Выйти
        </button>
      </div>
    </header>

    <p class="hero-subtitle">
      Создание вариантов школьных упражнений с помощью ИИ
    </p>

    <section class="content">
      <!-- Left: Library -->
      <aside class="library-column">
        <LibraryPanel
          :loading="loading"
          @selectTask="handleLibrarySelect"
          @loadGeneration="handleLoadGeneration"
        />
      </aside>

      <!-- Center: Task input -->
      <div class="main-column">
        <TaskForm
          :loading="loading"
          :libraryTask="libraryTask"
          @textChange="handleTextChange"
          @settingsFromLibrary="handleSettingsUpdate"
        />

        <div v-if="loading" class="status">
          Генерация...
        </div>

        <div v-if="error" class="error">
          {{ error }}
        </div>

        <ResultView
          v-if="result"
          :result="result"
          :sourceTask="lastPayload"
          :loading="loading"
          @regenerate="handleRegenerate"
        />
      </div>

      <!-- Right: Settings -->
      <aside class="settings-column">
        <SettingsPanel
          :settings="settings"
          :disabled="loading"
          :canSubmit="isReadyToSubmit"
          @update="handleSettingsUpdate"
          @submit="handleSubmit"
        />
      </aside>
    </section>
  </main>
</template>

<style scoped>
.top-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: var(--space-md) var(--space-lg);
  background: var(--card);
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  margin-bottom: var(--space-lg);
  box-shadow: var(--shadow-sm);
}

.top-bar-title {
  margin: 0;
  font-size: 22px;
  color: var(--sber-id-primary);
}

.top-bar-right {
  display: flex;
  align-items: center;
  gap: var(--space-md);
}

.user-email {
  font-size: 14px;
  color: var(--text-secondary);
  font-weight: 500;
}

.logout-btn {
  padding: var(--space-xs) var(--space-md);
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--card);
  color: var(--text-secondary);
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
  transition: all 0.15s ease;
}

.logout-btn:hover {
  background: var(--danger-bg);
  border-color: var(--danger);
  color: var(--danger);
}

.hero-subtitle {
  text-align: center;
  margin: 0 auto var(--space-2xl);
  color: var(--text-secondary);
  font-size: 16px;
}

/* Token counter in top bar */
.token-counter {
  display: flex;
  align-items: center;
  gap: var(--space-sm);
  padding: 6px 14px;
  border-radius: var(--radius-pill);
  background: var(--card);
  border: 1px solid var(--border);
  box-shadow: var(--shadow-sm);
  transition: all 0.3s ease;
}

.token-icon {
  font-size: 14px;
  flex-shrink: 0;
}

.token-bar-wrap {
  width: 64px;
  flex-shrink: 0;
}

.token-bar {
  width: 100%;
  height: 6px;
  background: var(--bg-soft);
  border-radius: 3px;
  overflow: hidden;
}

.token-bar-fill {
  height: 100%;
  border-radius: 3px;
  background: linear-gradient(90deg, var(--sber-id-primary), #34c756);
  transition: width 0.5s ease;
}

.token-value {
  font-size: 14px;
  font-weight: 700;
  color: var(--text);
  font-variant-numeric: tabular-nums;
  min-width: 42px;
  text-align: right;
  flex-shrink: 0;
}

/* Warning: < 20% remaining */
.token-counter.token-warning {
  border-color: rgba(245, 166, 35, 0.4);
}

.token-counter.token-warning .token-bar-fill {
  background: linear-gradient(90deg, #f5a623, #ffb347);
}

.token-counter.token-warning .token-value {
  color: var(--warning);
}

/* Empty: 0 remaining */
.token-counter.token-empty {
  border-color: var(--danger-border);
  background: var(--danger-bg);
}

.token-counter.token-empty .token-bar-fill {
  background: var(--danger);
  width: 0% !important;
}

.token-counter.token-empty .token-value {
  color: var(--danger);
}
</style>
