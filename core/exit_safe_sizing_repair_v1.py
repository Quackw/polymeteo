"""Pure prospective sizing checks, no orders, balances, or automatic top-ups."""
from math import ceil, isfinite
from core.free_paper_strategies_v2 import fee_upper


def plan(asks, bids, minimum_shares, fee_rate, budget_usd, *, minimum_buy_usd=1., visible_fraction=.25):
    """Require exit minimum after either fee convention; inspect current exit depth.

    minimum_buy_usd is a conservative research policy, not a historical exchange
    attestation. No assumption of future liquidity is made.
    """
    result=dict(schema_version='exit_safe_sizing_repair_v1',status='BLOCKED',entry_authorized=False,
                decision_influence=False,live_orders_allowed=False,minimum_buy_usd_policy=minimum_buy_usd)
    try:
        if not all(isfinite(v) for v in [minimum_shares,fee_rate,budget_usd,minimum_buy_usd,visible_fraction]) or not (
            minimum_shares>0 and 0<=fee_rate<1 and budget_usd>0 and minimum_buy_usd>0 and 0<visible_fraction<=1):
            raise ValueError('invalid_policy')
        def levels(raw,buy):
            out=[]
            for r in raw:
                p,s=float(r['price']),float(r['size'])
                if not (isfinite(p) and isfinite(s) and 0<p<1 and s>=0):raise ValueError('invalid_level')
                out.append((p,s*visible_fraction))
            return sorted(out,reverse=not buy)
        aa,bb=levels(asks,True),levels(bids,False)
        if not aa:raise ValueError('no_asks')
        if not bb:raise ValueError('no_immediate_exit_bids')
        if bb[0][0]>aa[0][0]:raise ValueError('crossed_book')
        def consume(ls,q):
            left=q;gross=fees=deduction=0.
            for price,size in ls:
                take=min(left,size);charge=fee_upper(take,price,fee_rate)
                gross+=take*price;fees+=charge;deduction+=charge/price;left-=take
                if left<1e-9:break
            if left>=1e-9:raise ValueError('depth_insufficient')
            return gross,fees,deduction
        # Initial notional quantity follows actual asks, not a best-price shortcut.
        remaining=minimum_buy_usd;notional_q=0.
        for price,size in aa:
            take=min(size,remaining/price);notional_q+=take;remaining-=take*price
            if remaining<=1e-9:break
        if remaining>1e-9:raise ValueError('entry_notional_depth_insufficient')
        q=ceil(max(minimum_shares,notional_q)*100)/100
        for _ in range(1000):
            cost,fee,deduction=consume(aa,q)
            if cost+fee>budget_usd+1e-9:raise ValueError('exit_safe_size_exceeds_budget')
            retained=q-deduction
            if retained+1e-9>=minimum_shares:break
            q=ceil((q+minimum_shares-retained+.01)*100)/100
        else:raise ValueError('sizing_not_converged')
        proceeds,exit_fee,_=consume(bb,q)
        share_proceeds,share_exit_fee,_=consume(bb,retained)
        result.update(status='RESEARCH_SIZE_AVAILABLE',requested_shares=q,remaining_after_share_fee=retained,
                      gross_entry_cost=cost,entry_cash_fee_upper=fee,reservation_usd=cost+fee,
                      immediate_cash_exit_loss_usd=cost+fee-proceeds+exit_fee,
                      immediate_share_exit_loss_usd=cost-share_proceeds+share_exit_fee,
                      future_exit_guaranteed=False)
    except (ValueError,TypeError,KeyError) as exc:result['reason']=str(exc)
    return result
