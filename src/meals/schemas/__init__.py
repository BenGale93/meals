"""Pydantic schemas for the API, web views, CLI, and repositories.

The models are grouped by domain; this package re-exports them so import sites can keep using
``from meals.schemas import ...``.
"""

from meals.constants import LABEL_LENGTH
from meals.schemas.health import (
    Check,
    CheckStatus,
    DiskCheck,
    LivenessResponse,
    ReadinessResponse,
    ReadinessStatus,
)
from meals.schemas.labels import (
    LABEL_FORM_ERROR,
    LABEL_PART_ERROR,
    LABEL_PART_PATTERN,
    LABEL_SEPARATOR,
    CreateLabel,
    LabelFilter,
    LabelResponse,
    Labels,
    check_unique_labels,
    normalise_label_part,
    parse_label,
)
from meals.schemas.planner import (
    DayToPlan,
    PlannedDay,
    PlannedDayResponse,
    PlannedDays,
    PlannedRecipe,
    RecipeSummary,
)
from meals.schemas.recipes import (
    INGREDIENT_ERROR,
    NAME_FIRST_REGEX,
    QUANTITY,
    QUANTITY_FIRST_REGEX,
    CreateIngredientRequest,
    CreateRecipeRequest,
    CreateRecipes,
    IngredientResponse,
    RecipeResponse,
    Recipes,
    UpdateRecipeRequest,
    check_unique_ingredient_names,
)
from meals.schemas.timings import (
    RecipeStep,
    TimingRecipe,
    TimingsCreate,
    TimingsList,
    TimingsResponse,
    TimingSteps,
    TimingsUpdate,
)
from meals.schemas.users import CreateUserRequest, UserResponse

__all__ = [
    "INGREDIENT_ERROR",
    "LABEL_FORM_ERROR",
    "LABEL_LENGTH",
    "LABEL_PART_ERROR",
    "LABEL_PART_PATTERN",
    "LABEL_SEPARATOR",
    "NAME_FIRST_REGEX",
    "QUANTITY",
    "QUANTITY_FIRST_REGEX",
    "Check",
    "CheckStatus",
    "CreateIngredientRequest",
    "CreateLabel",
    "CreateRecipeRequest",
    "CreateRecipes",
    "CreateUserRequest",
    "DayToPlan",
    "DiskCheck",
    "IngredientResponse",
    "LabelFilter",
    "LabelResponse",
    "Labels",
    "LivenessResponse",
    "PlannedDay",
    "PlannedDayResponse",
    "PlannedDays",
    "PlannedRecipe",
    "ReadinessResponse",
    "ReadinessStatus",
    "RecipeResponse",
    "RecipeStep",
    "RecipeSummary",
    "Recipes",
    "TimingRecipe",
    "TimingSteps",
    "TimingsCreate",
    "TimingsList",
    "TimingsResponse",
    "TimingsUpdate",
    "UpdateRecipeRequest",
    "UserResponse",
    "check_unique_ingredient_names",
    "check_unique_labels",
    "normalise_label_part",
    "parse_label",
]
