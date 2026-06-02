<script setup>
import { ref, computed } from "vue";
import { login, register } from "../api";

const emit = defineEmits(["authSuccess"]);

const isLogin = ref(true);
const email = ref("");
const password = ref("");
const confirmPassword = ref("");
const loading = ref(false);
const error = ref("");

const canSubmit = computed(() => {
  if (!email.value.trim() || !password.value.trim()) return false;
  if (!isLogin.value && password.value !== confirmPassword.value) return false;
  return true;
});

async function handleSubmit() {
  error.value = "";

  if (!isLogin.value && password.value !== confirmPassword.value) {
    error.value = "Пароли не совпадают";
    return;
  }

  if (password.value.length < 4) {
    error.value = "Пароль должен быть не менее 4 символов";
    return;
  }

  loading.value = true;

  try {
    const data = isLogin.value
      ? await login(email.value.trim().toLowerCase(), password.value)
      : await register(email.value.trim().toLowerCase(), password.value);
    emit("authSuccess", data.user);
  } catch (err) {
    error.value = err.message || (isLogin.value ? "Ошибка входа" : "Ошибка регистрации");
  } finally {
    loading.value = false;
  }
}

function toggleMode() {
  isLogin.value = !isLogin.value;
  error.value = "";
  password.value = "";
  confirmPassword.value = "";
}
</script>

<template>
  <div class="auth-container">
    <div class="auth-card">
      <div class="auth-header">
        <h1 class="auth-logo">Вариантик</h1>
        <p class="auth-subtitle">
          {{ isLogin ? "Войдите в аккаунт" : "Создайте аккаунт" }}
        </p>
      </div>

      <form class="auth-form" @submit.prevent="handleSubmit">
        <div class="auth-field">
          <label class="auth-label">Email</label>
          <input
            v-model="email"
            type="email"
            class="auth-input"
            placeholder="teacher@example.com"
            autocomplete="email"
            :disabled="loading"
          />
        </div>

        <div class="auth-field">
          <label class="auth-label">Пароль</label>
          <input
            v-model="password"
            type="password"
            class="auth-input"
            placeholder="Минимум 4 символа"
            autocomplete="current-password"
            :disabled="loading"
          />
        </div>

        <div v-if="!isLogin" class="auth-field">
          <label class="auth-label">Подтвердите пароль</label>
          <input
            v-model="confirmPassword"
            type="password"
            class="auth-input"
            placeholder="Повторите пароль"
            autocomplete="new-password"
            :disabled="loading"
          />
        </div>

        <div v-if="error" class="auth-error">
          {{ error }}
        </div>

        <button
          type="submit"
          class="sber-button sber-button--primary sber-button--l sber-button--full"
          :disabled="loading || !canSubmit"
        >
          <span v-if="loading" class="spinner"></span>
          {{ isLogin ? "Войти" : "Зарегистрироваться" }}
        </button>
      </form>

      <div class="auth-footer">
        <button class="auth-toggle" @click="toggleMode" :disabled="loading">
          {{ isLogin ? "Нет аккаунта? Зарегистрируйтесь" : "Уже есть аккаунт? Войдите" }}
        </button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.auth-container {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 100vh;
  background:
    radial-gradient(circle at top left, rgba(33, 160, 56, 0.1), transparent 35%),
    var(--bg);
}

.auth-card {
  width: 100%;
  max-width: 420px;
  padding: var(--space-4xl) var(--space-3xl);
  background: var(--card);
  border: 1px solid var(--border);
  border-radius: var(--radius-xl);
  box-shadow: var(--shadow-lg);
}

.auth-header {
  text-align: center;
  margin-bottom: var(--space-2xl);
}

.auth-logo {
  margin: 0 0 var(--space-xs);
  font-size: 36px;
  font-weight: 700;
  color: var(--sber-id-primary);
  letter-spacing: -0.03em;
}

.auth-subtitle {
  margin: 0;
  font-size: 16px;
  color: var(--text-secondary);
}

.auth-form {
  display: flex;
  flex-direction: column;
  gap: var(--space-lg);
}

.auth-field {
  display: flex;
  flex-direction: column;
  gap: var(--space-xs);
}

.auth-label {
  font-size: 14px;
  font-weight: 600;
  color: var(--text);
}

.auth-input {
  width: 100%;
  padding: var(--space-md) var(--space-lg);
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  background: var(--card);
  color: var(--text);
  font-size: 15px;
  outline: none;
  transition: border-color 0.15s ease, box-shadow 0.15s ease;
}

.auth-input:focus {
  border-color: var(--border-focus);
  box-shadow: var(--shadow-focus);
}

.auth-input::placeholder {
  color: var(--text-placeholder);
}

.auth-error {
  padding: var(--space-md) var(--space-lg);
  background: var(--danger-bg);
  color: var(--danger);
  border: 1px solid var(--danger-border);
  border-radius: var(--radius-md);
  font-size: 14px;
  font-weight: 600;
}

.auth-footer {
  margin-top: var(--space-xl);
  text-align: center;
}

.auth-toggle {
  color: var(--sber-id-primary);
  font-size: 14px;
  font-weight: 600;
  cursor: pointer;
  text-decoration: underline;
  text-underline-offset: 2px;
}

.auth-toggle:hover:not(:disabled) {
  color: var(--sber-id-primary-hover);
}

.auth-toggle:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
</style>
