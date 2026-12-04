"""Image extraction from both Digikala discovery card shapes."""
from __future__ import annotations

from app.sources.digikala import _first_image


def test_dict_shape_main_url_list():
    images = {"main": {"url": ["https://dkstatics-public.digikala.com/x.jpg"],
                       "webp_url": ["https://dkstatics-public.digikala.com/x.webp"]}}
    assert _first_image(images) == "https://dkstatics-public.digikala.com/x.jpg"


def test_dict_shape_main_url_string():
    assert _first_image({"main": {"url": "https://dkstatics-public.digikala.com/y.jpg"}}) \
        == "https://dkstatics-public.digikala.com/y.jpg"


def test_list_shape_still_supported():
    assert _first_image([{"url": "https://dkstatics-public.digikala.com/z.jpg"}]) \
        == "https://dkstatics-public.digikala.com/z.jpg"
    assert _first_image(["https://dkstatics-public.digikala.com/w.jpg"]) \
        == "https://dkstatics-public.digikala.com/w.jpg"
    assert _first_image([{"url": ["https://dkstatics-public.digikala.com/v.jpg"]}]) \
        == "https://dkstatics-public.digikala.com/v.jpg"


def test_missing_image_is_none():
    assert _first_image(None) is None
    assert _first_image({}) is None
    assert _first_image([]) is None
    assert _first_image({"main": {"url": []}}) is None
