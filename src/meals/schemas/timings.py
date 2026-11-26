"""Request and response models for timing sets."""

from datetime import time  # noqa: TC003

from pydantic import BaseModel, ConfigDict, Field, RootModel, field_serializer


class RecipeStep(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    description: str
    offset: int = Field(le=0)


class TimingSteps(RootModel[list[RecipeStep]]):
    model_config = ConfigDict(from_attributes=True)


class TimingRecipe(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    pk: int
    name: str


class TimingsCreate(BaseModel):
    name: str = Field(default="Default", min_length=1, max_length=100)
    steps: TimingSteps
    finish_time: time
    recipe_pk: int | None = None

    @field_serializer("finish_time", mode="plain")
    def time_to_str(self, value: time) -> str:
        """Formats the time as a string."""
        return value.isoformat()


class TimingsUpdate(BaseModel):
    steps: TimingSteps
    finish_time: time

    @field_serializer("finish_time", mode="plain")
    def time_to_str(self, value: time) -> str:
        """Formats the time as a string."""
        return value.isoformat()


class TimingsResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    pk: int | None
    name: str
    steps: TimingSteps
    finish_time: time
    recipe: TimingRecipe | None
    is_active: bool


class TimingsList(RootModel[list[TimingsResponse]]):
    model_config = ConfigDict(from_attributes=True)
