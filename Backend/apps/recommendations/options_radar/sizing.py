"""Deterministic sizing for a fully hedged spread; not an order authorizer."""
from decimal import Decimal, InvalidOperation


def lots_for_review(*, available_funds, risk_fraction, max_loss_per_lot, charges_per_lot,
                    verified_initial_margin_per_lot, verified_final_margin_per_lot):
    """Conservative sizing estimate. Missing margin/funds means zero lots.
    Exact basket margin still must be rechecked for the final quantity.
    """
    try:
        nums=[Decimal(str(x)) for x in (available_funds,risk_fraction,max_loss_per_lot,
            charges_per_lot,verified_initial_margin_per_lot,verified_final_margin_per_lot)]
        funds,risk,worst,cost,initial,final=nums
        if not all(x.is_finite() for x in nums) or funds<=0 or not 0<risk<=1 or worst<=0 or cost<0 or min(initial,final)<=0:
            return 0
        return max(0,min(int(funds*risk/(worst+cost)),int(funds/(max(initial,final)+cost))))
    except (InvalidOperation,ValueError,TypeError,ArithmeticError):
        return 0
