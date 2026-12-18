import html
import json
import re
import typing as t
from typing import TYPE_CHECKING

from starlette import status

from meals.web.timings import _error_message

from .assertions import assert_page_shell

if TYPE_CHECKING:
    from httpx import AsyncClient, Response


def timing_state(response: Response) -> dict[str, t.Any]:
    """Return the JSON state the Alpine timing component is initialised with."""
    match = re.search(r"""x-data=(?P<quote>['"])timingApp\((?P<state>\{.*?\})\)(?P=quote)""", response.text)
    assert match is not None

    return t.cast("dict[str, t.Any]", json.loads(html.unescape(match["state"])))


async def create_timing(client: AsyncClient, name: str, *, recipe_pk: int | None = None) -> int:
    """Create a timing set through the web editor and return its primary key."""
    response = await client.post(
        "/timings",
        data={
            "name": name,
            "finish_time": "18:00",
            "steps": '[{"description": "Finish", "offset": 0}]',
            "recipe_pk": "" if recipe_pk is None else str(recipe_pk),
        },
    )
    assert response.status_code == status.HTTP_200_OK
    pk = timing_state(response)["pk"]
    assert isinstance(pk, int)
    return pk


class TestTimingsAPI:
    async def test_get_index(self, client: AsyncClient):
        response = await client.get("/timings.html")

        assert_page_shell(response)
        assert "Timing Plan" in response.text
        assert 'id="timing-container"' in response.text
        assert "Loading timing data..." not in response.text
        assert "Timing set name" in response.text
        assert "Timing set" in response.text

    async def test_page_renders_the_active_timing(self, client: AsyncClient):
        pk = await create_timing(client, "Sunday dinner")

        response = await client.get("/timings.html")

        state = timing_state(response)
        assert state["pk"] == pk
        assert state["name"] == "Sunday dinner"

    async def test_editor_layout_classes(self, client: AsyncClient):
        response = await client.get("/timings.html")

        # The editor is rendered with the page, so Tailwind sees these classes on
        # first load instead of only after an HTMX swap.
        assert "px-8 py-4" in response.text
        assert "gap-4" in response.text
        assert "font-bold uppercase tracking-wide" in response.text

    async def test_get_placeholder_timings(self, client: AsyncClient):
        response = await client.get("/timings")

        assert response.status_code == status.HTTP_200_OK
        state = timing_state(response)
        assert state["pk"] is None
        assert state["name"] == ""
        assert state["finish_time"] == "18:00"
        assert state["steps"] == [{"description": "Finish", "offset": 0}]
        assert state["recipe_pk"] is None
        assert 'x-init="init()"' in response.text
        assert 'value="18:00"' in response.text
        assert 'placeholder="Sunday dinner"' in response.text
        assert "Draft" in response.text
        assert re.search(r'<option value="" selected="" disabled="">\s*New timing', response.text) is not None

    async def test_save_uses_form_encoding(self, client: AsyncClient):
        response = await client.get("/timings")

        # The POST route reads Form() fields, so the button must not ask HTMX for
        # the (unloaded) json-enc extension.
        assert 'hx-post="/timings"' in response.text
        assert "json-enc" not in response.text
        assert 'hx-vals="js:' in response.text
        assert "Alpine.store('timing')" in response.text

    async def test_get_existing_timings(self, client: AsyncClient):
        new_timings = {"finish_time": "12:00:00", "steps": '[{"description": "End", "offset": 0}]'}
        response = await client.patch("/timings", data=new_timings)

        response = await client.get("/timings")
        assert response.status_code == status.HTTP_200_OK
        assert 'value="12:00"' in response.text

        state = timing_state(response)
        assert state["pk"] is not None
        assert state["finish_time"] == "12:00"
        assert state["steps"] == [{"description": "End", "offset": 0}]

    async def test_update_timings(self, client: AsyncClient):
        new_timings = {"finish_time": "12:00:00", "steps": '[{"description": "End", "offset": 0}]'}
        response = await client.patch("/timings", data=new_timings)

        assert response.status_code == status.HTTP_200_OK
        assert "Timing saved successfully" in response.text

        check = await client.get("/api/v1/timings")
        pk = check.json().get("pk")

        assert pk is not None

    async def test_update_timings_failure(self, client: AsyncClient):
        new_timings = {"finish_time": "12:00:00", "steps": '[{"description": "End", "offset": 10}]'}
        response = await client.patch("/timings", data=new_timings)

        assert response.status_code == status.HTTP_200_OK
        assert "Error saving timings" in response.text

    async def test_alpine_component_initial_state(self, client: AsyncClient):
        steps = [
            {"description": 'Bob\'s "special" <start>', "offset": -60},
            {"description": "Finish", "offset": 0},
        ]
        await client.patch("/timings", data={"finish_time": "18:30:00", "steps": json.dumps(steps)})

        response = await client.get("/timings")

        assert response.status_code == status.HTTP_200_OK
        assert 'x-init="init()"' in response.text

        state = timing_state(response)

        assert state["steps"] == steps
        assert state["finish_time"] == "18:30"
        assert state["pk"] is not None

    async def test_alpine_component_step_controls(self, client: AsyncClient):
        page_response = await client.get("/timings.html")
        fragment_response = await client.get("/timings")
        script = page_response.text
        text = fragment_response.text

        # The component stores itself so the Save button reads live values, and exposes
        # the add/remove operations bound to the buttons.
        assert 'Alpine.store("timing", this)' in script
        assert "pk: initial.pk" in script
        assert "name: initial.name" in script
        assert "recipePk: initial.recipe_pk ?? ''" in script
        assert "steps: initial.steps?.length ? initial.steps : [{ description: 'Finish', offset: 0 }]" in script
        assert "addAboveStep() { this.steps.unshift({ description: '', offset: 0 }) }" in script
        assert "insertStepAfter(i) { this.steps.splice(i + 1, 0, { description: '', offset: 0 }) }" in script
        assert "removeStep(i) { this.steps.splice(i, 1) }" in script

        assert 'x-for="(step, index) in steps"' in text
        assert '@click="addAboveStep()"' in text
        assert '@click="insertStepAfter(index)"' in text
        assert '@click="removeStep(index)"' in text
        assert 'x-show="steps.length &gt; 1"' in text

    async def test_alpine_component_time_calculation(self, client: AsyncClient):
        page_response = await client.get("/timings.html")
        fragment_response = await client.get("/timings")
        script = page_response.text
        text = fragment_response.text

        # The finish time drives every step's displayed time, with offsets in minutes.
        assert 'x-model="finishTime"' in text
        assert "recalculate()" not in script
        assert 'x-text="calculateTimeString(step.offset)"' in text
        assert "if (!this.finishTime) return '--:--';" in script
        assert "const [hour, minute] = this.finishTime.split(':').map(Number);" in script
        assert "const total = hour * 60 + minute + Number(offset);" in script
        assert "const normalized = ((total % 1440) + 1440) % 1440;" in script
        assert (
            """return `${String(Math.floor(normalized / 60)).padStart(2, '0')}:"""
            """${String(normalized % 60).padStart(2, '0')}`;"""
        ) in script

    async def test_script_is_in_the_page_shell(self, client: AsyncClient):
        page_response = await client.get("/timings.html")
        fragment_response = await client.get("/timings")

        assert 'Alpine.store("timing", this)' in page_response.text
        assert 'Alpine.store("timing", this)' not in fragment_response.text

    async def test_create_timing(self, client: AsyncClient):
        response = await client.post(
            "/timings",
            data={
                "name": "Sunday dinner",
                "finish_time": "18:00",
                "steps": '[{"description": "Finish", "offset": 0}]',
                "recipe_pk": "",
            },
        )

        assert response.status_code == status.HTTP_200_OK
        assert "Timing saved successfully" in response.text
        state = timing_state(response)
        assert state["pk"] is not None
        assert state["name"] == "Sunday dinner"
        assert state["recipe_pk"] is None

        listing = await client.get("/api/v1/timings/all")
        assert listing.status_code == status.HTTP_200_OK
        assert [timing["name"] for timing in listing.json()] == ["Sunday dinner"]
        assert listing.json()[0]["is_active"] is True

    async def test_create_timing_with_recipe(self, client: AsyncClient, carrots_recipe):
        recipe_response = await client.post("/api/v1/recipes", json=carrots_recipe.model_dump())
        recipe_pk = recipe_response.json()["pk"]

        response = await client.post(
            "/timings",
            data={
                "name": "Sunday dinner",
                "finish_time": "18:00",
                "steps": '[{"description": "Finish", "offset": 0}]',
                "recipe_pk": str(recipe_pk),
            },
        )

        assert response.status_code == status.HTTP_200_OK
        state = timing_state(response)
        assert state["recipe_pk"] == recipe_pk
        assert re.search(rf'<option value="{recipe_pk}">\s*Carrot Surprise', response.text) is not None
        assert re.search(r'<option value="">\s*No recipe', response.text) is not None

    async def test_create_timing_duplicate_name_keeps_the_input(self, client: AsyncClient, carrots_recipe):
        recipe_response = await client.post("/api/v1/recipes", json=carrots_recipe.model_dump())
        recipe_pk = recipe_response.json()["pk"]
        await create_timing(client, "Sunday dinner", recipe_pk=recipe_pk)

        response = await client.post(
            "/timings",
            data={
                "name": "Sunday dinner",
                "finish_time": "19:00",
                "steps": '[{"description": "Finish", "offset": 0}]',
                "recipe_pk": str(recipe_pk),
            },
        )

        assert response.status_code == status.HTTP_200_OK
        assert "A timing set with that name already exists." in response.text
        state = timing_state(response)
        assert state["pk"] is None
        assert state["name"] == "Sunday dinner"
        assert state["finish_time"] == "19:00"
        assert state["recipe_pk"] == recipe_pk

    async def test_create_timing_validation_error_keeps_the_input(self, client: AsyncClient):
        response = await client.post(
            "/timings",
            data={
                "name": "Sunday dinner",
                "finish_time": "not-a-time",
                "steps": '[{"description": "Start", "offset": 10}]',
                "recipe_pk": "not-a-number",
            },
        )

        assert response.status_code == status.HTTP_200_OK
        assert "Error saving timings" not in response.text
        assert "Issue with" in response.text or "offset" in response.text
        state = timing_state(response)
        assert state["pk"] is None
        assert state["name"] == "Sunday dinner"
        assert state["finish_time"] == "18:00"
        assert state["steps"] == [{"description": "Finish", "offset": 0}]
        assert state["recipe_pk"] is None

    async def test_create_timing_missing_recipe(self, client: AsyncClient, carrots_recipe):
        await client.post("/api/v1/recipes", json=carrots_recipe.model_dump())
        response = await client.post(
            "/timings",
            data={
                "name": "Sunday dinner",
                "finish_time": "18:00",
                "steps": '[{"description": "Finish", "offset": 0}]',
                "recipe_pk": "999",
            },
        )

        assert response.status_code == status.HTTP_200_OK
        assert "Recipe does not exist. Use the create endpoint." in response.text
        state = timing_state(response)
        assert state["pk"] is None
        assert state["name"] == "Sunday dinner"
        assert state["recipe_pk"] is None

    async def test_switch_between_timings(self, client: AsyncClient):
        first_pk = await create_timing(client, "Weeknight")
        second_pk = await create_timing(client, "Weekend")

        response = await client.get(f"/timings?timing={first_pk}")

        assert response.status_code == status.HTTP_200_OK
        state = timing_state(response)
        assert state["pk"] == first_pk
        assert state["name"] == "Weeknight"
        assert re.search(rf'<option value="{first_pk}" selected="">\s*Weeknight', response.text) is not None
        assert re.search(rf'<option value="{second_pk}">\s*Weekend \(active\)', response.text) is not None
        assert f'hx-post="/timings/{first_pk}/activate"' in response.text
        assert f'hx-put="/timings/{first_pk}"' in response.text
        assert f'hx-delete="/timings/{first_pk}"' in response.text

    async def test_new_timing_draft(self, client: AsyncClient):
        await create_timing(client, "Weeknight")

        response = await client.get("/timings?new=1")

        assert response.status_code == status.HTTP_200_OK
        state = timing_state(response)
        assert state["pk"] is None
        assert state["name"] == ""
        assert "Draft" in response.text
        assert re.search(r'<option value="" selected="" disabled="">\s*New timing', response.text) is not None
        assert 'hx-post="/timings"' in response.text

    async def test_update_timing(self, client: AsyncClient, carrots_recipe):
        recipe_response = await client.post("/api/v1/recipes", json=carrots_recipe.model_dump())
        recipe_pk = recipe_response.json()["pk"]
        timing_pk = await create_timing(client, "Weeknight")

        response = await client.put(
            f"/timings/{timing_pk}",
            data={
                "name": "Weekend",
                "finish_time": "12:30",
                "steps": '[{"description": "Start", "offset": -90}, {"description": "Finish", "offset": 0}]',
                "recipe_pk": str(recipe_pk),
            },
        )

        assert response.status_code == status.HTTP_200_OK
        assert "Timing saved successfully" in response.text

        check = await client.get(f"/timings?timing={timing_pk}")
        state = timing_state(check)
        assert state["name"] == "Weekend"
        assert state["finish_time"] == "12:30"
        assert state["steps"] == [
            {"description": "Start", "offset": -90},
            {"description": "Finish", "offset": 0},
        ]
        assert state["recipe_pk"] == recipe_pk

    async def test_update_timing_name_conflict(self, client: AsyncClient):
        first_pk = await create_timing(client, "Weeknight")
        await create_timing(client, "Weekend")

        response = await client.put(
            f"/timings/{first_pk}",
            data={
                "name": "Weekend",
                "finish_time": "18:00",
                "steps": '[{"description": "Finish", "offset": 0}]',
                "recipe_pk": "",
            },
        )

        assert response.status_code == status.HTTP_200_OK
        assert "Error saving timings: A timing set with that name already exists." in response.text

    async def test_update_missing_timing(self, client: AsyncClient):
        response = await client.put(
            "/timings/999",
            data={
                "name": "Weekend",
                "finish_time": "18:00",
                "steps": '[{"description": "Finish", "offset": 0}]',
                "recipe_pk": "",
            },
        )

        assert response.status_code == status.HTTP_200_OK
        assert "Error saving timings: Timing set does not exist." in response.text

    async def test_activate_timing(self, client: AsyncClient):
        first_pk = await create_timing(client, "Weeknight")
        second_pk = await create_timing(client, "Weekend")

        response = await client.post(f"/timings/{first_pk}/activate")

        assert response.status_code == status.HTTP_200_OK
        assert "Timing set activated" in response.text
        assert "Active" in response.text
        state = timing_state(response)
        assert state["pk"] == first_pk

        active = await client.get("/api/v1/timings")
        assert active.json()["pk"] == first_pk
        assert active.json()["pk"] != second_pk

    async def test_delete_timing_promotes_another(self, client: AsyncClient):
        first_pk = await create_timing(client, "Weeknight")
        second_pk = await create_timing(client, "Weekend")

        response = await client.delete(f"/timings/{second_pk}")

        assert response.status_code == status.HTTP_200_OK
        assert "Timing set deleted" in response.text
        state = timing_state(response)
        assert state["pk"] == first_pk
        assert "Active" in response.text

        response = await client.delete(f"/timings/{first_pk}")

        assert response.status_code == status.HTTP_200_OK
        state = timing_state(response)
        assert state["pk"] is None
        assert state["name"] == ""

    async def test_error_message_for_unexpected_error(self):
        assert _error_message(ValueError("boom")) == "Unexpected error saving timings"
