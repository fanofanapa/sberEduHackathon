<script setup>
import { ref, computed } from "vue";

import { generateVariants, regenerateVariant } from "./api";
import LibraryPanel from "./components/LibraryPanel.vue";
import TaskForm from "./components/TaskForm.vue";
import SettingsPanel from "./components/SettingsPanel.vue";
import ResultView from "./components/ResultView.vue";

const loading = ref(false);
const error = ref("");
const result = ref(null);
const libraryTask = ref(null);
const lastPayload = ref(null);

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
  } catch (err) {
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
    error.value = err.message || "Не удалось перегенерировать вариант.";
  } finally {
    loading.value = false;
  }
}

function handleLibrarySelect(task) {
  libraryTask.value = task;
  result.value = null;
  error.value = "";
}

function handleTextChange(text) {
  sourceTask.value = text;
}

function handleSettingsUpdate(newSettings) {
  Object.assign(settings.value, newSettings);
}
</script>

<template>
  <main class="app">
    <section class="hero">
      <h1>Вариантик</h1>
      <p>
        Создание вариантов школьных упражнений с помощью ИИ 
      </p>
    </section>

    <section class="content">
      <!-- Left: Library -->
      <aside class="library-column">
        <LibraryPanel
          :loading="loading"
          @selectTask="handleLibrarySelect"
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
