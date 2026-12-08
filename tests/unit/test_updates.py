import pytest

import updates


@pytest.mark.parametrize("a,b,want", [
    ("0.1.1", "0.1.0", True), ("v1.0.0", "0.9.9", True), ("0.10.0", "0.9.0", True),
    ("0.1.0", "0.1.0", False), ("0.1.0", "0.2.0", False),
    ("0.1.0", "", True), ("0.1.0", "garbage", True), ("garbage", "0.1.0", False), ("1.2", "1.0.0", False),
])
def test_newer(a, b, want):
    assert updates.newer(a, b) is want
