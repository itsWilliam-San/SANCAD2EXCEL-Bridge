from pathlib import Path

import pytest
from flux_sdk.network import System
from pydantic import TypeAdapter

from main import TextEntity, convert

TEST_DIR = Path(__file__).parent
ENTITY_LIST_ADAPTER = TypeAdapter(list[TextEntity])


@pytest.mark.parametrize("case_name", ["case 1", "case 2"])
def test_convert_matches_expected_system(case_name: str) -> None:
    case_dir = TEST_DIR / case_name
    data_path = case_dir / "data.json"
    expected_path = case_dir / "system.json"

    raw_entities = ENTITY_LIST_ADAPTER.validate_json(
        data_path.read_text(encoding="utf-8")
    )
    expected_system = System.model_validate_json(
        expected_path.read_text(encoding="utf-8")
    )

    actual_system = convert(raw_entities)

    assert actual_system.model_dump() == expected_system.model_dump()
