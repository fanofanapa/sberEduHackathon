const BASE_URL = "/api";

// ============================================================
// Token management
// ============================================================

const TOKEN_KEY = "variantik_auth_token";
const USER_KEY = "variantik_user";

export function getToken() {
  return localStorage.getItem(TOKEN_KEY);
}

export function setToken(token) {
  localStorage.setItem(TOKEN_KEY, token);
}

export function clearToken() {
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(USER_KEY);
}

export function getUser() {
  const raw = localStorage.getItem(USER_KEY);
  return raw ? JSON.parse(raw) : null;
}

export function setUser(user) {
  localStorage.setItem(USER_KEY, JSON.stringify(user));
}

export function isLoggedIn() {
  return !!getToken();
}

// ============================================================
// Request helper with auth header
// ============================================================

async function apiFetch(url, options = {}) {
  const headers = { "Content-Type": "application/json" };
  const token = getToken();
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }

  const response = await fetch(`${BASE_URL}${url}`, {
    ...options,
    headers: { ...headers, ...(options.headers || {}) },
  });

  if (response.status === 401) {
    clearToken();
    throw new Error("Сессия истекла. Войдите заново.");
  }

  if (!response.ok) {
    throw new Error(await parseError(response));
  }

  // Если response пустой (например 204 или DELETE)
  const text = await response.text();
  return text ? JSON.parse(text) : {};
}

async function parseError(response) {
  try {
    const data = await response.json();
    const detail = data.detail || data.message;

    if (typeof detail === "string") return detail;

    if (Array.isArray(detail)) {
      return detail
        .map((err) => {
          const field = Array.isArray(err.loc) ? err.loc.join(".") : "";
          const msg = err.msg || "";
          return field ? `${field}: ${msg}` : msg;
        })
        .join("; ");
    }

    if (typeof detail === "object") return JSON.stringify(detail);

    return `Request failed with status ${response.status}`;
  } catch {
    return `Request failed with status ${response.status}`;
  }
}

// ============================================================
// Auth API
// ============================================================

export async function login(email, password) {
  const response = await fetch(`${BASE_URL}/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password }),
  });

  if (!response.ok) {
    throw new Error(await parseError(response));
  }

  const data = await response.json();
  setToken(data.access_token);
  setUser(data.user);
  return data;
}

export async function register(email, password) {
  const response = await fetch(`${BASE_URL}/auth/register`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password }),
  });

  if (!response.ok) {
    throw new Error(await parseError(response));
  }

  const data = await response.json();
  setToken(data.access_token);
  setUser(data.user);
  return data;
}

export async function logout() {
  clearToken();
}

export async function getMe() {
  if (!isLoggedIn()) return null;
  const response = await fetch(`${BASE_URL}/auth/me`, {
    headers: { "Authorization": `Bearer ${getToken()}` },
  });

  if (response.status === 401) {
    clearToken();
    return null;
  }

  if (!response.ok) {
    throw new Error(await parseError(response));
  }

  return response.json();
}

export async function getUsage() {
  const response = await fetch(`${BASE_URL}/auth/usage`, {
    headers: { "Authorization": `Bearer ${getToken()}` },
  });

  if (response.status === 401) {
    clearToken();
    return null;
  }

  if (!response.ok) {
    throw new Error(await parseError(response));
  }

  return response.json();
}

// ============================================================
// Generations API
// ============================================================

export async function generateVariants(payload) {
  const response = await fetch(`${BASE_URL}/generate`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "Authorization": `Bearer ${getToken()}`,
    },
    body: JSON.stringify(payload),
  });

  if (!response.ok) {
    throw new Error(await parseError(response));
  }

  return response.json();
}

export async function getGenerations(filters = {}) {
  const params = new URLSearchParams();

  if (filters.subject) params.set("subject", filters.subject);
  if (filters.grade_level) params.set("grade_level", filters.grade_level);
  if (filters.search) params.set("search", filters.search);
  if (filters.limit) params.set("limit", filters.limit);
  if (filters.offset) params.set("offset", filters.offset);

  const response = await fetch(`${BASE_URL}/generations?${params}`, {
    headers: { "Authorization": `Bearer ${getToken()}` },
  });

  if (!response.ok) {
    throw new Error(await parseError(response));
  }

  return response.json();
}

export async function getGenerationsCount(filters = {}) {
  const params = new URLSearchParams();

  if (filters.subject) params.set("subject", filters.subject);
  if (filters.grade_level) params.set("grade_level", filters.grade_level);
  if (filters.search) params.set("search", filters.search);

  const response = await fetch(`${BASE_URL}/generations/count?${params}`, {
    headers: { "Authorization": `Bearer ${getToken()}` },
  });

  if (!response.ok) {
    throw new Error(await parseError(response));
  }

  return response.json();
}

export async function getGenerationById(id) {
  const response = await fetch(`${BASE_URL}/generations/${id}`, {
    headers: { "Authorization": `Bearer ${getToken()}` },
  });

  if (!response.ok) {
    throw new Error(await parseError(response));
  }

  return response.json();
}

export async function deleteGeneration(id) {
  const response = await fetch(`${BASE_URL}/generations/${id}`, {
    method: "DELETE",
    headers: { "Authorization": `Bearer ${getToken()}` },
  });

  if (!response.ok) {
    throw new Error(await parseError(response));
  }

  return response.json();
}

export async function regenerateVariant(generationId, variantNumber) {
  const response = await fetch(
    `${BASE_URL}/generations/${generationId}/variants/${variantNumber}/regenerate`,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "Authorization": `Bearer ${getToken()}`,
      },
    },
  );

  if (!response.ok) {
    throw new Error(await parseError(response));
  }

  return response.json();
}

// ============================================================
// Library API (enhanced v2)
// ============================================================

export async function getLibrarySubjects() {
  const response = await fetch(`${BASE_URL}/library/subjects`, {
    headers: { "Authorization": `Bearer ${getToken()}` },
  });

  if (!response.ok) {
    throw new Error(await parseError(response));
  }

  return response.json();
}

export async function getLibraryTasksBySubject(subject, { page = 1, perPage = 20, favoritesOnly = false, sortBy = "created_at" } = {}) {
  const encodedSubject = encodeURIComponent(subject);
  const params = new URLSearchParams({
    page: String(page),
    per_page: String(perPage),
    favorites_only: String(favoritesOnly),
    sort_by: sortBy,
  });
  const response = await fetch(`${BASE_URL}/library/subjects/${encodedSubject}?${params}`, {
    headers: { "Authorization": `Bearer ${getToken()}` },
  });

  if (!response.ok) {
    throw new Error(await parseError(response));
  }

  return response.json();
}

export async function searchLibraryTasks(search, { page = 1, perPage = 20, favoritesOnly = false, subject, gradeLevel } = {}) {
  const params = new URLSearchParams({
    page: String(page),
    per_page: String(perPage),
    favorites_only: String(favoritesOnly),
  });
  if (search) params.set("search", search);
  if (subject) params.set("subject", subject);
  if (gradeLevel) params.set("grade_level", gradeLevel);

  const response = await fetch(`${BASE_URL}/library/tasks?${params}`, {
    headers: { "Authorization": `Bearer ${getToken()}` },
  });

  if (!response.ok) {
    throw new Error(await parseError(response));
  }

  return response.json();
}

export async function getLibraryTaskById(id) {
  const response = await fetch(`${BASE_URL}/library/tasks/${id}`, {
    headers: { "Authorization": `Bearer ${getToken()}` },
  });

  if (!response.ok) {
    throw new Error(await parseError(response));
  }

  return response.json();
}

export async function getLibraryTaskWithVariants(id) {
  const response = await fetch(`${BASE_URL}/library/tasks/${id}/with-variants`, {
    headers: { "Authorization": `Bearer ${getToken()}` },
  });

  if (!response.ok) {
    throw new Error(await parseError(response));
  }

  return response.json();
}

export async function createLibraryTask(payload) {
  const response = await fetch(`${BASE_URL}/library/tasks`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "Authorization": `Bearer ${getToken()}`,
    },
    body: JSON.stringify(payload),
  });

  if (!response.ok) {
    throw new Error(await parseError(response));
  }

  return response.json();
}

export async function updateLibraryTask(id, payload) {
  const response = await fetch(`${BASE_URL}/library/tasks/${id}`, {
    method: "PUT",
    headers: {
      "Content-Type": "application/json",
      "Authorization": `Bearer ${getToken()}`,
    },
    body: JSON.stringify(payload),
  });

  if (!response.ok) {
    throw new Error(await parseError(response));
  }

  return response.json();
}

export async function toggleLibraryTaskFavorite(id) {
  const response = await fetch(`${BASE_URL}/library/tasks/${id}/favorite`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "Authorization": `Bearer ${getToken()}`,
    },
  });

  if (!response.ok) {
    throw new Error(await parseError(response));
  }

  return response.json();
}

export async function regenerateFromLibrary(id) {
  const response = await fetch(`${BASE_URL}/library/tasks/${id}/regenerate`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "Authorization": `Bearer ${getToken()}`,
    },
  });

  if (!response.ok) {
    throw new Error(await parseError(response));
  }

  return response.json();
}

export async function deleteLibraryTask(id) {
  const response = await fetch(`${BASE_URL}/library/tasks/${id}`, {
    method: "DELETE",
    headers: { "Authorization": `Bearer ${getToken()}` },
  });

  if (!response.ok) {
    throw new Error(await parseError(response));
  }

  return response.json();
}

// ============================================================
// File parsing API
// ============================================================

export async function parseFile(file) {
  const formData = new FormData();
  formData.append("file", file);

  const response = await fetch(`${BASE_URL}/parse-file`, {
    method: "POST",
    headers: { "Authorization": `Bearer ${getToken()}` },
    body: formData,
  });

  if (!response.ok) {
    throw new Error(await parseError(response));
  }

  return response.json();
}

export async function parseFiles(files) {
  const formData = new FormData();
  for (const file of files) {
    formData.append("files", file);
  }

  const response = await fetch(`${BASE_URL}/parse-files`, {
    method: "POST",
    headers: { "Authorization": `Bearer ${getToken()}` },
    body: formData,
  });

  if (!response.ok) {
    throw new Error(await parseError(response));
  }

  return response.json();
}

// ============================================================
// Export API
// ============================================================

export function exportGeneration(generationId, format, mode = "student") {
  const url = `${BASE_URL}/generations/${generationId}/export/${format}?mode=${mode}`;
  return fetch(url, {
    headers: { "Authorization": `Bearer ${getToken()}` },
  })
    .then(res => {
      if (!res.ok) {
        return res.json().then(data => {
          throw new Error(data.detail || `Export failed with status ${res.status}`);
        });
      }
      return res.blob();
    })
    .then(blob => {
      const ext = format === "docx" ? ".docx" : ".pdf";
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = `variants${ext}`;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      URL.revokeObjectURL(a.href);
    });
}

// ============================================================
// Variant editing API
// ============================================================

export async function updateVariant(generationId, variantNumber, payload) {
  const response = await fetch(
    `${BASE_URL}/generations/${generationId}/variants/${variantNumber}`,
    {
      method: "PUT",
      headers: {
        "Content-Type": "application/json",
        "Authorization": `Bearer ${getToken()}`,
      },
      body: JSON.stringify(payload),
    },
  );

  if (!response.ok) {
    throw new Error(await parseError(response));
  }

  return response.json();
}

// ============================================================
// Validation API
// ============================================================

export async function validateGeneration(generationId, useLlm = false) {
  const response = await fetch(
    `${BASE_URL}/generations/${generationId}/validate?use_llm=${useLlm}`,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "Authorization": `Bearer ${getToken()}`,
      },
    },
  );

  if (!response.ok) {
    throw new Error(await parseError(response));
  }

  return response.json();
}

// ============================================================
// Comparison Matrix API
// ============================================================

export async function getComparisonMatrix(generationId) {
  const response = await fetch(
    `${BASE_URL}/generations/${generationId}/comparison-matrix`,
    {
      headers: { "Authorization": `Bearer ${getToken()}` },
    },
  );

  if (!response.ok) {
    throw new Error(await parseError(response));
  }

  return response.json();
}

// ============================================================
// Comparison Dashboard API (unified endpoint)
// ============================================================

export async function getComparisonDashboard(generationId) {
  const response = await fetch(
    `${BASE_URL}/generations/${generationId}/compare`,
    {
      headers: { "Authorization": `Bearer ${getToken()}` },
    },
  );

  if (!response.ok) {
    throw new Error(await parseError(response));
  }

  return response.json();
}
