"""The website's timing management page."""

import json
import typing as t
from dataclasses import dataclass
from datetime import time

from fastapi import Form
from htmy import Component, ComponentType, html
from pydantic import ValidationError

from meals.auth import CurrentUser  # noqa: TC001
from meals.exceptions import MealsError, RecipeDoesNotExistError, TimingAlreadyExistsError
from meals.schemas import (
    Recipes,
    RecipeStep,
    TimingRecipe,
    TimingsCreate,
    TimingsResponse,
    TimingSteps,
    TimingsUpdate,
)
from meals.services import RecipeServiceDep, TimingsServiceDep  # noqa: TC001
from meals.web.core import TIMINGS_PAGE, PageRegistry, format_form_error, htmy_renderer, page, router

if t.TYPE_CHECKING:
    from meals.services import RecipeService, TimingsService

DEFAULT_FINISH_TIME = time(18, 0)
FIELD_LABEL_CLASS = "block text-sm font-bold uppercase tracking-wide text-gray-700 mb-2"
FIELD_INPUT_CLASS = "w-full p-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-green-500 focus:outline-none"
SECONDARY_BUTTON_CLASS = (
    "inline-flex items-center justify-center px-4 py-2 bg-green-100 text-green-700 "
    "rounded-lg font-medium hover:bg-green-200 transition"
)


@dataclass(frozen=True)
class TimingsEditor:
    """Everything the timing editor needs to render."""

    timing: TimingsResponse
    timings: list[TimingsResponse]
    recipes: Recipes
    message: str | None = None
    error: str | None = None


def draft_timing() -> TimingsResponse:
    """Return a blank timing set for a user who has none."""
    return TimingsResponse(
        pk=None,
        name="",
        finish_time=DEFAULT_FINISH_TIME,
        steps=TimingSteps([RecipeStep(description="Finish", offset=0)]),
        recipe=None,
        is_active=False,
    )


def _recipe_for(recipe_pk: int | None, recipes: Recipes) -> TimingRecipe | None:
    """Return the recipe reference for a timing set, when it is one of the user's recipes."""
    if recipe_pk is None:
        return None
    for recipe in recipes:
        if recipe.pk == recipe_pk:
            return TimingRecipe(pk=recipe.pk, name=recipe.name)
    return None


def _draft_from_form(name: str, finish_time: str, steps: str, recipe_pk: str, recipes: Recipes) -> TimingsResponse:
    """Build a draft from submitted values so a failed create keeps the user's input."""
    try:
        parsed_steps = TimingSteps.model_validate_json(steps)
    except ValidationError:
        parsed_steps = TimingSteps([RecipeStep(description="Finish", offset=0)])
    try:
        parsed_finish_time = time.fromisoformat(finish_time)
    except ValueError:
        parsed_finish_time = DEFAULT_FINISH_TIME
    try:
        parsed_recipe_pk = int(recipe_pk) if recipe_pk else None
    except ValueError:
        parsed_recipe_pk = None
    return TimingsResponse(
        pk=None,
        name=name,
        finish_time=parsed_finish_time,
        steps=parsed_steps,
        recipe=_recipe_for(parsed_recipe_pk, recipes),
        is_active=False,
    )


def _error_message(error: Exception) -> str:
    """Turn a validation or domain error into a message for the editor."""
    if isinstance(error, ValidationError):
        return "; ".join(format_form_error(detail) for detail in error.errors())
    if isinstance(error, MealsError):
        return error.message
    return "Unexpected error saving timings"


def _timings_create(name: str, finish_time: str, steps: str, recipe_pk: str) -> TimingsCreate:
    """Parse the editor form fields into a create request."""
    return TimingsCreate.model_validate(
        {
            "name": name,
            "finish_time": finish_time,
            "steps": TimingSteps.model_validate_json(steps),
            "recipe_pk": recipe_pk or None,
        }
    )


async def _editor_for(  # noqa: PLR0913
    service: TimingsService,
    recipe_service: RecipeService,
    user_pk: int,
    *,
    timing_pk: int | None = None,
    new: bool = False,
    message: str | None = None,
) -> TimingsEditor:
    """Build the editor for the requested, active, or a blank timing set."""
    timings = (await service.list(user_pk)).root
    recipes = await recipe_service.list(user_pk)
    if new:
        return TimingsEditor(draft_timing(), timings, recipes, message=message)
    if timing_pk is not None:
        return TimingsEditor(await service.get(timing_pk, user_pk), timings, recipes, message=message)
    active = next((timing for timing in timings if timing.is_active), None)
    return TimingsEditor(active or draft_timing(), timings, recipes, message=message)


def _option(label: str, value: str, *, selected: bool, disabled: bool = False) -> ComponentType:
    """Build a select option, omitting false boolean attributes."""
    attributes: dict[str, str] = {"value": value}
    if selected:
        attributes["selected"] = ""
    if disabled:
        attributes["disabled"] = ""
    return html.option(label, **attributes)


def set_selector(editor: TimingsEditor) -> ComponentType:
    """Selector for switching between the user's timing sets."""
    is_draft = editor.timing.pk is None
    options: list[ComponentType] = [_option("New timing", "", selected=is_draft, disabled=True)]
    options.extend(
        _option(
            f"{timing.name} (active)" if timing.is_active else timing.name,
            str(timing.pk),
            selected=timing.pk == editor.timing.pk,
        )
        for timing in editor.timings
    )
    return html.div(
        html.label("Timing set", class_=FIELD_LABEL_CLASS),
        html.div(
            html.select(
                *options,
                name="timing",
                hx_get="/timings",
                hx_target="#timing-container",
                hx_swap="innerHTML",
                hx_trigger="change",
                class_=f"flex-1 {FIELD_INPUT_CLASS}",
            ),
            html.button(
                "New timing",
                type="button",
                hx_get="/timings?new=1",
                hx_target="#timing-container",
                hx_swap="innerHTML",
                class_=SECONDARY_BUTTON_CLASS,
            ),
            class_="flex gap-3",
        ),
        class_="mb-6",
    )


def name_input(name: str) -> ComponentType:
    """Input for the timing set name."""
    return html.div(
        html.label("Timing set name", class_=FIELD_LABEL_CLASS),
        html.input_(
            type="text",
            x_model="name",
            value=name,
            placeholder="Sunday dinner",
            class_=FIELD_INPUT_CLASS,
        ),
        class_="mb-6",
    )


def recipe_select(editor: TimingsEditor) -> ComponentType:
    """Selector for the optional recipe a timing set belongs to."""
    options: list[ComponentType] = [_option("No recipe", "", selected=False)]
    options.extend(_option(recipe.name, str(recipe.pk), selected=False) for recipe in editor.recipes)
    return html.div(
        html.label("Recipe", class_=FIELD_LABEL_CLASS),
        html.select(*options, **{"x-model": "recipePk"}, class_=FIELD_INPUT_CLASS),
        class_="mb-6",
    )


def finish_time_div(finish_time: time) -> ComponentType:
    """Input for the timings finish time."""
    return html.div(
        html.label("Target Finish Time", class_=FIELD_LABEL_CLASS),
        html.input_(
            **{"type": "time", "x-model": "finishTime", "value": finish_time.strftime("%H:%M")},
            class_=FIELD_INPUT_CLASS,
        ),
        class_="mb-6",
    )


def description_input() -> ComponentType:
    """Step description input."""
    return html.input_(
        type="text",
        x_model="step.description",
        placeholder="Step Description",
        class_="w-full p-3 border border-gray-300 rounded-lg focus:ring-2 "
        "focus:ring-green-500 focus:outline-none sm:mb-0",
    )


def offset_input() -> ComponentType:
    """Step offset input."""
    return html.input_(
        **{"x-model.number": "step.offset"},
        type="number",
        class_="w-24 p-3 border border-gray-300 rounded-lg focus:ring-2 "
        "focus:ring-green-500 focus:outline-none text-right",
    )


def computed_time() -> ComponentType:
    """The time compute using the finish time and offset."""
    return html.div(
        html.template(html.span(x_text="calculateTimeString(step.offset)"), x_if="finishTime"),
        class_="text-lg text-gray-700 font-medium sm:w-28 text-center sm:mt-0",
    )


def step_insert() -> ComponentType:
    """Button to insert a step below this one."""
    return html.button(
        "+",
        **{
            "type": "button",
            "@click": "insertStepAfter(index)",
            "aria-label": "Add step below",
            "title": "Add step below",
            "class": "inline-flex items-center justify-center p-2 text-green-700 "
            "hover:text-green-900 font-bold text-lg",
        },
    )


def step_delete() -> ComponentType:
    """Button to delete a step."""
    return html.button(
        "x",
        **{
            "type": "button",
            "@click": "removeStep(index)",
            "x-show": "steps.length > 1",
            "class": "inline-flex items-center justify-center p-2 text-red-500 hover:text-red-700 font-bold text-lg",
        },
    )


def steps_div() -> ComponentType:
    """Timings step div."""
    return html.div(
        html.template(
            html.div(
                description_input(),
                offset_input(),
                computed_time(),
                step_insert(),
                step_delete(),
                class_="flex flex-row items-center space-x-3 bg-gray-50 p-3 rounded-lg border border-gray-200",
            ),
            **{"x-for": "(step, index) in steps", ":key": "index"},
        ),
        class_="space-y-3",
    )


def timing_status(editor: TimingsEditor) -> ComponentType:
    """Active badge, activate button, and delete button for the current set."""
    timing = editor.timing
    children: list[ComponentType] = []
    if timing.pk is None:
        children.append(
            html.span(
                "Draft",
                class_=(
                    "inline-flex items-center px-4 py-2 bg-gray-100 text-gray-600 rounded-full text-sm font-semibold"
                ),
            )
        )
    elif timing.is_active:
        children.append(
            html.span(
                "Active",
                class_=(
                    "inline-flex items-center px-4 py-2 bg-green-100 text-green-800 rounded-full text-sm font-semibold"
                ),
            )
        )
    else:
        children.append(
            html.button(
                "Set active",
                type="button",
                hx_post=f"/timings/{timing.pk}/activate",
                hx_target="#timing-container",
                hx_swap="innerHTML",
                class_=SECONDARY_BUTTON_CLASS,
            )
        )
    if timing.pk is not None:
        children.append(
            html.button(
                "Delete",
                type="button",
                hx_delete=f"/timings/{timing.pk}",
                hx_confirm="Delete this timing set?",
                hx_target="#timing-container",
                hx_swap="innerHTML",
                class_=(
                    "inline-flex items-center justify-center px-4 py-2 bg-red-100 text-red-700 "
                    "rounded-lg font-medium hover:bg-red-200 transition"
                ),
            )
        )
    return html.div(*children, class_="mb-6 flex flex-wrap items-center justify-between gap-4")


def save_timing(editor: TimingsEditor) -> ComponentType:
    """Save timing button."""
    if editor.timing.pk is None:
        method_attributes = {"hx_post": "/timings", "hx_target": "#timing-container"}
    else:
        method_attributes = {"hx_put": f"/timings/{editor.timing.pk}", "hx_target": "#form-result"}
    return html.div(
        html.button(
            "Save Timing",
            type="button",
            hx_vals=(
                "js:{name: Alpine.store('timing').name, "
                "finish_time: Alpine.store('timing').finishTime, "
                "steps: JSON.stringify(Alpine.store('timing').steps), "
                "recipe_pk: Alpine.store('timing').recipePk}"
            ),
            hx_swap="innerHTML",
            class_=(
                "inline-flex items-center justify-center px-8 py-4 text-lg font-semibold "
                "bg-green-600 text-white rounded-xl shadow-md hover:bg-green-700 transition"
            ),
            **method_attributes,
        ),
        class_="mt-8 flex justify-end",
    )


def add_step() -> ComponentType:
    """Add timing step button for prepending a step to the list."""
    return html.div(
        html.button(
            "+ Add Step",
            **{
                "type": "button",
                "@click": "addAboveStep()",
                "class": SECONDARY_BUTTON_CLASS,
            },
        ),
        class_="mt-4",
    )


def _banner(text: str, *, success: bool) -> ComponentType:
    """A message or error banner for the editor."""
    classes = (
        "p-4 bg-green-50 border border-green-200 text-green-800 rounded-lg mb-4"
        if success
        else "p-4 bg-red-50 border border-red-200 text-red-800 rounded-lg mb-4"
    )
    return html.div(text, class_=classes)


def timings_div(editor: TimingsEditor) -> ComponentType:
    """Timing editor component."""
    timing = editor.timing
    timing_json = json.dumps(
        {
            "pk": timing.pk,
            "name": timing.name,
            "finish_time": timing.finish_time.strftime("%H:%M"),
            "steps": [step.model_dump() for step in timing.steps.root],
            "recipe_pk": timing.recipe.pk if timing.recipe is not None else None,
        }
    )
    banners: list[ComponentType] = []
    if editor.message is not None:
        banners.append(_banner(editor.message, success=True))
    if editor.error is not None:
        banners.append(_banner(editor.error, success=False))
    return html.div(
        set_selector(editor),
        *banners,
        timing_status(editor),
        name_input(timing.name),
        recipe_select(editor),
        finish_time_div(timing.finish_time),
        add_step(),
        steps_div(),
        save_timing(editor),
        html.div(id="form-result", class_="mt-6"),
        x_data=f"timingApp({timing_json})",
        x_init="init()",
    )


def update_timings_div(_: t.Any) -> ComponentType:
    """Component returned when an attempt to update the timings succeeds."""
    return _banner("Timing saved successfully", success=True)


def failed_to_update_timings_div(error: Exception) -> ComponentType:
    """Component returned when an attempt to update the timings fails."""
    return _banner(f"Error saving timings: {_error_message(error)}", success=False)


@PageRegistry.register(TIMINGS_PAGE)
def timings_page(editor: TimingsEditor) -> Component:
    """The HTML of the timings page of the app."""
    return page(
        html.main(
            html.h1("Timing Plan", class_="text-2xl font-bold text-green-700 mb-6"),
            html.div(timings_div(editor), id="timing-container"),
            class_="max-w-3xl mx-auto p-6 mt-8 bg-white shadow-md rounded-2xl",
        )
    )


@router.get(TIMINGS_PAGE.path)
@htmy_renderer.page(timings_page)
async def timings(service: TimingsServiceDep, recipe_service: RecipeServiceDep, user: CurrentUser) -> TimingsEditor:
    """The timings page of the application."""
    return await _editor_for(service, recipe_service, user.pk)


@router.get("/timings")
@htmy_renderer.page(timings_div)
async def get_timings(
    service: TimingsServiceDep,
    recipe_service: RecipeServiceDep,
    user: CurrentUser,
    timing: int | None = None,
    new: int | None = None,
) -> TimingsEditor:
    """Get the timing editor for the requested or active set."""
    return await _editor_for(service, recipe_service, user.pk, timing_pk=timing, new=new is not None)


@router.post("/timings")
@htmy_renderer.page(timings_div)
async def create_timings(  # noqa: PLR0913, PLR0917
    service: TimingsServiceDep,
    recipe_service: RecipeServiceDep,
    user: CurrentUser,
    name: t.Annotated[str, Form()] = "",
    finish_time: t.Annotated[str, Form()] = "",
    steps: t.Annotated[str, Form()] = "",
    recipe_pk: t.Annotated[str, Form()] = "",
) -> TimingsEditor:
    """Create a timing set from the editor and render it."""
    recipes = await recipe_service.list(user.pk)
    try:
        created = await service.create(_timings_create(name, finish_time, steps, recipe_pk), user.pk)
    except (ValidationError, TimingAlreadyExistsError, RecipeDoesNotExistError) as error:
        draft = _draft_from_form(name, finish_time, steps, recipe_pk, recipes)
        timings = (await service.list(user.pk)).root
        return TimingsEditor(draft, timings, recipes, error=_error_message(error))
    timings = (await service.list(user.pk)).root
    return TimingsEditor(created, timings, recipes, message="Timing saved successfully")


@router.put("/timings/{pk}")
@htmy_renderer.page(update_timings_div, error_component_selector=failed_to_update_timings_div)
async def update_timings(  # noqa: PLR0913, PLR0917
    pk: int,
    service: TimingsServiceDep,
    user: CurrentUser,
    name: t.Annotated[str, Form()] = "",
    finish_time: t.Annotated[str, Form()] = "",
    steps: t.Annotated[str, Form()] = "",
    recipe_pk: t.Annotated[str, Form()] = "",
) -> None:
    """Update one timing set."""
    await service.update(pk, _timings_create(name, finish_time, steps, recipe_pk), user.pk)


@router.patch("/timings")
@htmy_renderer.page(update_timings_div, error_component_selector=failed_to_update_timings_div)
async def patch_timings(
    service: TimingsServiceDep,
    user: CurrentUser,
    finish_time: t.Annotated[str, Form()] = "",
    steps: t.Annotated[str, Form()] = "",
) -> None:
    """Update the active timing set's finish time and steps."""
    data = TimingsUpdate.model_validate({"finish_time": finish_time, "steps": TimingSteps.model_validate_json(steps)})
    await service.upsert_active(data, user.pk)


@router.post("/timings/{pk}/activate")
@htmy_renderer.page(timings_div)
async def activate_timing(
    pk: int, service: TimingsServiceDep, recipe_service: RecipeServiceDep, user: CurrentUser
) -> TimingsEditor:
    """Make one timing set active and render it."""
    await service.activate(pk, user.pk)
    return await _editor_for(service, recipe_service, user.pk, timing_pk=pk, message="Timing set activated")


@router.delete("/timings/{pk}")
@htmy_renderer.page(timings_div)
async def delete_timing(
    pk: int, service: TimingsServiceDep, recipe_service: RecipeServiceDep, user: CurrentUser
) -> TimingsEditor:
    """Delete one timing set and render the next editor."""
    await service.delete(pk, user.pk)
    return await _editor_for(service, recipe_service, user.pk, message="Timing set deleted")
