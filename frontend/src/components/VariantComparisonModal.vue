<script setup>
import { ref, computed } from "vue";
import diff_match_patch from "diff-match-patch";

const props = defineProps({
  sourceTask: { type: String, default: "" },
  variants:   { type: Array,  default: () => [] },
});

const emit = defineEmits(["close"]);

const dmp = new diff_match_patch();
const selectedVariantNumber = ref(
  props.variants[0]?.number ?? 1
);

const selectedVariant = computed(() =>
  props.variants.find((v) => v.number === selectedVariantNumber.value) ||
  props.variants[0]
);

/* Escape HTML so injected diff markup is safe */
function escapeHtml(text) {
  return text
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#039;");
}

/* Build two HTML strings: left (source) and right (variant) */
function buildDiffHtml(source, variant) {
  const diffs = dmp.diff_main(source, variant);
  dmp.diff_cleanupSemantic(diffs);

  const left  = [];
  const right = [];

  for (const [op, text] of diffs) {
    const esc = escapeHtml(text);

    /* Do not highlight pure whitespace */
    if (text.trim() === "") {
      left.push(esc);
      right.push(esc);
      continue;
    }

    if (op === 0) {
      /* Equal */
      left.push(esc);
      right.push(esc);
    } else if (op === -1) {
      /* Delete — shows only in the left pane */
      left.push(`<span class="diff-delete">${esc}</span>`);
    } else if (op === 1) {
      /* Insert — shows only in the right pane */
      right.push(`<span class="diff-insert">${esc}</span>`);
    }
  }

  return { left: left.join(""), right: right.join("") };
}

const diffHtml = computed(() => {
  if (!selectedVariant.value) return { left: "", right: "" };
  return buildDiffHtml(props.sourceTask, selectedVariant.value.task);
});
</script>

<template>
  <div class="modal-overlay" @click.self="emit('close')">
    <div class="modal-content">
      <!-- Header -->
      <div class="modal-header">
        <h2>🔍 Сравнение вариантов</h2>
        <div class="header-controls">
          <label class="variant-selector">
            <span>Вариант:</span>
            <select v-model="selectedVariantNumber">
              <option
                v-for="v in variants"
                :key="v.number"
                :value="v.number"
              >
                Вариант {{ v.number }}
              </option>
            </select>
          </label>
          <button class="close-btn" @click="emit('close')" title="Закрыть">
            ✕
          </button>
        </div>
      </div>

      <!-- Body -->
      <div class="modal-body">
        <!-- Left: original -->
        <div class="compare-pane">
          <div class="pane-header">
            <span class="pane-label">📄 Оригинальное задание</span>
          </div>
          <div class="pane-content" v-html="diffHtml.left"></div>
        </div>

        <!-- Right: generated variant -->
        <div class="compare-pane">
          <div class="pane-header">
            <span class="pane-label">
              📝 Вариант {{ selectedVariantNumber }}
            </span>
          </div>
          <div class="pane-content" v-html="diffHtml.right"></div>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
/* ── Overlay ── */
.modal-overlay {
  position: fixed;
  top: 0;
  left: 0;
  right: 0;
  bottom: 0;
  background: rgba(0, 0, 0, 0.55);
  backdrop-filter: blur(4px);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 1000;
  padding: 24px;
}

/* ── Modal window ── */
.modal-content {
  background: #ffffff;
  border-radius: 16px;
  box-shadow: 0 20px 60px rgba(0, 0, 0, 0.25);
  max-width: 1200px;
  width: 100%;
  max-height: 90vh;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

/* ── Header ── */
.modal-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 18px 24px;
  border-bottom: 1px solid #e5e5e5;
  background: #fafafa;
  flex-shrink: 0;
}
.modal-header h2 {
  margin: 0;
  font-size: 20px;
  color: #1a1a1a;
  letter-spacing: -0.02em;
}

.header-controls {
  display: flex;
  align-items: center;
  gap: 16px;
}

.variant-selector {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 14px;
  color: #555;
}
.variant-selector select {
  padding: 6px 12px;
  border: 1px solid #ccc;
  border-radius: 8px;
  font-size: 14px;
  background: #fff;
  cursor: pointer;
  outline: none;
}
.variant-selector select:focus {
  border-color: #21a038;
}

.close-btn {
  width: 36px;
  height: 36px;
  display: flex;
  align-items: center;
  justify-content: center;
  border: 1px solid #ddd;
  border-radius: 8px;
  background: #fff;
  color: #666;
  font-size: 16px;
  cursor: pointer;
  transition: all 0.15s ease;
}
.close-btn:hover {
  background: #ffeaea;
  border-color: #e57373;
  color: #c62828;
}

/* ── Body (two columns) ── */
.modal-body {
  display: flex;
  flex: 1;
  overflow: hidden;
}

.compare-pane {
  flex: 1 1 50%;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  border-right: 1px solid #e5e5e5;
}
.compare-pane:last-child {
  border-right: none;
}

.pane-header {
  padding: 12px 20px;
  background: #f5f5f5;
  border-bottom: 1px solid #e5e5e5;
  font-size: 12px;
  font-weight: 700;
  color: #666;
  text-transform: uppercase;
  letter-spacing: 0.6px;
  flex-shrink: 0;
}

.pane-content {
  flex: 1;
  padding: 20px;
  overflow-y: auto;
  font-size: 15px;
  line-height: 1.65;
  color: #1a1a1a;
  white-space: pre-wrap;
  word-break: break-word;
}

/* ── Diff colours ── */
/* Insertions: light green, always visible */
:deep(.diff-insert) {
  background-color: #c8f5d8;
  color: #0a3d1a;
  padding: 1px 2px;
  border-radius: 3px;
  font-weight: 500;
}

/* Deletions: light red, strikethrough */
:deep(.diff-delete) {
  background-color: #ffe0e0;
  color: #a00000;
  text-decoration: line-through;
  padding: 1px 2px;
  border-radius: 3px;
}

/* ── Responsive ── */
@media (max-width: 768px) {
  .modal-body {
    flex-direction: column;
  }
  .compare-pane {
    border-right: none;
    border-bottom: 1px solid #e5e5e5;
  }
  .compare-pane:last-child {
    border-bottom: none;
  }
}
</style>
