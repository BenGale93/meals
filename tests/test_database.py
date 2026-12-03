import datetime as dt
from contextlib import contextmanager
from typing import TYPE_CHECKING

import pytest
from sqlalchemy import event, select, text
from sqlalchemy.exc import IntegrityError, InvalidRequestError
from sqlalchemy.ext.asyncio import async_sessionmaker

from meals.database.models import (
    Category,
    RecipeIngredient,
    StoredIngredient,
    StoredPlannedDay,
    StoredRecipe,
    StoredRecipeLabel,
    StoredTimings,
    SubCategory,
    User,
)
from meals.database.repository import PlanRepository, RecipeRepository, TimingsRepository, UserRepository
from meals.database.session import Base, async_engine, create_async_db_engine, get_db, get_engine
from meals.schemas import (
    CreateUserRequest,
    Labels,
    PlannedDay,
    PlannedDayResponse,
    PlannedRecipe,
    RecipeResponse,
    RecipeStep,
    TimingRecipe,
    TimingsCreate,
    TimingSteps,
    TimingsUpdate,
)

if TYPE_CHECKING:
    from collections.abc import Iterator

    from sqlalchemy.engine import Engine
    from sqlalchemy.ext.asyncio import AsyncSession


@contextmanager
def capture_statements(engine: Engine) -> Iterator[list[str]]:
    """Record every SQL statement issued against an engine."""
    statements: list[str] = []

    def before_cursor_execute(
        _conn: object,
        _cursor: object,
        statement: str,
        _parameters: object,
        _context: object,
        _executemany: object,
    ) -> None:
        statements.append(statement)

    event.listen(engine, "before_cursor_execute", before_cursor_execute)
    try:
        yield statements
    finally:
        event.remove(engine, "before_cursor_execute", before_cursor_execute)


def select_statements(statements: list[str]) -> list[str]:
    """Return the recorded SELECT statements."""
    return [statement for statement in statements if statement.lstrip().upper().startswith("SELECT")]


def deleted_tables(statements: list[str]) -> set[str]:
    """Return the tables named by the recorded DELETE statements."""
    return {statement.split()[2].lower() for statement in statements if statement.lstrip().upper().startswith("DELETE")}


async def test_get_db_commits_when_the_request_finishes(monkeypatch, tmp_path):
    engine = create_async_db_engine(f"sqlite+aiosqlite:///{tmp_path}/get_db.db")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(engine)
    monkeypatch.setattr("meals.database.session.async_session", session_factory)

    generator = get_db()
    session = await anext(generator)
    session.add(User(user_name="Committed"))

    with pytest.raises(StopAsyncIteration):
        await anext(generator)

    async with session_factory() as check_session:
        user = (await check_session.scalars(select(User))).one()

    assert user.user_name == "Committed"

    await engine.dispose()


async def test_requests_use_independent_sessions(test_get_db):
    first = test_get_db()
    first_session = await anext(first)
    second = test_get_db()
    second_session = await anext(second)

    assert first_session is not second_session

    await second.aclose()
    await first.aclose()


async def test_get_engine_returns_the_application_engine():
    assert await get_engine() is async_engine


async def test_request_commit_is_visible_to_the_test_session(client, db_session, carrots_recipe):
    response = await client.post("/api/v1/recipes", json=carrots_recipe.model_dump())
    response.raise_for_status()

    pk = response.json()["pk"]

    assert await db_session.get(StoredRecipe, pk) is not None


async def test_request_writes_stay_inside_the_test_transaction(client, db_engine, carrots_recipe):
    response = await client.post("/api/v1/recipes", json=carrots_recipe.model_dump())
    response.raise_for_status()

    # A separate connection cannot see the uncommitted outer transaction, so the
    # request's savepoint commit will be rolled back with the test.
    async with db_engine.connect() as other_connection:
        assert (await other_connection.scalars(select(StoredRecipe))).first() is None


async def test_foreign_keys_are_enforced(db_session: AsyncSession):
    assert (await db_session.execute(text("PRAGMA foreign_keys"))).scalar() == 1

    db_session.add(RecipeIngredient(recipe_pk=999, ingredient_pk=999, quantity=1, unit="unit"))

    with pytest.raises(IntegrityError):
        await db_session.flush()


async def test_deleting_a_recipe_cascades_to_planned_days(client, db_session: AsyncSession, carrots_recipe):
    response = await client.post("/api/v1/recipes", json=carrots_recipe.model_dump())
    response.raise_for_status()
    recipe = PlannedRecipe.model_validate(response.json())

    response = await client.post("/api/v1/planned_day", json={"day": "2025-01-01", "recipe": recipe.model_dump()})
    response.raise_for_status()

    stored_recipe = await db_session.get(StoredRecipe, recipe.pk)
    assert stored_recipe is not None
    await db_session.delete(stored_recipe)
    await db_session.flush()

    planned_days = (await db_session.scalars(select(StoredPlannedDay))).all()
    assert planned_days == []


async def test_queries_eager_load_serialised_relationships(db_session: AsyncSession, carrots_recipe):
    """Every response relationship must survive the session, with no lazy load left.

    The ORM objects are detached (`expunge_all`) before Pydantic validates them, so a
    relationship that was not eager-loaded raises `DetachedInstanceError` here instead of
    becoming a `MissingGreenlet` 500 in production.
    """
    user = await UserRepository(db_session).create(CreateUserRequest(user_name="User One"))
    recipe_repo = RecipeRepository(db_session)
    plan_repo = PlanRepository(db_session)

    recipe = await recipe_repo.create(carrots_recipe, user.pk)
    recipe.labels.append(StoredRecipeLabel(sub_category=SubCategory(name="beef", category=Category(name="meat"))))
    await db_session.flush()
    day = dt.date(2025, 1, 1)
    await plan_repo.update(PlannedDay(day=day, recipe=PlannedRecipe(pk=recipe.pk, name=recipe.name)), user.pk)

    db_session.expunge_all()

    stored = await recipe_repo.get(recipe.pk, user.pk)
    assert stored is not None
    db_session.expunge_all()
    stored_response = RecipeResponse.model_validate(stored)
    assert [ingredient.name for ingredient in stored_response.ingredients] == ["Carrot"]
    assert [(label.category, label.sub_category) for label in stored_response.labels] == [("meat", "beef")]
    assert [str(label) for label in Labels.model_validate(stored.labels)] == ["meat::beef"]

    stored_by_name = await recipe_repo.get_by_name(recipe.name, user.pk)
    assert stored_by_name is not None
    db_session.expunge_all()
    stored_response = RecipeResponse.model_validate(stored_by_name)
    assert [ingredient.name for ingredient in stored_response.ingredients] == ["Carrot"]
    assert [(label.category, label.sub_category) for label in stored_response.labels] == [("meat", "beef")]

    stored_all = await recipe_repo.get_all(user.pk)
    db_session.expunge_all()
    responses = [RecipeResponse.model_validate(stored) for stored in stored_all]
    assert [response.name for response in responses] == [recipe.name]
    assert [(label.category, label.sub_category) for label in responses[0].labels] == [("meat", "beef")]

    stored_like = await recipe_repo.is_like("Carrot", user.pk)
    db_session.expunge_all()
    responses = [RecipeResponse.model_validate(stored) for stored in stored_like]
    assert [response.name for response in responses] == [recipe.name]
    assert [(label.category, label.sub_category) for label in responses[0].labels] == [("meat", "beef")]

    stored_plan = await plan_repo.update(
        PlannedDay(day=day, recipe=PlannedRecipe(pk=recipe.pk, name=recipe.name)), user.pk
    )
    db_session.expunge_all()
    assert PlannedDayResponse.model_validate(stored_plan).recipe == PlannedRecipe(pk=recipe.pk, name=recipe.name)

    stored_plans = await plan_repo.get_range(day, day, user.pk)
    db_session.expunge_all()
    responses = [PlannedDayResponse.model_validate(stored) for stored in stored_plans]
    assert [response.recipe for response in responses] == [PlannedRecipe(pk=recipe.pk, name=recipe.name)]


async def test_recipe_queries_use_selectin_eager_loads(db_engine, db_session: AsyncSession, sausage_recipe):
    """Recipe responses load each tree with selectin queries, not lazy loads."""
    user = await UserRepository(db_session).create(CreateUserRequest(user_name="User One"))
    recipe = await RecipeRepository(db_session).create(sausage_recipe, user.pk)
    recipe_pk = recipe.pk
    db_session.expunge_all()

    with capture_statements(db_engine.sync_engine) as statements:
        stored = await RecipeRepository(db_session).get(recipe_pk, user.pk)
        assert stored is not None
        response = RecipeResponse.model_validate(stored)

    # One query for the recipe, one for ingredients, one for labels/sub-categories/categories.
    assert len(select_statements(statements)) == 3
    assert [ingredient.name for ingredient in response.ingredients] == ["Sausage"]
    assert {str(label) for label in response.labels} == {"meat::pork", "time::slow"}


async def test_plan_queries_do_not_load_unused_recipe_relationships(db_engine, db_session, sausage_recipe):
    """Plans only fetch the recipe pk and name their response model reads."""
    user = await UserRepository(db_session).create(CreateUserRequest(user_name="User One"))
    recipe = await RecipeRepository(db_session).create(sausage_recipe, user.pk)
    recipe_pk = recipe.pk
    day = dt.date(2025, 1, 1)
    await PlanRepository(db_session).update(
        PlannedDay(day=day, recipe=PlannedRecipe(pk=recipe_pk, name=sausage_recipe.name)), user.pk
    )
    db_session.expunge_all()

    with capture_statements(db_engine.sync_engine) as statements:
        plans = await PlanRepository(db_session).get_range(day, day, user.pk)
        response = PlannedDayResponse.model_validate(plans[0])

    assert len(select_statements(statements)) == 1
    assert response.recipe == PlannedRecipe(pk=recipe_pk, name=sausage_recipe.name)


async def test_deleting_a_recipe_cascades_to_recipe_labels(db_session: AsyncSession, carrots_recipe):
    user = await UserRepository(db_session).create(CreateUserRequest(user_name="User One"))
    recipe = await RecipeRepository(db_session).create(carrots_recipe, user.pk)
    recipe.labels.append(StoredRecipeLabel(sub_category=SubCategory(name="beef", category=Category(name="meat"))))
    await db_session.flush()

    await db_session.delete(recipe)
    await db_session.flush()

    assert (await db_session.scalars(select(StoredRecipeLabel))).all() == []


async def test_unloaded_collections_raise_instead_of_issuing_sql(db_session: AsyncSession, sausage_recipe):
    """Collections declared `raise_on_sql` fail on access instead of running a lazy query."""
    user = await UserRepository(db_session).create(CreateUserRequest(user_name="User One"))
    recipe = await RecipeRepository(db_session).create(sausage_recipe, user.pk)
    recipe_pk = recipe.pk
    ingredient_pk = recipe.ingredients[0].ingredient_pk
    db_session.expunge_all()

    stored = (await db_session.scalars(select(StoredRecipe).where(StoredRecipe.pk == recipe_pk))).first()
    stored_ingredient = (
        await db_session.scalars(select(StoredIngredient).where(StoredIngredient.pk == ingredient_pk))
    ).first()
    assert stored is not None
    assert stored_ingredient is not None

    with pytest.raises(InvalidRequestError):
        _ = stored.ingredients
    with pytest.raises(InvalidRequestError):
        _ = stored.labels
    with pytest.raises(InvalidRequestError):
        _ = stored_ingredient.recipes


async def test_unloaded_many_to_one_raises_instead_of_issuing_sql(db_session: AsyncSession, sausage_recipe):
    """A many-to-one access raises when the target is not in the identity map."""
    user = await UserRepository(db_session).create(CreateUserRequest(user_name="User One"))
    recipe = await RecipeRepository(db_session).create(sausage_recipe, user.pk)
    recipe_ingredient_pk = recipe.ingredients[0].pk
    db_session.expunge_all()

    stored = (
        await db_session.scalars(select(RecipeIngredient).where(RecipeIngredient.pk == recipe_ingredient_pk))
    ).first()
    assert stored is not None

    with pytest.raises(InvalidRequestError):
        _ = stored.recipe
    with pytest.raises(InvalidRequestError):
        _ = stored.ingredient


async def test_deleting_an_unloaded_recipe_uses_the_database_cascade(db_engine, db_session, sausage_recipe):
    """A recipe the session has not loaded is deleted with a single DELETE.

    `passive_deletes=True` lets SQLite's `ON DELETE CASCADE` remove the recipe's
    ingredients and labels, so the ORM never selects those rows. The ingredient
    catalog is shared, so the ingredient itself survives.
    """
    user = await UserRepository(db_session).create(CreateUserRequest(user_name="User One"))
    recipe = await RecipeRepository(db_session).create(sausage_recipe, user.pk)
    recipe_pk = recipe.pk
    db_session.expunge_all()

    stored = (await db_session.scalars(select(StoredRecipe).where(StoredRecipe.pk == recipe_pk))).first()
    assert stored is not None

    with capture_statements(db_engine.sync_engine) as statements:
        await db_session.delete(stored)
        await db_session.flush()

    assert deleted_tables(statements) == {"recipes"}
    assert (await db_session.scalars(select(RecipeIngredient))).all() == []
    assert (await db_session.scalars(select(StoredRecipeLabel))).all() == []
    assert [ingredient.name for ingredient in await db_session.scalars(select(StoredIngredient))] == ["Sausage"]


async def test_deleting_an_unloaded_ingredient_uses_the_database_cascade(db_engine, db_session, sausage_recipe):
    """Deleting an ingredient the session has not loaded relies on the FK cascade."""
    user = await UserRepository(db_session).create(CreateUserRequest(user_name="User One"))
    recipe = await RecipeRepository(db_session).create(sausage_recipe, user.pk)
    ingredient_pk = recipe.ingredients[0].ingredient_pk
    db_session.expunge_all()

    stored = (await db_session.scalars(select(StoredIngredient).where(StoredIngredient.pk == ingredient_pk))).first()
    assert stored is not None

    with capture_statements(db_engine.sync_engine) as statements:
        await db_session.delete(stored)
        await db_session.flush()

    assert deleted_tables(statements) == {"ingredients"}
    assert (await db_session.scalars(select(RecipeIngredient))).all() == []
    assert [recipe.name for recipe in await db_session.scalars(select(StoredRecipe))] == [sausage_recipe.name]


async def test_deleting_a_category_cascades_to_sub_categories_and_recipe_labels(
    db_session: AsyncSession, carrots_recipe
):
    user = await UserRepository(db_session).create(CreateUserRequest(user_name="User One"))
    recipe = await RecipeRepository(db_session).create(carrots_recipe, user.pk)
    category = Category(name="meat")
    sub_category = SubCategory(name="beef", category=category)
    recipe.labels.append(StoredRecipeLabel(sub_category=sub_category))
    await db_session.flush()

    await db_session.delete(category)
    await db_session.flush()

    assert (await db_session.scalars(select(SubCategory))).all() == []
    assert (await db_session.scalars(select(StoredRecipeLabel))).all() == []


async def test_recipe_labels_require_an_existing_recipe_and_sub_category(db_session: AsyncSession):
    db_session.add(StoredRecipeLabel(recipe_pk=999, sub_category_pk=999))

    with pytest.raises(IntegrityError):
        await db_session.flush()


async def test_sub_categories_require_an_existing_category(db_session: AsyncSession):
    db_session.add(SubCategory(name="beef", category_pk=999))

    with pytest.raises(IntegrityError):
        await db_session.flush()


async def test_recipe_labels_are_unique_per_recipe_and_sub_category(db_session: AsyncSession, carrots_recipe):
    user = await UserRepository(db_session).create(CreateUserRequest(user_name="User One"))
    recipe = await RecipeRepository(db_session).create(carrots_recipe, user.pk)
    sub_category = SubCategory(name="beef", category=Category(name="meat"))
    recipe.labels.extend(
        [
            StoredRecipeLabel(sub_category=sub_category),
            StoredRecipeLabel(sub_category=sub_category),
        ]
    )

    with pytest.raises(IntegrityError):
        await db_session.flush()


async def test_category_names_are_unique(db_session: AsyncSession):
    db_session.add_all([Category(name="meat"), Category(name="meat")])

    with pytest.raises(IntegrityError):
        await db_session.flush()


async def test_sub_category_names_are_unique_within_a_category(db_session: AsyncSession):
    db_session.add(Category(name="meat", sub_categories=[SubCategory(name="stew"), SubCategory(name="stew")]))

    with pytest.raises(IntegrityError):
        await db_session.flush()


async def test_the_same_sub_category_name_can_exist_in_different_categories(db_session: AsyncSession):
    db_session.add_all(
        [
            Category(name="meat", sub_categories=[SubCategory(name="stew")]),
            Category(name="fish", sub_categories=[SubCategory(name="stew")]),
        ]
    )
    await db_session.flush()

    assert len((await db_session.scalars(select(SubCategory))).all()) == 2


async def test_recipe_labels_are_ordered_by_sub_category_pk(db_session: AsyncSession, carrots_recipe):
    user = await UserRepository(db_session).create(CreateUserRequest(user_name="User One"))
    recipe = await RecipeRepository(db_session).create(carrots_recipe, user.pk)
    time_quick = SubCategory(name="quick", category=Category(name="time"))
    meat_beef = SubCategory(name="beef", category=Category(name="meat"))
    db_session.add_all([meat_beef, time_quick])
    await db_session.flush()
    recipe.labels.extend(
        [
            StoredRecipeLabel(sub_category=time_quick),
            StoredRecipeLabel(sub_category=meat_beef),
        ]
    )
    await db_session.flush()
    expected = [
        f"{sub_category.category.name}::{sub_category.name}"
        for sub_category in sorted([time_quick, meat_beef], key=lambda sub_category: sub_category.pk)
    ]
    db_session.expunge_all()

    stored = await RecipeRepository(db_session).get(recipe.pk, user.pk)
    assert stored is not None
    db_session.expunge_all()

    assert [str(label) for label in RecipeResponse.model_validate(stored).labels] == expected


def timing_request(name: str = "Sunday dinner") -> TimingsCreate:
    """Build a timing create request for the repository tests."""
    return TimingsCreate(
        name=name,
        steps=TimingSteps([RecipeStep(description="Finish", offset=0)]),
        finish_time=dt.time(18, 0),
    )


async def test_timing_names_are_unique_per_user(db_session: AsyncSession):
    user = await UserRepository(db_session).create(CreateUserRequest(user_name="User One"))
    db_session.add_all(
        [
            StoredTimings(name="Sunday", steps="[]", finish_time=dt.time(18, 0), user_pk=user.pk),
            StoredTimings(name="Sunday", steps="[]", finish_time=dt.time(18, 0), user_pk=user.pk),
        ]
    )

    with pytest.raises(IntegrityError):
        await db_session.flush()


async def test_only_one_timing_can_be_active_per_user(db_session: AsyncSession):
    user = await UserRepository(db_session).create(CreateUserRequest(user_name="User One"))
    db_session.add_all(
        [
            StoredTimings(name="Sunday", steps="[]", finish_time=dt.time(18, 0), is_active=True, user_pk=user.pk),
            StoredTimings(name="Weekend", steps="[]", finish_time=dt.time(18, 0), is_active=True, user_pk=user.pk),
        ]
    )

    with pytest.raises(IntegrityError):
        await db_session.flush()


async def test_the_same_timing_name_can_exist_for_different_users(db_session: AsyncSession):
    user_repo = UserRepository(db_session)
    first = await user_repo.create(CreateUserRequest(user_name="User One"))
    second = await user_repo.create(CreateUserRequest(user_name="User Two"))
    db_session.add_all(
        [
            StoredTimings(name="Sunday", steps="[]", finish_time=dt.time(18, 0), user_pk=first.pk),
            StoredTimings(name="Sunday", steps="[]", finish_time=dt.time(18, 0), user_pk=second.pk),
        ]
    )

    await db_session.flush()

    assert len((await db_session.scalars(select(StoredTimings))).all()) == 2


async def test_deleting_a_recipe_clears_the_timing_link(db_session: AsyncSession, carrots_recipe):
    user = await UserRepository(db_session).create(CreateUserRequest(user_name="User One"))
    recipe = await RecipeRepository(db_session).create(carrots_recipe, user.pk)
    timing = await TimingsRepository(db_session).create(timing_request(), user.pk, recipe)

    await db_session.delete(recipe)
    await db_session.flush()
    await db_session.refresh(timing)

    assert timing.recipe_pk is None


async def test_deleting_a_user_cascades_to_timings(db_session: AsyncSession):
    user = await UserRepository(db_session).create(CreateUserRequest(user_name="User One"))
    await TimingsRepository(db_session).create(timing_request(), user.pk)

    await db_session.delete(user)
    await db_session.flush()

    assert (await db_session.scalars(select(StoredTimings))).all() == []


async def test_timing_queries_eager_load_the_recipe(db_session: AsyncSession, carrots_recipe):
    user = await UserRepository(db_session).create(CreateUserRequest(user_name="User One"))
    recipe = await RecipeRepository(db_session).create(carrots_recipe, user.pk)
    timing = await TimingsRepository(db_session).create(timing_request(), user.pk, recipe)
    timing_pk = timing.pk
    db_session.expunge_all()

    repo = TimingsRepository(db_session)
    stored = await repo.get(timing_pk, user.pk)
    assert stored is not None
    db_session.expunge_all()
    stored_recipe = TimingRecipe.model_validate(stored.recipe)
    assert (stored_recipe.pk, stored_recipe.name) == (recipe.pk, recipe.name)

    stored_active = await repo.get_active(user.pk)
    assert stored_active is not None
    db_session.expunge_all()
    assert TimingRecipe.model_validate(stored_active.recipe).pk == recipe.pk

    stored_all = await repo.list(user.pk)
    db_session.expunge_all()
    assert [item.pk for item in stored_all] == [timing_pk]
    assert TimingRecipe.model_validate(stored_all[0].recipe).pk == recipe.pk


async def test_upsert_active_promotes_an_existing_set_when_none_is_active(db_session: AsyncSession):
    user = await UserRepository(db_session).create(CreateUserRequest(user_name="User One"))
    repo = TimingsRepository(db_session)
    timing = await repo.create(timing_request(), user.pk)
    timing.is_active = False
    await db_session.flush()

    updated = await repo.upsert_active(
        TimingsUpdate(
            steps=TimingSteps([RecipeStep(description="Finish", offset=0)]),
            finish_time=dt.time(12, 0),
        ),
        user.pk,
    )

    assert updated.pk == timing.pk
    assert updated.is_active is True
    assert updated.finish_time == dt.time(12, 0)
