from pydantic import BaseModel, Field, field_validator


# Allowed variation types per the official task description
VARIATION_TYPES = [
    "number_replace",        # замена числовых данных
    "order_change",          # изменение порядка перечисления
    "synonym_replace",       # синонимическая замена неключевых формулировок
    "context_change",        # замена контекста при сохранении логики
    "name_unit_change",      # изменение имён, названий, единиц измерения
    "step_reorder",          # перестановка шагов в многошаговой инструкции
]


class GenerateRequest(BaseModel):
    source_task: str = Field(..., min_length=1)
    subject: str = ""
    grade_level: str = Field(..., min_length=1)
    variants_count: int = Field(..., ge=2, le=10)
    with_answers: bool = True
    variation_types: list[str] = Field(
        default_factory=list,
        description="Types of variation to apply. Empty = auto-select all.",
    )

    @field_validator("source_task", "grade_level")
    @classmethod
    def strip_and_validate_not_empty(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Field must not be empty")
        return value

    @field_validator("variation_types")
    @classmethod
    def validate_variation_types(cls, value: list[str]) -> list[str]:
        allowed = set(VARIATION_TYPES)
        for v in value:
            if v not in allowed:
                raise ValueError(f"Unknown variation type: '{v}'. Allowed: {sorted(allowed)}")
        return value


class TaskVariant(BaseModel):
    number: int
    task: str
    answer: str | None = None


class TokenUsage(BaseModel):
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0


class GenerateResponse(BaseModel):
    id: int | None = None
    analysis: str
    variants: list[TaskVariant]
    raw_text: str | None = None
    model_name: str
    token_usage: TokenUsage | None = None


class GenerationListItem(BaseModel):
    id: int
    created_at: str
    subject: str
    grade_level: str
    variants_count: int
    variation_types: list[str] = []
    source_task_preview: str
    token_usage: dict | None = None


class GenerationFilter(BaseModel):
    subject: str | None = None
    grade_level: str | None = None
    search: str | None = None
    limit: int = Field(default=20, ge=1, le=100)
    offset: int = Field(default=0, ge=0)


class GenerationDetailResponse(BaseModel):
    id: int
    created_at: str
    source_task: str
    subject: str
    grade_level: str
    variants_count: int
    with_answers: bool
    variation_types: list[str] = []
    result: dict
    raw_text: str | None = None
    model_name: str


class RegenerateVariantResponse(BaseModel):
    id: int
    variant: TaskVariant
    updated_at: str
    model_name: str


class LibraryTaskCreate(BaseModel):
    subject: str = Field(..., min_length=1)
    title: str = Field(..., min_length=1)
    grade_level: str = Field(..., min_length=1)
    source_task: str = Field(..., min_length=1)
    with_answers: bool = True

    @field_validator("subject", "title", "grade_level", "source_task")
    @classmethod
    def strip_and_validate_not_empty(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Field must not be empty")
        return value


class LibraryTaskItem(BaseModel):
    id: int
    subject: str
    title: str
    grade_level: str
    source_task_preview: str
    created_at: str


class LibraryTaskDetail(BaseModel):
    id: int
    subject: str
    title: str
    grade_level: str
    source_task: str
    with_answers: bool
    created_at: str


class ParseFileResponse(BaseModel):
    extracted_text: str
    detected_subject: str = ""
    file_name: str
    content_type: str


class LibrarySubjectItem(BaseModel):
    subject: str
    task_count: int
    grade_levels: str


class UpdateVariantRequest(BaseModel):
    task: str = Field(..., min_length=1)
    answer: str | None = None

    @field_validator("task")
    @classmethod
    def strip_and_validate_not_empty(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Task text must not be empty")
        return value


class UpdateVariantResponse(BaseModel):
    id: int
    variant: TaskVariant
    updated_at: str
    edited: bool = True


# ============================================================
# Validation schemas
# ============================================================


class ValidationCheckItem(BaseModel):
    passed: bool
    detail: str
    score: int = 0


class ValidationWarning(BaseModel):
    variant_numbers: list[int] = []
    issue: str
    severity: str = "warning"  # warning | error

    @classmethod
    def from_dict(cls, d):
        if isinstance(d, cls):
            return d
        return cls(
            variant_numbers=d.get("variant_numbers", []),
            issue=d.get("issue", ""),
            severity=d.get("severity", "warning"),
        )


class ValidationResponse(BaseModel):
    generation_id: int
    passed: bool
    overall_score: int  # 0-100
    checks: dict[str, ValidationCheckItem] = {}
    warnings: list[ValidationWarning] = []
    recommendations: list[str] = []
    mode: str = "heuristic"  # heuristic | llm | llm+heuristic


# ============================================================
# Variant comparison matrix schemas
# ============================================================


class VariantPairComparison(BaseModel):
    variant_i: int
    variant_j: int
    similarity_score: float  # 0-1, where 1 = identical
    word_diff: int
    char_diff: int
    changed_concepts: list[str] = []  # e.g. ["numbers", "names", "context"]
    warning: str | None = None  # e.g. "Too similar"


class SourceComparisonItem(BaseModel):
    variant_number: int
    similarity_to_source: float
    word_count: int
    source_word_count: int


class ComparisonMatrixResponse(BaseModel):
    generation_id: int
    variants_count: int
    pairs: list[VariantPairComparison]
    average_similarity: float
    max_similarity: float
    min_similarity: float
    has_warnings: bool
    warnings: list[str] = []
    source_comparison: list[SourceComparisonItem] = []