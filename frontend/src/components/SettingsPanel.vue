<script setup>
import { computed, ref } from "vue";

const props = defineProps({
  settings: {
    type: Object,
    required: true,
  },
  disabled: {
    type: Boolean,
    default: false,
  },
  canSubmit: {
    type: Boolean,
    default: false,
  },
});

const emit = defineEmits(["update", "submit"]);

const SUBJECTS = [
  "Математика",
  "Алгебра",
  "Геометрия",
  "Русский язык",
  "Литература",
  "Физика",
  "Химия",
  "Биология",
  "История",
  "Обществознание",
  "География",
  "Информатика",
  "Английский язык",
  "Немецкий язык",
  "Французский язык",
  "Физкультура",
  "Музыка",
  "ИЗО",
  "Технология",
  "ОБЖ",
];

const GRADE_LEVELS = ["Младшая", "Средняя", "Старшая"];

const VARIATION_TYPES = [
  {
    key: "number_replace",
    label: "Замена чисел и величин",
    icon: "🔢",
    tip: "Заменить все числа в условии на другие, сохранив тип операций и сложность. Пример: 25 + 17 × 3 → 34 + 26 × 2.",
  },
  {
    key: "order_change",
    label: "Перестановка элементов",
    icon: "🔀",
    tip: "Изменить порядок слагаемых, условий, пунктов списка или вариантов ответов. Структура и логика задачи остаются прежними.",
  },
  {
    key: "synonym_replace",
    label: "Синонимы формулировок",
    icon: "✏️",
    tip: "Заменить глаголы и описательные слова на синонимы: «вычислите» → «найдите значение», «прямоугольник» → «четырёхугольник с прямыми углами». Числа и формулы не меняются.",
  },
  {
    key: "context_change",
    label: "Замена контекста",
    icon: "🎭",
    tip: "Заменить бытовую ситуацию на другую с теми же математическими отношениями: яблоки → апельсины, поезд → автобус. Числа и операции остаются.",
  },
  {
    key: "name_unit_change",
    label: "Имена и единицы",
    icon: "📏",
    tip: "Заменить имена (Аня → Борис), названия (Москва → Казань), единицы измерения (метры → километры) с пересчётом чисел при необходимости.",
  },
  {
    key: "step_reorder",
    label: "Порядок шагов",
    icon: "↕️",
    tip: "Изменить порядок подпунктов или шагов в многошаговом задании. Не适用于 одношаговых заданий.",
  },
];

const PRESETS = [
  {
    key: "all",
    label: "Все типы",
    icon: "✨",
    description: "Максимальное разнообразие: все типы вариации одновременно",
    types: VARIATION_TYPES.map((v) => v.key),
  },
  {
    key: "numbers_only",
    label: "Только числа",
    icon: "🔢",
    description: "Менять только числовые данные, всё остальное без изменений",
    types: ["number_replace"],
  },
  {
    key: "context_only",
    label: "Только контекст",
    icon: "🎭",
    description: "Менять сюжет и имена, числа и структуру сохранять",
    types: ["context_change", "name_unit_change"],
  },
  {
    key: "text_only",
    label: "Только формулировки",
    icon: "✏️",
    description: "Менять слова и порядок, числа и контекст сохранять",
    types: ["synonym_replace", "order_change"],
  },
];

const selectedVariationTypes = computed(() => props.settings.variation_types || []);
const activePreset = ref(null);

function updateSettings(updates) {
  emit("update", updates);
}

function toggleVariationType(key) {
  const current = [...selectedVariationTypes.value];
  const idx = current.indexOf(key);
  if (idx === -1) {
    current.push(key);
  } else {
    current.splice(idx, 1);
  }
  activePreset.value = null;
  updateSettings({ variation_types: current });
}

function applyPreset(preset) {
  activePreset.value = preset.key;
  updateSettings({ variation_types: [...preset.types] });
}

function selectAll() {
  activePreset.value = "all";
  updateSettings({ variation_types: VARIATION_TYPES.map((v) => v.key) });
}

function selectNone() {
  activePreset.value = null;
  updateSettings({ variation_types: [] });
}

function handleSubmit() {
  emit("submit");
}
</script>

<template>
  <div class="settings-panel">
    <h2 class="settings-title">Параметры генерации</h2>

    <!-- Subject -->
    <div class="settings-section">
      <label class="settings-label" for="settings-subject">Предмет</label>
      <select
        id="settings-subject"
        class="settings-select"
        :value="settings.subject"
        :disabled="disabled"
        @change="updateSettings({ subject: $event.target.value })"
      >
        <option value="">— Не выбран —</option>
        <option v-for="subj in SUBJECTS" :key="subj" :value="subj">
          {{ subj }}
        </option>
      </select>
    </div>

    <!-- Grade Level -->
    <div class="settings-section">
      <span class="settings-label">Уровень школы</span>
      <div class="grade-level-buttons">
        <button
          v-for="level in GRADE_LEVELS"
          :key="level"
          type="button"
          class="grade-btn"
          :class="{ active: settings.grade_level === level }"
          :disabled="disabled"
          @click="updateSettings({ grade_level: level })"
        >
          {{ level }}
        </button>
      </div>
    </div>

    <!-- Variants Count -->
    <div class="settings-section">
      <label class="settings-label" for="variants-count">
        Количество вариантов
        <span class="settings-value">{{ settings.variants_count }}</span>
      </label>
      <input
        id="variants-count"
        type="range"
        class="settings-range"
        :value="settings.variants_count"
        :disabled="disabled"
        min="2"
        max="10"
        step="1"
        @input="updateSettings({ variants_count: parseInt($event.target.value) })"
      />
      <div class="range-labels">
        <span>2</span>
        <span>10</span>
      </div>
    </div>

    <!-- With Answers -->
    <div class="settings-section">
      <label class="settings-checkbox-label">
        <input
          type="checkbox"
          :checked="settings.with_answers"
          :disabled="disabled"
          @change="updateSettings({ with_answers: $event.target.checked })"
        />
        <span class="settings-checkbox-custom"></span>
        Генерировать ответы
      </label>
    </div>

    <!-- Variation Presets -->
    <div class="settings-section">
      <span class="settings-label">Быстрые пресеты</span>
      <div class="presets-grid">
        <button
          v-for="preset in PRESETS"
          :key="preset.key"
          type="button"
          class="preset-btn"
          :class="{ active: activePreset === preset.key }"
          :disabled="disabled"
          :title="preset.description"
          @click="applyPreset(preset)"
        >
          <span class="preset-icon">{{ preset.icon }}</span>
          <span class="preset-label">{{ preset.label }}</span>
        </button>
      </div>
    </div>

    <!-- Variation Types -->
    <div class="settings-section">
      <div class="variation-header">
        <span class="settings-label">Характер вариации</span>
        <div class="variation-quick-actions">
          <button
            type="button"
            class="quick-action-btn"
            :disabled="disabled"
            @click="selectAll"
          >
            Все
          </button>
          <button
            type="button"
            class="quick-action-btn"
            :disabled="disabled"
            @click="selectNone"
          >
            Нет
          </button>
        </div>
      </div>
      <span class="settings-hint">
        <template v-if="selectedVariationTypes.length === 0">
          Не выбрано — будут использованы все типы
        </template>
        <template v-else>
          Выбрано: {{ selectedVariationTypes.length }} из {{ VARIATION_TYPES.length }}
        </template>
      </span>
      <div class="settings-variation-list">
        <label
          v-for="vt in VARIATION_TYPES"
          :key="vt.key"
          class="settings-variation-checkbox"
          :class="{ selected: selectedVariationTypes.includes(vt.key) }"
        >
          <input
            type="checkbox"
            :checked="selectedVariationTypes.includes(vt.key)"
            :disabled="disabled"
            @change="toggleVariationType(vt.key)"
          />
          <span class="settings-checkbox-variant"></span>
          <span class="settings-variation-label">
            <span class="variation-icon">{{ vt.icon }}</span>
            {{ vt.label }}
          </span>
          <span class="tooltip-trigger" :title="vt.tip">
            <span class="tooltip-icon">?</span>
          </span>
        </label>
      </div>
    </div>

    <!-- Submit Button -->
    <button
      type="button"
      class="sber-button sber-button--primary sber-button--l sber-button--full"
      :disabled="disabled || !canSubmit"
      @click="handleSubmit"
    >
      {{ disabled ? "Генерация..." : "Сгенерировать варианты" }}
    </button>
  </div>
</template>
