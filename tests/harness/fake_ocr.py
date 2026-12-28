"""Reusable deterministic OCR stubs for synthetic frame tests and micro-benchmarks."""

from __future__ import annotations

from typing import Any


class FastSyntheticOCR:
    """Ultra-fast deterministic OCR engine matching synthetic frame metadata without ONNX latency."""

    def __init__(self, card_defs: list[dict[str, Any]]) -> None:
        self.card_map = {c["tag"]: c for c in card_defs}

    def __call__(self, crop: Any) -> tuple[list[Any] | None, float]:
        if crop is None or getattr(crop, "size", 0) == 0:
            return None, 0.0

        h, w = crop.shape[:2]

        # 1. Rotated banner crop (h=264, w=1207)
        if h == 264 and w == 1207:
            px = crop[6, 1203]
            if px[1] == 42 and px[2] == 99:
                c = self.card_map.get(int(px[0]))
                if c:
                    return [
                        [
                            [[50.0, 100.0], [200.0, 100.0], [200.0, 140.0], [50.0, 140.0]],
                            c["subname"],
                            0.99,
                        ],
                        [
                            [[50.0, 200.0], [300.0, 200.0], [300.0, 250.0], [50.0, 250.0]],
                            c["name"],
                            0.99,
                        ],
                    ], 0.0

        # 2. Badge crop: 100..150 height, 100..200 width
        if 100 <= h <= 150 and 100 <= w <= 200:
            px = crop[3, 4]
            if px[1] == 42 and px[2] == 99:
                c = self.card_map.get(int(px[0]))
                if c:
                    return [
                        [
                            [[10.0, 20.0], [80.0, 20.0], [80.0, 45.0], [10.0, 45.0]],
                            c["class"],
                            0.99,
                        ],
                        [
                            [[10.0, 60.0], [80.0, 60.0], [80.0, 95.0], [10.0, 95.0]],
                            c["element"],
                            0.99,
                        ],
                    ], 0.0

        # 3. Super Attack crop: around 84 height, 151 width
        if 50 <= h <= 100 and 100 <= w <= 200:
            return [[[[10.0, 10.0], [80.0, 10.0], [80.0, 30.0], [10.0, 30.0]], "20/20", 0.99]], 0.0

        # 4. Level crop: around 108 height, 324 width
        if 80 <= h <= 130 and 250 <= w <= 380:
            return [
                [[[10.0, 10.0], [80.0, 10.0], [80.0, 30.0], [10.0, 30.0]], "150/150", 0.99]
            ], 0.0

        # 5. Card details screen top crop (20% height of 1080x2400)
        if h == 480 and w == 1080:
            return [
                [[[10.0, 10.0], [120.0, 10.0], [120.0, 40.0], [10.0, 40.0]], "Growth", 0.99]
            ], 0.0

        return None, 0.0


class DeterministicStubOCR:
    """Zero-I/O deterministic OCR stub returning synthetic card detail text."""

    def __call__(self, img: Any, **_kwargs: Any) -> tuple[list[list[Any]], None]:
        h, w = img.shape[:2]
        # Banner crop is rotated horizontally (~1207x264); badge/level crops are smaller.
        if w > h * 2:
            return (
                [
                    [[[10, 80], [200, 80], [200, 120], [10, 120]], "Miraculous Awakening", 0.99],
                    [[[10, 180], [240, 180], [240, 220], [10, 220]], "Super Saiyan Goku", 0.99],
                ],
                None,
            )
        return (
            [
                [[[10, 10], [80, 10], [80, 40], [10, 40]], "SUPER AGL 150/150 20/20", 0.99],
            ],
            None,
        )


__all__ = ["DeterministicStubOCR", "FastSyntheticOCR"]
