import datetime as dt
from typing import TYPE_CHECKING

from fastapi import status

if TYPE_CHECKING:
    from httpx import AsyncClient


class TestTimingsAPI:
    async def test_create_only_one(self, client: AsyncClient, dummy_timings):
        response = await client.post("/api/v1/timings", json=dummy_timings.model_dump())
        pk = response.json().get("pk")

        assert pk is not None

        response = await client.post("/api/v1/timings", json=dummy_timings.model_dump())
        assert response.status_code == status.HTTP_409_CONFLICT

    async def test_create_then_get(self, client: AsyncClient, dummy_timings):
        timings_json = dummy_timings.model_dump()
        response = await client.post("/api/v1/timings", json=timings_json)
        pk = response.json().get("pk")

        assert pk is not None

        response = await client.get("/api/v1/timings")
        response_json = response.json()
        assert response_json["pk"] == pk
        assert response_json["name"] == "Default"
        assert response_json["steps"] == timings_json["steps"]
        assert response_json["finish_time"] == timings_json["finish_time"]
        assert response_json["is_active"] is True
        assert response_json["recipe"] is None

    async def test_create_with_recipe(self, client: AsyncClient, dummy_timings, carrots_recipe):
        recipe_response = await client.post("/api/v1/recipes", json=carrots_recipe.model_dump())
        recipe_pk = recipe_response.json()["pk"]
        timings_json = dummy_timings.model_dump() | {"recipe_pk": recipe_pk}

        response = await client.post("/api/v1/timings", json=timings_json)

        assert response.status_code == status.HTTP_201_CREATED
        assert response.json()["recipe"] == {"pk": recipe_pk, "name": "Carrot Surprise"}

    async def test_create_with_missing_recipe(self, client: AsyncClient, dummy_timings):
        timings_json = dummy_timings.model_dump() | {"recipe_pk": 999}

        response = await client.post("/api/v1/timings", json=timings_json)

        assert response.status_code == status.HTTP_404_NOT_FOUND

    async def test_get_not_found(self, client: AsyncClient):
        response = await client.get("/api/v1/timings")

        assert response.status_code == status.HTTP_404_NOT_FOUND

    async def test_create_then_update(self, client: AsyncClient, dummy_timings):
        timings_json = dummy_timings.model_dump()
        response = await client.post("/api/v1/timings", json=timings_json)
        pk = response.json().get("pk")

        assert pk is not None

        dummy_timings.finish_time = dt.time(12, 0, 0)
        timings_json = dummy_timings.model_dump()
        response = await client.patch("/api/v1/timings", json=timings_json)
        response_json = response.json()
        assert response_json["pk"] == pk
        assert response_json["finish_time"] == "12:00:00"

    async def test_update(self, client: AsyncClient, dummy_timings):
        response = await client.get("/api/v1/timings")

        assert response.status_code == status.HTTP_404_NOT_FOUND

        timings_json = dummy_timings.model_dump()
        response = await client.patch("/api/v1/timings", json=timings_json)
        response_json = response.json()
        assert response_json["name"] == "Default"
        assert response_json["steps"] == timings_json["steps"]
        assert response_json["finish_time"] == timings_json["finish_time"]

    async def test_update_keeps_the_name_and_recipe(self, client: AsyncClient, dummy_timings, carrots_recipe):
        recipe_response = await client.post("/api/v1/recipes", json=carrots_recipe.model_dump())
        recipe_pk = recipe_response.json()["pk"]
        await client.post("/api/v1/timings", json=dummy_timings.model_dump() | {"recipe_pk": recipe_pk})

        response = await client.patch(
            "/api/v1/timings",
            json={"finish_time": "12:00:00", "steps": [{"description": "Finish", "offset": 0}]},
        )

        assert response.status_code == status.HTTP_200_OK
        assert response.json()["name"] == "Default"
        assert response.json()["recipe"] == {"pk": recipe_pk, "name": "Carrot Surprise"}

    async def test_list_and_get_by_pk(self, client: AsyncClient, dummy_timings):
        first = await client.post("/api/v1/timings", json=dummy_timings.model_dump() | {"name": "Weeknight"})
        second = await client.post("/api/v1/timings", json=dummy_timings.model_dump() | {"name": "Weekend"})
        first_pk = first.json()["pk"]
        second_pk = second.json()["pk"]

        listing = await client.get("/api/v1/timings/all")

        assert listing.status_code == status.HTTP_200_OK
        assert [timing["name"] for timing in listing.json()] == ["Weekend", "Weeknight"]
        assert [timing["is_active"] for timing in listing.json()] == [True, False]

        response = await client.get(f"/api/v1/timings/{first_pk}")

        assert response.status_code == status.HTTP_200_OK
        assert response.json()["pk"] == first_pk
        assert response.json()["name"] == "Weeknight"

        missing = await client.get(f"/api/v1/timings/{second_pk + 100}")

        assert missing.status_code == status.HTTP_404_NOT_FOUND

    async def test_replace_timing(self, client: AsyncClient, dummy_timings, carrots_recipe):
        recipe_response = await client.post("/api/v1/recipes", json=carrots_recipe.model_dump())
        recipe_pk = recipe_response.json()["pk"]
        created = await client.post("/api/v1/timings", json=dummy_timings.model_dump())
        pk = created.json()["pk"]

        response = await client.put(
            f"/api/v1/timings/{pk}",
            json={
                "name": "Weekend",
                "finish_time": "12:00:00",
                "steps": [{"description": "Finish", "offset": 0}],
                "recipe_pk": recipe_pk,
            },
        )

        assert response.status_code == status.HTTP_200_OK
        assert response.json()["name"] == "Weekend"
        assert response.json()["finish_time"] == "12:00:00"
        assert response.json()["recipe"] == {"pk": recipe_pk, "name": "Carrot Surprise"}

    async def test_replace_timing_name_conflict(self, client: AsyncClient, dummy_timings):
        first = await client.post("/api/v1/timings", json=dummy_timings.model_dump() | {"name": "Weeknight"})
        await client.post("/api/v1/timings", json=dummy_timings.model_dump() | {"name": "Weekend"})

        response = await client.put(
            f"/api/v1/timings/{first.json()['pk']}",
            json={
                "name": "Weekend",
                "finish_time": "12:00:00",
                "steps": [{"description": "Finish", "offset": 0}],
            },
        )

        assert response.status_code == status.HTTP_409_CONFLICT

    async def test_replace_missing_timing(self, client: AsyncClient):
        response = await client.put(
            "/api/v1/timings/999",
            json={
                "name": "Weekend",
                "finish_time": "12:00:00",
                "steps": [{"description": "Finish", "offset": 0}],
            },
        )

        assert response.status_code == status.HTTP_404_NOT_FOUND

    async def test_replace_timing_missing_recipe(self, client: AsyncClient, dummy_timings):
        created = await client.post("/api/v1/timings", json=dummy_timings.model_dump())

        response = await client.put(
            f"/api/v1/timings/{created.json()['pk']}",
            json={
                "name": "Weekend",
                "finish_time": "12:00:00",
                "steps": [{"description": "Finish", "offset": 0}],
                "recipe_pk": 999,
            },
        )

        assert response.status_code == status.HTTP_404_NOT_FOUND

    async def test_delete_timing(self, client: AsyncClient, dummy_timings):
        first = await client.post("/api/v1/timings", json=dummy_timings.model_dump() | {"name": "Weeknight"})
        second = await client.post("/api/v1/timings", json=dummy_timings.model_dump() | {"name": "Weekend"})

        response = await client.delete(f"/api/v1/timings/{first.json()['pk']}")

        assert response.status_code == status.HTTP_204_NO_CONTENT

        listing = await client.get("/api/v1/timings/all")
        assert [timing["pk"] for timing in listing.json()] == [second.json()["pk"]]

        response = await client.delete(f"/api/v1/timings/{second.json()['pk']}")

        assert response.status_code == status.HTTP_204_NO_CONTENT
        assert (await client.get("/api/v1/timings")).status_code == status.HTTP_404_NOT_FOUND

    async def test_delete_missing_timing(self, client: AsyncClient):
        response = await client.delete("/api/v1/timings/999")

        assert response.status_code == status.HTTP_404_NOT_FOUND

    async def test_activate_timing(self, client: AsyncClient, dummy_timings):
        first = await client.post("/api/v1/timings", json=dummy_timings.model_dump() | {"name": "Weeknight"})
        await client.post("/api/v1/timings", json=dummy_timings.model_dump() | {"name": "Weekend"})
        first_pk = first.json()["pk"]

        response = await client.post(f"/api/v1/timings/{first_pk}/activate")

        assert response.status_code == status.HTTP_200_OK
        assert response.json()["pk"] == first_pk
        assert response.json()["is_active"] is True
        assert (await client.get("/api/v1/timings")).json()["pk"] == first_pk

        # Activating the active set is a no-op.
        response = await client.post(f"/api/v1/timings/{first_pk}/activate")

        assert response.status_code == status.HTTP_200_OK
        assert response.json()["pk"] == first_pk

    async def test_activate_missing_timing(self, client: AsyncClient):
        response = await client.post("/api/v1/timings/999/activate")

        assert response.status_code == status.HTTP_404_NOT_FOUND
