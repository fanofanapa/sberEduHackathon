<script setup>
import { ref, computed } from "vue";
import {
  getLibrarySubjects,
  getLibraryTasksBySubject,
  getLibraryTaskById,
  deleteLibraryTask,
} from "../api";

const props = defineProps({
  loading: {
    type: Boolean,
    default: false,
  },
});

const emit = defineEmits(["selectTask"]);

const subjects = ref([]);
const tasksBySubject = ref({});
const expandedSubjects = ref(new Set());
const selectedTaskDetail = ref(null);
const loadingLibrary = ref(false);
const libraryError = ref("");

const totalTasks = computed(() =>
  subjects.value.reduce((sum, s) => sum + s.task_count, 0),
);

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

async function toggleSubject(subject) {
  const set = new Set(expandedSubjects.value);
  if (set.has(subject)) {
    set.delete(subject);
  } else {
    set.add(subject);
  }
  expandedSubjects.value = set;

  if (!tasksBySubject.value[subject]) {
    try {
      tasksBySubject.value[subject] = await getLibraryTasksBySubject(subject);
    } catch (err) {
      libraryError.value = "Не удалось загрузить задания.";
    }
  }
}

async function selectTask(taskId) {
  loadingLibrary.value = true;

  try {
    const task = await getLibraryTaskById(taskId);
    selectedTaskDetail.value = task;
  } catch (err) {
    libraryError.value = "Не удалось загрузить задание.";
  } finally {
    loadingLibrary.value = false;
  }
}

function backToTasks() {
  selectedTaskDetail.value = null;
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

async function deleteTask(taskId) {
  try {
    await deleteLibraryTask(taskId);
    selectedTaskDetail.value = null;
    // Refresh subjects
    await loadLibrary();
  } catch (err) {
    libraryError.value = "Не удалось удалить задание.";
  }
}

function isSubjectExpanded(subject) {
  return expandedSubjects.value.has(subject);
}

// Initial load
loadLibrary();
</script>

<template>
  <aside class="library-panel">
    <div class="library-header">
      <div>
        <h2>Библиотека заданий</h2>
        <p v-if="!selectedTaskDetail" class="muted">
          {{ totalTasks }} заданий в {{ subjects.length }} предметах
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

    <!-- Task detail view -->
    <div v-if="selectedTaskDetail" class="task-detail">
      <div class="task-detail-card">
        <div class="task-meta">
          <span class="meta-subject">{{ selectedTaskDetail.subject }}</span>
          <span class="meta-grade">{{ selectedTaskDetail.grade_level }}</span>
        </div>
        <h3 class="task-title">{{ selectedTaskDetail.title }}</h3>
        <p class="task-full-text">{{ selectedTaskDetail.source_task }}</p>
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
            type="button"
            class="delete-task-btn"
            @click="deleteTask(selectedTaskDetail.id)"
          >
            Удалить
          </button>
        </div>
      </div>
    </div>

    <!-- Subject list view -->
    <div v-else class="library-body">
      <div
        v-if="loadingLibrary && subjects.length === 0"
        class="library-empty"
      >
        Загрузка...
      </div>

      <div
        v-else-if="subjects.length === 0"
        class="library-empty"
      >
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
                <span class="task-item-title">{{ task.title }}</span>
                <span class="task-item-grade">{{ task.grade_level }}</span>
              </div>
              <p class="task-item-preview">{{ task.source_task_preview }}</p>
            </div>
          </div>
        </div>
      </div>
    </div>
  </aside>
</template>

