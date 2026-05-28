<script setup>
import { ref, reactive, watch, computed } from "vue";
import { parseFile, parseFiles } from "../api";
import { hasMathContent, textToLatex, detectMathHints, renderLatex } from "../mathParser";

const props = defineProps({
  loading: {
    type: Boolean,
    default: false,
  },
  libraryTask: {
    type: Object,
    default: null,
  },
});

const emit = defineEmits(["textChange", "settingsFromLibrary"]);

const MAX_FILES = 5;

// Text input
const manualText = ref("");

// Multi-file upload state
const fileInputRef = ref(null);
const fileError = ref("");
const dragOver = ref(false);
const uploadingFiles = ref(false);

// Each uploaded file: { id, name, text, detectedSubject, loading, error }
const uploadedFiles = reactive([]);
let fileIdCounter = 0;

// Emit text whenever manual input changes
watch(manualText, (text) => {
  emit("textChange", text);
});

// Предпросмотр формул (рендерится KaTeX-ом)
const mathPreview = computed(() => {
  if (!hasMathContent(manualText.value)) return "";
  const latex = textToLatex(manualText.value);
  return renderLatex(latex);
});

const mathHints = computed(() => {
  if (!hasMathContent(manualText.value)) return [];
  return detectMathHints(manualText.value);
});

// Sync libraryTask → form population
watch(
  () => props.libraryTask,
  (task) => {
    if (task) {
      manualText.value = task.source_task || "";
      emit("textChange", task.source_task || "");
      emit("settingsFromLibrary", {
        subject: task.subject || "",
        grade_level: task.grade_level ? gradeLevelLabel(task.grade_level) : "Средняя",
        variants_count: 3,
        with_answers: task.with_answers !== undefined ? task.with_answers : true,
        variation_types: [],
      });
    }
  },
);

function gradeLevelLabel(value) {
  const map = { "1-4": "Младшая", "5-9": "Средняя", "10-11": "Старшая" };
  return map[value] || "Средняя";
}

function validateFile(file) {
  const ext = "." + file.name.split(".").pop().toLowerCase();
  const allowed = [".pdf", ".docx", ".txt", ".png", ".jpg", ".jpeg", ".webp", ".bmp"];

  if (!allowed.includes(ext)) {
    return `Формат "${ext}" не поддерживается. Используйте PDF, DOCX, TXT или изображение (PNG, JPG, WEBP, BMP).`;
  }

  if (file.size > 10 * 1024 * 1024) {
    return "Файл слишком большой (макс. 10 МБ).";
  }

  return "";
}

async function processFilesBatch(fileList) {
  const files = Array.from(fileList);

  if (uploadedFiles.length + files.length > MAX_FILES) {
    fileError.value = `Можно загрузить максимум ${MAX_FILES} файлов.`;
    return;
  }

  fileError.value = "";
  uploadingFiles.value = true;

  for (const file of files) {
    const error = validateFile(file);
    if (error) {
      uploadedFiles.push({
        id: fileIdCounter++,
        name: file.name,
        text: "",
        detectedSubject: "",
        loading: false,
        error,
      });
      continue;
    }

    const entry = {
      id: fileIdCounter++,
      name: file.name,
      text: "",
      detectedSubject: "",
      loading: true,
      error: "",
    };
    uploadedFiles.push(entry);

    try {
      const result = await parseFile(file);
      entry.text = result.extracted_text || "";
      entry.detectedSubject = result.detected_subject || "";
      entry.loading = false;

      // Append text from each file to the existing content
      if (entry.text.trim()) {
        const separator = manualText.value.trim() ? "\n\n" : "";
        const fileHeader = `--- ${file.name} ---\n`;
        manualText.value += separator + fileHeader + entry.text;
        emit("textChange", manualText.value);
      }
    } catch (err) {
      entry.error = err.message || "Ошибка парсинга файла.";
      entry.loading = false;
    }
  }

  uploadingFiles.value = false;
  if (fileInputRef.value) {
    fileInputRef.value.value = "";
  }
}

async function handleDrop(event) {
  event.preventDefault();
  event.stopPropagation();
  dragOver.value = false;
  if (event.dataTransfer?.files?.length) {
    await processFilesBatch(event.dataTransfer.files);
  }
}

function handleDragOver(event) {
  event.preventDefault();
  event.stopPropagation();
  dragOver.value = true;
}

function handleDragLeave(event) {
  event.preventDefault();
  event.stopPropagation();
  dragOver.value = false;
}

function removeFile(id) {
  const file = uploadedFiles.find((f) => f.id === id);
  if (file && file.text) {
    // Remove this file's text block from the textarea
    const header = `--- ${file.name} ---\n`;
    const separatorBefore = "\n\n";
    const textBlock = separatorBefore + header + file.text;

    // Try removing with double-newline separator
    if (manualText.value.includes(textBlock)) {
      manualText.value = manualText.value.replace(textBlock, "");
    } else if (manualText.value === header + file.text) {
      // Only file in textarea
      manualText.value = "";
    } else {
      // Fallback: try without separator
      const blockNoSep = header + file.text;
      if (manualText.value.includes(blockNoSep)) {
        manualText.value = manualText.value.replace(blockNoSep, "");
      }
    }
    // Clean up excessive newlines
    manualText.value = manualText.value.replace(/\n{3,}/g, "\n\n").trim();
    emit("textChange", manualText.value);
  }
  const idx = uploadedFiles.findIndex((f) => f.id === id);
  if (idx !== -1) uploadedFiles.splice(idx, 1);
  fileError.value = "";
}


</script>

<template>
  <div class="task-form">
    <!-- File upload area -->
    <div class="field file-upload-field">
      <label class="field-label">
        Загрузить файлы
        <span v-if="uploadedFiles.length" class="file-count-badge">
          {{ uploadedFiles.length }} / {{ MAX_FILES }}
        </span>
      </label>
      <div
        class="file-drop-zone"
        :class="{
          'drag-over': dragOver,
          'is-full': uploadedFiles.length >= MAX_FILES,
          'is-uploading': uploadingFiles,
        }"
        @click="uploadedFiles.length < MAX_FILES && fileInputRef?.click()"
        @drop="handleDrop"
        @dragover="handleDragOver"
        @dragleave="handleDragLeave"
      >
        <input
          ref="fileInputRef"
          type="file"
          accept=".pdf,.docx,.txt,.png,.jpg,.jpeg,.webp,.bmp"
          multiple
          class="file-input-hidden"
          @change="(e) => processFilesBatch(e.target.files)"
        />

        <div v-if="uploadingFiles" class="file-upload-status uploading">
          <span class="spinner"></span>
          Обработка файлов...
        </div>
        <div
          v-else-if="uploadedFiles.length >= MAX_FILES"
          class="file-drop-hint"
        >
          <span class="upload-icon">⚠️</span>
          <span class="upload-text">Достигнут лимит файлов</span>
          <span class="upload-subtext">Удалите файл чтобы загрузить новый</span>
        </div>
        <div v-else class="file-drop-hint">
          <span class="upload-icon">📄</span>
          <span class="upload-text">
            Перетащите файлы или <strong>нажмите для выбора</strong>
          </span>
          <span class="upload-subtext">PDF, DOCX, TXT, изображения до 10 МБ (макс. {{ MAX_FILES }})</span>
        </div>
      </div>

      <!-- Uploaded files list -->
      <ul v-if="uploadedFiles.length" class="uploaded-files-list">
        <li
          v-for="file in uploadedFiles"
          :key="file.id"
          class="uploaded-file-item"
          :class="{ 'file-error': file.error, 'file-loading': file.loading }"
        >
          <span class="file-status-icon">
            <span v-if="file.loading" class="spinner small"></span>
            <span v-else-if="file.error">✕</span>
            <span v-else>✓</span>
          </span>
          <span class="file-item-name">{{ file.name }}</span>
          <span
            v-if="file.detectedSubject && !file.loading"
            class="file-item-subject"
          >
            {{ file.detectedSubject }}
          </span>
          <button
            type="button"
            class="file-remove-btn"
            @click.stop="removeFile(file.id)"
            title="Удалить файл"
          >
            ✕
          </button>
        </li>
      </ul>

      <p v-if="fileError" class="form-error file-error">
        {{ fileError }}
      </p>
    </div>

    <!-- Source task textarea -->
    <div class="field">
      <label for="source-task" class="field-label">
        Исходное задание
        <span class="field-hint">Введите текст задания вручную или загрузите из файла</span>
      </label>
      <textarea
        id="source-task"
        v-model="manualText"
        placeholder="Напишите задание здесь или загрузите PDF/DOCX/TXT/изображение..."
        rows="10"
      ></textarea>
      <p v-if="mathHints.length" class="math-hints">
        Найдены формулы: {{ mathHints.join(", ") }}
      </p>
      <div v-if="mathPreview" class="math-preview" v-html="mathPreview"></div>
    </div>
  </div>
</template>
