<script setup>
import { computed, ref } from "vue";
import { updateVariant, exportGeneration } from "../api";
import { hasMathContent, textToLatex, renderLatex } from "../mathParser";
import VariantComparisonModal from "./VariantComparisonModal.vue";

const props = defineProps({
  result: {
    type: Object,
    required: true,
  },
  sourceTask: {
    type: String,
    default: "",
  },
  loading: {
    type: Boolean,
    default: false,
  },
});

const emit = defineEmits(["regenerate", "update"]);

const copied = ref(false);
const variants = computed(() => props.result?.variants || []);

const copyText = computed(() => {
  const lines = [];

  if (props.result?.id) {
    lines.push(`ID генерации: ${props.result.id}`);
    lines.push("");
  }

  if (props.result?.analysis) {
    lines.push("Анализ:");
    lines.push(props.result.analysis);
    lines.push("");
  }

  if (variants.value.length > 0) {
    lines.push("Варианты:");

    variants.value.forEach((variant) => {
      lines.push("");
      lines.push(`Вариант ${variant.number}`);
      lines.push(variant.task || "");

      if (variant.answer) {
        if (Array.isArray(variant.answer)) {
          lines.push("Ответы:");
          variant.answer.forEach((ans, idx) => {
            lines.push(`  ${idx + 1}. ${ans}`);
          });
        } else {
          lines.push(`Ответ: ${variant.answer}`);
        }
      }
    });
  }

  if (props.result?.raw_text) {
    lines.push("");
    lines.push("Raw text:");
    lines.push(props.result.raw_text);
  }

  return lines.join("\n");
});

async function copyResult() {
  await navigator.clipboard.writeText(copyText.value);
  copied.value = true;
  setTimeout(() => { copied.value = false; }, 1500);
}

// ============================================================
// Comparison Dashboard (replaces separate diff/validation/matrix)
// ============================================================

const showComparisonModal = ref(false);

function openComparison() {
  showComparisonModal.value = true;
}

function closeComparison() {
  showComparisonModal.value = false;
}

async function handleRegenerate(variantNumber) {
  emit("regenerate", variantNumber);
}

// ============================================================
// Inline editing of variants
// ============================================================

const editingVariants = ref({});
const editOriginals = ref({});
const editDrafts = ref({});
const savingVariant = ref(null);
const editError = ref({});

// ============================================================
// Export to DOCX / PDF
// ============================================================

const exportMode = ref("student");
const exportLoading = ref(false);
const exportError = ref("");

async function handleExport(format) {
  if (!props.result?.id) return;
  exportLoading.value = true;
  exportError.value = "";
  try {
    await exportGeneration(props.result.id, format, exportMode.value);
  } catch (err) {
    exportError.value = err.message || "Не удалось экспортировать файл.";
  } finally {
    exportLoading.value = false;
  }
}

function startEdit(variantNumber) {
  const variant = variants.value.find(v => v.number === variantNumber);
  if (!variant) return;

  editingVariants.value[variantNumber] = true;

  // Format answer for editing: array → multiline string, string → as-is
  const answerForEdit = Array.isArray(variant.answer)
    ? variant.answer.join("\n")
    : (variant.answer || "");

  editOriginals.value[variantNumber] = {
    task: variant.task || "",
    answer: answerForEdit,
  };
  editDrafts.value[variantNumber] = {
    task: variant.task || "",
    answer: answerForEdit,
  };
  editError.value[variantNumber] = "";
}

function cancelEdit(variantNumber) {
  editingVariants.value[variantNumber] = false;
  delete editOriginals.value[variantNumber];
  delete editDrafts.value[variantNumber];
  delete editError.value[variantNumber];
}

async function saveEdit(variantNumber) {
  const draft = editDrafts.value[variantNumber];
  if (!draft || !draft.task.trim()) {
    editError.value[variantNumber] = "Текст задания не может быть пустым.";
    return;
  }

  savingVariant.value = variantNumber;
  editError.value[variantNumber] = "";

  try {
    // Determine answer format: if original was array (multiline), convert back
    const originalAnswer = editOriginals.value[variantNumber].answer;
    const wasArray = originalAnswer.includes("\n");

    let answerPayload = draft.answer?.trim() || null;
    if (wasArray && answerPayload) {
      const lines = answerPayload.split("\n").map(l => l.trim()).filter(l => l);
      answerPayload = lines.length > 1 ? lines : lines[0] || null;
    }

    const payload = {
      task: draft.task.trim(),
      answer: answerPayload,
    };

    const response = await updateVariant(props.result.id, variantNumber, payload);

    const variant = variants.value.find(v => v.number === variantNumber);
    if (variant) {
      variant.task = response.variant.task;
      variant.answer = response.variant.answer;
      variant.edited = true;
    }

    emit("update", {
      variantNumber,
      variant: response.variant,
    });

    cancelEdit(variantNumber);
  } catch (err) {
    editError.value[variantNumber] = err.message || "Не удалось сохранить изменения.";
  } finally {
    savingVariant.value = null;
  }
}

function isEditing(variantNumber) {
  return !!editingVariants.value[variantNumber];
}

function isEdited(variant) {
  return !!variant.edited;
}

// ============================================================
// Math rendering in results
// ============================================================

function renderTaskText(text) {
  if (!text || !hasMathContent(text)) return text;
  const latex = textToLatex(text);
  return renderLatex(latex);
}

function renderAnswerText(text) {
  if (!text || !hasMathContent(text)) return text;
  const latex = textToLatex(text);
  return renderLatex(latex);
}


</script>

<template>
  <section class="result-view">
    <div class="result-header">
      <div>
        <h2>Результат генерации</h2>
        <p v-if="result.id" class="muted">
          ID генерации: {{ result.id }}
        </p>
        <p v-if="result.token_usage" class="muted token-usage">
          Токены: {{ result.token_usage.prompt_tokens }} prompt /
          {{ result.token_usage.completion_tokens }} completion /
          <strong>{{ result.token_usage.total_tokens }} total</strong>
        </p>
      </div>

      <div class="header-actions">
        <button
          v-if="variants.length >= 1 && !showComparisonModal"
          type="button"
          class="comparison-dashboard-btn"
          @click="openComparison"
        >
          📊 Сравнение вариантов
        </button>
        <button type="button" class="secondary-button" @click="copyResult">
          {{ copied ? "Скопировано" : "Скопировать результат" }}
        </button>
      </div>
    </div>

    <!-- Export controls -->
    <div class="export-controls">
      <div class="export-mode-group">
        <label class="export-label">Режим экспорта:</label>
        <div class="export-mode-buttons">
          <button
            type="button"
            class="mode-btn"
            :class="{ active: exportMode === 'student' }"
            @click="exportMode = 'student'"
          >
            Для учеников
          </button>
          <button
            type="button"
            class="mode-btn"
            :class="{ active: exportMode === 'teacher' }"
            @click="exportMode = 'teacher'"
          >
            Для учителя (с ответами)
          </button>
        </div>
      </div>
      <div class="export-buttons">
        <button
          type="button"
          class="export-btn export-btn-docx"
          :disabled="exportLoading"
          @click="handleExport('docx')"
        >
          <span v-if="exportLoading" class="spinner small"></span>
           Скачать DOCX
        </button>
        <button
          type="button"
          class="export-btn export-btn-pdf"
          :disabled="exportLoading"
          @click="handleExport('pdf')"
        >
          <span v-if="exportLoading" class="spinner small"></span>
           Скачать PDF
        </button>
      </div>
      <p v-if="exportError" class="form-error">{{ exportError }}</p>
    </div>

    <!-- Variant Comparison Modal -->
    <VariantComparisonModal
      v-if="showComparisonModal"
      :sourceTask="sourceTask"
      :variants="variants"
      @close="closeComparison"
    />

    <div v-if="result.analysis" class="result-block">
      <h3>Анализ исходного задания</h3>
      <p>{{ result.analysis }}</p>
    </div>

    <div v-if="variants.length" class="variants-list">
      <article
        v-for="variant in variants"
        :key="variant.number"
        class="variant-card"
        :class="{ 'variant-edited': isEdited(variant) }"
      >
        <div class="variant-header">
          <h3>
            Вариант {{ variant.number }}
          </h3>
          <div class="variant-actions">
            <!-- Edit mode buttons -->
            <template v-if="isEditing(variant.number)">
              <button
                type="button"
                class="save-button"
                :disabled="savingVariant === variant.number"
                @click="saveEdit(variant.number)"
              >
                <span v-if="savingVariant === variant.number" class="spinner small"></span>
                {{ savingVariant === variant.number ? "Сохранение..." : "Сохранить" }}
              </button>
              <button
                type="button"
                class="cancel-button"
                :disabled="savingVariant === variant.number"
                @click="cancelEdit(variant.number)"
              >
                Отмена
              </button>
            </template>
            <!-- Normal mode buttons -->
            <template v-else>
              <button
                type="button"
                class="edit-button"
                title="Редактировать вариант"
                @click="startEdit(variant.number)"
              >
                 Редактировать
              </button>
              <button
                type="button"
                class="regenerate-button"
                :disabled="props.loading"
                @click="handleRegenerate(variant.number)"
              >
                 Перегенерировать
              </button>
            </template>
          </div>
        </div>

        <!-- Edit mode: textarea for task -->
        <template v-if="isEditing(variant.number)">
          <div class="edit-field">
            <label class="edit-label">Текст задания:</label>
            <textarea
              v-model="editDrafts[variant.number].task"
              class="edit-textarea"
              rows="6"
              placeholder="Введите текст задания..."
            ></textarea>
          </div>
          <div class="edit-field">
            <label class="edit-label">Ответ для учителя:</label>
            <textarea
              v-model="editDrafts[variant.number].answer"
              class="edit-textarea"
              rows="3"
              placeholder="Введите ответ (необязательно)..."
            ></textarea>
          </div>
          <p v-if="editError[variant.number]" class="form-error">
            {{ editError[variant.number] }}
          </p>
        </template>
        <!-- Normal mode: display variant text -->
        <template v-else>
          <p class="task-text" v-html="renderTaskText(variant.task)"></p>

          <div v-if="variant.answer" class="answer">
            <strong>Ответ:</strong>
            <template v-if="Array.isArray(variant.answer)">
              <ol class="answer-list">
                <li
                  v-for="(ans, idx) in variant.answer"
                  :key="idx"
                  v-html="renderAnswerText(ans)"
                ></li>
              </ol>
            </template>
            <p v-else v-html="renderAnswerText(variant.answer)"></p>
          </div>
        </template>
      </article>
    </div>

    <div v-if="!variants.length && result.raw_text" class="result-block">
      <h3>Ответ модели</h3>
      <pre>{{ result.raw_text }}</pre>
    </div>

    <details v-else-if="result.raw_text" class="raw-text">
      <summary>Показать raw_text</summary>
      <pre>{{ result.raw_text }}</pre>
    </details>
  </section>
</template>
