"""Aggregate anonymized daily observations. Unknown amounts stay unknown."""
import argparse
import json
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from math import isfinite
from statistics import median


def summarize_week(rows):
    if len(rows) != 7 or not rows[0].get('release'):
        raise ValueError('需要同一候选版连续七天记录')
    start = date.fromisoformat(rows[0]['date'])
    for offset, row in enumerate(rows):
        if row['release'] != rows[0]['release'] or date.fromisoformat(row['date']) != start + timedelta(days=offset):
            raise ValueError('换版、缺日或日期重复，请重新核对窗口')
        if not row['currency'] or row['currency'] != rows[0]['currency']:
            raise ValueError('不能跨币种合计')
        for field in ('views','worth','saves','duplicates','requests','tokens'):
            if type(row[field]) is not int or row[field] < 0:
                raise ValueError(field)
        if max(row['worth'],row['duplicates'],row['saves']) > row['views']:
            raise ValueError('分子超过浏览数')
        if not row['decisions_ms'] or any(type(v) not in (int,float) or not isfinite(v) or v < 0
                                           for v in row['decisions_ms']):
            raise ValueError('缺少有效判断耗时')

    def total(key):
        return sum(row[key] for row in rows)

    def amount(key):
        if any(r.get(key) is None for r in rows):
            return None
        values = [Decimal(str(r[key])) for r in rows]
        if any(not v.is_finite() or v < 0 for v in values):
            raise ValueError(key)
        return str(sum(values))

    errors = {}
    for category in ('translation','summary','discussion','events'):
        pairs = [r['errors'].get(category) for r in rows]
        if any(p is None for p in pairs):
            errors[category] = None
            continue
        if any(not 0 <= a <= b for a,b in pairs):
            raise ValueError(category)
        n = sum(b for _,b in pairs)
        errors[category] = [sum(a for a,_ in pairs),n] if n else None
    amounts = {k:amount(k) for k in ('paid','credit','pending','estimated')}
    if amounts['paid'] is None or amounts['estimated'] is None:
        difference = None
    else:
        difference = str(Decimal(amounts['paid']) - Decimal(amounts['estimated']))
    return dict(release=rows[0]['release'], currency=rows[0]['currency'],
                median_ms=median(t for row in rows for t in row['decisions_ms']),
                requests=total('requests'), tokens=total('tokens'), errors=errors,
                **{k:[total(k), total('views')] if total('views') else None
                   for k in ('duplicates','saves','worth')},
                **amounts, paid_minus_estimated=difference,
                missing_review_days=[r['date'] for r in rows if any(
                    not r.get(k) for k in ('comment_basis','reason','review'))])


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('week',type=Path)
    args = parser.parse_args()
    print(json.dumps(summarize_week(json.loads(args.week.read_text())),ensure_ascii=False,indent=2))
