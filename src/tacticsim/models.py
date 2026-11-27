"""Frozen domain models and enumerations for TACTIC SIM.

All data is supplied by the caller. Nothing in this module reads the network,
the file system, or the host.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class Exposure(str, Enum):
    """How reachable an asset is from outside the lab."""

    INTERNAL = "internal"
    INTERNET = "internet"

    @property
    def rank(self) -> int:
        return 1 if self is Exposure.INTERNET else 0


class Criticality(str, Enum):
    """Asset value; assets with rank >= HIGH can be simulation targets."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"

    @property
    def rank(self) -> int:
        return {Criticality.LOW: 1, Criticality.MEDIUM: 2, Criticality.HIGH: 3, Criticality.CRITICAL: 4}[self]


class LinkKind(str, Enum):
    """Relationship between two assets."""

    NETWORK = "network"
    TRUST = "trust"
    CREDENTIALS = "credentials"

    @property
    def rank(self) -> int:
        return {LinkKind.NETWORK: 1, LinkKind.TRUST: 2, LinkKind.CREDENTIALS: 3}[self]


class Cost(str, Enum):
    """Relative implementation cost of a control."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"

    @property
    def rank(self) -> int:
        return {Cost.LOW: 1, Cost.MEDIUM: 2, Cost.HIGH: 3}[self]


def rate(score: float) -> str:
    """Map a 0..10 score to a rating shared by reports, API and UI."""
    if score >= 9:
        return "critical"
    if score >= 7:
        return "high"
    if score >= 4:
        return "medium"
    if score > 0:
        return "low"
    return "none"


@dataclass(frozen=True, slots=True)
class Asset:
    id: str
    name: str
    exposure: Exposure
    criticality: Criticality


@dataclass(frozen=True, slots=True)
class Technique:
    id: str
    name: str
    asset: str
    tactic: str
    probability: float
    detection_probability: float
    time_minutes: float


@dataclass(frozen=True, slots=True)
class Control:
    id: str
    name: str
    techniques: tuple[str, ...]
    blocks: float
    detects: float
    cost: Cost
    enabled: bool = True


@dataclass(frozen=True, slots=True)
class Link:
    source: str
    target: str
    kind: LinkKind
    bidirectional: bool = False


@dataclass(frozen=True, slots=True)
class Scenario:
    name: str
    seed: int
    runs: int
    assets: tuple[Asset, ...]
    techniques: tuple[Technique, ...]
    controls: tuple[Control, ...]
    links: tuple[Link, ...]
    notes: tuple[str, ...] = ()
