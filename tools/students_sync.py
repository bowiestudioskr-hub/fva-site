#!/usr/bin/env python3
"""피바 수강생 명단 자동 정리.
어사이드(CDP 9330)에 로그인된 스마트스토어센터에서 주문을 읽어 「피바 수강생 명단(자동)」 시트의 탭을 다시 쓴다.
손으로 쓰는 수강생 리스트(MASTER/BASIC/PRO) 시트는 건드리지 않는다.
  --dry       시트에 쓰지 않고 탭별 줄 수만 출력
  --selftest  분류 규칙 자체 검사
연락처는 주문 상세에만 있고 구매확정 뒤에는 네이버가 가린다. 그래서 확정 전 주문만 한 건씩 열어 읽고 로컬에 기억해 둔다
(매일 돌아야 새 수강생 연락처가 남는다. 이미 확정된 옛 주문의 연락처는 못 채운다).
"""
import asyncio, json, os, re, sys, time, urllib.request
HOME = os.path.expanduser('~/Library/Application Support/fva')
WEBAPP = 'https://script.google.com/macros/s/AKfycbxqfl5-FKkosbDsSJ7dbYBQH0TyEO61uWk_2xv2JZCySl4YugrHdUr2d9xyOl9-OkUw/exec'
PORT, MERCHANT, PHONE_DAYS, WINDOWS = 9330, '511264617', 180, 4      # 180일 x 4 = 2년(셀러센터가 보여주는 한도)
COURSE = {'12653524153': ('MASTER', '포트폴리오 워크샵'), '12653199616': ('MASTER', '기획·연출 이론'),
          '12653512698': ('MASTER', '비주얼 디렉팅'), '13725425855': ('BASIC', 'BASIC'),
          '13819797024': ('PRO', 'PRO CLASS'), '12653596398': ('연장결제', '연장결제'), '9069552448': ('MASTER', '수강권')}   # 9069552448 = 7~14기 옛 수강권 상품
STATUS = {'PURCHASE_DECIDED': '구매확정', 'DELIVERED': '결제완료', 'DELIVERING': '결제완료', 'PAYED': '결제완료',
          'CANCELED': '취소', 'RETURNED': '환불', 'CANCELED_BY_NOPAYMENT': '미결제 취소', 'PAYMENT_WAITING': '입금 대기'}
HEAD = ['기수', '반', '이름', '연락처', '과정', '결제일', '상태', '상품주문번호']
QUERY = '''query q($dateRange_from:String,$dateRange_to:String,$merchantNo:String!,$paging_page:Int,$paging_size:Int,$serviceType:String!,$rangeType:RangeType,$sellerOrderSearchTypes:[SellerOrderSearchType]!){
 orderStatusList: orderStatus_ForOrderStatus(dateRange_from:$dateRange_from,dateRange_to:$dateRange_to,merchantNo:$merchantNo,paging_page:$paging_page,paging_size:$paging_size,serviceType:$serviceType,rangeType:$rangeType,sellerOrderSearchTypes:$sellerOrderSearchTypes){
  elements{orderDateTime orderMemberName orderNo productNo productOrderNo productOptionContents productOrderStatus claimStatus productName}
  pagination{totalElements page totalPages}}}'''
JS_LIST = '''(async()=>{const out=[];const now=Date.now();
 for(let i=0;i<%d;i++){const to=now-i*180*864e5,from=to-180*864e5+1;
  for(let p=1;p<30;p++){const r=await fetch('/o/v3/graphql',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({query:%s,variables:{merchantNo:'%s',serviceType:'MP',rangeType:'PAY_COMPLETED',dateRange_from:String(from),dateRange_to:String(to),paging_page:p,paging_size:300,sellerOrderSearchTypes:['NORMAL_ORDER','GIFTING','TODAY_DISPATCH','PRE_ORDER','SUBSCRIPTION','RENTAL','ARRIVAL_GUARANTEE']}})});
   if(!r.ok) return {err:'HTTP '+r.status+' '+location.href.slice(0,80)};
   const j=await r.json(); if(!j.data||!j.data.orderStatusList) return {err:JSON.stringify(j).slice(0,200)};
   const L=j.data.orderStatusList; out.push(...L.elements); if(p>=L.pagination.totalPages)break;}}
 return {rows:out}})()''' % (WINDOWS, json.dumps(QUERY), MERCHANT)
JS_PHONE = '''(async()=>{const out={};for(const no of %s){
  const r=await fetch('/o/v3/manage/order/popup/'+no+'/productOrderDetail'); if(!r.ok){out[no]=null;continue}
  const d=new DOMParser().parseFromString(await r.text(),'text/html');
  const th=[...d.querySelectorAll('th')].find(t=>t.textContent.replace(/\\s+/g,'')==='연락처1');
  out[no]=th&&th.nextElementSibling?th.nextElementSibling.textContent.replace(/\\s+/g,''):null;
  await new Promise(r=>setTimeout(r,350));}
 return out})()'''

def classify(o):
    """주문 한 건 → (탭, 줄 앞부분[기수, 반, 과정])"""
    tab, course = COURSE.get(str(o['productNo']), ('기타', (o.get('productName') or '')[:30]))
    # 옵션은 「수강요일 선택: 21기 금요일 저녁반」 또는 옛 상품의 「수강기간 선택: 3개월 풀코스권 / 수강요일 선택: 토요일 점심반」
    opts = dict((p.split(':', 1) + [''])[:2] for p in (o.get('productOptionContents') or '').split(' / ') if p.strip())
    opts = {k.strip(): v.strip() for k, v in opts.items()}
    opt = opts.pop('수강요일 선택', '')
    if opts: course = ' '.join(opts.values())               # 옛 상품은 수강기간이 과정 구분
    m = re.match(r'(\d+기)\s*(.*)', opt)
    gen, cls = (m.group(1), m.group(2)) if m else ('', opt)
    if not gen:
        m = re.search(r'(\d+기)', o.get('productName') or '')
        gen = m.group(1) if m else ''
    if (STATUS.get(o['productOrderStatus'], '') in ('취소', '환불', '미결제 취소')) or o.get('claimStatus'):
        tab = '취소·환불'
    return tab, [gen, cls, course]

def build(rows, phones):
    tabs = {k: [] for k in ('MASTER', 'BASIC', 'PRO', '연장결제', '기타', '취소·환불')}
    seen = set()
    for o in rows:
        if o['productOrderNo'] in seen: continue           # 기간 경계에서 두 번 잡힌 주문
        seen.add(o['productOrderNo'])
        tab, (gen, cls, course) = classify(o)
        day = time.strftime('%Y-%m-%d', time.localtime(int(o['orderDateTime']) / 1000))
        st = STATUS.get(o['productOrderStatus'], o['productOrderStatus'])
        tabs[tab].append([gen, cls, o.get('orderMemberName') or '', phones.get(o['productOrderNo']) or '', course, day, st, o['productOrderNo']])
    num = lambda g: int(re.sub(r'\D', '', g) or 0)
    for t in tabs.values(): t.sort(key=lambda r: (-num(r[0]), r[1], r[5]) if r[0] else (0, r[1], r[5]), reverse=False)
    for name in ('BASIC', 'PRO', '기타', '취소·환불'): tabs[name].sort(key=lambda r: r[5], reverse=True)   # 기수가 없는 탭은 최근 결제 먼저
    return {k: [HEAD] + v for k, v in tabs.items()}

async def cdp(jobs):
    """뒤 탭을 하나 열어 jobs(각각 js 문자열을 받아 결과를 돌려주는 호출)를 차례로 실행."""
    import websockets
    v = json.load(urllib.request.urlopen(f'http://127.0.0.1:{PORT}/json/version', timeout=5))
    async with websockets.connect(v['webSocketDebuggerUrl'], max_size=None) as ws:
        n = [0]
        async def call(method, params=None, sid=None, timeout=240):
            n[0] += 1; i = n[0]; m = {'id': i, 'method': method, 'params': params or {}}
            if sid: m['sessionId'] = sid
            await ws.send(json.dumps(m))
            while True:
                r = json.loads(await asyncio.wait_for(ws.recv(), timeout))
                if r.get('id') == i: return r.get('result', {})
        tid = (await call('Target.createTarget', {'url': 'https://sell.smartstore.naver.com/o/v3/iframe/manage/order', 'background': True}))['targetId']
        try:
            sid = (await call('Target.attachToTarget', {'targetId': tid, 'flatten': True}))['sessionId']
            await asyncio.sleep(8)
            async def run(js):
                r = await call('Runtime.evaluate', {'expression': js, 'awaitPromise': True, 'returnByValue': True}, sid)
                return r.get('result', {}).get('value')
            return await jobs(run)
        finally:
            await call('Target.closeTarget', {'targetId': tid})

def selftest():
    o = lambda **k: dict({'productNo': '12653524153', 'productOrderNo': '1', 'orderDateTime': '1796658915261', 'productOrderStatus': 'PURCHASE_DECIDED', 'claimStatus': None, 'productName': 'x', 'orderMemberName': '홍'}, **k)
    assert classify(o(productOptionContents='수강요일 선택: 21기 금요일 저녁반 (19:00-21:00)')) == ('MASTER', ['21기', '금요일 저녁반 (19:00-21:00)', '포트폴리오 워크샵'])
    assert classify(o(productNo='13725425855', productOptionContents='수강요일 선택: 주말반 (토 13:30-16:30)')) == ('BASIC', ['', '주말반 (토 13:30-16:30)', 'BASIC'])
    assert classify(o(productNo='12653596398', productOptionContents=None, productName='[수강생 전용] 17기 연장결제'))[1][0] == '17기'
    assert classify(o(productOrderStatus='RETURNED', claimStatus='RETURN_DONE'))[0] == '취소·환불'
    assert classify(o(productNo='999', productOptionContents=None))[0] == '기타'
    assert classify(o(productNo='9069552448', productName='피바 아카데미 9기 수강권', productOptionContents='수강기간 선택: 1개월권 (4회) / 수강요일 선택: 토요일 점심반 (13:00-15:00)')) == ('MASTER', ['9기', '토요일 점심반 (13:00-15:00)', '1개월권 (4회)'])
    t = build([o(productOptionContents='수강요일 선택: 9기 A'), o(productOptionContents='수강요일 선택: 9기 A'), o(productOrderNo='2', productOptionContents='수강요일 선택: 21기 B')], {'2': '010'})
    assert [r[0] for r in t['MASTER']] == ['기수', '21기', '9기'] and t['MASTER'][1][3] == '010'
    print('자체 검사 통과')

def main():
    if '--selftest' in sys.argv: return selftest()
    dry = '--dry' in sys.argv
    cache_path = os.path.join(HOME, 'students_phones.json')
    phones = json.load(open(cache_path)) if os.path.exists(cache_path) else {}
    async def jobs(run):
        got = await run(JS_LIST)
        if not got or 'rows' not in got: raise SystemExit('주문을 못 읽음(스마트스토어센터 로그인이 풀렸을 수 있음): ' + str(got)[:200])
        rows = got['rows']
        limit = (time.time() - PHONE_DAYS * 86400) * 1000
        need = [o['productOrderNo'] for o in rows if int(o['orderDateTime']) > limit and o['productOrderNo'] not in phones and classify(o)[0] != '취소·환불'
                and o['productOrderStatus'] != 'PURCHASE_DECIDED']   # 구매확정 뒤엔 네이버가 연락처를 가려서 열어도 없다
        need = list(dict.fromkeys(need))[:150]              # 한 번에 너무 많이 열지 않는다. 남으면 다음 날 이어서.
        if need and not dry:
            new = await run(JS_PHONE % json.dumps(need)) or {}
            phones.update({k: v for k, v in new.items() if v})
        return rows, len(need)
    try: rows, asked = asyncio.run(cdp(jobs))
    except (OSError, urllib.error.URLError) as e: raise SystemExit(f'어사이드가 꺼져 있어 건너뜀: {e}')
    if not rows: raise SystemExit('주문 0건 — 이상해서 시트를 건드리지 않음')
    tabs = build(rows, phones)
    print(time.strftime('%Y-%m-%d %H:%M'), '주문', len(rows), '· 연락처 새로 읽음', 0 if dry else asked, '·', ' '.join(f'{k} {len(v)-1}' for k, v in tabs.items()))
    if dry: return
    fd = os.open(cache_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w') as f: json.dump(phones, f)
    body = json.dumps({'key': open(os.path.join(HOME, 'students_key')).read().strip(), 'tabs': tabs}).encode()
    r = urllib.request.urlopen(urllib.request.Request(WEBAPP, body, {'Content-Type': 'text/plain'}), timeout=180).read().decode()
    res = json.loads(r)
    if not res.get('ok'): raise SystemExit('시트 쓰기 실패: ' + r[:200])
    print('  →', res['시트'])

if __name__ == '__main__': main()
