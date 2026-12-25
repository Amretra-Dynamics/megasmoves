# Copyright 2026 Amretra Dynamics
# SPDX-License-Identifier: Apache-2.0
"""Versioned simulation adapter interface (DevNetSim / private industrial worlds)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class SimulationAdapter(ABC):
    """Contract keeping simulation & RL execution separate from PLE competition runtime."""

    adapter_version: str = "1.0.0"

    @abstractmethod
    def initialize(self, scenario_config: dict[str, Any]) -> dict[str, Any]: ...

    @abstractmethod
    def observe(self) -> dict[str, Any]: ...

    @abstractmethod
    def scene_metadata(self) -> dict[str, Any]: ...

    @abstractmethod
    def import_engineering_model(self, model_spec: dict[str, Any]) -> dict[str, Any]: ...

    @abstractmethod
    def execute_task(self, action_spec: dict[str, Any]) -> dict[str, Any]: ...

    @abstractmethod
    def evaluate_constraints(self) -> dict[str, Any]: ...

    @abstractmethod
    def state_transitions(self) -> list[dict[str, Any]]: ...

    @abstractmethod
    def inspect_results(self) -> dict[str, Any]: ...

    @abstractmethod
    def reset(self, *, seed: int = 0) -> dict[str, Any]: ...

    @abstractmethod
    def telemetry(self) -> dict[str, Any]: ...
