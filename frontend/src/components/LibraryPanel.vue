<script setup>
import { ref, computed, watch, onMounted } from "vue";
import {
  getLibrarySubjects,
  getLibraryTasksBySubject,
  searchLibraryTasks,
  getLibraryTaskById,
  getLibraryTaskWithVariants,
  deleteLibraryTask,
  toggleLibraryTaskFavorite,
  updateLibraryTask,
} from "../api";

const props = defineProps({
  loading: {
    type: Boolean,
    default: false,
  },
});

const emit = defineEmits(["selectTask", "loadGeneration"]);

const subjects = ref([]);
const tasksBySubject = ref({});
const expandedSubjects = ref(new Set());
const selectedTaskDetail = ref(null);
const loadingLibrary = ref(false);
const libraryError = ref("");
const searchQuery = ref("");
const searchResults = ref([]);
const isSearching = ref(false);
const showFavoritesOnly = ref(false);
const currentPage = ref(1);
const perPage = 20;
const totalPages = ref(1);
const totalTasks = ref(0);

// Inline editing
const editingTaskId = ref(null);
const editTitle = ref("");
const editNote = ref("");
const editTags = ref("");

const totalTasksCount = computed(() =>
  subjects.value.reduce((sum, s) => sum + (s.task_count || 0), 0),
);

const totalFavoritesCount = computed(() =>
  subjects.value.reduce((sum, s) => sum + (s.favorite_count || 0), 0),
);

// Search with debounce
let searchTimeout = null;
watch(searchQuery, (val) => {
  clearTimeout(searchTimeout);
  searchTimeout = setTimeout(() => {
    if (val.trim().length >= 2) {
      performSearch(val.trim());
    } else if (val.trim().length === 0) {
      isSearching.value = false;
      searchResults.value = [];
    }
  }, 350);
});

watch(showFavoritesOnly, () => {
  currentPage.value = 1;
  refreshCurrentView();
});

async function performSearch(query) {
  isSearching.value = true;
  try {
    const result = await searchLibraryTasks(query, {
      page: currentPage.value,
      perPage,
      favoritesOnly: showFavoritesOnly.value,
    });
    searchResults.value = result.tasks || [];
    totalTasks.value = result.total || 0;
    totalPages.value = Math.ceil(totalTasks.value / perPage);
  } catch (err) {
    libraryError.value = "Не удалось выполнить поиск.";
  }
}

async function loadLibrary() {
  loadingLibrary.value = true;
  libraryError.value = "";

  try {
    subjects.value = await getLibrarySubjects();
  } catch (err) {
    libraryError.value = "Не удалось загрузить библиотеку.";
  } finally {
    loadingLibrary.value = false;
  }
}

async function refreshCurrentView() {
  if (isSearching.value) {
    await performSearch(searchQuery.value);
  } else {
    // Refresh all expanded subjects
    for (const subject of expandedSubjects.value) {
      await loadTasksForSubject(subject, true);
    }
  }
}

async function loadTasksForSubject(subject, force = false) {
  if (!force && tasksBySubject.value[subject]) return;

  try {
    const result = await getLibraryTasksBySubject(subject, {
      page: currentPage.value,
      perPage,
      favoritesOnly: showFavoritesOnly.value,
    });
    tasksBySubject.value[subject] = result.tasks || [];
    totalTasks.value = result.total || 0;
    totalPages.value = Math.ceil(totalTasks.value / perPage);
  } catch (err) {
    libraryError.value = "Не удалось загрузить задания.";
  }
}

async function toggleSubject(subject) {
  const set = new Set(expandedSubjects.value);
  if (set.has(subject)) {
    set.delete(subject);
  } else {
    set.add(subject);
    await loadTasksForSubject(subject);
  }
  expandedSubjects.value = set;
}

async function selectTask(taskId) {
  loadingLibrary.value = true;

  try {
    // Try to get task with variants first
    try {
      const task = await getLibraryTaskWithVariants(taskId);
      selectedTaskDetail.value = task;
    } catch {
      // Fallback to basic task detail
      const task = await getLibraryTaskById(taskId);
      selectedTaskDetail.value = task;
    }
  } catch (err) {
    libraryError.value = "Не удалось загрузить задание.";
  } finally {
    loadingLibrary.value = false;
  }
}

function backToTasks() {
  selectedTaskDetail.value = null;
  editingTaskId.value = null;
}

async function useTask() {
  if (!selectedTaskDetail.value) return;

  const task = selectedTaskDetail.value;
  emit("selectTask", {
    source_task: task.source_task,
    subject: task.subject,
    grade_level: task.grade_level,
    with_answers: !!task.with_answers,
  });
  selectedTaskDetail.value = null;
}

async function loadSavedGeneration() {
  if (!selectedTaskDetail.value?.generation_id) return;

  emit("loadGeneration", selectedTaskDetail.value.generation_id);
  selectedTaskDetail.value = null;
}

async function deleteTask(taskId) {
  try {
    await deleteLibraryTask(taskId);
    selectedTaskDetail.value = null;
    // Refresh
    await loadLibrary();
    // Clear loaded tasks for affected subjects
    tasksBySubject.value = {};
  } catch (err) {
    libraryError.value = "Не удалось удалить задание.";
  }
}

async function toggleFavorite(taskId) {
  try {
    const result = await toggleLibraryTaskFavorite(taskId);
    // Update local state
    if (selectedTaskDetail.value && selectedTaskDetail.value.id === taskId) {
      selectedTaskDetail.value.is_favorite = result.is_favorite;
    }
    // Refresh subjects to update counts
    await loadLibrary();
  } catch (err) {
    libraryError.value = "Не удалось изменить избранное.";
  }
}

function startEdit(task) {
  editingTaskId.value = task.id;
  editTitle.value = task.title || "";
  editNote.value = task.note || "";
  editTags.value = (task.tags || []).join(", ");
}

function cancelEdit() {
  editingTaskId.value = null;
  editTitle.value = "";
  editNote.value = "";
  editTags.value = "";
}

async function saveEdit() {
  if (!editingTaskId.value) return;

  try {
    const tags = editTags.value
      .split(",")
      .map((t) => t.trim())
      .filter((t) => t);

    await updateLibraryTask(editingTaskId.value, {
      title: editTitle.value,
      note: editNote.value,
      tags,
    });

    // Refresh the detail view
    const task = await getLibraryTaskById(editingTaskId.value);
    selectedTaskDetail.value = task;
    editingTaskId.value = null;

    // Refresh list
    await loadLibrary();
    tasksBySubject.value = {};
  } catch (err) {
    libraryError.value = "Не удалось сохранить изменения.";
  }
}

function isSubjectExpanded(subject) {
  return expandedSubjects.value.has(subject);
}

function goToPage(page) {
  if (page < 1 || page > totalPages.value) return;
  currentPage.value = page;
  refreshCurrentView();
}

function formatDate(isoStr) {
  if (!isoStr) return "";
  try {
    const d = new Date(isoStr);
    return d.toLocaleDateString("ru-RU", {
      day: "2-digit",
      month: "2-digit",
      year: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return isoStr;
  }
}

// Initial load
onMounted(() => loadLibrary());
</script>

<template>
  <aside class="library-panel">
    <div class="library-header">
      <div>
        <h2>Библиотека заданий</h2>
        <p v-if="!selectedTaskDetail" class="muted">
          {{ totalTasksCount }} заданий в {{ subjects.length }} предметах
          <span v-if="totalFavoritesCount > 0">
            · ⭐ {{ totalFavoritesCount }}
          </span>
        </p>
      </div>
      <button
        v-if="selectedTaskDetail"
        type="button"
        class="secondary-button back-btn"
        @click="backToTasks"
      >
        ← Назад
      </button>
    </div>

    <div v-if="libraryError" class="error">
      {{ libraryError }}
    </div>

    <!-- Search & Filters -->
    <div v-if="!selectedTaskDetail" class="library-controls">
      <div class="search-box">
        <input
          v-model="searchQuery"
          type="text"
          class="search-input"
          placeholder="🔍 Поиск по названию или тексту..."
        />
      </div>
      <div class="filter-row">
        <label class="filter-checkbox">
          <input
            type="checkbox"
            v-model="showFavoritesOnly"
          />
          <span class="filter-checkmark">⭐</span>
          Только избранное
        </label>
      </div>
    </div>

    <!-- Task detail view -->
    <div v-if="selectedTaskDetail" class="task-detail">
      <div class="task-detail-card">
        <div class="task-meta">
          <span class="meta-subject">{{ selectedTaskDetail.subject }}</span>
          <span class="meta-grade">{{ selectedTaskDetail.grade_level }}</span>
          <button
            class="fav-btn"
            :class="{ 'fav-active': selectedTaskDetail.is_favorite }"
            @click="toggleFavorite(selectedTaskDetail.id)"
          >
            {{ selectedTaskDetail.is_favorite ? '★' : '☆' }}
          </button>
        </div>

        <!-- Editing mode -->
        <template v-if="editingTaskId === selectedTaskDetail.id">
          <div class="edit-section">
            <label class="edit-label">Название:</label>
            <input
              v-model="editTitle"
              type="text"
              class="edit-input"
              placeholder="Краткое название задания"
            />
          </div>
          <div class="edit-section">
            <label class="edit-label">Заметка:</label>
            <textarea
              v-model="editNote"
              class="edit-textarea"
              rows="3"
              placeholder="Заметка учителя (необязательно)"
            ></textarea>
          </div>
          <div class="edit-section">
            <label class="edit-label">Теги (через запятую):</label>
            <input
              v-model="editTags"
              type="text"
              class="edit-input"
              placeholder="контрольная, 5 класс, алгебра"
            />
          </div>
          <div class="edit-actions">
            <button class="save-edit-btn" @click="saveEdit">Сохранить</button>
            <button class="cancel-edit-btn" @click="cancelEdit">Отмена</button>
          </div>
        </template>

        <!-- View mode -->
        <template v-else>
          <h3 class="task-title">{{ selectedTaskDetail.title }}</h3>
          <p class="task-full-text">{{ selectedTaskDetail.source_task }}</p>

          <!-- Tags -->
          <div v-if="selectedTaskDetail.tags?.length" class="task-tags">
            <span
              v-for="tag in selectedTaskDetail.tags"
              :key="tag"
              class="tag-chip"
            >
              {{ tag }}
            </span>
          </div>

          <!-- Note -->
          <div v-if="selectedTaskDetail.note" class="task-note">
            <strong>Заметка:</strong> {{ selectedTaskDetail.note }}
          </div>

          <!-- Stats -->
          <div class="task-stats">
            <span v-if="selectedTaskDetail.last_generated_at" class="stat">
              🕑 Последняя генерация: {{ formatDate(selectedTaskDetail.last_generated_at) }}
            </span>
            <span v-if="selectedTaskDetail.variants_count" class="stat">
              📄 Вариантов: {{ selectedTaskDetail.variants_count }}
            </span>
            <span class="stat">
              📅 Создано: {{ formatDate(selectedTaskDetail.created_at) }}
            </span>
          </div>

          <div class="task-detail-actions">
            <button
              type="button"
              class="task-form-button"
              :disabled="props.loading"
              @click="useTask"
            >
              {{ props.loading ? "Генерация..." : "Сгенерировать варианты" }}
            </button>
            <button
              v-if="selectedTaskDetail.generation_id"
              type="button"
              class="task-load-button"
              @click="loadSavedGeneration"
            >
              📂 Загрузить результат
            </button>
            <button
              type="button"
              class="edit-task-btn"
              @click="startEdit(selectedTaskDetail)"
            >
              ✏️
            </button>
            <button
              type="button"
              class="delete-task-btn"
              @click="deleteTask(selectedTaskDetail.id)"
            >
              🗑️
            </button>
          </div>
        </template>
      </div>
    </div>

    <!-- Subject list view -->
    <div v-else class="library-body">
      <!-- Search results -->
      <template v-if="isSearching">
        <div v-if="loadingLibrary && searchResults.length === 0" class="library-empty">
          Поиск...
        </div>
        <div v-else-if="searchResults.length === 0" class="library-empty">
          <p>Ничего не найдено.</p>
        </div>
        <div v-else>
          <div class="search-results-header">
            <span>Найдено: {{ totalTasks }} результатов</span>
          </div>
          <div class="tasks-list search-tasks-list">
            <div
              v-for="task in searchResults"
              :key="task.id"
              class="task-item"
              @click="selectTask(task.id)"
            >
              <div class="task-item-header">
                <span class="task-item-title">
                  <span v-if="task.is_favorite" class="fav-inline">⭐</span>
                  {{ task.title }}
                </span>
                <span class="task-item-grade">{{ task.grade_level }}</span>
              </div>
              <p class="task-item-preview">{{ task.source_task_preview }}</p>
              <div v-if="task.tags?.length" class="task-item-tags">
                <span v-for="tag in task.tags.slice(0, 3)" :key="tag" class="tag-chip small">
                  {{ tag }}
                </span>
              </div>
            </div>
          </div>
          <!-- Pagination for search -->
          <div v-if="totalPages > 1" class="pagination">
            <button
              :disabled="currentPage <= 1"
              @click="goToPage(currentPage - 1)"
            >
              ← Назад
            </button>
            <span class="page-info">{{ currentPage }} / {{ totalPages }}</span>
            <button
              :disabled="currentPage >= totalPages"
              @click="goToPage(currentPage + 1)"
            >
              Далее →
            </button>
          </div>
        </div>
      </template>

      <!-- Normal subject-based view -->
      <template v-else>
        <div v-if="loadingLibrary && subjects.length === 0" class="library-empty">
          Загрузка...
        </div>

        <div v-else-if="subjects.length === 0" class="library-empty">
          <p>Библиотека пуста.</p>
          <p class="muted">
            Сгенерированные задания автоматически добавляются в библиотеку.
          </p>
        </div>

        <div v-else class="subjects-list">
          <div
            v-for="subjectItem in subjects"
            :key="subjectItem.subject"
            class="subject-group"
          >
            <button
              type="button"
              class="subject-btn"
              :class="{ active: isSubjectExpanded(subjectItem.subject) }"
              @click="toggleSubject(subjectItem.subject)"
            >
              <span class="subject-name">{{ subjectItem.subject }}</span>
              <span class="subject-count">{{ subjectItem.task_count }} шт.</span>
            </button>

            <div
              v-if="isSubjectExpanded(subjectItem.subject)"
              class="tasks-list"
            >
              <div
                v-for="task in tasksBySubject[subjectItem.subject] || []"
                :key="task.id"
                class="task-item"
                @click="selectTask(task.id)"
              >
                <div class="task-item-header">
                  <span class="task-item-title">
                    <span v-if="task.is_favorite" class="fav-inline">⭐</span>
                    {{ task.title }}
                  </span>
                  <span class="task-item-grade">{{ task.grade_level }}</span>
                </div>
                <p class="task-item-preview">{{ task.source_task_preview }}</p>
                <div v-if="task.tags?.length" class="task-item-tags">
                  <span v-for="tag in task.tags.slice(0, 3)" :key="tag" class="tag-chip small">
                    {{ tag }}
                  </span>
                </div>
                <div v-if="task.last_generated_at" class="task-item-date">
                  {{ formatDate(task.last_generated_at) }}
                </div>
              </div>

              <!-- Pagination -->
              <div v-if="totalPages > 1" class="pagination">
                <button :disabled="currentPage <= 1" @click="goToPage(currentPage - 1)">
                  ←
                </button>
                <span class="page-info">{{ currentPage }} / {{ totalPages }}</span>
                <button :disabled="currentPage >= totalPages" @click="goToPage(currentPage + 1)">
                  →
                </button>
              </div>
            </div>
          </div>
        </div>
      </template>
    </div>
  </aside>
</template>
