"""The routes for the data API."""

import typing as t
from datetime import date  # noqa: TC003

from fastapi import APIRouter, Depends, HTTPException, Query, status

from meals import schemas
from meals.auth import CurrentUser  # noqa: TC001
from meals.database.repository import UserRepo  # noqa: TC001
from meals.exceptions import (
    RecipeAlreadyExistsError,
    RecipeDoesNotExistError,
    TimingAlreadyExistsError,
    TimingDoesNotExistError,
    UserAlreadyExistsError,
)
from meals.schemas import LabelFilter
from meals.services import PlanServiceDep, RecipeServiceDep, TimingsServiceDep  # noqa: TC001

router = APIRouter(prefix="/v1", tags=["v1"])


def get_label_filter(labels: t.Annotated[list[str] | None, Query()] = None) -> LabelFilter:
    """Parse repeated label query parameters, mapping malformed tokens to 422."""
    try:
        return LabelFilter(labels or [])
    except ValueError as error:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(error)) from None


LabelFilterDep = t.Annotated[LabelFilter, Depends(get_label_filter)]


@router.post("/users", status_code=status.HTTP_201_CREATED)
async def create_user(data: schemas.CreateUserRequest, repo: UserRepo) -> schemas.UserResponse:
    """Creates the user in the given database."""
    try:
        new_user = await repo.create(data)
    except UserAlreadyExistsError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=e.message) from None
    return schemas.UserResponse.model_validate(new_user)


@router.get("/users/me")
async def read_users_me(current_user: CurrentUser) -> schemas.UserResponse:
    """Reads the current user."""
    return current_user


@router.post("/recipes", status_code=status.HTTP_201_CREATED)
async def create_recipe(
    data: schemas.CreateRecipeRequest, service: RecipeServiceDep, user: CurrentUser
) -> schemas.RecipeResponse:
    """Creates the recipe in the given database."""
    try:
        return await service.create(data, user.pk)
    except RecipeAlreadyExistsError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=e.message) from None


@router.get("/labels", status_code=status.HTTP_200_OK)
async def get_labels(service: RecipeServiceDep, _: CurrentUser) -> schemas.Labels:
    """Get the full label taxonomy."""
    return await service.labels()


@router.get("/recipes", status_code=status.HTTP_200_OK)
async def get_recipes(
    service: RecipeServiceDep,
    user: CurrentUser,
    label_filter: LabelFilterDep,
) -> schemas.Recipes:
    """Get the user's recipes, excluding meals that have no recipe."""
    return await service.list(user.pk, label_filter=label_filter)


@router.post("/meals", status_code=status.HTTP_201_CREATED)
async def create_meal(
    data: schemas.CreateMealRequest, service: RecipeServiceDep, user: CurrentUser
) -> schemas.RecipeResponse:
    """Create a meal that is planned without a recipe."""
    try:
        return await service.create_meal(data.name, user.pk)
    except RecipeAlreadyExistsError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=e.message) from None


@router.get("/meals", status_code=status.HTTP_200_OK)
async def get_meals(service: RecipeServiceDep, user: CurrentUser) -> schemas.Recipes:
    """Get the user's meals that have no recipe."""
    return await service.list(user.pk, is_recipe=False)


@router.get("/recipes/{pk}", status_code=status.HTTP_200_OK)
async def get_recipe_by_key(pk: int, service: RecipeServiceDep, user: CurrentUser) -> schemas.RecipeResponse:
    """Get the recipe by the primary key of that recipe."""
    try:
        return await service.get(pk, user.pk)
    except RecipeDoesNotExistError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=e.message) from None


@router.get("/recipes/", status_code=status.HTTP_200_OK)
async def get_recipe(name: str, service: RecipeServiceDep, user: CurrentUser) -> schemas.RecipeResponse:
    """Get a recipe by name."""
    try:
        return await service.get_by_name(name, user.pk)
    except RecipeDoesNotExistError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=e.message) from None


@router.put("/recipes", status_code=status.HTTP_200_OK)
async def update_recipe(
    data: schemas.UpdateRecipeRequest, service: RecipeServiceDep, user: CurrentUser
) -> schemas.RecipeResponse:
    """Update an existing recipe."""
    try:
        return await service.update(data, user.pk)
    except RecipeDoesNotExistError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=e.message) from None
    except RecipeAlreadyExistsError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=e.message) from None


@router.get("/recipes/like/", status_code=status.HTTP_200_OK)
async def get_recipe_like(snippet: str, service: RecipeServiceDep, user: CurrentUser) -> schemas.Recipes:
    """Get a recipe by snippet."""
    return await service.like(snippet, user.pk)


@router.post("/timings", status_code=status.HTTP_201_CREATED)
async def create_timings(
    data: schemas.TimingsCreate, service: TimingsServiceDep, user: CurrentUser
) -> schemas.TimingsResponse:
    """Create a timing set and make it active."""
    try:
        return await service.create(data, user.pk)
    except TimingAlreadyExistsError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=e.message) from None
    except RecipeDoesNotExistError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=e.message) from None


@router.get("/timings", status_code=status.HTTP_200_OK)
async def get_timings(service: TimingsServiceDep, user: CurrentUser) -> schemas.TimingsResponse:
    """Get the active timing set."""
    timings = await service.get_active(user.pk)

    if timings is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Timing does not exist.")

    return timings


@router.patch("/timings", status_code=status.HTTP_200_OK)
async def update_timings(
    timings_data: schemas.TimingsUpdate, service: TimingsServiceDep, user: CurrentUser
) -> schemas.TimingsResponse:
    """Update the active timing set's finish time and steps."""
    return await service.upsert_active(timings_data, user.pk)


@router.get("/timings/all", status_code=status.HTTP_200_OK)
async def get_all_timings(service: TimingsServiceDep, user: CurrentUser) -> schemas.TimingsList:
    """List every timing set for the current user."""
    return await service.list(user.pk)


@router.get("/timings/{pk}", status_code=status.HTTP_200_OK)
async def get_timing(pk: int, service: TimingsServiceDep, user: CurrentUser) -> schemas.TimingsResponse:
    """Get one timing set by primary key."""
    try:
        return await service.get(pk, user.pk)
    except TimingDoesNotExistError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=e.message) from None


@router.put("/timings/{pk}", status_code=status.HTTP_200_OK)
async def replace_timing(
    pk: int, data: schemas.TimingsCreate, service: TimingsServiceDep, user: CurrentUser
) -> schemas.TimingsResponse:
    """Replace one timing set."""
    try:
        return await service.update(pk, data, user.pk)
    except TimingDoesNotExistError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=e.message) from None
    except TimingAlreadyExistsError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=e.message) from None
    except RecipeDoesNotExistError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=e.message) from None


@router.delete("/timings/{pk}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_timing(pk: int, service: TimingsServiceDep, user: CurrentUser) -> None:
    """Delete one timing set."""
    try:
        await service.delete(pk, user.pk)
    except TimingDoesNotExistError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=e.message) from None


@router.post("/timings/{pk}/activate", status_code=status.HTTP_200_OK)
async def activate_timing(pk: int, service: TimingsServiceDep, user: CurrentUser) -> schemas.TimingsResponse:
    """Make one timing set active."""
    try:
        return await service.activate(pk, user.pk)
    except TimingDoesNotExistError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=e.message) from None


@router.post("/planned_day", status_code=status.HTTP_201_CREATED)
async def update_planned_day(
    data: schemas.PlannedDay, service: PlanServiceDep, user: CurrentUser
) -> schemas.PlannedDayResponse:
    """Update the planned day."""
    try:
        return await service.plan(data, user.pk)
    except RecipeDoesNotExistError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=e.message) from None


@router.get("/planned_day", status_code=status.HTTP_200_OK)
async def get_plans(
    start_date: date, end_date: date, service: PlanServiceDep, user: CurrentUser
) -> list[schemas.PlannedDayResponse]:
    """Get the plans over the given range."""
    return await service.get_range(start_date, end_date, user.pk)


@router.delete("/planned_day", status_code=status.HTTP_204_NO_CONTENT)
async def clear_planned_day(day: date, service: PlanServiceDep, user: CurrentUser) -> None:
    """Remove the plan for a day, if there is one."""
    await service.clear(day, user.pk)


@router.get("/planned_day/summary/", status_code=status.HTTP_200_OK)
async def plan_summary(
    service: PlanServiceDep, user: CurrentUser, label_filter: LabelFilterDep
) -> list[schemas.RecipeSummary]:
    """Get the plans over the given range."""
    return await service.summary(user.pk, label_filter=label_filter)
