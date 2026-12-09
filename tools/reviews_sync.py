#!/usr/bin/env python3
"""스마트스토어 새 후기를 사이트 후기 페이지에 넣는다.

  python3 tools/reviews_sync.py          새 후기가 있으면 사이트에 올린다
  python3 tools/reviews_sync.py --dry    올리지 않고 무엇이 새로 들어오는지만 본다

어떻게: 어사이드(CDP 9330)에 상품 페이지를 뒤 탭으로 열어 「리뷰 전체보기」를 누르고,
        페이지가 스스로 부르는 후기 응답을 가로챈다. 요청에 서명값(x-client-rtk)이 붙어
        밖에서 직접 부르면 419 가 난다 — 그래서 화면을 거친다. 로그인은 필요 없다.
올리기: ~/Documents 는 launchd 에서 git 이 안 되므로 보호 밖 복제본에서 커밋·푸시한다.
매일 한 번 launchd(kr.fva.reviews)가 ~/Library/Application Support/fva/reviews_sync.sh 로 부른다.
"""
import asyncio, datetime, json, os, subprocess, sys, urllib.request

PORT = 9330
STORE = 'https://smartstore.naver.com/bowiestudios/products/'
PRODUCTS = ['12653524153', '13725425855', '13819797024']   # 마스터 · 베이직 · 프로페셔널. 상품이 늘면 여기에 추가
WORK = os.path.expanduser('~/Library/Application Support/fva')
CLONE = os.path.join(WORK, 'site-reviews')
REPO = 'bowiestudioskr-hub/fva-site'
MAX_NEW = 40          # 한 번에 이보다 많이 새로 잡히면 중복 판별이 깨진 것으로 보고 멈춘다
KST = datetime.timezone(datetime.timedelta(hours=9))

JS = r"""(async()=>{const s=ms=>new Promise(r=>setTimeout(r,ms));
  const txt=e=>(e.innerText||'').trim();
  for(let i=0;i<4;i++){window.scrollBy(0,900); await s(500);}
  const all=[...document.querySelectorAll('a,button')].find(e=>txt(e)==='리뷰 전체보기');
  if(!all) return {noButton:true,title:document.title};
  all.scrollIntoView({block:'center'}); await s(400); all.click(); await s(3500);
  const dlg=document.querySelector('[role=dialog]')||document.body;
  const scs=()=>[...dlg.querySelectorAll('*')].filter(e=>e.scrollHeight>e.clientHeight+50&&/auto|scroll/.test(getComputedStyle(e).overflowY));
  let last=-1, same=0;
  for(let i=0;i<120&&same<4;i++){           // 끝까지 내려 다음 쪽을 계속 불러온다
    let h=0;
    for(const e of scs()){e.scrollTop=e.scrollHeight-e.clientHeight-200; e.dispatchEvent(new Event('scroll',{bubbles:true})); await s(200); e.scrollTop=e.scrollHeight; e.dispatchEvent(new Event('scroll',{bubbles:true})); h+=e.scrollHeight;}
    await s(1200);
    if(h===last) same++; else {same=0; last=h;}
  }
  return {ok:true}})()"""


async def capture(pid):
    """상품 하나의 후기 전부. 돌려주는 값: (후기 dict 목록, 스토어가 말한 총 개수). 후기 0건이면 ([], 0)."""
    import websockets
    v = json.load(urllib.request.urlopen(f'http://127.0.0.1:{PORT}/json/version', timeout=5))
    async with websockets.connect(v['webSocketDebuggerUrl'], max_size=None) as b:
        n = [0]; pend = {}; want = {}; bodies = []; summary = []

        async def call(method, params=None, sid=None):
            n[0] += 1
            msg = {'id': n[0], 'method': method, 'params': params or {}}
            if sid: msg['sessionId'] = sid
            await b.send(json.dumps(msg)); return n[0]

        async def pump(until=None, timeout=20):
            loop = asyncio.get_event_loop(); end = loop.time() + timeout
            while True:
                left = end - loop.time()
                if left <= 0: return None
                try: m = json.loads(await asyncio.wait_for(b.recv(), left))
                except asyncio.TimeoutError: return None
                if m.get('method') == 'Network.responseReceived':
                    u = m['params']['response']['url']
                    if 'reviews/query-pages' in u: want[m['params']['requestId']] = 'page'
                    elif 'reviews/product-summary' in u: summary.append(m['params']['response']['status'])
                if m.get('method') == 'Network.loadingFinished' and m['params']['requestId'] in want:
                    pend[await call('Network.getResponseBody', {'requestId': m['params']['requestId']}, sid)] = 1
                if m.get('id') in pend:
                    pend.pop(m['id']); bodies.append(m.get('result', {}).get('body', ''))
                if until and m.get('id') == until: return m

        # ⚠ 브라우저는 뒤에서만: background:true, 앞으로 꺼내는 명령은 쓰지 않는다
        tid = (await pump(await call('Target.createTarget', {'url': 'about:blank', 'background': True})))['result']['targetId']
        sid = None
        try:
            sid = (await pump(await call('Target.attachToTarget', {'targetId': tid, 'flatten': True})))['result']['sessionId']
            await pump(await call('Network.enable', {}, sid)); await pump(await call('Page.enable', {}, sid))
            await pump(await call('Page.navigate', {'url': STORE + pid}, sid))
            await pump(None, 8)
            m = await pump(await call('Runtime.evaluate', {'expression': JS, 'awaitPromise': True, 'returnByValue': True}, sid), 240)
            info = (m or {}).get('result', {}).get('result', {}).get('value') or {}
            await pump(None, 3)
        finally:
            await call('Target.closeTarget', {'targetId': tid}); await pump(None, 1)

    if info.get('noButton'):
        if summary and all(s == 204 for s in summary): return [], 0      # 후기가 아직 없는 상품
        raise RuntimeError(f'{pid}: 「리뷰 전체보기」를 못 찾음 ({info.get("title")})')
    rv = {}; total = None
    for body in bodies:
        d = json.loads(body); total = d.get('totalElements', total)
        for c in d.get('contents', []): rv[c['id']] = c
    if total is None: raise RuntimeError(f'{pid}: 후기 응답을 못 받음')
    if len(rv) != total: raise RuntimeError(f'{pid}: 후기 {total}건 중 {len(rv)}건만 읽힘')
    return list(rv.values()), total


def convert(c):
    att = sorted(c.get('reviewAttaches') or [], key=lambda a: a.get('sortOrder', 0))
    photo = next((a['attachUrl'] for a in att if a.get('reviewAttachmentType') == 'I'), '')
    if not photo.startswith('https://phinf.pstatic.net/'): photo = ''
    # 본문은 사이트에서 innerHTML 로 들어간다. 꺾쇠는 전각으로 바꿔 태그가 되지 못하게 한다.
    safe = lambda s: (s or '').replace('<', '＜').replace('>', '＞')
    return {
        'product': safe(c.get('productName')) or 'FVA 피바아카데미',
        'type': '한달사용' if c.get('reviewType') == 'AFTER_USE' else '일반',
        'rating': int(c.get('reviewScore') or 5),
        'photo': photo,
        'content': safe(c.get('reviewContent')).strip(),
        'reviewer': safe(c.get('maskedWriterId')),
        'date': datetime.datetime.fromisoformat(c['createDate']).astimezone(KST).strftime('%Y.%m.%d'),
    }


def merge(old, fresh):
    """(작성자, 날짜)가 같으면 같은 후기로 본다. 사진 있는 것 먼저, 그 안에서 최신순."""
    seen = {(r['reviewer'], r['date']) for r in old}
    new = []
    for r in fresh:
        k = (r['reviewer'], r['date'])
        if k not in seen: seen.add(k); new.append(r)
    out = sorted(old + new, key=lambda r: r['date'], reverse=True)     # 안정 정렬 — 같은 날은 기존 순서 유지
    out = [r for r in out if r['photo']] + [r for r in out if not r['photo']]
    return out, new


def git(*a, token=None):
    cmd = ['git', '-C', CLONE]
    if token: cmd += ['-c', f'http.extraheader=AUTHORIZATION: basic {token}']
    return subprocess.run(cmd + list(a), check=True, capture_output=True, text=True).stdout


def gh_token():
    import base64
    t = ''
    try: t = open(os.path.join(WORK, 'gh_fva_token')).read().strip()
    except OSError: pass
    if not t: t = subprocess.run(['gh', 'auth', 'token', '--user', 'bowiestudioskr-hub'], capture_output=True, text=True).stdout.strip()
    if not t: raise RuntimeError('피바 깃허브 토큰 없음 — gh_fva_token 확인')
    return base64.b64encode(f'x-access-token:{t}'.encode()).decode()


def main():
    dry = '--dry' in sys.argv
    try: urllib.request.urlopen(f'http://127.0.0.1:{PORT}/json/version', timeout=3)
    except Exception:
        print('어사이드가 꺼져 있어 건너뜀'); return 0
    fresh = []
    for pid in PRODUCTS:
        try:
            rv, total = asyncio.run(capture(pid))
            print(f'  {pid}: 후기 {total}건'); fresh += [convert(c) for c in rv]
        except Exception as e:                       # 한 상품이 실패해도 나머지는 계속
            print(f'  ⚠ {e}')
    if not fresh: print('읽은 후기 없음'); return 1

    token = gh_token()
    if not os.path.isdir(os.path.join(CLONE, '.git')):
        subprocess.run(['git', '-c', f'http.extraheader=AUTHORIZATION: basic {token}', 'clone', '-q', '--depth', '1',
                        f'https://github.com/{REPO}.git', CLONE], check=True)
    git('fetch', '-q', '--depth', '1', 'origin', 'main', token=token); git('reset', '-q', '--hard', 'origin/main')
    path = os.path.join(CLONE, 'assets/data/reviews.json')
    old = json.load(open(path, encoding='utf-8'))
    out, new = merge(old, fresh)
    print(f'기존 {len(old)}건 · 새 후기 {len(new)}건')
    for r in new: print(f"   + {r['date']} {r['reviewer']} ({'사진' if r['photo'] else '글'}) {r['product'][:28]}")
    if not new or dry: return 0
    if len(new) > MAX_NEW:
        print(f'⚠ 새 후기가 {len(new)}건 — 중복 판별을 의심해 올리지 않음'); return 1

    json.dump(out, open(path, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    subprocess.run(['node', 'tools/build_reviews.js'], cwd=CLONE, check=True)
    # 올리기 전 확인: 개수가 맞고, 새 후기가 정적 HTML 에 실제로 들어갔는지
    html = open(os.path.join(CLONE, 'reviews.html'), encoding='utf-8').read()
    assert len(json.load(open(path, encoding='utf-8'))) == len(old) + len(new)
    assert html.count('class="card"') == len(out), '정적 카드 수가 후기 수와 다름'
    assert f'후기 {len(out)}건' in html, '제목의 후기 수가 안 바뀜'
    assert all(r['reviewer'] in html for r in new)
    git('add', '-u')   # reviews.json·reviews.html + 후기 수가 박힌 페이지들(build_reviews.js syncCounts)
    git('-c', 'user.name=fva-bot', '-c', 'user.email=bowiestudios.kr@gmail.com', 'commit', '-q', '-m',
        f'후기 {len(new)}건 자동 추가 (총 {len(out)}건)')
    git('push', '-q', 'origin', 'HEAD:main', token=token)
    print(f'올림 — 총 {len(out)}건')
    return 0


if __name__ == '__main__':
    if '--selftest' in sys.argv:
        a = [{'reviewer': 'a*', 'date': '2026.01.02', 'photo': '', 'x': 1}, {'reviewer': 'b*', 'date': '2026.01.01', 'photo': 'p'}]
        out, new = merge(a, [{'reviewer': 'a*', 'date': '2026.01.02', 'photo': ''}, {'reviewer': 'c*', 'date': '2026.03.01', 'photo': ''},
                             {'reviewer': 'd*', 'date': '2026.02.01', 'photo': 'p'}])
        assert [r['reviewer'] for r in new] == ['c*', 'd*'] and [r['reviewer'] for r in out] == ['d*', 'b*', 'c*', 'a*'], out
        c = convert({'createDate': '2026-11-30T15:30:00.000+00:00', 'reviewContent': '<b>x</b>', 'maskedWriterId': 'q*', 'reviewType': 'NORMAL',
                     'reviewAttaches': [{'reviewAttachmentType': 'I', 'attachUrl': 'http://evil/x.jpg'}]})
        assert c['date'] == '2026.12.01' and '<' not in c['content'] and c['photo'] == '', c
        print('selftest 통과'); sys.exit(0)
    sys.exit(main())
