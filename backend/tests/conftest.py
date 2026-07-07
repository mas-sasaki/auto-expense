from unittest.mock import AsyncMock

from fastapi.testclient import TestClient
import pytest

from main import app


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


@pytest.fixture
def mock_firestore(mocker: pytest.MonkeyPatch) -> AsyncMock:
    mock_db = AsyncMock()
    mocker.patch("services.job_service._db", mock_db)
    return mock_db
