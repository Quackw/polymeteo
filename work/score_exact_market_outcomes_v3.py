"""Score retained final distributions against primary exact-token Gamma payouts."""
from math import log
from core.exact_final_distribution_score_v3 import number
from work.exact_boundary_settlement_adapter_v2 import adapt_official_settlement
from work.exact_boundary_source_archive_v2 import source_read_cycle


def score_market(event,archive,official_sha,*,decision_at_utc):
    rows=(event.get('probability_surface') or {}).get('rows')
    try:
        if not isinstance(rows,list) or len(rows)<2:
            raise ValueError('distribution absent')
        for row in rows:
            interval=row['interval_c'];low,high=interval['low'],interval['high']
            if (not number(row['probability']) or not 0<=row['probability']<=1
                or (low is not None and not number(low)) or (high is not None and not number(high))
                or (low is not None and high is not None and low>=high)):
                raise ValueError('invalid row')
        rows=sorted(rows,key=lambda r:float('-inf') if r['interval_c']['low'] is None else r['interval_c']['low'])
        if (rows[0]['interval_c']['low'] is not None or rows[-1]['interval_c']['high'] is not None
            or any(a['interval_c']['high'] is None or a['interval_c']['high']!=b['interval_c']['low'] for a,b in zip(rows,rows[1:]))
            or abs(sum(r['probability'] for r in rows)-1)>1e-6):
            raise ValueError('distribution topology or mass')
        payouts=[];tokens=[]
        with source_read_cycle():
            for row in rows:
                quotes=[q for q in event['market_ladder'] if q.get('side')=='YES' and q.get('bucket_interval_c')==row['interval_c']]
                if len(quotes)!=1:
                    raise ValueError('ambiguous interval token')
                quote=quotes[0];token=quote['token_id'];tokens.append(token)
                position=dict(entered_at_utc=decision_at_utc,entry=dict(station=event['icao'],local_date=event['local_date'],
                    event_slug=event['event_slug'],market_slug=quote['market_slug'],condition_id=quote['condition_id'],token_id=token))
                result=adapt_official_settlement(archive,official_sha,opportunity_id=event['icao']+'|'+event['local_date'],position=position)
                if result['event'] is None:
                    return dict(status='UNSCORED_OFFICIAL_MARKET',reasons=result['reasons'],entry_authorized=False)
                payouts.append(result['event']['payout'])
        if len(set(tokens))!=len(tokens) or sum(payouts)!=1:
            raise ValueError('duplicate token or ambiguous final winner')
    except (KeyError,ValueError,TypeError,AttributeError):
        return dict(status='UNSCORED_OFFICIAL_MARKET',reasons=['DISTRIBUTION_OR_MARKET_IDENTITY_INVALID'],entry_authorized=False)
    winner=payouts.index(1);pw=rows[winner]['probability']
    result=dict(status='SCORED_OFFICIAL_MARKET',reasons=[],entry_authorized=False,official_source_sha256=official_sha,
        winning_token_id=tokens[winner],winning_interval_c=rows[winner]['interval_c'],
        multiclass_brier=sum((r['probability']-y)**2 for r,y in zip(rows,payouts)),
        final_log_loss=-log(pw) if pw>0 else None,zero_probability_realized=pw==0,
        scope='Forecast accuracy against exact token payouts; no simulated fills or PnL.')
    target=(event.get('ladder_roles') or {}).get('higher_step_1_yes') or {}
    if target.get('token_id') in tokens:
        idx=tokens.index(target['token_id'])
        if target.get('bucket_interval_c')!=rows[idx]['interval_c']:
            return dict(status='UNSCORED_OFFICIAL_MARKET',reasons=['EXACT_TARGET_INTERVAL_MISMATCH'],entry_authorized=False)
        result.update(exact_next_probability=rows[idx]['probability'],exact_next_outcome=payouts[idx],
            next_or_hotter_probability=sum(r['probability'] for r in rows[idx:]),next_or_hotter_outcome=int(winner>=idx),
            overshot_next=int(winner>idx),exact_next_brier=(rows[idx]['probability']-payouts[idx])**2)
    else:
        result['exact_next_status']='TARGET_ABSENT_FULL_DISTRIBUTION_ONLY'
    return result
