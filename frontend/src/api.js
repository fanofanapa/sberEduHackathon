const BASE_URL = "http://localhost:8000/api";

async function parseError(response) {
  try {
    const data = await response.json();
    const detail = data.detail || data.message;

    if (typeof detail === "string") return detail;

    if (Array.isArray(detail)) {
      // Pydantic validation errors: [{loc: [...], msg: "...", type: "..."}]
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

export async function generateVariants(payload) {
  const response = await fetch(`${BASE_URL}/generate`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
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

  const response = await fetch(`${BASE_URL}/generations?${params}`);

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

  const response = await fetch(`${BASE_URL}/generations/count?${params}`);

  if (!response.ok) {
    throw new Error(await parseError(response));
  }

  return response.json();
}

export async function getGenerationById(id) {
  const response = await fetch(`${BASE_URL}/generations/${id}`);

  if (!response.ok) {
    throw new Error(await parseError(response));
  }

  return response.json();
}

export async function deleteGeneration(id) {
  const response = await fetch(`${BASE_URL}/generations/${id}`, {
    method: "DELETE",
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
      },
    },
  );

  if (!response.ok) {
    throw new Error(await parseError(response));
  }

  return response.json();
}

// ============================================================
// Library API
// ============================================================

export async function getLibrarySubjects() {
  const response = await fetch(`${BASE_URL}/library/subjects`);

  if (!response.ok) {
    throw new Error(await parseError(response));
  }

  return response.json();
}

export async function getLibraryTasksBySubject(subject) {
  const encodedSubject = encodeURIComponent(subject);
  const response = await fetch(`${BASE_URL}/library/subjects/${encodedSubject}`);

  if (!response.ok) {
    throw new Error(await parseError(response));
  }

  return response.json();
}

export async function searchLibraryTasks(search) {
  const params = new URLSearchParams();
  if (search) params.set("search", search);

  const response = await fetch(`${BASE_URL}/library/tasks?${params}`);

  if (!response.ok) {
    throw new Error(await parseError(response));
  }

  return response.json();
}

export async function getLibraryTaskById(id) {
  const response = await fetch(`${BASE_URL}/library/tasks/${id}`);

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
    },
    body: JSON.stringify(payload),
  });

  if (!response.ok) {
    throw new Error(await parseError(response));
  }

  return response.json();
}

export async function deleteLibraryTask(id) {
  const response = await fetch(`${BASE_URL}/library/tasks/${id}`, {
    method: "DELETE",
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
  return fetch(url)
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
  );

  if (!response.ok) {
    throw new Error(await parseError(response));
  }

  return response.json();
}