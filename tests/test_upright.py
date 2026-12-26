"""The small direction model is unsure on some pages. Reading the page both ways must settle it."""
from pathlib import Path

import pytest
from PIL import Image

from copilot import pages

PAGE = Path(__file__).resolve().parents[1] / "data/blind_cases_3/BN-05/doc3.jpg"


def seen_text(im):
    engine = pages._engine()
    try:
        return pages._legible(im, engine)
    finally:
        pages._engines.put(engine)


@pytest.mark.skipif(not PAGE.exists(), reason="test pages not included")
@pytest.mark.parametrize("turn", [None, Image.ROTATE_90, Image.ROTATE_180, Image.ROTATE_270])
def test_a_sideways_table_ends_the_right_way_up(turn):
    im = Image.open(PAGE).convert("RGB")
    assert seen_text(pages.upright(im.transpose(turn) if turn is not None else im)) > 150
