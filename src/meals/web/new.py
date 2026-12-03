"""The websites new recipe page."""

import logging
import typing as t

from fastapi import Form
from htmy import Component, ComponentType, html
from pydantic import ValidationError

from meals.auth import CurrentUser  # noqa: TC001
from meals.exceptions import RecipeAlreadyExistsError
from meals.schemas import CreateRecipeRequest, Labels, RecipeResponse
from meals.services import RecipeServiceDep  # noqa: TC001
from meals.web.core import (
    NEW_RECIPE_PAGE,
    PageRegistry,
    clean_ingredients,
    clean_labels,
    format_form_error,
    htmy_renderer,
    label_editor,
    page,
    recipe_section,
    router,
)

logger = logging.getLogger(__name__)


class NewRecipePage(t.NamedTuple):
    """The data rendered by the new recipe page."""

    labels: Labels


class NewMealForm(t.NamedTuple):
    """The data rendered by the add-meal form."""

    notice: str | None = None
    is_error: bool = False


def new_recipe_error(error: Exception) -> ComponentType:
    """Component returned when an error occurs adding a new recipe."""
    messages: list[ComponentType]
    if isinstance(error, RecipeAlreadyExistsError):
        messages = [error.message]
    elif isinstance(error, ValidationError):
        messages = [html.p(format_form_error(e)) for e in error.errors()]
        messages = ["❌ Error(s) adding recipe", html.br(), *messages]
    else:
        logger.error("Unexpected error adding a recipe", exc_info=error)
        messages = ["Unexpected error adding a recipe"]
    return html.div(
        *messages,
        class_="p-4 bg-red-50 border border-red-200 text-red-800 rounded-lg",
    )


def recipe_name() -> ComponentType:
    """Input for setting the recipe name."""
    return html.div(
        html.label("Recipe Name", class_="block font-semibold mb-1", **{"for": "name"}),
        html.input_(
            id="name",
            name="name",
            type="text",
            required="",
            class_="w-full p-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-green-500 focus:outline-none",
        ),
    )


def ingredient_details() -> ComponentType:
    """Details of the ingredient."""
    return html.div(
        html.input_(
            **{
                "type": "text",
                "name": "ingredients",
                "x-model": "ingredients[index]",
                "placeholder": "Flour 2 cups",
            },
            class_="flex-1 p-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-green-500 focus:outline-none",
        ),
        html.button(
            "×",  # noqa: RUF001
            **{
                "type": "button",
                "@click": "ingredients.splice(index, 1)",
                "x-show": "ingredients.length > 1",
            },
            class_="text-red-500 hover:text-red-700 font-bold text-xl",
        ),
        class_="flex items-center mb-2 space-x-2",
    )


def add_ingredient() -> ComponentType:
    """Button to add another ingredient."""
    return html.button(
        "+ Add Ingredient",
        **{"type": "button", "@click": "ingredients.push('')"},
        class_="mt-2 px-3 py-1 bg-green-100 text-green-700 rounded-lg hover:bg-green-200 transition",
    )


def instructions_input() -> ComponentType:
    """Input for specifying the recipe's instructions."""
    return html.div(
        html.label("Instructions", class_="block font-semibold mb-1", **{"for": "instructions"}),
        html.textarea(
            id="instructions",
            name="instructions",
            rows="6",
            placeholder="Describe the preparation steps here...",
            class_="w-full p-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-green-500 focus:outline-none",
        ),
    )


def save_recipe() -> ComponentType:
    """Button for saving the recipe."""
    return html.div(
        html.button(
            "Save Recipe",
            type="submit",
            class_="px-6 py-3 bg-green-600 text-white rounded-lg font-medium hover:bg-green-700 transition",
        ),
        class_="text-right",
    )


def new_meal_form(form_data: NewMealForm) -> ComponentType:
    """Form for adding a meal that has no recipe."""
    notice_class = (
        "rounded-lg bg-red-50 px-3 py-2 text-red-800"
        if form_data.is_error
        else "rounded-lg bg-green-50 px-3 py-2 text-green-800"
    )
    return html.form(
        html.p(form_data.notice, role="status", class_=notice_class) if form_data.notice else "",
        html.label("Meal Name", **{"for": "meal"}, class_="block font-semibold mb-1"),
        html.div(
            html.input_(
                id="meal",
                name="meal",
                placeholder="Take Away",
                required="",
                class_="flex-grow p-3 border border-gray-300 rounded-lg focus:ring-2 "
                "focus:ring-green-500 focus:outline-none",
            ),
            html.button(
                "Add meal",
                type="submit",
                class_="px-4 py-1 bg-green-600 text-white rounded-lg font-medium hover:bg-green-700 transition",
            ),
            class_="flex items-center space-x-2",
        ),
        html.p(
            "Plan the meal without a recipe. Adding ingredients and instructions to it later turns it into a recipe.",
            class_="mt-2 text-sm text-gray-600",
        ),
        hx_post="/new_meal",
        hx_target="this",
        hx_swap="outerHTML",
        class_="rounded-xl border border-gray-200 p-4",
    )


def new_recipe_form(labels: Labels) -> ComponentType:
    """Form for submitting a new recipe."""
    return html.form(
        recipe_name(),
        html.div(
            html.label("Ingredients", class_="block font-semibold mb-1"),
            html.template(
                ingredient_details(),
                **{"x-for": "(ingredient, index) in ingredients", ":key": "index"},
            ),
            add_ingredient(),
            **{"x-data": "{ ingredients: [''] }"},
        ),
        label_editor([], labels),
        instructions_input(),
        save_recipe(),
        hx_post="/new_recipe",
        hx_target="#form-result",
        hx_swap="innerHTML",
        class_="space-y-6",
    )


@PageRegistry.register(NEW_RECIPE_PAGE)
def new_recipe_page(page_data: NewRecipePage) -> Component:
    """The HTML of the page for creating new recipes."""
    return page(
        html.main(
            html.h1("Create a New Recipe", class_="text-2xl font-bold text-green-700 mb-6"),
            new_recipe_form(page_data.labels),
            html.div(id="form-result", class_="mt-6"),
            html.section(
                html.h2(
                    "Add a meal without a recipe",
                    class_="text-xl font-semibold text-green-700 mb-3",
                ),
                new_meal_form(NewMealForm()),
                class_="mt-8",
            ),
            class_="max-w-3xl mx-auto p-6 mt-8 bg-white shadow-md rounded-2xl",
        )
    )


@router.get(NEW_RECIPE_PAGE.path)
@htmy_renderer.page(new_recipe_page)
async def new(service: RecipeServiceDep, _: CurrentUser) -> NewRecipePage:
    """The new page of the application."""
    return NewRecipePage(labels=await service.labels())


@router.post("/new_meal", response_model=None)
@htmy_renderer.page(new_meal_form)
async def new_meal(
    service: RecipeServiceDep,
    user: CurrentUser,
    meal: t.Annotated[str, Form()] = "",
) -> NewMealForm:
    """Add a meal that has no recipe."""
    name = meal.strip()
    if not name:
        return NewMealForm(notice="Enter a name for the meal.", is_error=True)

    try:
        await service.create_meal(name, user.pk)
    except RecipeAlreadyExistsError:
        return NewMealForm(notice=f"'{name}' is already on the list.", is_error=True)

    return NewMealForm(notice=f"Added '{name}'.")


@router.post("/new_recipe", response_model=None)
@htmy_renderer.page(recipe_section, error_component_selector=new_recipe_error)
async def new_recipe(  # noqa: PLR0913, PLR0917
    service: RecipeServiceDep,
    user: CurrentUser,
    ingredients: t.Annotated[list[str], Form(default_factory=list)],
    labels: t.Annotated[list[str], Form(default_factory=list)],
    name: t.Annotated[str, Form()] = "",
    instructions: t.Annotated[str, Form()] = "",
) -> RecipeResponse:
    """Create a new recipe using a form."""
    recipe_data = CreateRecipeRequest.model_validate(
        {
            "name": name,
            "ingredients": clean_ingredients(ingredients),
            "instructions": instructions,
            "labels": clean_labels(labels),
        }
    )

    return await service.create(recipe_data, user.pk)
