"""Fixture-uri comune."""

import custom_components  # noqa: F401  (înainte ca fixture-ul hass să schimbe sys.path)
import pytest


@pytest.fixture(scope="session")
def mock_bluetooth_adapters():
    """Fixture-ul original nu funcționează pe macOS și nu avem nevoie de Bluetooth."""
    yield


@pytest.fixture(autouse=True)
def _custom_integrations(enable_custom_integrations):
    yield
