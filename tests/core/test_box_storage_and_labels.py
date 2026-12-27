from __future__ import annotations

import json
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

import pytest

from dokkan_scouter.core.storage.box_store import load_user_box_data


def test_load_user_box_data_accepts_valid_payload(tmp_path: Path) -> None:
    box_file = tmp_path / "user_box.json"
    box_payload = {
        "updated_at": "2026-10-29T15:06:01+00:00",
        "total_cards": 1,
        "unique_cards": 1,
        "cards": [
            {
                "id": 1013391,
                "name": "Great Saiyaman 1 & 2",
                "potential_percent": 100,
                "is_eza": True,
                "is_rainbow": True,
            }
        ],
    }
    box_file.write_text(json.dumps(box_payload), encoding="utf-8")

    loaded = load_user_box_data(str(box_file))

    assert len(loaded["cards"]) == 1
    assert loaded["cards"][0]["id"] == 1013391
    assert loaded["cards"][0]["potential_percent"] == 100
    assert loaded["cards"][0]["is_eza"] is True


def test_load_user_box_data_rejects_non_dict_root(tmp_path: Path) -> None:
    box_file = tmp_path / "user_box.json"
    box_file.write_text(json.dumps(["not", "a", "dict"]), encoding="utf-8")

    with pytest.raises(TypeError, match="expected JSON object"):
        load_user_box_data(str(box_file))


def test_load_user_box_data_raises_on_corrupted_json(tmp_path: Path) -> None:
    box_file = tmp_path / "user_box.json"
    box_file.write_text("{not valid json", encoding="utf-8")

    with pytest.raises(ValueError, match="Corrupted JSON"):
        load_user_box_data(str(box_file))


def test_team_builder_load_user_box_fails_fast_on_empty_box(tmp_path: Path) -> None:
    from dokkan_scouter.core.storage import load_user_box

    box_file = tmp_path / "empty_box.json"
    box_file.write_text(json.dumps({"cards": []}), encoding="utf-8")

    with pytest.raises(ValueError, match="0 valid cards"):
        load_user_box(str(box_file))
