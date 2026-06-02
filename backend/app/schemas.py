from pydantic import BaseModel, Field, field_validator


# ============================================================
# LLM response schemas — used for structured JSON output
# ============================================================

class LLMVariant(BaseModel):
    """Schema for a single variant inside the LLM generation response."""
    number: int = Field(..., description="Variant number starting from 1")
    task: str = Field(..., min_length=1, description="Full text of the variant task")
    answer: str | list[str] | None = None

    @field_validator("answer")
    @classmethod
    def normalize_null_answer(cls, value: str | list[str] | None) -> str | list[str] | None:
        if value is None:
            return None
        if isinstance(value, list):
            return [
                None if (isinstance(item, str) and item.strip().lower() in ("null", "none", "", "нет", "нет ответа", "n/a"))
                else item
                for item in value
            ]
        if isinstance(value, str) and value.strip().lower() in ("null", "none", "", "нет", "нет ответа", "n/a"):
            return None
        return value


class LLMGenerationResponse(BaseModel):
    """Schema for the LLM response when generating multiple variants."""
    analysis: str = Field(
        ...,
        description="Analysis of the source task: type, didactic goal, variation strategy, difficulty assessment"
    )
    variants: list[LLMVariant] = Field(
        ...,
        min_length=1,
        description="List of generated task variants"
    )


class LLMRegenerationResponse(BaseModel):
    """Schema for the LLM response when regenerating a single variant."""
    variant: LLMVariant = Field(..., description="The regenerated single variant")


class LLMValidationCheck(BaseModel):
    """Schema for a single validation check inside the LLM validation response."""
    passed: bool = False
    score: int = Field(0, ge=0, le=100)
    detail: str = ""


class LLMValidationResponse(BaseModel):
    """Schema for the LLM response when validating variants.

    Models sometimes return checks as dict[str, bool] instead of dict[str, LLMValidationCheck].
    We accept both and normalize.
    """
    checks: dict[str, LLMValidationCheck] = Field(
        default_factory=dict,
        description="Named validation checks (e.g. solvability, difficulty_match, etc.)"
    )
    overall_score: int = Field(0, ge=0, le=100)
    passed: bool = False
    warnings: list[str] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)

    @field_validator("checks", mode="before")
    @classmethod
    def normalize_checks(cls, value: dict) -> dict:
        """Convert dict[str, bool] to dict[str, LLMValidationCheck]."""
        if not isinstance(value, dict):
            return value
        result = {}
        for key, val in value.items():
            if isinstance(val, bool):
                result[key] = LLMValidationCheck(passed=val, score=100 if val else 0, detail="")
            elif isinstance(val, dict):
                result[key] = LLMValidationCheck(**val)
            else:
                result[key] = val
        return result


# ============================================================
# Variation types
# ============================================================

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
    answer: str | list[str] | None = None

    @field_validator("answer")
    @classmethod
    def normalize_null_answer(cls, value: str | list[str] | None) -> str | list[str] | None:
        """Convert the string 'null' (which LLMs sometimes return) to None.
        Also handle cases where a single sub-answer 'null' should be null."""
        if value is None:
            return None
        if isinstance(value, list):
            # Normalize each element in the list
            result = []
            for item in value:
                if isinstance(item, str) and item.strip().lower() in ("null", "none", "нет", "нет ответа", "n/a", ""):
                    result.append(None)
                else:
                    result.append(item)
            return result
        if isinstance(value, str) and value.strip().lower() in ("null", "none", "нет", "нет ответа", "n/a", ""):
            return None
        return value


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
    note: str | None = None
    tags: list[str] = Field(default_factory=list)
    generation_id: int | None = None

    @field_validator("subject", "title", "grade_level", "source_task")
    @classmethod
    def strip_and_validate_not_empty(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Field must not be empty")
        return value


class LibraryTaskUpdate(BaseModel):
    """Fields that can be updated on a library task."""
    title: str | None = None
    source_task: str | None = None
    note: str | None = None
    tags: list[str] | None = None
    is_favorite: bool | None = None

    @field_validator("title", "source_task")
    @classmethod
    def strip_if_present(cls, value: str | None) -> str | None:
        if value is not None:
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
    is_favorite: bool = False
    generation_id: int | None = None
    last_generated_at: str | None = None
    tags: list[str] = []


class LibraryTaskDetail(BaseModel):
    id: int
    subject: str
    title: str
    grade_level: str
    source_task: str
    with_answers: bool
    created_at: str
    updated_at: str | None = None
    is_favorite: bool = False
    generation_id: int | None = None
    last_generated_at: str | None = None
    note: str | None = None
    tags: list[str] = []
    variants_count: int | None = None  # from linked generation


class ParseFileResponse(BaseModel):
    extracted_text: str
    detected_subject: str = ""
    file_name: str
    content_type: str


class LibrarySubjectItem(BaseModel):
    subject: str
    task_count: int
    grade_levels: str


class LibraryTasksPage(BaseModel):
    """Paginated response for library tasks by subject."""
    tasks: list[LibraryTaskItem]
    total: int
    page: int
    per_page: int


class LibrarySearchPage(BaseModel):
    """Paginated response for library search."""
    tasks: list[LibraryTaskItem]
    total: int
    page: int
    per_page: int


class UpdateVariantRequest(BaseModel):
    task: str = Field(..., min_length=1)
    answer: str | list[str] | None = None

    @field_validator("task")
    @classmethod
    def strip_and_validate_not_empty(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Task text must not be empty")
        return value

    @field_validator("answer")
    @classmethod
    def normalize_null_answer(cls, value: str | list[str] | None) -> str | list[str] | None:
        if value is None:
            return None
        if isinstance(value, list):
            return [
                None if (isinstance(item, str) and item.strip().lower() in ("null", "none", "", "нет", "нет ответа", "n/a"))
                else item
                for item in value
            ]
        if isinstance(value, str) and value.strip().lower() in ("null", "none", "", "нет", "нет ответа", "n/a"):
            return None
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


# ============================================================
# Token usage schema
# ============================================================


class TokenUsageResponse(BaseModel):
    used: int
    limit: int
    remaining: int


# ============================================================
# Semantic diff & comparison dashboard schemas
# ============================================================


class DiffBlockItem(BaseModel):
    category: str  # numbers | names | context | instructions | order | synonyms
    source_text: str
    variant_text: str
    description: str


class VariantSemanticDiff(BaseModel):
    variant_number: int
    similarity: float
    total_changes: int
    changed_words: int
    total_words: int
    blocks: list[DiffBlockItem] = []
    change_summary: str = ""


class VariantComplianceItem(BaseModel):
    type: str
    applied: bool
    detail: str


class VariantCompliance(BaseModel):
    requested: list[str] = []
    detected: dict[str, bool] = {}
    compliance: list[VariantComplianceItem] = []
    unexpected: list[str] = []
    score: int = 100


class VariantPairDetail(BaseModel):
    variant_a: int
    variant_b: int
    similarity: float
    summary: str
    total_changes: int
    blocks: list[DiffBlockItem] = []
    answer_a: str | None = None
    answer_b: str | None = None


class ComparisonDashboardResponse(BaseModel):
    generation_id: int
    variants_count: int
    # Tab 1: Source vs Variants
    source_diffs: list[VariantSemanticDiff] = []
    # Tab 2: Pairwise matrix
    pairs: list[VariantPairComparison] = []
    pair_details: list[VariantPairDetail] = []
    average_similarity: float = 0.0
    max_similarity: float = 0.0
    min_similarity: float = 0.0
    has_warnings: bool = False
    warnings: list[str] = []
    source_comparison: list[SourceComparisonItem] = []
    # Tab 3: Variation compliance
    variation_compliance: list[VariantCompliance] = []
    overall_compliance_score: int = 100