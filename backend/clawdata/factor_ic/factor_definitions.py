"""
47 factor class-string definitions for the Factor IC engine.

Source: verbatim from panda_quantflow batch_run scripts (alpha101, gtja191,
custom CF, fundamental). These class-strings are exec'd by engine.py with
the operator namespace.

Factor families:
  Alpha101:  17 factors (001,002,011,019,025,028,034,046,051,061,067,068,069,086,094,096,100)
  GTJA191:   15 factors (002,048,054,069,084,112,116,124,129,137,157,165,172,179,183)
  Custom CF: 12 factors (103,105,106,122,124,128,130,132,150,165,171,177)
  Fund:       3 factors (201,208,212)
"""
from __future__ import annotations


# Base class for all factors
class Factor:
    """Base class — subclasses implement calculate(self, factors)."""
    def calculate(self, factors: dict) -> 'pd.DataFrame':
        raise NotImplementedError


# ============================================================================
# Alpha101 (17 factors)
# ============================================================================

ALPHA_DEFINITIONS: dict[str, str] = {}

ALPHA_DEFINITIONS['Alpha001'] = '''
class Alpha001(Factor):
    def calculate(self, factors):
        close = factors['close']
        ret = RETURNS(close, 1)
        inner = IF(ret < 0, STDDEV(ret, 20), close)
        signed_pow = SIGNEDPOWER(inner, 2)
        ts_argmax = TS_ARGMAX(signed_pow, 5)
        return RANK(ts_argmax) - 0.5
'''

ALPHA_DEFINITIONS['Alpha002'] = '''
class Alpha002(Factor):
    def calculate(self, factors):
        close = factors['close']
        open_ = factors['open']
        volume = factors['volume']
        log_vol_delta = DELTA(LOG(volume), 2)
        intraday_ret = (close - open_) / open_
        return -1 * CORRELATION(RANK(log_vol_delta), RANK(intraday_ret), 6)
'''

ALPHA_DEFINITIONS['Alpha011'] = '''
class Alpha011(Factor):
    def calculate(self, factors):
        close = factors['close']
        amount = factors['amount']
        volume = factors['volume']
        vwap = amount / (volume + 1e-8)
        spread = vwap - close
        part1 = RANK(TS_MAX(spread, 3)) + RANK(TS_MIN(spread, 3))
        part2 = RANK(DELTA(volume, 3))
        return part1 * part2
'''

ALPHA_DEFINITIONS['Alpha019'] = '''
class Alpha019(Factor):
    def calculate(self, factors):
        close = factors['close']
        ret = RETURNS(close, 1)
        short_term = (close - DELAY(close, 7)) + DELTA(close, 7)
        long_term_rank = 1 + RANK(1 + SUM(ret, 250))
        return -1 * SIGN(short_term) * long_term_rank
'''

ALPHA_DEFINITIONS['Alpha025'] = '''
class Alpha025(Factor):
    def calculate(self, factors):
        close = factors['close']
        high = factors['high']
        volume = factors['volume']
        amount = factors['amount']
        ret = RETURNS(close, 1)
        adv20 = ADV(volume, 20)
        vwap = amount / (volume + 1e-8)
        return RANK((-1 * ret) * adv20 * vwap * (high - close))
'''

ALPHA_DEFINITIONS['Alpha028'] = '''
class Alpha028(Factor):
    def calculate(self, factors):
        close = factors['close']
        high = factors['high']
        low = factors['low']
        volume = factors['volume']
        adv20 = ADV(volume, 20)
        corr = CORRELATION(adv20, low, 5)
        mid = (high + low) / 2
        return SCALE(corr + mid - close)
'''

ALPHA_DEFINITIONS['Alpha034'] = '''
class Alpha034(Factor):
    def calculate(self, factors):
        close = factors['close']
        ret = RETURNS(close, 1)
        vol_ratio = STDDEV(ret, 2) / STDDEV(ret, 5)
        return RANK((1 - RANK(vol_ratio)) + (1 - RANK(DELTA(close, 1))))
'''

ALPHA_DEFINITIONS['Alpha046'] = '''
class Alpha046(Factor):
    def calculate(self, factors):
        close = factors['close']
        d10 = DELAY(close, 10)
        d20 = DELAY(close, 20)
        slope_old = (d20 - d10) / 10
        slope_new = (d10 - close) / 10
        diff = slope_old - slope_new
        delta1 = close - DELAY(close, 1)
        return IF(diff > 0.25, -1, IF(diff < 0, 1, -1 * delta1))
'''

ALPHA_DEFINITIONS['Alpha051'] = '''
class Alpha051(Factor):
    def calculate(self, factors):
        close = factors['close']
        d10 = DELAY(close, 10)
        d20 = DELAY(close, 20)
        diff = (d20 - d10) / 10 - (d10 - close) / 10
        return IF(diff < -0.05, 1, -1 * (close - DELAY(close, 1)))
'''

ALPHA_DEFINITIONS['Alpha061'] = '''
class Alpha061(Factor):
    def calculate(self, factors):
        volume = factors['volume']
        amount = factors['amount']
        vwap = amount / (volume + 1e-8)
        adv180 = ADV(volume, 180)
        left = RANK(vwap - TS_MIN(vwap, 16))
        right = RANK(CORRELATION(vwap, adv180, 18))
        return IF(left < right, 1, 0)
'''

# Alpha067/069/100 use .groupby(level='date') — engine transforms via IND_DEMEAN
ALPHA_DEFINITIONS['Alpha067'] = '''
class Alpha067(Factor):
    def calculate(self, factors):
        high = factors['high']
        volume = factors['volume']
        amount = factors['amount']
        vwap = amount / (volume + 1e-8)
        adv20 = ADV(volume, 20)
        vwap_neutral = IND_DEMEAN(vwap)
        adv_neutral = IND_DEMEAN(adv20)
        part1 = RANK(high - TS_MIN(high, 2))
        part2 = RANK(CORRELATION(vwap_neutral, adv_neutral, 6))
        return SIGNEDPOWER(part1, part2) * -1
'''

# Alpha068/086 use pd.Series(...values...) — engine transforms to direct comparison
ALPHA_DEFINITIONS['Alpha068'] = '''
class Alpha068(Factor):
    def calculate(self, factors):
        close = factors['close']
        high = factors['high']
        low = factors['low']
        volume = factors['volume']
        adv15 = ADV(volume, 15)
        left = TS_RANK(CORRELATION(RANK(high), RANK(adv15), 9), 14)
        weighted_cl = close * 0.518 + low * 0.482
        right = RANK(DELTA(weighted_cl, 1))
        cond = left < right
        return IF(cond, -1, 0)
'''

ALPHA_DEFINITIONS['Alpha069'] = '''
class Alpha069(Factor):
    def calculate(self, factors):
        close = factors['close']
        volume = factors['volume']
        amount = factors['amount']
        vwap = amount / (volume + 1e-8)
        adv20 = ADV(volume, 20)
        vwap_neutral = IND_DEMEAN(vwap)
        part1 = RANK(TS_MAX(DELTA(vwap_neutral, 3), 5))
        weighted_cv = close * 0.491 + vwap * 0.509
        part2 = TS_RANK(CORRELATION(weighted_cv, adv20, 5), 9)
        return SIGNEDPOWER(part1, part2) * -1
'''

ALPHA_DEFINITIONS['Alpha086'] = '''
class Alpha086(Factor):
    def calculate(self, factors):
        close = factors['close']
        open_ = factors['open']
        volume = factors['volume']
        amount = factors['amount']
        vwap = amount / (volume + 1e-8)
        adv20 = ADV(volume, 20)
        left = TS_RANK(CORRELATION(close, SUM(adv20, 15), 6), 20)
        right = RANK((open_ + close) - (vwap + open_))
        cond = left < right
        return IF(cond, -1, 0)
'''

ALPHA_DEFINITIONS['Alpha094'] = '''
class Alpha094(Factor):
    def calculate(self, factors):
        volume = factors['volume']
        amount = factors['amount']
        vwap = amount / (volume + 1e-8)
        adv60 = ADV(volume, 60)
        p1 = RANK(vwap - TS_MIN(vwap, 12))
        p2 = TS_RANK(CORRELATION(TS_RANK(vwap, 20), TS_RANK(adv60, 4), 18), 3)
        return SIGNEDPOWER(p1, p2) * -1
'''

ALPHA_DEFINITIONS['Alpha096'] = '''
class Alpha096(Factor):
    def calculate(self, factors):
        close = factors['close']
        volume = factors['volume']
        amount = factors['amount']
        vwap = amount / (volume + 1e-8)
        adv60 = ADV(volume, 60)
        p1 = TS_RANK(DECAY_LINEAR(CORRELATION(RANK(vwap), RANK(volume), 4), 4), 8)
        inner_corr = CORRELATION(TS_RANK(close, 7), TS_RANK(adv60, 4), 4)
        p2 = TS_RANK(DECAY_LINEAR(TS_MAX(inner_corr, 13), 14), 13)
        return MAX(p1, p2) * -1
'''

ALPHA_DEFINITIONS['Alpha100'] = '''
class Alpha100(Factor):
    def calculate(self, factors):
        close = factors['close']
        high = factors['high']
        low = factors['low']
        volume = factors['volume']
        adv20 = ADV(volume, 20)
        clv = ((close - low) - (high - close)) / (high - low + 1e-10)
        clv_vol = RANK(clv * volume)
        clv_neutral = IND_DEMEAN(clv_vol)
        clv_neutral = IND_DEMEAN(clv_neutral)
        part1 = 1.5 * SCALE(clv_neutral)
        corr_part = CORRELATION(close, RANK(adv20), 5) - RANK(TS_ARGMIN(close, 30))
        corr_neutral = IND_DEMEAN(corr_part)
        part2 = SCALE(corr_neutral)
        return -1 * (part1 - part2) * (volume / adv20)
'''


# ============================================================================
# GTJA191 (15 factors)
# ============================================================================

GTJA_DEFINITIONS: dict[str, str] = {}

GTJA_DEFINITIONS['GTJA002'] = '''
class GTJA002(Factor):
    def calculate(self, factors):
        close = factors['close']
        high = factors['high']
        low = factors['low']
        ad_intensity = ((close - low) - (high - close)) / (high - low)
        return -1 * DELTA(ad_intensity, 1)
'''

GTJA_DEFINITIONS['GTJA048'] = '''
class GTJA048(Factor):
    def calculate(self, factors):
        close = factors['close']
        volume = factors['volume']
        d1 = SIGN(close - DELAY(close, 1))
        d2 = SIGN(DELAY(close, 1) - DELAY(close, 2))
        d3 = SIGN(DELAY(close, 2) - DELAY(close, 3))
        sum_signs = d1 + d2 + d3
        vol_ratio = SUM(volume, 5) / (SUM(volume, 20) + 1e-8)
        return -1 * RANK(sum_signs) * vol_ratio
'''

GTJA_DEFINITIONS['GTJA054'] = '''
class GTJA054(Factor):
    def calculate(self, factors):
        close = factors['close']
        open_ = factors['open']
        body = close - open_
        std10 = STDDEV(ABS(body), 10)
        corr10 = CORRELATION(close, open_, 10)
        return -1 * RANK(std10 + body + corr10)
'''

GTJA_DEFINITIONS['GTJA069'] = '''
class GTJA069(Factor):
    def calculate(self, factors):
        open_ = factors['open']
        high = factors['high']
        low = factors['low']
        delay_open = DELAY(open_, 1)
        h_o = high - open_
        o_do = open_ - delay_open
        o_l = open_ - low
        dtm = IF(open_ <= delay_open, 0, IF(h_o > o_do, h_o, o_do))
        dbm = IF(open_ >= delay_open, 0, IF(o_l > o_do, o_l, o_do))
        sum_dtm = SUM(dtm, 20)
        sum_dbm = SUM(dbm, 20)
        diff = sum_dtm - sum_dbm
        cond_gt = IF(sum_dtm > sum_dbm, diff / (sum_dtm + 1e-8), diff / (sum_dbm + 1e-8))
        res = IF(sum_dtm == sum_dbm, 0, cond_gt)
        return res
'''

GTJA_DEFINITIONS['GTJA084'] = '''
class GTJA084(Factor):
    def calculate(self, factors):
        close = factors['close']
        volume = factors['volume']
        delay1 = DELAY(close, 1)
        res = IF(close > delay1, volume, IF(close < delay1, -volume, 0))
        return SUM(res, 20)
'''

GTJA_DEFINITIONS['GTJA112'] = '''
class GTJA112(Factor):
    def calculate(self, factors):
        close = factors['close']
        delay1 = DELAY(close, 1)
        diff = close - delay1
        up = IF(diff > 0, diff, 0)
        dw = IF(diff < 0, ABS(diff), 0)
        sum_up = SUM(up, 12)
        sum_dw = SUM(dw, 12)
        return ((sum_up - sum_dw) / (sum_up + sum_dw + 1e-8)) * 100
'''

GTJA_DEFINITIONS['GTJA116'] = '''
class GTJA116(Factor):
    def calculate(self, factors):
        close = factors['close']
        return SLOPE(close, 20)
'''

GTJA_DEFINITIONS['GTJA124'] = '''
class GTJA124(Factor):
    def calculate(self, factors):
        close = factors['close']
        volume = factors['volume']
        amount = factors['amount']
        vwap = amount / (volume + 1e-8)
        diff = close - vwap
        den = DECAYLINEAR(RANK(TS_MAX(close, 30)), 2)
        return diff / (den + 1e-8)
'''

GTJA_DEFINITIONS['GTJA129'] = '''
class GTJA129(Factor):
    def calculate(self, factors):
        close = factors['close']
        diff = close - DELAY(close, 1)
        down_move = IF(diff < 0, ABS(diff), 0)
        return SUM(down_move, 12)
'''

GTJA_DEFINITIONS['GTJA137'] = '''
class GTJA137(Factor):
    def calculate(self, factors):
        close = factors['close']
        open_ = factors['open']
        high = factors['high']
        low = factors['low']
        delay_c = DELAY(close, 1)
        delay_o = DELAY(open_, 1)
        num = 16 * (close - delay_c + (close - open_)/2 + delay_c - delay_o)
        max_h_c = ABS(high - delay_c)
        max_l_c = ABS(low - delay_c)
        max_hl = IF(max_h_c > max_l_c, max_h_c, max_l_c)
        den = max_hl + (max_hl / 2) + (ABS(delay_c - delay_o) / 4) + 1e-8
        return (num / den) * max_hl
'''

GTJA_DEFINITIONS['GTJA157'] = '''
class GTJA157(Factor):
    def calculate(self, factors):
        close = factors['close']
        ret = RETURNS(close, 1)
        base_delta = -1 * RANK(DELTA(close - 1, 5))
        core = TS_MIN(RANK(base_delta), 2)
        log_core = LOG(core + 1e-8)
        part_1 = IF(RANK(log_core) < 5, RANK(log_core), 5)
        part_2 = TS_RANK(DELAY(-1 * ret, 6), 5)
        return part_1 + part_2
'''

GTJA_DEFINITIONS['GTJA165'] = '''
class GTJA165(Factor):
    def calculate(self, factors):
        close = factors['close']
        ma48 = SUM(close, 48) / 48
        resid = close - ma48
        cumsum_resid = SUM(resid, 48)
        r_range = TS_MAX(cumsum_resid, 48) - TS_MIN(cumsum_resid, 48)
        s_std = STDDEV(close, 48)
        return r_range / (s_std + 1e-8)
'''

GTJA_DEFINITIONS['GTJA172'] = '''
class GTJA172(Factor):
    def calculate(self, factors):
        high = factors['high']
        low = factors['low']
        close = factors['close']
        delay_c = DELAY(close, 1)
        delay_h = DELAY(high, 1)
        delay_l = DELAY(low, 1)
        tr = IF(IF(high - low > ABS(high - delay_c), high - low, ABS(high - delay_c)) > ABS(low - delay_c),
                IF(high - low > ABS(high - delay_c), high - low, ABS(high - delay_c)), ABS(low - delay_c))
        hd = high - delay_h
        ld = delay_l - low
        dm_plus = IF((hd > 0) & (hd > ld), hd, 0)
        dm_minus = IF((ld > 0) & (ld > hd), ld, 0)
        di_plus = (SUM(dm_plus, 14) / (SUM(tr, 14) + 1e-8)) * 100
        di_minus = (SUM(dm_minus, 14) / (SUM(tr, 14) + 1e-8)) * 100
        dx = ABS(di_minus - di_plus) / (di_minus + di_plus + 1e-8) * 100
        return SUM(dx, 6) / 6
'''

GTJA_DEFINITIONS['GTJA179'] = '''
class GTJA179(Factor):
    def calculate(self, factors):
        low = factors['low']
        volume = factors['volume']
        amount = factors['amount']
        vwap = amount / (volume + 1e-8)
        part1 = RANK(CORRELATION(vwap, volume, 4))
        mean_vol50 = SUM(volume, 50) / 50
        part2 = RANK(CORRELATION(RANK(low), RANK(mean_vol50), 12))
        return part1 * part2
'''

GTJA_DEFINITIONS['GTJA183'] = '''
class GTJA183(Factor):
    def calculate(self, factors):
        close = factors['close']
        ma24 = SUM(close, 24) / 24
        resid = close - ma24
        cumsum_resid = SUM(resid, 24)
        r_range = TS_MAX(cumsum_resid, 24) - TS_MIN(cumsum_resid, 24)
        s_std = STDDEV(close, 24)
        return r_range / (s_std + 1e-8)
'''


# ============================================================================
# Custom CF (12 factors)
# ============================================================================

CF_DEFINITIONS: dict[str, str] = {}

CF_DEFINITIONS['CF103'] = '''
class CF103(Factor):
    def calculate(self, factors):
        pe = factors['pe']
        z = (TS_MEAN(pe, 20) - pe) / (STDDEV(pe, 20) + 1e-8)
        return RANK(z)
'''

CF_DEFINITIONS['CF105'] = '''
class CF105(Factor):
    def calculate(self, factors):
        close, high, pe, pb = factors['close'], factors['high'], factors['pe'], factors['pb']
        graham = 1.0 / (pe.clip(lower=0.01) * pb.clip(lower=0.01) + 1e-8)
        dd = TS_MAX(high, 60) / (close + 1e-8)
        return RANK(graham) * RANK(dd)
'''

CF_DEFINITIONS['CF106'] = '''
class CF106(Factor):
    def calculate(self, factors):
        close, pb, amount = factors['close'], factors['pb'], factors['amount']
        bp = 1.0 / (pb.clip(lower=0.01) + 1e-8)
        return RANK(bp) * RANK(-1.0 * CORRELATION(amount, close, 20))
'''

CF_DEFINITIONS['CF122'] = '''
class CF122(Factor):
    def calculate(self, factors):
        close, high = factors['close'], factors['high']
        return RANK((TS_MAX(high, 10) - close) / (close + 1e-8))
'''

CF_DEFINITIONS['CF124'] = '''
class CF124(Factor):
    def calculate(self, factors):
        high, low = factors['high'], factors['low']
        rng = high - low
        return RANK(-1.0 * rng / (TS_MEAN(rng, 10) + 1e-8))
'''

CF_DEFINITIONS['CF128'] = '''
class CF128(Factor):
    def calculate(self, factors):
        close = factors['close']
        return RANK(-1.0 * DELTA(close, 5) / (STDDEV(close, 15) + 0.001))
'''

CF_DEFINITIONS['CF130'] = '''
class CF130(Factor):
    def calculate(self, factors):
        close = factors['close']
        return RANK(DELTA(close, 20) / (STDDEV(close, 20) + 0.001))
'''

CF_DEFINITIONS['CF132'] = '''
class CF132(Factor):
    def calculate(self, factors):
        pb = factors['pb']
        amount, volume = factors['amount'], factors['volume']
        vwap = amount / (volume + 1e-8)
        bp = 1.0 / (pb.clip(lower=0.01) + 1e-8)
        return RANK(bp / (STDDEV(vwap, 20) + 0.001))
'''

CF_DEFINITIONS['CF150'] = '''
class CF150(Factor):
    def calculate(self, factors):
        high, low = factors['high'], factors['low']
        amount, volume = factors['amount'], factors['volume']
        vwap = amount / (volume + 1e-8)
        return RANK(-1.0 * TS_MEAN(high - low, 20) / (TS_MEAN(vwap, 20) + 0.001))
'''

CF_DEFINITIONS['CF165'] = '''
class CF165(Factor):
    def calculate(self, factors):
        close = factors['close']
        return RANK(-1.0 * (close / (DELAY(close, 60) + 1e-8) - 1.0))
'''

CF_DEFINITIONS['CF171'] = '''
class CF171(Factor):
    def calculate(self, factors):
        close, open_ = factors['close'], factors['open']
        gap_up = SIGN(open_ - DELAY(close, 1))
        close_down = SIGN(open_ - close)
        return RANK(SUM(gap_up * close_down, 10))
'''

CF_DEFINITIONS['CF177'] = '''
class CF177(Factor):
    def calculate(self, factors):
        close = factors['close']
        ret = DELTA(close, 1) / (DELAY(close, 1) + 1e-8)
        near_ceil = SUM(IF(ret > 0.05, 1.0, 0.0), 10)
        near_floor = SUM(IF(ret < -0.05, 1.0, 0.0), 10)
        return RANK(near_floor - near_ceil)
'''


# ============================================================================
# Fundamental (3 factors)
# ============================================================================

FUND_DEFINITIONS: dict[str, str] = {}

FUND_DEFINITIONS['Fund201'] = '''
class Fund201(Factor):
    def calculate(self, factors):
        pe = factors['pe']
        ey = 1.0 / (pe.clip(lower=0.1) + 1e-8)
        return RANK(ey)
'''

FUND_DEFINITIONS['Fund208'] = '''
class Fund208(Factor):
    def calculate(self, factors):
        close = factors['close']
        volume = factors['volume']
        ret = close / DELAY(close, 1) - 1
        dollar_vol = volume * close
        amihud = ret.abs() / (dollar_vol.clip(lower=1.0))
        amihud_avg = SUM(amihud, 20) / 20
        return -1 * RANK(amihud_avg)
'''

FUND_DEFINITIONS['Fund212'] = '''
class Fund212(Factor):
    def calculate(self, factors):
        pe = factors['pe']
        close = factors['close']
        ey = 1.0 / (pe.clip(lower=0.1) + 1e-8)
        val_rank = RANK(ey)
        ret_20 = close / DELAY(close, 20) - 1
        mom_rank = RANK(ret_20)
        return val_rank * mom_rank
'''


# ============================================================================
# Registry: all 47 factors
# ============================================================================

ALL_DEFINITIONS: dict[str, str] = {}
ALL_DEFINITIONS.update(ALPHA_DEFINITIONS)
ALL_DEFINITIONS.update(GTJA_DEFINITIONS)
ALL_DEFINITIONS.update(CF_DEFINITIONS)
ALL_DEFINITIONS.update(FUND_DEFINITIONS)

# Factor metadata for UI/reporting
FACTOR_FAMILIES: dict[str, str] = {}
for name in ALPHA_DEFINITIONS:
    FACTOR_FAMILIES[name] = 'alpha101'
for name in GTJA_DEFINITIONS:
    FACTOR_FAMILIES[name] = 'gtja191'
for name in CF_DEFINITIONS:
    FACTOR_FAMILIES[name] = 'custom_cf'
for name in FUND_DEFINITIONS:
    FACTOR_FAMILIES[name] = 'fundamental'

# Factors that require amount/vwap — will have insufficient_history for backfill
VWAP_FACTORS = {
    'Alpha011', 'Alpha025', 'Alpha061', 'Alpha067', 'Alpha069', 'Alpha086',
    'Alpha094', 'Alpha096', 'Alpha100',
    'GTJA124', 'GTJA179',
    'CF106', 'CF132', 'CF150',
}
