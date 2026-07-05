"""Routing profiles: how much extra distance a rider will accept to avoid stress.

A multiplier of 4 on LTS 3 means "I'd ride 4 m of calm street instead of 1 m
of LTS 3 street". Costs are in *seconds-equivalent*, so profiles trade
time against comfort.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Profile:
    name: str
    label: str
    lts_mult: dict = field(default_factory=dict)
    unpaved_mult: float = 1.2
    sidewalk_mult: float = 1.5   # be polite: prefer real bike facilities over sidewalks
    steps_mult: float = 10.0
    max_lts: int = 4             # edges above this are forbidden
    crossing_cost: dict = field(default_factory=dict)  # crossing LTS -> extra seconds-equivalent


PROFILES: dict[str, Profile] = {
    "comfortable": Profile(
        "comfortable", "Comfortable (all ages)",
        lts_mult={1: 1.0, 2: 1.4, 3: 5.0, 4: 20.0},
        crossing_cost={3: 60, 4: 180},
    ),
    "balanced": Profile(
        "balanced", "Balanced",
        lts_mult={1: 1.0, 2: 1.15, 3: 2.0, 4: 5.0},
        crossing_cost={3: 20, 4: 60},
    ),
    "fastest": Profile(
        "fastest", "Fastest (confident riders)",
        lts_mult={1: 1.0, 2: 1.0, 3: 1.1, 4: 1.4},
        sidewalk_mult=2.0,
        crossing_cost={3: 5, 4: 15},
    ),
    # Winter: same as comfortable for now. Once Calgary's snow-clearing
    # priority data is joined (edge.winter_priority), cleared routes get
    # a bonus and uncleared ones a penalty. See docs/PLAN.md.
    "winter": Profile(
        "winter", "Winter (cleared routes)",
        lts_mult={1: 1.0, 2: 1.4, 3: 5.0, 4: 20.0},
        unpaved_mult=3.0,
        crossing_cost={3: 60, 4: 180},
    ),
}


def edge_cost(edge, p: Profile) -> float:
    if edge.lts > p.max_lts:
        return float("inf")
    seconds = edge.length_m / (edge.bike_speed_kmh / 3.6)
    mult = p.lts_mult[edge.lts]
    if edge.unpaved:
        mult *= p.unpaved_mult
    if edge.infra == "sidewalk":
        mult *= p.sidewalk_mult
    elif edge.infra == "steps":
        mult *= p.steps_mult
    return seconds * mult
