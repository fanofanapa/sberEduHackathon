<script setup>
import { ref, computed, onMounted } from "vue";
import { getComparisonDashboard, validateGeneration } from "../api";

const props = defineProps({
  generationId: { type: Number, required: true },
  sourceTask: { type: String, default: "" },
  variants: { type: Array, default: () => [] },
  variationTypes: { type: Array, default: () => [] },
  loading: { type: Boolean, default: false },
});

const emit = defineEmits(["close"]);

const activeTab = ref("source");
const dashboardLoading = ref(false);
const dashboard = ref(null);
const dashboardError = ref("");
const expandedPairKey = ref(null);
const showValidation = ref(false);
const validationLoading = ref(false);
const validationResult = ref(null);
const validationUseLlm = ref(false);

const CATEGORY_ICONS = {
  numbers: "🔢", names: "👤", context: "🌍",
  instructions: "📝", order: "🔄", synonyms: "🔤",
};
const CATEGORY_LABELS = {
  numbers: "Числа", names: "Имена", context: "Контекст",
  instructions: "Инструкции", order: "Порядок", synonyms: "Формулировки",
};
const VARIATION_LABELS = {
  number_replace: "Замена чисел",
  order_change: "Перестановка элементов",
  synonym_replace: "Синонимическая замена",
  context_change: "Замена контекста",
  name_unit_change: "Замена имён/единиц",
  step_reorder: "Перестановка шагов",
};

function catIcon(c) { return CATEGORY_ICONS[c] || "✏️"; }
function catLabel(c) { return CATEGORY_LABELS[c] || c; }
function varLabel(t) { return VARIATION_LABELS[t] || t; }

function simColor(s) {
  if (s >= 0.85) return "#c62828";
  if (s >= 0.70) return "#f57c00";
  if (s >= 0.50) return "#e8a500";
  return "#2e7d32";
}
function simBg(s) {
  if (s >= 0.85) return "rgba(198,40,40,0.08)";
  if (s >= 0.70) return "rgba(245,124,0,0.08)";
  if (s >= 0.50) return "rgba(232,165,0,0.08)";
  return "rgba(46,125,50,0.08)";
}
function scoreColor(s) {
  if (s >= 80) return "#2e7d32";
  if (s >= 50) return "#f57c00";
  return "#c62828";
}

function getPairDetail(a, b) {
  if (!dashboard.value?.pair_details) return null;
  return dashboard.value.pair_details.find(
    (p) => p.variant_a === a && p.variant_b === b
  );
}

function expandedDetailKey(variantI, variantJ) {
  return "pair-" + variantI + "-" + variantJ;
}

function togglePair(key) {
  expandedPairKey.value = expandedPairKey.value === key ? null : key;
}

async function loadDashboard() {
  dashboardLoading.value = true;
  dashboardError.value = "";
  try {
    dashboard.value = await getComparisonDashboard(props.generationId);
  } catch (err) {
    dashboardError.value = err.message || "Не удалось загрузить данные сравнения.";
  } finally {
    dashboardLoading.value = false;
  }
}

async function runValidation() {
  validationLoading.value = true;
  validationResult.value = null;
  try {
    validationResult.value = await validateGeneration(
      props.generationId, validationUseLlm.value
    );
    showValidation.value = true;
  } catch (err) {
    dashboardError.value = err.message || "Не удалось выполнить проверку.";
  } finally {
    validationLoading.value = false;
  }
}

onMounted(() => loadDashboard());
</script>

<template>
  <div class="comparison-dashboard">
    <!-- Header -->
    <div class="dashboard-header">
      <h2>📊 Панель сравнения</h2>
      <button class="close-btn" @click="emit('close')" title="Закрыть">✕</button>
    </div>

    <!-- Loading -->
    <div v-if="dashboardLoading" class="loading-state">
      <span class="spinner"></span>
      <span>Загрузка данных сравнения...</span>
    </div>

    <!-- Error -->
    <div v-else-if="dashboardError" class="error">{{ dashboardError }}</div>

    <template v-else-if="dashboard">
      <!-- Tabs -->
      <div class="dashboard-tabs">
        <button class="tab-btn" :class="{ active: activeTab === 'source' }"
                @click="activeTab = 'source'">📄 Исходное → Варианты</button>
        <button class="tab-btn" :class="{ active: activeTab === 'matrix' }"
                @click="activeTab = 'matrix'">📋 Матрица</button>
        <button v-if="variationTypes.length > 0" class="tab-btn"
                :class="{ active: activeTab === 'compliance' }"
                @click="activeTab = 'compliance'">🎯 Проверка вариации</button>
        <button class="tab-btn validate-tab-btn"
                :class="{ active: showValidation }"
                @click="showValidation ? (showValidation = false) : runValidation()"
                :disabled="validationLoading">
          <span v-if="validationLoading" class="spinner small"></span>
          {{ showValidation ? "Закрыть" : "✅ Качество" }}
        </button>
      </div>

      <!-- ====== TAB 1: Source vs Variants ====== -->
      <div v-if="activeTab === 'source'" class="tab-content">
        <div class="source-stats">
          <div class="stat-card" v-for="d in dashboard.source_diffs"
               :key="'s-' + d.variant_number">
            <div class="stat-card-header">
              <span class="stat-card-title">Вариант {{ d.variant_number }}</span>
              <span class="stat-card-badge"
                    :style="{ backgroundColor: simBg(d.similarity), color: simColor(d.similarity) }">
                {{ (d.similarity * 100).toFixed(0) }}%
              </span>
            </div>
            <div class="stat-card-summary">{{ d.change_summary }}</div>
            <div class="stat-bar-wrap">
              <div class="stat-bar-fill"
                   :style="{ width: (d.similarity * 100) + '%', backgroundColor: simColor(d.similarity) }">
              </div>
            </div>
          </div>
        </div>

        <div class="variant-diff-card" v-for="d in dashboard.source_diffs"
             :key="'v-' + d.variant_number">
          <div class="diff-card-header">
            <h3>Вариант {{ d.variant_number }} — детали изменений</h3>
            <span class="diff-card-count">{{ d.total_changes }} блоков</span>
          </div>
          <div v-if="d.blocks.length === 0" class="no-changes">Без изменений</div>
          <div class="diff-blocks">
            <div class="diff-block" v-for="(b, i) in d.blocks" :key="'b-' + i"
                 :class="'block-' + b.category">
              <div class="diff-block-icon">{{ catIcon(b.category) }}</div>
              <div class="diff-block-content">
                <div class="diff-block-label">{{ catLabel(b.category) }}</div>
                <div class="diff-block-texts">
                  <div class="diff-block-text source-text">
                    <span class="text-prefix">Исходное:</span>
                    <span class="text-value">{{ b.source_text }}</span>
                  </div>
                  <div class="diff-block-text variant-text">
                    <span class="text-prefix">Вариант:</span>
                    <span class="text-value">{{ b.variant_text }}</span>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>

      <!-- ====== TAB 2: Matrix ====== -->
      <div v-if="activeTab === 'matrix'" class="tab-content">
        <div class="matrix-summary">
          <div class="summary-item">
            <span class="summary-label">Среднее</span>
            <span class="summary-value" :style="{ color: simColor(dashboard.average_similarity) }">
              {{ (dashboard.average_similarity * 100).toFixed(1) }}%
            </span>
          </div>
          <div class="summary-item">
            <span class="summary-label">Макс</span>
            <span class="summary-value" :style="{ color: simColor(dashboard.max_similarity) }">
              {{ (dashboard.max_similarity * 100).toFixed(1) }}%
            </span>
          </div>
          <div class="summary-item">
            <span class="summary-label">Мин</span>
            <span class="summary-value" :style="{ color: simColor(dashboard.min_similarity) }">
              {{ (dashboard.min_similarity * 100).toFixed(1) }}%
            </span>
          </div>
          <div v-if="dashboard.has_warnings" class="summary-item summary-warn">
            <span class="summary-label">Предупреждения</span>
            <span class="summary-value warn-value">{{ dashboard.warnings.length }}</span>
          </div>
        </div>

        <div v-if="dashboard.has_warnings" class="matrix-warnings">
          <h4>⚠️ Предупреждения</h4>
          <ul><li v-for="(w, i) in dashboard.warnings" :key="'w-' + i">{{ w }}</li></ul>
        </div>

        <div class="matrix-table-wrapper">
          <table class="matrix-table">
            <thead>
              <tr>
                <th>Пара</th><th>Сходство</th><th>Что изменилось</th>
                <th>Различия</th><th>Статус</th><th></th>
              </tr>
            </thead>
            <tbody>
              <template v-for="(p, idx) in dashboard.pairs" :key="'p-' + idx">
                <tr class="matrix-row" :class="{ 'row-warning': p.warning }">
                  <td class="pair-label">В{{ p.variant_i }} ↔ В{{ p.variant_j }}</td>
                  <td>
                    <div class="similarity-bar">
                      <div class="similarity-fill"
                           :style="{ width: (p.similarity_score * 100) + '%', backgroundColor: simColor(p.similarity_score) }">
                      </div>
                      <span class="similarity-value">{{ (p.similarity_score * 100).toFixed(1) }}%</span>
                    </div>
                  </td>
                  <td class="concepts-cell">
                    <span class="concept-tag" v-for="c in p.changed_concepts" :key="c">
                      {{ catIcon(c) }} {{ catLabel(c) }}
                    </span>
                  </td>
                  <td class="diff-cell">
                    <span class="diff-stat">Δ{{ p.word_diff }} сл.</span>
                    <span class="diff-stat">Δ{{ p.char_diff }} зн.</span>
                  </td>
                  <td v-if="p.warning" class="warning-cell">
                    <span class="warning-text">{{ p.warning }}</span>
                  </td>
                  <td v-else class="ok-cell">✓ OK</td>
                  <td>
                    <button class="expand-btn"
                            @click="togglePair(expandedDetailKey(p.variant_i, p.variant_j))">
                      {{ expandedPairKey === expandedDetailKey(p.variant_i, p.variant_j) ? '▲' : '▼' }}
                    </button>
                  </td>
                </tr>

                <!-- Expandable pair detail -->
                <tr v-if="expandedPairKey === expandedDetailKey(p.variant_i, p.variant_j)"
                    class="detail-row">
                  <td colspan="6">
                    <div class="pair-detail">
                      <template v-if="getPairDetail(p.variant_i, p.variant_j)">
                        <div class="detail-inner">
                          <div class="detail-summary">
                            <span class="detail-sim"
                                  :style="{ color: simColor(getPairDetail(p.variant_i, p.variant_j).similarity) }">
                              Сходство: {{ (getPairDetail(p.variant_i, p.variant_j).similarity * 100).toFixed(1) }}%
                            </span>
                            <span class="detail-summary-text">{{ getPairDetail(p.variant_i, p.variant_j).summary }}</span>
                          </div>
                          <div class="detail-blocks-wrap">
                            <template v-if="getPairDetail(p.variant_i, p.variant_j).blocks.length > 0">
                              <div class="detail-block-item"
                                   v-for="(db, di) in getPairDetail(p.variant_i, p.variant_j).blocks"
                                   :key="'db-' + di"
                                   :class="'block-' + db.category">
                                <div class="detail-block-icon">{{ catIcon(db.category) }}</div>
                                <div class="detail-block-content">
                                  <div class="detail-block-label">{{ catLabel(db.category) }}</div>
                                  <div class="detail-block-texts">
                                    <div class="detail-block-text">
                                      <span class="text-prefix">В{{ getPairDetail(p.variant_i, p.variant_j).variant_a }}:</span>
                                      <span class="text-value">{{ db.source_text }}</span>
                                    </div>
                                    <div class="detail-block-text">
                                      <span class="text-prefix">В{{ getPairDetail(p.variant_i, p.variant_j).variant_b }}:</span>
                                      <span class="text-value">{{ db.variant_text }}</span>
                                    </div>
                                  </div>
                                </div>
                              </div>
                            </template>
                            <div v-else class="no-changes">Минимальные различия</div>
                          </div>
                          <div v-if="getPairDetail(p.variant_i, p.variant_j).answer_a || getPairDetail(p.variant_i, p.variant_j).answer_b"
                               class="detail-answers">
                            <div v-if="getPairDetail(p.variant_i, p.variant_j).answer_a" class="answer-compare">
                              <strong>Ответ В{{ getPairDetail(p.variant_i, p.variant_j).variant_a }}:</strong>
                              {{ getPairDetail(p.variant_i, p.variant_j).answer_a }}
                            </div>
                            <div v-if="getPairDetail(p.variant_i, p.variant_j).answer_b" class="answer-compare">
                              <strong>Ответ В{{ getPairDetail(p.variant_i, p.variant_j).variant_b }}:</strong>
                              {{ getPairDetail(p.variant_i, p.variant_j).answer_b }}
                            </div>
                          </div>
                        </div>
                      </template>
                      <div v-else class="no-changes">Нет данных</div>
                    </div>
                  </td>
                </tr>
              </template>
            </tbody>
          </table>
        </div>

        <div class="source-comparison">
          <h4>Сравнение с исходным заданием</h4>
          <div class="source-comp-list">
            <div class="source-comp-item" v-for="c in dashboard.source_comparison"
                 :key="'sc-' + c.variant_number">
              <span class="source-comp-label">Вариант {{ c.variant_number }}</span>
              <div class="source-comp-bar">
                <div class="source-comp-fill"
                     :style="{ width: (c.similarity_to_source * 100) + '%', backgroundColor: simColor(c.similarity_to_source) }">
                </div>
              </div>
              <span class="source-comp-value"
                    :style="{ color: simColor(c.similarity_to_source) }">
                {{ (c.similarity_to_source * 100).toFixed(1) }}%
              </span>
            </div>
          </div>
        </div>
      </div>

      <!-- ====== TAB 3: Compliance ====== -->
      <div v-if="activeTab === 'compliance' && dashboard.variation_compliance" class="tab-content">
        <div class="compliance-overall">
          <div class="compliance-score-circle"
               :style="{ borderColor: scoreColor(dashboard.overall_compliance_score) }">
            <span class="compliance-score-number"
                  :style="{ color: scoreColor(dashboard.overall_compliance_score) }">
              {{ dashboard.overall_compliance_score }}
            </span>
            <span class="compliance-score-label">/ 100</span>
          </div>
          <div class="compliance-info">
            <span class="compliance-status">Соответствие типам вариации</span>
            <span class="compliance-sub">
              Запрошено: {{ variationTypes.map(varLabel).join(", ") }}
            </span>
          </div>
        </div>

        <div class="compliance-variant-card"
             v-for="(vc, vIdx) in dashboard.variation_compliance" :key="'vc-' + vIdx">
          <div class="compliance-variant-header">
            <h3>Вариант {{ vIdx + 1 }}</h3>
            <span class="compliance-badge"
                  :style="{ backgroundColor: scoreColor(vc.score) + '18', color: scoreColor(vc.score) }">
              {{ vc.score }}%
            </span>
          </div>
          <div class="compliance-list">
            <div class="compliance-item" v-for="item in vc.compliance" :key="item.type">
              <span class="compliance-icon">{{ item.applied ? "✅" : "❌" }}</span>
              <div class="compliance-item-info">
                <span class="compliance-type-name">{{ varLabel(item.type) }}</span>
                <span class="compliance-type-detail">{{ item.detail }}</span>
              </div>
            </div>
          </div>
          <div v-if="vc.unexpected.length > 0" class="compliance-unexpected">
            <span class="unexpected-label">⚡ Непредусмотренные:</span>
            <span class="unexpected-tag" v-for="u in vc.unexpected" :key="u">
              {{ catIcon(u) }} {{ catLabel(u) }}
            </span>
          </div>
        </div>
      </div>

      <!-- ====== Validation overlay ====== -->
      <div v-if="showValidation" class="validation-overlay" @click.self="showValidation = false">
        <div class="validation-panel">
          <div class="validation-header">
            <h3>Проверка качества</h3>
            <div class="validation-controls">
              <label class="validation-llm-toggle">
                <input type="checkbox" v-model="validationUseLlm" :disabled="validationLoading">
                <span>LLM-проверка</span>
              </label>
              <button class="validation-rerun-btn" @click="runValidation" :disabled="validationLoading">
                <span v-if="validationLoading" class="spinner small"></span>
                Перепроверить
              </button>
              <button class="close-panel-btn" @click="showValidation = false">Закрыть</button>
            </div>
          </div>

          <div v-if="validationLoading" class="loading-state">
            <span class="spinner"></span><span>Проверка...</span>
          </div>

          <template v-else-if="validationResult">
            <div class="validation-score">
              <div class="score-circle"
                   :style="{ borderColor: scoreColor(validationResult.overall_score) }">
                <span class="score-number"
                      :style="{ color: scoreColor(validationResult.overall_score) }">
                  {{ validationResult.overall_score }}
                </span>
                <span class="score-label">/ 100</span>
              </div>
              <div class="score-info">
                <span class="score-status"
                      :class="validationResult.passed ? 'passed' : 'failed'">
                  {{ validationResult.passed ? "✓ Пройдена" : "✗ Замечания" }}
                </span>
                <span class="score-mode">
                  {{ validationResult.mode === "heuristic" ? "Эвристический" : "LLM" }}
                </span>
              </div>
            </div>

            <div class="validation-checks">
              <div class="check-item"
                   v-for="(check, name) in validationResult.checks" :key="'c-' + name"
                   :class="check.passed ? 'check-passed' : 'check-failed'">
                <div class="check-info">
                  <span class="check-name">{{ name }}</span>
                  <span class="check-detail">{{ check.detail }}</span>
                </div>
                <span v-if="check.score !== undefined && check.score !== 0" class="check-score">
                  {{ check.score }}/100
                </span>
              </div>
            </div>

            <div v-if="validationResult.warnings?.length" class="validation-warnings">
              <h4>⚠️ Предупреждения</h4>
              <ul>
                <li v-for="(w, i) in validationResult.warnings" :key="'vw-' + i">{{ w.issue }}</li>
              </ul>
            </div>

            <div v-if="validationResult.recommendations?.length" class="validation-recommendations">
              <h4>💡 Рекомендации</h4>
              <ul>
                <li v-for="(r, i) in validationResult.recommendations" :key="'rec-' + i">{{ r }}</li>
              </ul>
            </div>
          </template>
        </div>
      </div>
    </template>
  </div>
</template>

<style scoped>
.comparison-dashboard {
  width: 100%;
  max-width: 960px;
  margin: 0 auto var(--space-2xl);
  background: var(--card);
  border: 1px solid var(--border);
  border-radius: var(--radius-xl);
  box-shadow: var(--shadow-md);
  overflow: hidden;
}

.dashboard-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: var(--space-xl) var(--space-2xl);
  border-bottom: 1px solid var(--border);
  background: var(--bg-subtle);
}
.dashboard-header h2 {
  margin: 0; font-size: 20px; letter-spacing: -0.02em; color: var(--text);
}
.close-btn {
  width: 36px; height: 36px;
  display: flex; align-items: center; justify-content: center;
  border: 1px solid var(--border); border-radius: var(--radius-sm);
  background: var(--card); color: var(--text-secondary); font-size: 16px;
  cursor: pointer; transition: all 0.15s ease;
}
.close-btn:hover {
  background: var(--danger-bg); border-color: var(--danger); color: var(--danger);
}

.dashboard-tabs {
  display: flex; gap: var(--space-xs);
  padding: var(--space-md) var(--space-2xl);
  border-bottom: 1px solid var(--border);
  background: var(--bg-subtle);
  overflow-x: auto; scrollbar-width: thin;
}
.tab-btn {
  padding: var(--space-sm) var(--space-lg);
  border: 1px solid var(--border); border-radius: var(--radius-pill);
  background: var(--card); color: var(--text-secondary);
  font-size: 13px; font-weight: 600; cursor: pointer;
  transition: all 0.15s ease; white-space: nowrap;
}
.tab-btn:hover:not(:disabled) {
  border-color: var(--sber-id-primary); color: var(--green-dark); background: var(--green-soft);
}
.tab-btn.active {
  background: var(--sber-id-primary); border-color: var(--sber-id-primary); color: var(--text-on-green);
}
.validate-tab-btn {
  margin-left: auto; border-color: var(--sber-id-primary); color: var(--sber-id-primary);
}
.validate-tab-btn:hover:not(:disabled) {
  background: var(--green-soft); color: var(--green-dark);
}
.validate-tab-btn.active {
  background: var(--sber-id-primary); color: var(--text-on-green);
}

.tab-content {
  padding: var(--space-xl) var(--space-2xl);
  display: flex; flex-direction: column; gap: var(--space-xl);
}

/* Tab 1: Stats cards */
.source-stats {
  display: grid; grid-template-columns: repeat(auto-fill, minmax(200px, 1fr)); gap: var(--space-md);
}
.stat-card {
  padding: var(--space-lg);
  border: 1px solid var(--border); border-radius: var(--radius-md);
  background: var(--bg-subtle);
}
.stat-card-header {
  display: flex; align-items: center; justify-content: space-between; margin-bottom: var(--space-xs);
}
.stat-card-title { font-weight: 700; font-size: 14px; color: var(--text); }
.stat-card-badge {
  font-size: 13px; font-weight: 700; padding: 2px 8px; border-radius: var(--radius-pill);
}
.stat-card-summary {
  font-size: 12px; color: var(--text-secondary); margin-bottom: var(--space-sm);
}
.stat-bar-wrap {
  width: 100%; height: 6px; background: var(--border);
  border-radius: 3px; overflow: hidden;
}
.stat-bar-fill {
  height: 100%; border-radius: 3px;
  transition: width 0.4s ease, background 0.3s ease;
}

/* Diff cards */
.variant-diff-card {
  border: 1px solid var(--border); border-radius: var(--radius-lg);
  background: var(--card); overflow: hidden;
}
.diff-card-header {
  display: flex; align-items: center; justify-content: space-between;
  padding: var(--space-md) var(--space-lg);
  background: var(--bg-subtle); border-bottom: 1px solid var(--border);
}
.diff-card-header h3 { margin: 0; font-size: 15px; color: var(--green-dark); }
.diff-card-count { font-size: 12px; color: var(--text-secondary); font-weight: 600; }

.diff-blocks {
  display: flex; flex-direction: column; gap: var(--space-sm);
  padding: var(--space-md) var(--space-lg);
}
.diff-block {
  display: flex; gap: var(--space-md); padding: var(--space-md);
  border-radius: var(--radius-md); background: var(--bg-subtle);
  border: 1px solid var(--border); transition: background 0.15s ease;
}
.diff-block:hover { background: var(--green-soft); }
.diff-block-icon { font-size: 22px; flex-shrink: 0; padding-top: 2px; }
.diff-block-content { flex: 1; min-width: 0; }
.diff-block-label {
  font-size: 12px; font-weight: 700; text-transform: uppercase;
  letter-spacing: 0.04em; color: var(--text-secondary); margin-bottom: var(--space-xs);
}
.diff-block-texts { display: flex; flex-direction: column; gap: var(--space-xs); }
.diff-block-text {
  display: flex; gap: var(--space-sm); font-size: 13px; line-height: 1.4;
}
.text-prefix {
  flex-shrink: 0; font-weight: 600; color: var(--text-secondary); min-width: 75px;
}
.text-value {
  color: var(--text); font-family: var(--font-mono); word-break: break-word;
}
.no-changes {
  padding: var(--space-lg); text-align: center;
  color: var(--text-secondary); font-size: 14px; font-style: italic;
}

/* Matrix */
.matrix-summary {
  display: flex; gap: var(--space-lg); flex-wrap: wrap;
}
.summary-item {
  display: flex; flex-direction: column; align-items: center; gap: var(--space-xs);
  padding: var(--space-md) var(--space-lg);
  background: var(--bg-subtle); border: 1px solid var(--border);
  border-radius: var(--radius-md); min-width: 120px; flex: 1;
}
.summary-item.summary-warn {
  border-color: var(--warning); background: var(--warning-bg);
}
.summary-label {
  font-size: 12px; color: var(--text-secondary); font-weight: 600;
  text-transform: uppercase; letter-spacing: 0.04em;
}
.summary-value { font-size: 20px; font-weight: 700; }
.summary-value.warn-value { color: var(--danger); }

.matrix-warnings {
  padding: var(--space-md) var(--space-lg);
  background: var(--warning-bg); border: 1px solid var(--warning);
  border-radius: var(--radius-md);
}
.matrix-warnings h4 { margin: 0 0 var(--space-sm); font-size: 14px; color: var(--text); }
.matrix-warnings ul { margin: 0; padding-left: var(--space-lg); }
.matrix-warnings li { font-size: 13px; color: var(--text-secondary); margin-bottom: var(--space-xs); }

.matrix-table-wrapper {
  overflow-x: auto; border: 1px solid var(--border);
  border-radius: var(--radius-md); background: var(--card);
}
.matrix-table { width: 100%; border-collapse: collapse; font-size: 13px; }
.matrix-table th {
  padding: var(--space-md); background: var(--bg-soft); color: var(--text-secondary);
  font-weight: 600; font-size: 12px; text-align: center;
  border-bottom: 2px solid var(--border); white-space: nowrap;
}
.matrix-table td {
  padding: var(--space-md); border-bottom: 1px solid var(--border);
  vertical-align: middle;
}
.matrix-table tr:last-child td { border-bottom: none; }
.matrix-table tr:hover td { background: var(--green-soft); }
.matrix-row.row-warning td { background: rgba(245, 166, 35, 0.04); }
.pair-label { font-weight: 700; color: var(--text); white-space: nowrap; font-size: 13px; }

.similarity-bar {
  width: 100%; height: 24px; background: var(--bg-soft);
  border-radius: var(--radius-sm); position: relative; overflow: hidden; min-width: 80px;
}
.similarity-fill { height: 100%; border-radius: var(--radius-sm); transition: width 0.3s ease; }
.similarity-value {
  position: absolute; top: 50%; left: 50%; transform: translate(-50%, -50%);
  font-size: 11px; font-weight: 700; color: var(--text); white-space: nowrap;
}

.concepts-cell { display: flex; flex-wrap: wrap; gap: var(--space-xs); }
.concept-tag {
  font-size: 11px; font-weight: 600; padding: 2px var(--space-sm);
  border-radius: var(--radius-pill); background: var(--green-soft); color: var(--green-dark);
  white-space: nowrap;
}
.diff-cell { display: flex; gap: var(--space-sm); flex-wrap: wrap; }
.diff-stat { font-size: 12px; font-weight: 600; color: var(--text-secondary); }
.warning-cell { font-size: 12px; color: var(--danger); font-weight: 600; }
.warning-text { white-space: nowrap; }
.ok-cell { font-size: 14px; color: var(--success); font-weight: 700; }

.expand-btn {
  padding: var(--space-xs) var(--space-sm);
  border: 1px solid var(--border); border-radius: var(--radius-xs);
  background: var(--card); color: var(--text-secondary);
  cursor: pointer; font-size: 12px; transition: all 0.15s ease;
}
.expand-btn:hover {
  border-color: var(--sber-id-primary); color: var(--green-dark); background: var(--green-soft);
}

.detail-row td { padding: 0 !important; background: var(--bg-subtle); }
.pair-detail { border-top: 1px solid var(--border); }
.detail-inner { padding: var(--space-lg); }

.detail-summary {
  display: flex; align-items: center; gap: var(--space-md);
  margin-bottom: var(--space-md); padding-bottom: var(--space-md);
  border-bottom: 1px solid var(--border);
}
.detail-sim { font-weight: 700; font-size: 14px; white-space: nowrap; }
.detail-summary-text { font-size: 13px; color: var(--text-secondary); }

.detail-blocks-wrap { margin-bottom: var(--space-md); }
.detail-block-item {
  display: flex; gap: var(--space-md); padding: var(--space-sm) var(--space-md);
  border-radius: var(--radius-sm); background: var(--card);
  border: 1px solid var(--border); margin-bottom: var(--space-xs);
}
.detail-block-item .detail-block-icon {
  font-size: 18px; flex-shrink: 0; padding-top: 2px;
}
.detail-block-item .detail-block-content { flex: 1; min-width: 0; }
.detail-block-item .detail-block-label {
  font-size: 11px; font-weight: 700; text-transform: uppercase;
  letter-spacing: 0.04em; color: var(--text-secondary); margin-bottom: 2px;
}
.detail-block-item .detail-block-texts {
  display: flex; flex-direction: column; gap: 2px;
}
.detail-block-item .detail-block-text {
  display: flex; gap: var(--space-xs); font-size: 12px; line-height: 1.4;
}
.detail-block-item .detail-block-text .text-prefix { min-width: 55px; }
.detail-block-item .detail-block-text .text-value { font-size: 12px; }

.detail-answers {
  display: flex; flex-direction: column; gap: var(--space-xs);
  padding-top: var(--space-sm); border-top: 1px solid var(--border);
}
.answer-compare { font-size: 13px; color: var(--text); line-height: 1.5; }

.source-comparison {
  padding: var(--space-lg); background: var(--card);
  border: 1px solid var(--border); border-radius: var(--radius-md);
}
.source-comparison h4 { margin: 0 0 var(--space-md); font-size: 16px; color: var(--text); }
.source-comp-list { display: flex; flex-direction: column; gap: var(--space-sm); }
.source-comp-item { display: flex; align-items: center; gap: var(--space-md); }
.source-comp-label {
  font-size: 13px; font-weight: 600; color: var(--text);
  min-width: 80px; flex-shrink: 0;
}
.source-comp-bar {
  flex: 1; height: 8px; background: var(--bg-soft);
  border-radius: var(--radius-pill); overflow: hidden;
}
.source-comp-fill {
  height: 100%; border-radius: var(--radius-pill);
  transition: width 0.3s ease, background 0.3s ease;
}
.source-comp-value {
  font-size: 13px; font-weight: 700; min-width: 45px;
  text-align: right; flex-shrink: 0;
}

/* Compliance */
.compliance-overall {
  display: flex; align-items: center; gap: var(--space-xl);
  padding: var(--space-lg); background: var(--bg-subtle);
  border: 1px solid var(--border); border-radius: var(--radius-md);
}
.compliance-score-circle {
  display: flex; flex-direction: column; align-items: center; justify-content: center;
  width: 80px; height: 80px; border: 4px solid; border-radius: 50%; flex-shrink: 0;
}
.compliance-score-number { font-size: 24px; font-weight: 700; line-height: 1; }
.compliance-score-label { font-size: 11px; color: var(--text-secondary); margin-top: 2px; }
.compliance-info { display: flex; flex-direction: column; gap: var(--space-xs); }
.compliance-status { font-size: 16px; font-weight: 700; color: var(--text); }
.compliance-sub { font-size: 13px; color: var(--text-secondary); }

.compliance-variant-card {
  border: 1px solid var(--border); border-radius: var(--radius-lg);
  overflow: hidden; background: var(--card);
}
.compliance-variant-header {
  display: flex; align-items: center; justify-content: space-between;
  padding: var(--space-md) var(--space-lg);
  background: var(--bg-subtle); border-bottom: 1px solid var(--border);
}
.compliance-variant-header h3 { margin: 0; font-size: 15px; color: var(--green-dark); }
.compliance-badge {
  font-size: 13px; font-weight: 700; padding: 2px 10px; border-radius: var(--radius-pill);
}
.compliance-list {
  padding: var(--space-sm) var(--space-lg);
  display: flex; flex-direction: column; gap: var(--space-xs);
}
.compliance-item {
  display: flex; align-items: center; gap: var(--space-sm);
  padding: var(--space-sm) var(--space-md); border-radius: var(--radius-sm);
}
.compliance-icon { font-size: 16px; flex-shrink: 0; }
.compliance-item-info { display: flex; flex-direction: column; gap: 2px; }
.compliance-type-name { font-size: 13px; font-weight: 600; color: var(--text); }
.compliance-type-detail { font-size: 12px; color: var(--text-secondary); }

.compliance-unexpected {
  padding: var(--space-sm) var(--space-lg) var(--space-md);
  display: flex; align-items: center; gap: var(--space-sm); flex-wrap: wrap;
}
.unexpected-label { font-size: 12px; font-weight: 600; color: var(--warning); }
.unexpected-tag {
  font-size: 11px; font-weight: 600; padding: 2px var(--space-sm);
  border-radius: var(--radius-pill); background: var(--warning-bg);
  color: var(--warning); border: 1px solid rgba(245, 166, 35, 0.3);
}

/* Validation overlay */
.validation-overlay {
  position: fixed; top: 0; left: 0; right: 0; bottom: 0;
  background: rgba(0, 0, 0, 0.4); display: flex; align-items: center;
  justify-content: center; z-index: 1000; padding: var(--space-xl);
}
.validation-panel {
  background: var(--card); border: 1px solid var(--border);
  border-radius: var(--radius-xl); padding: var(--space-2xl);
  max-width: 640px; width: 100%; max-height: 85vh;
  overflow-y: auto; box-shadow: var(--shadow-xl);
}
.validation-header {
  display: flex; align-items: center; justify-content: space-between;
  gap: var(--space-lg); padding-bottom: var(--space-lg);
  border-bottom: 1px solid var(--border); margin-bottom: var(--space-lg);
  flex-wrap: wrap;
}
.validation-header h3 { margin: 0; font-size: 18px; color: var(--green-dark); }
.validation-controls { display: flex; align-items: center; gap: var(--space-md); flex-wrap: wrap; }
.validation-llm-toggle {
  display: flex; align-items: center; gap: var(--space-sm);
  font-size: 13px; color: var(--text-secondary); cursor: pointer;
}
.validation-llm-toggle input[type="checkbox"] { accent-color: var(--sber-id-primary); cursor: pointer; }
.validation-rerun-btn {
  display: inline-flex; align-items: center; gap: var(--space-xs);
  padding: var(--space-xs) var(--space-md); border: 1px solid var(--border);
  border-radius: var(--radius-sm); background: var(--card); color: var(--text);
  font-weight: 600; font-size: 13px; transition: all 0.15s ease; cursor: pointer;
}
.validation-rerun-btn:hover:not(:disabled) {
  background: var(--green-soft); border-color: var(--sber-id-primary); color: var(--green-dark);
}
.close-panel-btn {
  display: inline-flex; align-items: center; justify-content: center;
  padding: var(--space-xs) var(--space-md); border: 1px solid var(--border);
  border-radius: var(--radius-sm); background: var(--card); color: var(--text-secondary);
  font-weight: 600; font-size: 13px; cursor: pointer; transition: all 0.15s ease;
}
.close-panel-btn:hover {
  background: var(--danger-bg); border-color: var(--danger); color: var(--danger);
}
.validation-score {
  display: flex; align-items: center; gap: var(--space-xl);
  padding: var(--space-lg); background: var(--bg-subtle);
  border: 1px solid var(--border); border-radius: var(--radius-md);
  margin-bottom: var(--space-lg);
}
.score-circle {
  display: flex; flex-direction: column; align-items: center; justify-content: center;
  width: 80px; height: 80px; border: 4px solid; border-radius: 50%; flex-shrink: 0;
}
.score-number { font-size: 24px; font-weight: 700; line-height: 1; }
.score-label { font-size: 11px; color: var(--text-secondary); margin-top: 2px; }
.score-info { display: flex; flex-direction: column; gap: var(--space-xs); }
.score-status { font-size: 16px; font-weight: 700; }
.score-status.passed { color: var(--success); }
.score-status.failed { color: var(--danger); }
.score-mode { font-size: 12px; color: var(--text-secondary); }
.validation-checks { display: flex; flex-direction: column; gap: var(--space-sm); margin-bottom: var(--space-lg); }
.check-item {
  display: flex; align-items: flex-start; gap: var(--space-md);
  padding: var(--space-md); border-radius: var(--radius-sm);
  background: var(--card); border: 1px solid var(--border);
}
.check-item.check-passed { border-color: var(--sber-id-primary); background: var(--green-soft); }
.check-item.check-failed { border-color: var(--danger); background: var(--danger-bg); }
.check-info { flex: 1; display: flex; flex-direction: column; gap: 2px; }
.check-name { font-size: 14px; font-weight: 600; color: var(--text); }
.check-detail { font-size: 13px; color: var(--text-secondary); line-height: 1.4; }
.check-score {
  flex-shrink: 0; font-size: 13px; font-weight: 700; color: var(--text-secondary);
  padding: var(--space-xs) var(--space-sm); border-radius: var(--radius-xs); background: var(--bg-soft);
}
.validation-warnings, .validation-recommendations {
  padding: var(--space-lg); background: var(--card); border-radius: var(--radius-md); margin-bottom: var(--space-sm);
}
.validation-warnings { border: 1px solid var(--warning); background: var(--warning-bg); }
.validation-warnings h4, .validation-recommendations h4 { margin: 0 0 var(--space-md); font-size: 15px; color: var(--text); }
.validation-warnings ul, .validation-recommendations ul { margin: 0; padding-left: var(--space-lg); display: flex; flex-direction: column; gap: var(--space-sm); }
.validation-warnings li, .validation-recommendations li { font-size: 14px; color: var(--text); line-height: 1.5; }

/* Loading / Error */
.loading-state {
  display: flex; align-items: center; gap: var(--space-md);
  padding: var(--space-xl); color: var(--text-secondary); font-size: 14px; justify-content: center;
}
.spinner {
  display: inline-block; width: 16px; height: 16px;
  border: 2px solid var(--border); border-top-color: var(--sber-id-primary);
  border-radius: 50%; animation: spin 0.6s linear infinite;
}
.spinner.small { width: 12px; height: 12px; border-width: 2px; }
@keyframes spin { to { transform: rotate(360deg); } }
.error {
  margin: var(--space-lg) var(--space-2xl); padding: var(--space-md) var(--space-lg);
  background: var(--danger-bg); color: var(--danger);
  border: 1px solid var(--danger-border); border-radius: var(--radius-md);
  font-size: 14px; font-weight: 600;
}

/* Responsive */
@media (max-width: 720px) {
  .dashboard-header { flex-direction: column; gap: var(--space-md); }
  .dashboard-tabs { flex-wrap: wrap; }
  .tab-btn { flex: 1; text-align: center; }
  .validate-tab-btn { margin-left: 0; width: 100%; }
  .tab-content { padding: var(--space-lg); }
  .source-stats { grid-template-columns: 1fr; }
  .matrix-summary { flex-direction: column; }
  .summary-item { min-width: auto; }
  .diff-block { flex-direction: column; }
  .compliance-overall { flex-direction: column; text-align: center; }
}
</style>
