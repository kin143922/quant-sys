from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import List

import pandas as pd


@dataclass
class Factor(ABC):
    name: str
    description: str
    dependencies: List[str] = field(default_factory=list)

    @abstractmethod
    def compute(self, bars: pd.DataFrame) -> pd.DataFrame:
        """Return a standardized factor frame with trade_date, instrument, value."""
