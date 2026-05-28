<script setup>
import { computed, ref } from "vue";
import { updateVariant, exportGeneration, validateGeneration, getComparisonMatrix } from "../api";
import { hasMathContent, textToLatex, renderLatex } from "../mathParser";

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
        lines.push(`Ответ: ${variant.answer}`);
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
// Char-level diff: source_task vs variant
// ============================================================

const showDiff = ref(false);
const selectedVariantIdx = ref(0);

function charDiff(oldStr, newStr) {
  const m = oldStr.length;
  const n = newStr.length;

  const MAX_LEN = 3000;
  if (m > MAX_LEN || n > MAX_LEN) {
    return wordDiffFallback(oldStr, newStr);
  }

  const dp = Array(m + 1).fill(null).map(() => Array(n + 1).fill(0));
  for (let i = 1; i <= m; i++) {
    for (let j = 1; j <= n; j++) {
      if (oldStr[i - 1] === newStr[j - 1]) {
        dp[i][j] = dp[i - 1][j - 1] + 1;
      } else {
        dp[i][j] = Math.max(dp[i - 1][j], dp[i][j - 1]);
      }
    }
  }

  const ops = [];
  let i = m, j = n;
  while (i > 0 || j > 0) {
    if (i > 0 && j > 0 && oldStr[i - 1] === newStr[j - 1]) {
      ops.push({ type: "same", char: oldStr[i - 1] });
      i--;
      j--;
    } else if (j > 0 && (i === 0 || dp[i][j - 1] >= dp[i - 1][j])) {
      ops.push({ type: "added", char: newStr[j - 1] });
      j--;
    } else {
      ops.push({ type: "removed", char: oldStr[i - 1] });
      i--;
    }
  }

  ops.reverse();

  const segments = [];
  let last = null;
  for (const op of ops) {
    if (last && last.type === op.type) {
      last.text += op.char;
    } else {
      last = { type: op.type, text: op.char };
      segments.push(last);
    }
  }

  return segments;
}

function wordDiffFallback(oldStr, newStr) {
  const oldWords = oldStr.split(/\s+/);
  const newWords = newStr.split(/\s+/);
  const segments = [];

  const maxLen = Math.max(oldWords.length, newWords.length);
  for (let i = 0; i < maxLen; i++) {
    const ow = oldWords[i] || "";
    const nw = newWords[i] || "";
    if (ow === nw) {
      segments.push({ type: "same", text: ow + " " });
    } else {
      if (ow) segments.push({ type: "removed", text: ow + " " });
      if (nw) segments.push({ type: "added", text: nw + " " });
    }
  }

  return segments;
}

const diffTaskSegments = computed(() => {
  if (!showDiff.value) return null;
  const source = props.sourceTask || "";
  const variant = variants.value[selectedVariantIdx.value];
  if (!variant) return null;

  const variantTask = variant.task || "";
  return charDiff(source, variantTask);
});

const diffAnswerSegments = computed(() => {
  if (!showDiff.value) return null;
  const variant = variants.value[selectedVariantIdx.value];
  if (!variant || !variant.answer) return null;

  return [{ type: "added", text: variant.answer }];
});

const diffStats = computed(() => {
  if (!diffTaskSegments.value) return null;

  let removed = 0;
  let added = 0;
  let same = 0;

  for (const seg of diffTaskSegments.value) {
    if (seg.type === "removed") removed += seg.text.length;
    else if (seg.type === "added") added += seg.text.length;
    else same += seg.text.length;
  }

  const total = same + removed + added;
  const similarity = total > 0 ? Math.round((same / total) * 100) : 100;

  return { removed, added, same, similarity };
});

const variantOptions = computed(() =>
  variants.value.map((v, i) => ({ index: i, label: `Вариант ${v.number}` }))
);

function onShowDiff() {
  showDiff.value = true;
  selectedVariantIdx.value = 0;
}

function onHideDiff() {
  showDiff.value = false;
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
  editOriginals.value[variantNumber] = {
    task: variant.task || "",
    answer: variant.answer || "",
  };
  editDrafts.value[variantNumber] = {
    task: variant.task || "",
    answer: variant.answer || "",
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
    const payload = {
      task: draft.task.trim(),
      answer: draft.answer?.trim() || null,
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

// ============================================================
// Validation
// ============================================================

const showValidation = ref(false);
const validationLoading = ref(false);
const validationResult = ref(null);
const validationError = ref("");
const validationUseLlm = ref(false);

async function runValidation() {
  if (!props.result?.id) return;
  validationLoading.value = true;
  validationError.value = "";
  validationResult.value = null;

  try {
    const result = await validateGeneration(props.result.id, validationUseLlm.value);
    validationResult.value = result;
    showValidation.value = true;
  } catch (err) {
    validationError.value = err.message || "Не удалось выполнить проверку качества.";
  } finally {
    validationLoading.value = false;
  }
}

function toggleValidation() {
  if (!showValidation.value) {
    runValidation();
  } else {
    showValidation.value = false;
  }
}

const validationScoreColor = computed(() => {
  if (!validationResult.value) return "";
  const score = validationResult.value.overall_score;
  if (score >= 80) return "#2e7d32";
  if (score >= 60) return "#f57c00";
  return "#c62828";
});

const validationScoreLabel = computed(() => {
  if (!validationResult.value) return "";
  const score = validationResult.value.overall_score;
  if (score >= 80) return "Отлично";
  if (score >= 60) return "Хорошо";
  if (score >= 40) return "Требует внимания";
  return "Проблемы";
});

// ============================================================
// Comparison Matrix
// ============================================================

const showMatrix = ref(false);
const matrixLoading = ref(false);
const matrixResult = ref(null);
const matrixError = ref("");

async function runComparison() {
  if (!props.result?.id) return;
  matrixLoading.value = true;
  matrixError.value = "";
  matrixResult.value = null;

  try {
    const result = await getComparisonMatrix(props.result.id);
    matrixResult.value = result;
    showMatrix.value = true;
  } catch (err) {
    matrixError.value = err.message || "Не удалось построить матрицу сравнения.";
  } finally {
    matrixLoading.value = false;
  }
}

function toggleMatrix() {
  if (!showMatrix.value) {
    runComparison();
  } else {
    showMatrix.value = false;
  }
}

function similarityColor(score) {
  if (score >= 0.85) return "#c62828";  // too similar
  if (score >= 0.70) return "#f57c00";  // somewhat similar
  return "#2e7d32";  // good diversity
}

function similarityLabel(score) {
  if (score >= 0.85) return "Слишком похожи";
  if (score >= 0.70) return "Умеренно похожи";
  if (score >= 0.50) return "Хорошо";
  return "Очень разные";
}

function checkName(key) {
  const names = {
    has_task_text: "Текст задания",
    has_task_structure: "Структура задания",
    similar_length: "Сопоставимая длина",
    similar_complexity: "Схожая сложность",
    unique_variants: "Уникальность вариантов",
    valid_latex: "Корректность формул",
    valid_answers: "Корректность ответов",
    all_answers_present: "Все ответы на месте",
    solvability: "Решаемость",
    difficulty_match: "Соответствие сложности",
    task_type_preserved: "Сохранение типа задания",
    diversity: "Разнообразие вариантов",
    answer_correctness: "Правильность ответов",
  };
  return names[key] || key;
}

function conceptLabel(key) {
  const labels = {
    numbers: "Числа",
    names: "Имена",
    context: "Контекст",
    order: "Порядок",
    synonyms: "Синонимы",
  };
  return labels[key] || key;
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
          v-if="variants.length >= 1 && !showDiff && !showValidation && !showMatrix"
          type="button"
          class="diff-toggle-btn"
          @click="onShowDiff"
        >
          🔍 Сравнить с исходным
        </button>
        <button
          v-if="variants.length >= 1 && !showDiff && !showValidation && !showMatrix"
          type="button"
          class="validation-btn"
          @click="runValidation"
          :disabled="validationLoading"
        >
          ✅ Проверить качество
        </button>
        <button
          v-if="variants.length >= 2 && !showDiff && !showValidation && !showMatrix"
          type="button"
          class="matrix-btn"
          @click="runComparison"
          :disabled="matrixLoading"
        >
          📊 Матрица сравнения
        </button>
        <button
          v-if="showDiff"
          type="button"
          class="diff-toggle-btn active"
          @click="onHideDiff"
        >
          ✕ Скрыть сравнение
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
          📄 Скачать DOCX
        </button>
        <button
          type="button"
          class="export-btn export-btn-pdf"
          :disabled="exportLoading"
          @click="handleExport('pdf')"
        >
          <span v-if="exportLoading" class="spinner small"></span>
          📕 Скачать PDF
        </button>
      </div>
      <p v-if="exportError" class="form-error">{{ exportError }}</p>
    </div>

    <!-- Validation panel -->
    <div v-if="showValidation" class="validation-panel">
      <div class="validation-header">
        <h3>Проверка качества генерации</h3>
        <div class="validation-controls">
          <label class="validation-llm-toggle">
            <input
              type="checkbox"
              v-model="validationUseLlm"
              :disabled="validationLoading"
            />
            <span>LLM-проверка (медленнее, но точнее)</span>
          </label>
          <button
            type="button"
            class="validation-rerun-btn"
            @click="runValidation"
            :disabled="validationLoading"
          >
            <span v-if="validationLoading" class="spinner small"></span>
            🔄 Перепроверить
          </button>
          <button
            type="button"
            class="close-panel-btn"
            @click="showValidation = false"
          >
            ✕ Закрыть
          </button>
        </div>
      </div>

      <div v-if="validationLoading" class="loading-state">
        <span class="spinner"></span>
        <span>Проверка качества...</span>
      </div>

      <div v-else-if="validationError" class="error">
        {{ validationError }}
      </div>

      <template v-else-if="validationResult">
        <!-- Overall score -->
        <div class="validation-score">
          <div class="score-circle" :style="{ borderColor: validationScoreColor }">
            <span class="score-number" :style="{ color: validationScoreColor }">
              {{ validationResult.overall_score }}
            </span>
            <span class="score-label">/ 100</span>
          </div>
          <div class="score-info">
            <span class="score-status" :class="validationResult.passed ? 'passed' : 'failed'">
              {{ validationResult.passed ? '✅ Проверка пройдена' : '⚠️ Есть замечания' }}
            </span>
            <span class="score-label-text">{{ validationScoreLabel }}</span>
            <span class="score-mode">Режим: {{ validationResult.mode === 'heuristic' ? 'Эвристический (быстрый)' : 'LLM-проверка' }}</span>
          </div>
        </div>

        <!-- Individual checks -->
        <div class="validation-checks">
          <h4>Детали проверки</h4>
          <div
            v-for="(check, name) in validationResult.checks"
            :key="name"
            class="check-item"
            :class="check.passed ? 'check-passed' : 'check-failed'"
          >
            <span class="check-icon">{{ check.passed ? '✅' : '❌' }}</span>
            <div class="check-info">
              <span class="check-name">{{ checkName(name) }}</span>
              <span class="check-detail">{{ check.detail }}</span>
            </div>
            <span v-if="check.score !== undefined && check.score !== 0" class="check-score">
              {{ check.score }}/100
            </span>
          </div>
        </div>

        <!-- Warnings -->
        <div v-if="validationResult.warnings && validationResult.warnings.length" class="validation-warnings">
          <h4>⚠️ Предупреждения</h4>
          <ul>
            <li
              v-for="(warning, idx) in validationResult.warnings"
              :key="idx"
              class="warning-item"
            >
              <span class="warning-badge" :class="warning.severity">
                {{ warning.severity === 'error' ? '🔴' : '🟡' }}
              </span>
              <span>
                <span v-if="warning.variant_numbers && warning.variant_numbers.length">
                  Варианты {{ warning.variant_numbers.join(', ') }}:
                </span>
                {{ warning.issue }}
              </span>
            </li>
          </ul>
        </div>

        <!-- Recommendations -->
        <div v-if="validationResult.recommendations && validationResult.recommendations.length" class="validation-recommendations">
          <h4>💡 Рекомендации</h4>
          <ul>
            <li
              v-for="(rec, idx) in validationResult.recommendations"
              :key="idx"
            >
              {{ rec }}
            </li>
          </ul>
        </div>
      </template>
    </div>

    <!-- Comparison matrix panel -->
    <div v-if="showMatrix" class="matrix-panel">
      <div class="matrix-header">
        <h3>Матрица сравнения вариантов</h3>
        <div class="matrix-controls">
          <button
            type="button"
            class="validation-rerun-btn"
            @click="runComparison"
            :disabled="matrixLoading"
          >
            🔄 Обновить
          </button>
          <button
            type="button"
            class="close-panel-btn"
            @click="showMatrix = false"
          >
            ✕ Закрыть
          </button>
        </div>
      </div>

      <div v-if="matrixLoading" class="loading-state">
        <span class="spinner"></span>
        <span>Построение матрицы...</span>
      </div>

      <div v-else-if="matrixError" class="error">
        {{ matrixError }}
      </div>

      <template v-else-if="matrixResult">
        <!-- Summary stats -->
        <div class="matrix-summary">
          <div class="summary-item">
            <span class="summary-label">Среднее сходство</span>
            <span class="summary-value" :style="{ color: similarityColor(matrixResult.average_similarity) }">
              {{ (matrixResult.average_similarity * 100).toFixed(1) }}%
            </span>
          </div>
          <div class="summary-item">
            <span class="summary-label">Макс. сходство</span>
            <span class="summary-value" :style="{ color: similarityColor(matrixResult.max_similarity) }">
              {{ (matrixResult.max_similarity * 100).toFixed(1) }}%
            </span>
          </div>
          <div class="summary-item">
            <span class="summary-label">Мин. сходство</span>
            <span class="summary-value" :style="{ color: similarityColor(matrixResult.min_similarity) }">
              {{ (matrixResult.min_similarity * 100).toFixed(1) }}%
            </span>
          </div>
          <div class="summary-item" v-if="matrixResult.has_warnings">
            <span class="summary-label">⚠️ Предупреждения</span>
            <span class="summary-value warning">
              {{ matrixResult.warnings.length }}
            </span>
          </div>
        </div>

        <!-- Warnings list -->
        <div v-if="matrixResult.has_warnings" class="matrix-warnings">
          <h4>⚠️ Предупреждения о схожести</h4>
          <ul>
            <li v-for="(warning, idx) in matrixResult.warnings" :key="idx">
              {{ warning }}
            </li>
          </ul>
        </div>

        <!-- Similarity matrix table -->
        <div class="matrix-table-wrapper">
          <table class="matrix-table">
            <thead>
              <tr>
                <th>Пара вариантов</th>
                <th>Сходство</th>
                <th>Изменённые концепции</th>
                <th>Различия</th>
                <th>Статус</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(pair, idx) in matrixResult.pairs" :key="'p' + idx">
                <td class="pair-label">
                  В{{ pair.variant_i }} ↔ В{{ pair.variant_j }}
                </td>
                <td>
                  <div class="similarity-bar">
                    <div
                      class="similarity-fill"
                      :style="{
                        width: (pair.similarity_score * 100) + '%',
                        backgroundColor: similarityColor(pair.similarity_score)
                      }"
                    ></div>
                    <span class="similarity-value">{{ (pair.similarity_score * 100).toFixed(1) }}%</span>
                  </div>
                </td>
                <td class="concepts-cell">
                  <span
                    v-for="concept in pair.changed_concepts"
                    :key="concept"
                    class="concept-tag"
                  >
                    {{ conceptLabel(concept) }}
                  </span>
                </td>
                <td class="diff-cell">
                  <span class="diff-stat">Δ{{ pair.word_diff }} сл.</span>
                  <span class="diff-stat">Δ{{ pair.char_diff }} зн.</span>
                </td>
                <td v-if="pair.warning" class="warning-cell">
                  <span class="warning-text">⚠️ {{ pair.warning }}</span>
                </td>
                <td v-else class="ok-cell">
                  ✅ OK
                </td>
              </tr>
            </tbody>
          </table>
        </div>

        <!-- Source comparison -->
        <div class="source-comparison">
          <h4>Сравнение с исходным заданием</h4>
          <div class="source-comp-list">
            <div
              v-for="comp in matrixResult.source_comparison"
              :key="comp.variant_number"
              class="source-comp-item"
            >
              <span class="source-comp-label">Вариант {{ comp.variant_number }}</span>
              <div class="source-comp-bar">
                <div
                  class="source-comp-fill"
                  :style="{ width: (comp.similarity_to_source * 100) + '%' }"
                ></div>
              </div>
              <span class="source-comp-value">
                {{ (comp.similarity_to_source * 100).toFixed(1) }}%
              </span>
            </div>
          </div>
        </div>
      </template>
    </div>
    <div v-if="showDiff && variants.length >= 1" class="diff-panel">
      <h3>Сравнение: исходное задание vs сгенерированный вариант</h3>

      <!-- Variant selector -->
      <div class="diff-controls">
        <div class="diff-select-group">
          <label>Показать вариант:</label>
          <select v-model.number="selectedVariantIdx">
            <option
              v-for="opt in variantOptions"
              :key="opt.index"
              :value="opt.index"
            >
              {{ opt.label }}
            </option>
          </select>
        </div>
      </div>

      <!-- Diff stats -->
      <div v-if="diffStats" class="diff-stats">
        <span class="stat-item stat-similarity">
          Сходство: <strong>{{ diffStats.similarity }}%</strong>
        </span>
        <span class="stat-item stat-removed">
          Удалено символов: <strong>{{ diffStats.removed }}</strong>
        </span>
        <span class="stat-item stat-added">
          Добавлено символов: <strong>{{ diffStats.added }}</strong>
        </span>
      </div>

      <!-- Legend -->
      <div class="diff-legend">
        <span class="legend-item legend-same">Неизменённый текст</span>
        <span class="legend-item legend-removed">− Удалён из исходного</span>
        <span class="legend-item legend-added">+ Добавлен в варианте</span>
      </div>

      <!-- Char-level diff of task text -->
      <div class="diff-section">
        <h4>Текст задания</h4>
        <div class="diff-content char-diff">
          <template v-if="diffTaskSegments && diffTaskSegments.length > 0">
            <span
              v-for="(seg, i) in diffTaskSegments"
              :key="i"
              :class="['char-seg', `char-${seg.type}`]"
            >{{ seg.text }}</span>
          </template>
          <div v-else class="diff-empty">Нет различий</div>
        </div>
      </div>

      <!-- Variant answer (shown as added) -->
      <div v-if="variants[selectedVariantIdx]?.answer" class="diff-section">
        <h4>Ответ для {{ variants[selectedVariantIdx].number }}-го варианта</h4>
        <div class="diff-content variant-answer">
          {{ variants[selectedVariantIdx].answer }}
        </div>
      </div>
    </div>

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
            <span v-if="isEdited(variant)" class="edited-badge" title="Отредактировано">
              ✏️
            </span>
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
                ✏️ Редактировать
              </button>
              <button
                type="button"
                class="regenerate-button"
                :disabled="props.loading"
                @click="handleRegenerate(variant.number)"
              >
                🔄 Перегенерировать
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
            <p v-html="renderAnswerText(variant.answer)"></p>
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
