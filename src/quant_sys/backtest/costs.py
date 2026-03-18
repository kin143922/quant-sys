from __future__ import annotations


def buy_cost(gross: float, commission_rate: float, slippage_bps: float) -> float:
    return gross * commission_rate + gross * (slippage_bps / 10_000)


def sell_cost(gross: float, commission_rate: float, stamp_tax_rate: float, slippage_bps: float) -> float:
    return gross * commission_rate + gross * stamp_tax_rate + gross * (slippage_bps / 10_000)
