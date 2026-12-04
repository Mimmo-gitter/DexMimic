import pytest


@pytest.fixture(autouse=True)
def clean_db() -> None:
    """Override the root DB truncation fixture so unit tests run completely DB-free."""
    return None
