#!/usr/bin/env python3
"""피바 수강생 리스트 자동 입력.
어사이드(CDP 9330)에 로그인된 스마트스토어센터에서 주문을 읽어, 손으로 쓰는 수강생 리스트 시트(MASTER / BASIC / PRO)에
  1) 새 주문만 맨 아래에 한 줄씩 덧붙이고(기존 줄은 건드리지 않는다)
  2) 환불·취소가 생기면 그 사람 줄에 「환불 MM/DD」만 적는다.
  --dry       시트에 쓰지 않고 무엇을 넣을지만 출력(이름은 가려서)
  --selftest  규칙 자체 검사
네이버는 구매확정된 주문의 이름 가운데 글자와 연락처를 가린다. 그래서 하루 여러 번 돌면서 확정 전에 읽어
로컬(students_seen.json)에 기억해 둔다. 자동으로 넣은 줄은 보충/특이사항 칸에 「* 자동입력, 결제 MM/DD」를 적는다(확인할 것이 있으면 뒤에 덧붙인다).
"""
import asyncio, json, os, re, sys, time, urllib.request
HOME = os.environ.get('FVA_HOME') or os.path.expanduser('~/Library/Application Support/fva')     # 서버에서는 FVA_HOME 으로 폴더를 정한다
WEBAPP = {   # 시트마다 묶어 둔 스크립트(자기 시트 하나만 접근). 소스: tools/students-script/
    'MASTER': 'https://script.google.com/macros/s/AKfycbx-GST6MTdzwjBrRZwoB2UmQkBNJj-3v7dIVUoEZTl7LIwfXdeZFBP1ytDWHXwW1sz-bA/exec',
    'BASIC': 'https://script.google.com/macros/s/AKfycbxV6cUZwiSQMibwlxRw9AwZI95laNUyg0i4QwxblTFUj9AxXx5MGZHf2P948ngYpyM/exec',
    'PRO': 'https://script.google.com/macros/s/AKfycbxwXIVBSwWGM4zFPFlsvnmWI3NM5JAhbTliWMffqEp6yWw6N-zrW3VMpJND8CN-zY5c/exec'}
FIRST_DAYS = 45          # 처음 돌릴 때는 최근 45일 주문만 「새 주문」 후보로 본다. 그 전 것은 이미 손으로 정리된 것으로 친다.
TERM = {'포트폴리오 워크샵': '3개월 풀코스', '비주얼 디렉팅': '2개월', '기획·연출 이론': '1개월'}   # 시트의 등록기간 표기
REFUND_COLOR = '#EA9999'
REFUND_COL = {'MASTER': 5, 'BASIC': 4, 'PRO': 4}   # 환불을 적는 칸. MASTER 는 기존 줄들이 「추가 연장」 칸에 「환불 2개월」처럼 적어 왔다
PORT, MERCHANT = 9330, '511264617'
# 1분마다 돌므로 평소엔 최근 180일만 읽고, 매시 정각 무렵과 --full 일 때만 2년(180일 x 4, 셀러센터 한도)을 다 읽는다
WINDOWS = 4 if '--full' in sys.argv or time.localtime().tm_min == 0 else 1
COURSE = {'12653524153': ('MASTER', '포트폴리오 워크샵'), '12653199616': ('MASTER', '기획·연출 이론'),
          '12653512698': ('MASTER', '비주얼 디렉팅'), '13725425855': ('BASIC', 'BASIC'),
          '13819797024': ('PRO', 'PRO CLASS'), '12653596398': ('연장결제', '연장결제'), '9069552448': ('MASTER', '수강권')}   # 9069552448 = 7~14기 옛 수강권 상품
STATUS = {'PURCHASE_DECIDED': '구매확정', 'DELIVERED': '결제완료', 'DELIVERING': '결제완료', 'PAYED': '결제완료',
          'CANCELED': '취소', 'RETURNED': '환불', 'CANCELED_BY_NOPAYMENT': '미결제 취소', 'PAYMENT_WAITING': '입금 대기'}
WAIT_SHIP = ('PAYED', 'PAYMENT_WAITING', 'DELIVERING')      # 아직 배송완료 전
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


def dead(o): return classify(o)[0] == '취소·환불'
def masked(n): return '*' in n
def same(a, b):
    """시트 이름 a 와 주문 이름 b 가 같은 사람으로 볼 만한가(b 는 가운데가 * 로 가려졌을 수 있다)."""
    b = b.strip()
    # 시트에는 「송수빈(노영신)」처럼 수강생(결제자)로 적힌 줄이 있다 → 괄호 안팎 이름 어느 쪽과 같아도 같은 사람
    for a in [p for p in re.split(r'[()（）/,\s]+', a) if p]:
        if a == b or ('*' in b and len(a) == len(b) and all(y == '*' or x == y for x, y in zip(a, b))): return True
    return False
def gen_of(cell): m = re.match(r'\d+기', cell.strip()); return m.group(0) if m else ''

def sheet_of(o):
    t = COURSE.get(str(o['productNo']), ('',))[0]
    return t if t in WEBAPP else None                       # 연장결제·모르는 상품은 넣지 않는다

def is_new(o): return str(o['productNo']) not in COURSE      # 코드에 없는 상품 = 새 클래스일 수 있음(12/13). 명단 시트는 없고 구매 문자만 보낸다

def new_orders(orders, seen, now_ms):
    """새 클래스 주문의 기록. → {주문번호: 기록}. 배송완료 뒤, 최근 45일 결제만. 취소되면 dead 로 바꿔 대기 문자를 막는다."""
    out = {}
    for o in orders:
        no = o['productOrderNo']
        if not is_new(o) or (no not in seen and (dead(o) or o['productOrderStatus'] in WAIT_SHIP or int(o['orderDateTime']) < now_ms - FIRST_DAYS * 864e5)): continue
        out[no] = {'name': o.get('orderMemberName') or '', 'tel': o.get('_tel') or '', 'dead': dead(o), 'in': False, 'sheet': 'NEW', 'paid': time.strftime('%m/%d', time.localtime(int(o['orderDateTime']) / 1000))}
    return out

def note_for(o, name, tel):
    """보충/특이사항 칸에 적는 표시: 「* 자동입력, 결제 11/25」 (+ 확인할 것이 있으면 덧붙임)"""
    day = time.strftime('%m/%d', time.localtime(int(o['orderDateTime']) / 1000))
    need = '이름·연락처 확인 필요' if masked(name) else ('' if tel else '연락처 확인 필요')
    return f'* 자동입력, 결제 {day}' + (', ' + need if need else '')

def row_for(o, name, tel, sheet, rows):
    """시트에 덧붙일 한 줄. rows = 그 시트의 지금 내용(반 표기를 맞추는 데 쓴다)."""
    _, (gen, cls, course) = classify(o)
    note = note_for(o, name, tel)
    if sheet == 'MASTER':
        # 「21기 금요일 저녁반 (19:00-21:00)」 → 「21기 금요일 19시반」
        m = re.match(r'(\S+요일)\s+\S+\s+\((\d+):', cls)
        ban = f'{gen} {m.group(1)} {int(m.group(2))}시반' if m else f'{gen} {cls}'.strip()
        return [name, tel, ban, TERM.get(course, course), '', note]
    # BASIC·PRO 는 주문에 기수가 없다 → 시트 맨 아래 줄의 기수를 따른다. 「평일반 (목 19:30-22:30)」 → 「2기 목요일」
    last = next((gen_of(r[2]) for r in reversed(rows) if len(r) > 2 and gen_of(r[2])), '')
    m = re.search(r'\(([월화수목금토일]+)', cls)
    day = (m.group(1) + '요일') if m and len(m.group(1)) == 1 else (m.group(1) + '반' if m else '')
    return [name, tel, f'{last} {day}'.strip(), '', note]

def find_row(rows, sheet, name, gen):
    """그 사람의 줄 번호들(1부터). MASTER 는 같은 기수 안에서만 찾는다."""
    return [i + 1 for i, r in enumerate(rows) if i and r and r[0].strip() and same(r[0], name)
            and (sheet != 'MASTER' or not gen or gen_of(r[2] if len(r) > 2 else '') == gen)]

def plan(orders, seen, sheets, now_ms, first):
    """무엇을 할지 계산만 한다. → (덧붙일 줄 {시트: [[주문번호, 줄]]}, 환불 표시 [[시트, 줄번호, 이름, 값, 주문번호]], 새 seen)"""
    add, marks, out = {k: [] for k in WEBAPP}, [], dict(seen)
    for o in sorted(orders, key=lambda o: int(o['orderDateTime'])):
        no, sheet = o['productOrderNo'], sheet_of(o)
        if not sheet: continue
        # 12/11 감독님: 결제만 하면 아직 넣지 않는다. 발송 처리되어 「배송완료」(또는 구매확정)가 된 뒤에 명단과 문자가 나간다.
        # 기록(seen)에도 안 남겨서, 발송 처리로 상태가 바뀌어 다시 들어오면 그때 새 주문으로 본다.
        if no not in seen and o['productOrderStatus'] in WAIT_SHIP: continue
        prev = seen.get(no) or {}
        name = prev.get('name') if prev.get('name') and not masked(prev['name']) else (o.get('orderMemberName') or '')
        tel = prev.get('tel') or o.get('_tel') or ''
        paid = time.strftime('%m/%d', time.localtime(int(o['orderDateTime']) / 1000))
        rec = {'name': name, 'tel': tel, 'dead': dead(o), 'in': prev.get('in', False), 'sheet': sheet, 'paid': prev.get('paid') or paid}
        gen = classify(o)[1][0]
        rows = sheets[sheet]
        payer = o.get('_payer') or prev.get('payer') or ''
        if payer: rec['payer'] = payer
        payer_rows = lambda: [h for h in find_row(rows, sheet, payer, gen) if rows[h - 1][0].strip() == payer] if payer else []      # 손으로 결제자 이름만 적어 둔 줄
        refunded = lambda h: h <= len(rows) and '환불' in ' '.join(rows[h - 1])
        # 같은 사람(같은 시트)의 다른 주문들 = 재주문 판단용
        others = [v for k, v in out.items() if k != no and isinstance(v, dict) and v.get('name') == name and v.get('sheet', sheet) == sheet and v.get('in')]
        if no not in seen:
            recent = int(o['orderDateTime']) > now_ms - FIRST_DAYS * 864e5
            if not dead(o) and (recent or not first):
                hit = find_row(rows + [r for _, r in add[sheet]], sheet, name, gen)
                hit += [h for h in payer_rows() if h not in hit]
                live = [h for h in hit if h > len(rows) or not refunded(h)]
                # 감독님이 손으로 먼저 적어 둔 줄이면(이 사람의 다른 주문 기록이 없고, 환불 아닌 줄이 있음) 새로 안 쓴다.
                # 그 밖(환불된 줄만 있음, 또는 이미 다른 주문이 있는 사람의 새 주문 = 재주문)은 맨 아래 새 줄.
                if live and not others: rec['in'] = True
                else: add[sheet].append([no, row_for(o, f'{name}({payer})' if payer else name, tel, sheet, rows)]); rec['in'] = True
        elif dead(o) and not prev.get('dead'):
            found = find_row(rows, sheet, name, gen)
            # 결제자 이름 줄은 수강생 줄이 아예 없고, 그 결제자 본인 이름의 살아 있는 주문도 없을 때만(부모님 본인 수강 줄을 잘못 건드리지 않게)
            if not found and not any(isinstance(v, dict) and v.get('name') == payer and not v.get('dead') for v in {**seen, **out}.values()): found = payer_rows()
            hit = [h for h in found if not refunded(h)]
            already = bool(found) and not hit
            if len(hit) > 1:    # 재주문 줄이 따로 있으면: 살아 있는 다른 주문의 「결제 MM/DD」가 적힌 줄은 빼고, 이 주문 결제일이 적힌 줄을 고른다
                keep = [h for h in hit if not any(v.get('paid') and not v.get('dead') and f"결제 {v['paid']}" in ' '.join(rows[h - 1]) for v in others)]
                mine = [h for h in keep if f"결제 {rec['paid']}" in ' '.join(rows[h - 1])]
                hit = mine if len(mine) == 1 else keep
            day = time.strftime('%m/%d %H:%M', time.localtime(int(o.get('_done') or now_ms) / 1000))     # 커머스API는 취소·반품 완료 시각을 준다. 셀러센터 화면에서 읽을 때는 없어서 알아챈 시각을 적는다
            if len(hit) == 1: marks.append([sheet, hit[0], rows[hit[0] - 1][0].strip(), f'환불 {day}', no])
            elif already and not any(not v.get('dead') for v in others): pass      # 사람이 이미 환불로 표시해 둠
            else: rec['dead'] = False; rec['환불미처리'] = len(hit)        # 줄을 하나로 못 집으면 건드리지 않고 다음에 다시 본다
        out[no] = rec
    return add, marks, out

def api_row(d):
    """커머스API 「상품 주문 상세 내역 조회」 한 건 → 셀러센터 화면에서 읽던 것과 같은 모양."""
    o, p = d.get('order') or {}, d.get('productOrder') or {}
    ms = lambda t: str(int(time.mktime(time.strptime(t[:19], '%Y-%m-%dT%H:%M:%S')) * 1000)) if t else '0'     # 서버 시간대는 한국(Asia/Seoul)으로 맞춘다
    # 12/11 감독님: 부모님이 결제하는 경우가 많다 → 이름·연락처는 수취인(수강생) 기준. 결제자가 다르면 시트에 「수강생(결제자)」로 적는다
    ship = p.get('shippingAddress') or {}
    payer, name = (o.get('ordererName') or '').strip(), (ship.get('name') or '').strip()
    tel = re.sub(r'\D', '', ship.get('tel1') or '') or re.sub(r'\D', '', o.get('ordererTel') or '')
    done = (d.get('cancel') or {}).get('cancelCompletedDate') or (d.get('return') or {}).get('returnCompletedDate') or ''
    return {'orderDateTime': ms(o.get('paymentDate') or o.get('orderDate')), 'orderMemberName': name or payer, '_payer': payer if name and name != payer else '', 'orderNo': o.get('orderId'),
            'productNo': str(p.get('productId') or ''), 'productOrderNo': str(p.get('productOrderId') or ''), 'productOptionContents': p.get('productOption') or '',
            'productOrderStatus': p.get('productOrderStatus'), 'claimStatus': p.get('claimStatus'), 'productName': p.get('productName') or '',
            '_tel': tel, '_done': ms(done) if done else ''}

def api_orders(cfg):
    """커머스API로 「마지막으로 본 뒤 바뀐 주문」만 읽는다. cfg = {id, secret}. 어디까지 봤는지는 students_cursor 에 적는다.
    ponytail: 한 번에 24시간·300건까지만 본다. 하루 넘게 서버가 멈췄다 켜지면 여러 번 돌면서 따라잡는다(2분마다 도니 금방)."""
    import base64, bcrypt, urllib.parse
    API = 'https://api.commerce.naver.com/external/v1'
    ts = str(int(time.time() * 1000))
    sign = base64.b64encode(bcrypt.hashpw(f"{cfg['id']}_{ts}".encode(), cfg['secret'].encode())).decode()
    def call(path, data=None, token=None, form=False):
        h = {'Authorization': 'Bearer ' + token} if token else {}
        if data is not None: h['Content-Type'] = 'application/x-www-form-urlencoded' if form else 'application/json'
        body = None if data is None else (urllib.parse.urlencode(data) if form else json.dumps(data)).encode()
        return json.loads(urllib.request.urlopen(urllib.request.Request(API + path, body, h), timeout=30).read().decode())
    tok_path = os.path.join(HOME, 'commerce_token.json')      # 토큰은 유효시간 동안 다시 쓴다(매번 새로 받지 않음)
    try: tk = json.load(open(tok_path))
    except (OSError, ValueError): tk = {}
    if tk.get('exp', 0) < time.time() + 120:
        r = call('/oauth2/token', {'client_id': cfg['id'], 'timestamp': ts, 'client_secret_sign': sign, 'grant_type': 'client_credentials', 'type': 'SELF'}, form=True)
        tk = {'token': r['access_token'], 'exp': time.time() + int(r.get('expires_in') or 3600)}
        fd = os.open(tok_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, 'w') as f: json.dump(tk, f)
    token = tk['token']
    cur_path = os.path.join(HOME, 'students_cursor')
    iso = lambda t: time.strftime('%Y-%m-%dT%H:%M:%S.000+09:00', time.localtime(t))
    start = float(open(cur_path).read()) if os.path.exists(cur_path) else time.time() - 86400
    end = min(int(time.time()) - 5, start + 86400)
    if end - start < 2: return [], (cur_path, start)      # 바로 앞에서 본 구간이면 건너뛴다(구간 시작=끝이면 네이버가 400으로 거절)
    try: got = call('/pay-order/seller/product-orders/last-changed-statuses?' + urllib.parse.urlencode({'lastChangedFrom': iso(start), 'lastChangedTo': iso(end)}), token=token)
    except urllib.error.HTTPError as e:
        if e.code == 401: os.remove(tok_path)      # 토큰이 일찍 끊겼으면 다음 번에 새로 받는다
        raise
    ids = list({x['productOrderId'] for x in (got.get('data') or {}).get('lastChangeStatuses') or []})[:300]
    # 배송중 → 배송완료는 「바뀐 주문」 목록에 안 나올 수 있어, 배송중이던 주문은 2분마다 직접 다시 본다
    wp = os.path.join(HOME, 'students_wait.json')
    if os.path.exists(wp) and time.time() - os.path.getmtime(wp) > 120:
        ids = list(dict.fromkeys(json.load(open(wp))[-100:] + ids))[:300]
    rows = [api_row(d) for d in (call('/pay-order/seller/product-orders/query', {'productOrderIds': ids}, token)['data'] if ids else [])]
    return rows, (cur_path, end if not (got.get('data') or {}).get('more') else start)      # 300건을 넘겨 잘렸으면 다음에 같은 구간을 다시 본다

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


def post(sheet, body):
    body = dict(body, key=open(os.path.join(HOME, 'students_key')).read().strip())
    r = urllib.request.urlopen(urllib.request.Request(WEBAPP[sheet], json.dumps(body).encode(), {'Content-Type': 'text/plain'}), timeout=180).read().decode()
    res = json.loads(r)
    if not res.get('ok'): raise SystemExit(f'{sheet} 시트 {body["action"]} 실패: ' + r[:200])
    return res

def selftest():
    o = lambda **k: dict({'productNo': '12653524153', 'productOrderNo': '1', 'orderDateTime': '1796658915261', 'productOrderStatus': 'DELIVERED', 'claimStatus': None, 'productName': 'x', 'orderMemberName': '홍길동',
                          'productOptionContents': '수강요일 선택: 21기 금요일 저녁반 (19:00-21:00)'}, **k)
    assert classify(o()) == ('MASTER', ['21기', '금요일 저녁반 (19:00-21:00)', '포트폴리오 워크샵'])
    assert classify(o(productNo='9069552448', productName='피바 아카데미 9기 수강권', productOptionContents='수강기간 선택: 1개월권 (4회) / 수강요일 선택: 토요일 점심반 (13:00-15:00)')) == ('MASTER', ['9기', '토요일 점심반 (13:00-15:00)', '1개월권 (4회)'])
    assert classify(o(productOrderStatus='RETURNED', claimStatus='RETURN_DONE'))[0] == '취소·환불'
    assert same('송수빈(홍길동)', '홍길동') and same('송수빈(홍길동)', '송*빈') and same('홍길동', '홍*동') and not same('홍길동', '홍*순') and not same('홍길동전', '홍*동') and same(' 홍길동 ', '홍길동')
    r = api_row({'order': {'paymentDate': '2026-11-24T15:10:17.0+09:00', 'ordererName': '홍길동', 'ordererTel': '010-1234-5678', 'orderId': '9'},
                 'productOrder': {'productId': 13725425855, 'productOrderId': '1', 'productOption': '수강요일 선택: 평일반 (목 19:30-22:30)', 'productOrderStatus': 'CANCELED', 'claimStatus': 'ADMIN_CANCEL_DONE'},
                 'cancel': {'cancelCompletedDate': '2026-12-08T18:10:00.0+09:00'}})
    assert sheet_of(dict(r, productOrderStatus='PAYED', claimStatus=None)) == 'BASIC' and dead(r) and r['_tel'] == '01012345678' and time.strftime('%m/%d %H:%M', time.localtime(int(r['_done']) / 1000)) == '12/08 18:10'
    M = [['이름', '연락처', '반구분', '등록기간', '추가 연장', '보충'], ['김하나', '1', '21기 금요일 19시반', '3개월 풀코스', '', ''], ['홍길동', '1', '20기 수요일 19시반', '2개월', '', '']]
    B = [['이름', '연락처', '반구분', '환불', '보충'], ['이둘', '1', '2기 목요일', '', '']]
    assert row_for(o(), '홍길동', '010-1', 'MASTER', M) == ['홍길동', '010-1', '21기 금요일 19시반', '3개월 풀코스', '', '* 자동입력, 결제 12/08']
    assert row_for(o(productNo='13725425855', productOptionContents='수강요일 선택: 평일반 (목 19:30-22:30)'), '박셋', '', 'BASIC', B) == ['박셋', '', '2기 목요일', '', '* 자동입력, 결제 12/08, 연락처 확인 필요']
    assert row_for(o(productNo='13725425855', productOptionContents='수강요일 선택: 주말반 (토일 13:30-15:30)'), '박*셋', '', 'BASIC', B)[2:] == ['2기 토일반', '', '* 자동입력, 결제 12/08, 이름·연락처 확인 필요']
    now = 1796658915261 + 1000; S = {'MASTER': M, 'BASIC': B, 'PRO': [['이름']]}
    # 처음: 20기 홍길동은 시트에 있지만 이 주문은 21기 → 새 줄. 21기 김하나는 이미 있음 → 안 넣음. 오래된 주문 → 안 넣음.
    add, marks, seen = plan([o(), o(productOrderNo='2', orderMemberName='김*나'), o(productOrderNo='3', orderMemberName='옛사람', orderDateTime=str(now - 90 * 86400000))], {}, S, now, True)
    assert [r[1][0] for r in add['MASTER']] == ['홍길동'] and not marks and seen['2']['in'] and not seen['3']['in']
    # 다음 번: 같은 주문은 다시 안 넣고, 환불되면 그 줄에 표시
    M2 = M + [add['MASTER'][0][1]]
    add2, marks2, seen2 = plan([o(productOrderStatus='RETURNED', claimStatus='RETURN_DONE', orderMemberName='홍*동')], seen, dict(S, MASTER=M2), now, False)
    # 재주문 먼저 → 환불 나중: 옛 줄에 환불 표시, 재주문은 새 줄
    P = [['이름', '연락처', '반구분', '환불', '보충'], ['배셋', '1', '1기', '', '']]
    pro = lambda **k: o(**dict(dict(productNo='13725425855', productOptionContents='수강요일 선택: 평일반 (목 19:30-22:30)', orderMemberName='배셋'), **k))
    S2 = dict(S, BASIC=P)
    a1, m1, s1 = plan([pro(productOrderNo='a', orderDateTime=str(now - 5 * 86400000))], {}, S2, now, False)
    assert not a1['BASIC'] and not m1, '손으로 적힌 줄의 첫 주문은 새로 안 쓴다'
    a2, _m, s2 = plan([pro(productOrderNo='b')], s1, S2, now, False)
    assert len(a2['BASIC']) == 1, '이미 주문이 있는 사람이 또 주문하면(재주문) 새 줄'
    P2 = P + [a2['BASIC'][0][1]]
    _a, m3, _s = plan([pro(productOrderNo='a', orderDateTime=str(now - 5 * 86400000), productOrderStatus='RETURNED', claimStatus='RETURN_DONE')], s2, dict(S, BASIC=P2), now, False)
    assert [m[1] for m in m3] == [2], '환불 표시는 옛 줄(2행)에만, 재주문 줄은 그대로'
    # 환불 먼저 → 재주문 나중: 환불 줄은 두고 새 줄
    P3 = [P[0], ['배셋', '1', '1기', '환불', '환불 12/07 20:49']]
    a4, m4, _s = plan([pro(productOrderNo='c')], {}, dict(S, BASIC=P3), now, False)
    assert len(a4['BASIC']) == 1 and not m4, '환불된 줄만 있는 사람의 새 주문은 새 줄'
    # 결제만 된 주문은 아무것도 안 하고, 배송완료가 되면 그때 한 번 넣는다. 발송 전 취소는 안 넣는다.
    w = dict(S, MASTER=M[:1])
    a5, _m, s5 = plan([o(productOrderStatus='PAYED')], {}, w, now, False); assert not a5['MASTER'] and '1' not in s5
    a6, _m, s6 = plan([o(productOrderStatus='DELIVERING')], s5, w, now, False); assert not a6['MASTER'] and '1' not in s6
    a6, _m, s6 = plan([o(productOrderStatus='DELIVERED')], s6, w, now, False); assert len(a6['MASTER']) == 1
    a7, _m, _s = plan([o(productOrderStatus='PURCHASE_DECIDED')], s6, w, now, False); assert not a7['MASTER']
    a8, m8, _s = plan([o(productOrderStatus='CANCELED')], s5, w, now, False); assert not a8['MASTER'] and not m8
    a9, _m, _s = plan([o(productOrderStatus='PAYED')], {'1': {'in': True, 'name': '홍길동'}}, w, now, False); assert not a9['MASTER']
    # 부모님 결제: 수취인 이름·번호로, 시트에는 「수강생(결제자)」. 환불도 그 줄을 찾는다. 결제자 이름만 손으로 적어 둔 줄이 있으면 새로 안 쓴다.
    d = {'order': {'ordererName': '김엄마', 'ordererTel': '010-1', 'paymentDate': time.strftime('%Y-%m-%dT%H:%M:%S')}, 'productOrder': {'productId': '12653524153', 'productOrderId': '77', 'productOrderStatus': 'DELIVERED', 'productOption': '수강요일 선택: 21기 금요일 저녁반 (19:00-21:00)', 'shippingAddress': {'name': '김자녀', 'tel1': '010-2'}}}
    x = api_row(d); b1, _m, t1 = plan([x], {}, w, time.time() * 1000, False); r1 = b1['MASTER'][0][1]
    assert r1[:2] == ['김자녀(김엄마)', '0102']
    _a, b2, _s = plan([dict(x, productOrderStatus='RETURNED')], t1, dict(w, MASTER=M[:1] + [r1]), time.time() * 1000, False); assert b2 and b2[0][2] == '김자녀(김엄마)'
    b3, _m, _s = plan([x], {}, dict(w, MASTER=M[:1] + [['김엄마'] + r1[1:]]), time.time() * 1000, False); assert not b3['MASTER']
    b4, b5, _s = plan([dict(x, productOrderStatus='RETURNED')], _s, dict(w, MASTER=M[:1] + [['김엄마'] + r1[1:]]), time.time() * 1000, False); assert b5 and b5[0][2] == '김엄마'      # 결제자 이름 줄의 환불
    _b, b6, t6 = plan([dict(x, productOrderStatus='RETURNED')], t1, dict(w, MASTER=M[:1] + [r1, r1]), time.time() * 1000, False); assert not b6 and t6['77']['환불미처리'] == 2      # 애매하면 안 건드림
    mom = ['김엄마'] + r1[1:]; ref = r1[:4] + ['환불'] + r1[5:]
    _b, b7, t7 = plan([dict(x, productOrderStatus='RETURNED')], t1, dict(w, MASTER=M[:1] + [ref, mom]), time.time() * 1000, False); assert not b7 and '환불미처리' not in t7['77']      # 이미 환불 표시됨 → 엄마 줄은 안 건드림
    _b, b8, t8 = plan([dict(x, productOrderStatus='RETURNED')], dict(t1, z={'name': '김엄마', 'dead': False, 'in': True, 'sheet': 'MASTER'}), dict(w, MASTER=M[:1] + [mom]), time.time() * 1000, False); assert not b8 and t8['77']['환불미처리'] == 0
    two = dict(t1, z=dict(t1['77'])); _b, b9, t9 = plan([dict(x, productOrderStatus='RETURNED')], two, dict(w, MASTER=M[:1] + [r1, r1]), time.time() * 1000, False); assert not b9 and '환불미처리' in t9['77']      # 같은 날 두 주문 중 하나 환불 → 애매하니 알린다
    _b, _c, t10 = plan([dict(x, productOrderStatus='RETURNED')], two, dict(w, MASTER=M[:1] + [ref]), time.time() * 1000, False); assert '환불미처리' in t10['77']
    d['productOrder']['shippingAddress'] = {'name': '김엄마', 'tel1': '010-3'}; x = api_row(d); assert (x['orderMemberName'], x['_payer'], x['_tel']) == ('김엄마', '', '0103')
    d['productOrder'].pop('shippingAddress'); x = api_row(d); assert (x['orderMemberName'], x['_payer'], x['_tel']) == ('김엄마', '', '0101')
    assert not add2['MASTER'] and marks2 == [['MASTER', 4, '홍길동', '환불 ' + time.strftime('%m/%d %H:%M', time.localtime(now / 1000)), '1']] and seen2['1']['dead']
    n1 = o(productNo='999', productOrderNo='n', orderDateTime=str(now - 86400000)); r1 = new_orders([n1], {}, now)
    assert r1['n']['sheet'] == 'NEW' and not r1['n']['dead'] and not new_orders([dict(n1, productOrderStatus='PAYED')], {}, now) and not new_orders([o()], {}, now)
    assert new_orders([dict(n1, productOrderStatus='CANCELED')], r1, now)['n']['dead'] and not new_orders([dict(n1, productOrderStatus='CANCELED')], {}, now)
    print('자체 검사 통과')

def in_sheet(e):
    """문자 나간 사람의 줄이 명단 엑셀에 정말 있나: 이름과 번호가 같고, 기수가 있으면 기수까지 같은 줄."""
    d = lambda s: re.sub(r'\D', '', str(s or '')).lstrip('0'); gen = re.match(r'\d+기', e['ban'])
    for k in WEBAPP:
        for r in post(k, {'action': 'read'})['rows']:
            if r and str(r[0]).strip() == e['name'] and any(d(c) and d(c) == d(e['tel']) for c in r) and (not gen or any(gen.group(0) in str(c) for c in r)): return True
    return False

def sms_after(add, orders, seen, first_row, fresh=()):
    """명단에 새로 들어간 주문에 구매 안내 문자(tools/purchase_sms.py). 실제로 보내면 그 줄 메모 칸에 「문자 보냄」을 덧붙인다."""
    import purchase_sms as ps
    if not os.path.exists(os.path.join(HOME, 'solapi.json')): return
    by = {o['productOrderNo']: o for o in orders}
    new, rowno = [], {}
    for k, v in add.items():
        for i, (no, r) in enumerate(v):
            o = by.get(no)
            if not o or k not in ps.COURSE: continue
            _, (gen, cls, _c) = classify(o)
            new.append({'no': no, 'sheet': k, 'gen': gen, 'cls': cls, 'name': r[0], 'tel': re.sub(r'\D', '', o.get('_tel') or str(r[1]))})
            if first_row.get(k): rowno[no] = (k, first_row[k] + i, r[0], len(r))
    for no in fresh:      # 새 클래스: 옵션 이름표가 무엇이든 값만 모아 반 이름을 찾는다
        o = by[no]; opt = ' '.join(p.split(':', 1)[-1].strip() for p in (o.get('productOptionContents') or '').split(' / '))
        new.append({'no': no, 'sheet': 'NEW', 'gen': (re.search(r'\d+기', opt) or re.search(r'\d+기', o.get('productName') or '') or [''])[0], 'cls': opt, 'product': o.get('productName') or '', 't': time.time(), 'name': seen[no]['name'], 'tel': re.sub(r'\D', '', seen[no]['tel'])})
    queued = os.path.exists(os.path.join(HOME, 'purchase_sms_queue.json')) and json.load(open(os.path.join(HOME, 'purchase_sms_queue.json')))
    if not new and not queued: return
    ps.hold(new)      # 개강 일정 탭을 읽다 실패해도 이 문자들이 사라지지 않게 먼저 적어 둔다(다음에 다시 보냄)
    sched = post('MASTER', {'action': 'schedule'})['rows']
    for no, live in ps.run(new, sched, lambda n: not (seen.get(n) or {}).get('dead')):
        if live and no in rowno:
            k, row, name, width = rowno[no]
            try: post(k, {'action': 'mark', 'row': row, 'col': width, 'name': name, 'value': '문자 보냄 ' + time.strftime('%m/%d %H:%M')})
            except SystemExit as e: print('  문자 표시 실패', e)

def main():
    if '--selftest' in sys.argv: return selftest()
    dry = '--dry' in sys.argv
    path = os.path.join(HOME, 'students_seen.json')
    seen = json.load(open(path)) if os.path.exists(path) else {}
    async def jobs(run):
        got = await run(JS_LIST)
        if not got or 'rows' not in got: raise SystemExit('주문을 못 읽음(스마트스토어센터 로그인이 풀렸을 수 있음): ' + str(got)[:200])
        rows = got['rows']
        # 연락처: 아직 확정 전이고(=상세에 연락처가 남아 있고) 우리가 모르는 주문만 연다
        need = [o['productOrderNo'] for o in rows if sheet_of(o) and not dead(o) and o['productOrderStatus'] != 'PURCHASE_DECIDED'
                and not (seen.get(o['productOrderNo']) or {}).get('tel')][:60]
        tels = (await run(JS_PHONE % json.dumps(need)) or {}) if need else {}
        for o in rows: o['_tel'] = tels.get(o['productOrderNo']) or ''
        return rows
    api_path, cursor = os.path.join(HOME, 'commerce_api.json'), None
    if os.path.exists(api_path):                                   # 커머스API 열쇠가 있으면 브라우저 없이 읽는다
        orders, cursor = api_orders(json.load(open(api_path)))
    else:
        try: orders = asyncio.run(cdp(jobs))
        except (OSError, urllib.error.URLError) as e: raise SystemExit(f'어사이드가 꺼져 있어 건너뜀: {e}')
        if not orders: raise SystemExit('주문 0건 — 이상해서 아무것도 하지 않음')
    uniq = list({o['productOrderNo']: o for o in orders}.values())
    if not dry and os.path.exists(os.path.join(HOME, 'purchase_sms_log.json')):
        try: import purchase_sms; purchase_sms.check()          # 보낸 구매 문자의 최종 결과 → 건마다 확인 메일(12/10)
        except Exception as e: print('  구매 문자 확인 오류', str(e)[:200])
        try: purchase_sms.team(excel=in_sheet)          # 같은 결과를 팀 네 명에게 카톡으로(12/13)
        except Exception as e: print('  팀 카톡 오류', str(e)[:200])
    if not dry and os.path.exists(os.path.join(HOME, 'solapi.json')) and time.localtime().tm_hour >= 9:
        try:
            import purchase_sms
            if purchase_sms.load('schedule_audit.json', {}).get('day') != time.strftime('%Y-%m-%d'):     # 개강 일정 탭 하루 한 번 점검(12/10)
                st = purchase_sms.audit(post('MASTER', {'action': 'schedule'})['rows'])
                print('  개강 일정 점검', len(st.get('probs', [])), '건 확인 필요')
        except (Exception, SystemExit) as e: print('  개강 일정 점검 오류', str(e)[:200])
    qf = os.path.join(HOME, 'purchase_sms_queue.json')
    if not uniq and not dry and os.path.exists(qf) and time.time() - os.path.getmtime(qf) > 300 and open(qf).read().strip() not in ('', '[]'):
        try: sms_after({}, [], seen, {})     # 못 보내고 남은 문자는 새 주문이 없어도 5분마다 다시
        except (Exception, SystemExit) as e: print('  구매 문자 오류', str(e)[:200])
    if cursor and not uniq and not dry:      # 바뀐 주문이 없으면 시트를 읽지 않고 「여기까지 봤다」만 옮긴다(자주 돌려도 가볍게)
        open(cursor[0], 'w').write(str(cursor[1])); return
    sheets = {k: post(k, {'action': 'read'})['rows'] for k in WEBAPP}
    add, marks, out = plan(uniq, seen, sheets, time.time() * 1000, first=not seen)
    extra = new_orders(uniq, seen, time.time() * 1000); out.update(extra); fresh = [no for no in extra if no not in seen]
    for no in fresh: print('  + 새 클래스 상품', extra[no]['name'])
    hide = lambda n: n      # 12/9 정환님 「왜 이름이 안 보임」 → 기록에 전체 이름(비서실장 피바 탭에서 봄)
    if dry or marks or any(add.values()):      # 배송완료를 기다리며 다시 볼 때마다 빈 기록이 쌓이지 않게
        print(time.strftime('%Y-%m-%d %H:%M'), '주문', len(uniq), '· 새 줄', {k: len(v) for k, v in add.items()}, '· 환불 표시', len(marks), '(미리보기)' if dry else '')
    for k, v in add.items():
        for no, r in v: print('  +', k, [hide(r[0]), '연락처 있음' if r[1] else '연락처 없음'] + r[2:])
    for m in marks: print('  환불', m[0], f'{m[1]}번째 줄', hide(m[2]), m[3])
    if dry: return
    first_row = {}
    for k, v in add.items():
        if v: first_row[k] = post(k, {'action': 'append', 'rows': [r for _, r in v]}).get('첫줄')
    try: sms_after(add, uniq, out, first_row, fresh)          # 구매 안내 문자(12/10). 실패해도 명단 일은 막지 않는다
    except (Exception, SystemExit) as e: print('  구매 문자 오류', str(e)[:200])
    for no, v in out.items():      # 환불됐는데 줄을 하나로 못 찾은 주문: 커머스API는 다시 알려 주지 않으므로 바로 알린다
        if isinstance(v, dict) and '환불미처리' in v and '환불미처리' not in (seen.get(no) or {}):
            try:
                import purchase_sms as ps; ps.send(ps.ADMIN, f"[피바 환불] {v['name']}님이 환불·취소됐는데 {v.get('sheet')} 명단에서 줄을 하나로 못 찾아 손대지 않았습니다. 엑셀에 직접 환불 표시를 해 주세요.", '피바 환불 확인 필요')      # 12/17 메일을 꺼서 문자로
                ps.mail('[피바 환불] ⚠️ 엑셀에서 직접 표시 필요 · ' + v['name'], f"{v['name']}님 주문이 환불·취소됐는데, {v.get('sheet')} 명단에서 맞는 줄을 하나로 찾지 못해({v['환불미처리']}줄) 손대지 않았습니다.\n엑셀에서 직접 환불 표시를 해 주세요.")
            except Exception as e: print('  환불 알림 실패', str(e)[:120])
    for sheet, row, name, value, no in marks:
        c = REFUND_COL[sheet]; cur = sheets[sheet][row - 1]
        # 환불 칸은 드롭다운이라 기존 값 「환불」로만 맞춘다(이미 뭔가 적혀 있으면 그대로 둔다). 언제 환불인지는 보충/특이사항 칸에.
        if not (cur[c - 1] if len(cur) >= c else '').strip(): post(sheet, {'action': 'mark', 'row': row, 'col': c, 'name': name, 'value': '환불'})
        post(sheet, {'action': 'mark', 'row': row, 'col': c + 1, 'name': name, 'value': value})
        try: post(sheet, {'action': 'paint', 'row': row, 'name': name, 'color': REFUND_COLOR})      # 줄 전체 빨간 바탕(감독님 요청 12/8). 색칠이 안 돼도 표시는 남는다
        except SystemExit as e: print('  색칠 실패', e)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w') as f: json.dump(out, f, ensure_ascii=False)
    wp = os.path.join(HOME, 'students_wait.json')
    old = json.load(open(wp)) if os.path.exists(wp) else []
    ship = [o['productOrderNo'] for o in uniq if o['productOrderStatus'] == 'DELIVERING' and o['productOrderNo'] not in out and (sheet_of(o) or is_new(o))]
    got = {o['productOrderNo'] for o in uniq}
    json.dump([n for n in old if n not in got] + ship, open(wp, 'w'))
    if cursor: open(cursor[0], 'w').write(str(cursor[1]))      # 시트에 다 반영한 뒤에만 「여기까지 봤다」를 옮긴다

if __name__ == '__main__': main()
