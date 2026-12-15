from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from dokkan_scouter.ai.models.card_models import DokkanCard
from dokkan_scouter.ai.models.team_models import RotationPair, TeamRecommendation
from dokkan_scouter.ui.desktop_api import DesktopScouterApi


def _make_card(cid: int, name: str, elem: int = 3) -> DokkanCard:
    return DokkanCard(
        id=cid,
        name=name,
        element=elem,
        rarity=5,
        links=["Prepared for Battle", "Fierce Battle"],
    )


class _FakeTeamBuilder:
    def select_best_team_for_boss(
        self,
        candidate_pool: list[Any],
        boss_stage: Any,
        **_kwargs: Any,
    ) -> tuple[TeamRecommendation, None]:
        cards = candidate_pool[:6]
        rec = TeamRecommendation(
            leader=cards[0],
            friend_leader=cards[0],
            rotation_a=RotationPair(
                slot1=cards[0],
                slot2=cards[1],
                shared_links=["Prepared for Battle", "Fierce Battle"],
                shared_ki_links=["Prepared for Battle"],
                synergy_score=90.0,
            ),
            rotation_b=RotationPair(
                slot1=cards[2],
                slot2=cards[3],
                shared_links=["Fierce Battle"],
                shared_ki_links=[],
                synergy_score=80.0,
            ),
            floaters=[cards[4], cards[5]],
            all_cards=cards,
            tactical_analysis="Solid coverage",
            boss_stage=boss_stage,
        )
        return rec, None


class _FakeDokkanDB:
    def get_challenge_events(self, *, active_only: bool = True) -> list[dict[str, Any]]:
        _ = active_only
        return [{"id": 7001, "name": "Supreme Magnificent Battle: Beast"}]

    def get_event_details(self, event_id: int) -> dict[str, Any]:
        return {
            "id": event_id,
            "quests": [
                {
                    "quest_id": 1,
                    "stage_num": 1,
                    "stage_name": "Stage 1",
                    "stages": [{"stage_id": 700101, "difficulty": 3, "difficulty_name": "Super3"}],
                }
            ],
        }

    def get_stage_boss_info(self, _event_id: int, _stage_id: int) -> dict[str, Any]:
        return {"phases": []}


class _FakeEngine:
    def __init__(self) -> None:
        self.dokkandb = _FakeDokkanDB()
        self.team_builder = _FakeTeamBuilder()
        self._pool = [_make_card(100 + i, f"Unit {i}") for i in range(8)]

    def load_catalog_pool(self, *_args: Any, **_kwargs: Any) -> list[Any]:
        return list(self._pool)

    def load_user_box(self, *_args: Any, **_kwargs: Any) -> list[Any]:
        return list(self._pool)

    def list_devices(self) -> list[dict[str, str]]:
        return [{"serial": "emulator-5554", "status": "device", "model": "Pixel"}]

    def get_status_summary(self) -> dict[str, Any]:
        return {"state": "Idle", "runs_completed": 0}

    def is_task_running(self) -> bool:
        return False

    def connect(self) -> None:
        return None

    def start_eza_farm(self, **_kwargs: Any) -> bool:
        return True

    def start_box_scanner(self, **_kwargs: Any) -> bool:
        return True

    def stop_task(self) -> None:
        return None


def test_desktop_api_bootstrap_stages_and_solve(monkeypatch: Any, tmp_path: Any) -> None:
    monkeypatch.setattr(
        "dokkan_scouter.core.system_tools.AppPaths.get_base_dir",
        lambda: str(tmp_path),
    )
    engine: Any = SimpleNamespace(**_FakeEngine().__dict__)
    fake = _FakeEngine()
    engine = fake
    api = DesktopScouterApi(engine)

    boot = api.bootstrap()
    assert len(boot["events"]) == 1
    assert boot["events"][0]["id"] == 7001

    stages = api.get_event_stages(7001)
    assert len(stages["stages"]) == 1
    assert stages["stages"][0]["difficulties"][0]["stage_id"] == 700101

    solved = api.solve_stage(7001, 700101, 3, "Stage 1", "SMB: Beast", mode="lazy")
    assert solved["ok"] is True
    assert len(solved["rot1"]) == 2
    assert len(solved["rot2"]) == 2
    assert len(solved["floaters"]) == 2

    def _raise_val_err(*_args: Any, **_kwargs: Any) -> Any:
        raise ValueError("No valid team")

    fake.team_builder.select_best_team_for_boss = _raise_val_err
    failed = api.solve_stage(7001, 700101, 3, "Stage 1", "SMB: Beast", mode="lazy")
    assert failed["ok"] is False
    assert "No valid team" in failed["error"]

    excluded = api.exclude_card(100)
    assert any(c["card_id"] == 100 for c in excluded)
    restored = api.restore_card(100)
    assert not any(c["card_id"] == 100 for c in restored)
