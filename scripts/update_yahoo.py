#!/usr/bin/env python3
"""只從 Yahoo 抓配息，合併進 dividends.json（其他網站一律不用）。
台股 00919／00878／0056：Yahoo 奇摩股市（tw.stock.yahoo.com）頁面內嵌的最新一期股利（除息日、發放日、每股現金股利）。
美股 VOO／QQQM：Yahoo Finance chart API 的配息事件（除息日、每股金額；Yahoo 沒有發放日，依慣例估算，officialPay=false）。
規則：同一除息日視為同一筆，已有就更新、沒有就新增；金額未公告的預定項目（amount=null）在日期相近（14 天內）時被補上。
抓不到或格式變了就不動檔案，絕不清空。"""
import json, re, urllib.request, datetime

TW = ['00919', '00878', '0056']
US = ['VOO', 'QQQM']
TW_URL = 'https://tw.stock.yahoo.com/quote/{}.TW/dividend'
US_URL = 'https://finance.yahoo.com/quote/{}/history/?filter=div'
US_API = 'https://query1.finance.yahoo.com/v8/finance/chart/{}?range=1y&interval=1d&events=div'
PAY_LAG = {'VOO': 2, 'QQQM': 4}   # 美股發放日估算：除息日後幾天（依歷史慣例）
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36'
LATEST = re.compile(r'"latestDividend":\{[^{}]*"exDividend":\{"cash":"(\d+(?:\.\d+)?)","cashPayDate":"(\d{4}-\d{2}-\d{2})[^"]*"[^{}]*?"date":"(\d{4}-\d{2}-\d{2})')
US_NOTE = 'Yahoo 沒有發放日，發放日為依慣例估算'

def get(url):
    req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept-Language': 'zh-TW,zh;q=0.9'})
    return urllib.request.urlopen(req, timeout=30).read().decode('utf-8', 'replace')

def tw_rows(raw):
    m = LATEST.search(raw)
    if not m: return []
    amt, pay, ex = float(m.group(1)), m.group(2), m.group(3)
    return [{'ex': ex, 'pay': pay, 'amount': amt}] if 0 < amt < 10 and pay >= ex else []

def us_rows(sym):
    d = json.loads(get(US_API.format(sym)))
    ev = ((d['chart']['result'] or [{}])[0].get('events') or {}).get('dividends') or {}
    rows = []
    for v in ev.values():
        ex = datetime.datetime.fromtimestamp(v['date'], datetime.timezone.utc).date()
        amt = round(float(v['amount']), 5)
        if 0 < amt < 50:
            rows.append({'ex': ex.isoformat(), 'pay': (ex + datetime.timedelta(days=PAY_LAG.get(sym, 3))).isoformat(), 'amount': amt})
    return sorted(rows, key=lambda r: r['ex'], reverse=True)

def dd(a, b):
    return abs((datetime.date.fromisoformat(a) - datetime.date.fromisoformat(b)).days)

def merge(lst, rows, src, tw):
    """tw=True：Yahoo 有列發放日，發放日與金額都以 Yahoo 為準；tw=False（美股）：Yahoo 只有除息日與金額。"""
    changed = []
    cutoff = (datetime.date.today() - datetime.timedelta(days=120)).isoformat()
    for r in rows:
        cur = next((x for x in lst if x.get('ex') == r['ex']), None)
        new = cur is None
        if new:
            if not tw and r['ex'] < cutoff: continue          # 美股太舊的歷史不補
            cur = next((x for x in lst if not x.get('amount') and x.get('ex') and dd(x['ex'], r['ex']) <= 14), None)   # 補上預定項目
            if cur is None:
                cur = {'ex': r['ex'], 'pay': None, 'amount': None, 'officialPay': False, 'amountEstimated': False, 'sources': []}
                lst.append(cur); tag = '新增'
            else:
                cur['ex'] = r['ex']; tag = '補上金額'
        else:
            tag = '更新'
        before = (cur.get('pay'), cur.get('amount'), cur.get('officialPay'), tuple(cur.get('sources', [])))
        cur['amount'] = r['amount']; cur['amountEstimated'] = False; cur['sources'] = [src]
        if tw:
            cur['pay'] = r['pay']; cur['officialPay'] = True; cur.pop('note', None)
        elif not cur.get('pay'):
            cur['pay'] = r['pay']; cur['officialPay'] = False; cur['note'] = US_NOTE   # 已有發放日的不用估算值蓋掉
        if before != (cur.get('pay'), cur.get('amount'), cur.get('officialPay'), tuple(cur['sources'])):
            changed.append((r['ex'], tag))
    lst.sort(key=lambda x: x.get('ex', ''), reverse=True)
    return changed

def main():
    path = 'dividends.json'
    data = json.load(open(path, encoding='utf-8'))
    changed = []
    for code in TW:
        try: raw = get(TW_URL.format(code))
        except Exception as e:
            print(code, '抓取失敗', e); continue
        rows = tw_rows(raw)
        print(code, '解析到', len(rows), '筆', rows)
        if not rows:
            print(code, '解析不到，頁面格式可能變了'); continue
        changed += [(code,) + c for c in merge(data['items'].setdefault(code, []), rows, TW_URL.format(code), True)]
    for sym in US:
        try: rows = us_rows(sym)
        except Exception as e:
            print(sym, '抓取失敗', e); continue
        print(sym, '解析到', len(rows), '筆', rows[:2])
        if not rows: continue
        changed += [(sym,) + c for c in merge(data['items'].setdefault(sym, []), rows, US_URL.format(sym), False)]
    if not changed:
        print('沒有變動'); return
    data['updatedAt'] = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).isoformat(timespec='seconds')
    json.dump(data, open(path, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    open(path, 'a').write('\n')
    print('變動：', changed)

if __name__ == '__main__':
    main()
