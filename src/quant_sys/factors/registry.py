from __future__ import annotations

from typing import Dict, Iterable

from quant_sys.factors.base import Factor
from quant_sys.factors.builtin import (
    Momentum20dFactor,
    QualityRoeFactor,
    Reversal5dFactor,
    Turnover20dFactor,
    ValuePbFactor,
    Volatility20dFactor,
)


class FactorRegistry:
    def __init__(self, factors: Iterable[Factor]) -> None:
        self._factors: Dict[str, Factor] = {factor.name: factor for factor in factors}

    def has(self, factor_name: str) -> bool:
        return factor_name in self._factors

    def get(self, factor_name: str) -> Factor:
        if factor_name not in self._factors:
            raise KeyError(f"Unknown factor: {factor_name}")
        return self._factors[factor_name]

    def names(self) -> list[str]:
        return sorted(self._factors.keys())


def default_registry() -> FactorRegistry:
    return FactorRegistry(
        [
            Momentum20dFactor(),
            Reversal5dFactor(),
            Volatility20dFactor(),
            Turnover20dFactor(),
            ValuePbFactor(),
            QualityRoeFactor(),
        ]
    )
