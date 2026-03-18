from __future__ import annotations

import importlib

from quant_sys.core.errors import DependencyNotAvailableError


class QlibFacade:
    def ensure_available(self) -> None:
        if importlib.util.find_spec("qlib") is None:
            raise DependencyNotAvailableError(
                "Qlib is not installed. Add it when you are ready to move factor research onto the Qlib stack."
            )

    def describe(self) -> str:
        return "Qlib façade placeholder for future dataset and model integration."
