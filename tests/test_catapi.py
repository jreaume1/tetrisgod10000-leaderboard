"""Tests for the TheCatAPI client, using a fake HTTP transport."""
import httpx
import pytest

from tetrisbot.cats.catapi import BreedCat, CatAPI, CatAPIError

BOMBAY = {"id": "bomb", "name": "Bombay", "description": "A small panther.", "history": None,
          "reference_image_id": "5iYq9NmT1"}


def make_api(handler) -> CatAPI:
    return CatAPI("test-key", transport=httpx.MockTransport(handler))


async def test_random_cat_ok():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/images/search"
        assert request.url.params["has_breeds"] == "1"
        assert request.headers["x-api-key"] == "test-key"
        return httpx.Response(200, json=[{"url": "https://img/1.jpg", "breeds": [BOMBAY]}])

    api = make_api(handler)
    assert await api.random_cat() == BreedCat("https://img/1.jpg", "Bombay", "A small panther.")
    await api.aclose()


async def test_random_cat_500_raises():
    api = make_api(lambda request: httpx.Response(500))
    with pytest.raises(CatAPIError):
        await api.random_cat()
    await api.aclose()


async def test_random_cat_no_breeds_raises():
    api = make_api(lambda request: httpx.Response(200, json=[{"url": "https://img/1.jpg", "breeds": []}]))
    with pytest.raises(CatAPIError):
        await api.random_cat()
    await api.aclose()


async def test_random_cat_bad_json_raises():
    api = make_api(lambda request: httpx.Response(200, text="not json"))
    with pytest.raises(CatAPIError):
        await api.random_cat()
    await api.aclose()


async def test_breed_image_caches_breeds():
    breed_list_requests = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal breed_list_requests
        if request.url.path == "/v1/breeds":
            breed_list_requests += 1
            return httpx.Response(200, json=[BOMBAY])
        assert request.url.params["breed_ids"] == "bomb"
        return httpx.Response(200, json=[{"url": "https://img/bombay.jpg"}])

    api = make_api(handler)
    assert await api.breed_image("Bombay") == "https://img/bombay.jpg"
    assert await api.breed_image("Bombay") == "https://img/bombay.jpg"
    assert breed_list_requests == 1
    await api.aclose()


async def test_breed_image_unknown_or_failing_is_none():
    api = make_api(lambda request: httpx.Response(200, json=[BOMBAY]))
    assert await api.breed_image("Not A Breed") is None
    await api.aclose()
    api = make_api(lambda request: httpx.Response(503))
    assert await api.breed_image("Bombay") is None
    await api.aclose()


@pytest.mark.parametrize("body", [None, [None], [{"url": "https://img/1.jpg", "breeds": None}], "x"])
async def test_random_cat_odd_json_raises(body):
    api = make_api(lambda request: httpx.Response(200, json=body))
    with pytest.raises(CatAPIError):
        await api.random_cat()
    await api.aclose()


@pytest.mark.parametrize("breeds_body", [None, [None], {"message": "rate limited"}])
async def test_breed_image_odd_json_is_none(breeds_body):
    api = make_api(lambda request: httpx.Response(200, json=breeds_body))
    assert await api.breed_image("Bombay") is None
    await api.aclose()


async def test_breed_names():
    api = make_api(lambda request: httpx.Response(200, json=[BOMBAY, {"id": "siam", "name": "Siamese"}]))
    assert await api.breed_names() == frozenset({"Bombay", "Siamese"})
    await api.aclose()
    api = make_api(lambda request: httpx.Response(503))
    assert await api.breed_names() is None
    await api.aclose()


async def test_catchable_breeds_only_those_with_photos():
    no_photos = {"id": "xyz", "name": "Photoless", "description": "No pictures on TheCatAPI."}
    api = make_api(lambda request: httpx.Response(200, json=[BOMBAY, no_photos]))
    assert await api.catchable_breeds() == frozenset({"Bombay"})
    assert await api.breed_names() == frozenset({"Bombay", "Photoless"})  # still a real breed for /inspectcat
    await api.aclose()
    api = make_api(lambda request: httpx.Response(503))
    assert await api.catchable_breeds() is None
    await api.aclose()
