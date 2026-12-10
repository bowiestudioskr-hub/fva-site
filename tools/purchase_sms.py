#!/usr/bin/env python3
"""피바 구매 안내 문자 — 명단 자동입력(students_sync.py)이 새 줄을 넣은 직후 부른다.
마스터 시트 「개강 일정」 탭에서 옵션에 맞는 줄을 찾아 「배정 반 / 개강 일시 / 장소」를 솔라피 문자로 보낸다.
  - 시험 모드(기본): 손님 대신 SMS_TEST 번호로만 보낸다. HOME/purchase_sms_live 파일이 있으면 실제 손님에게.
  - 개강일이 비었거나 맞는 줄이 없으면 보내지 않고 정환님께 알림(하루 한 번).
  - 21시~09시에 들어온 건은 모아 뒀다가 9시 넘어 보낸다. 같은 주문은 두 번 안 보낸다. 보내기 전 취소된 건은 뺀다.
  --selftest 규칙 검사
"""
import json, os, re, sys, time, hmac, hashlib, uuid, datetime, urllib.request
HOME = os.environ.get('FVA_HOME') or os.path.expanduser('~/Library/Application Support/fva')
ADMIN = '01062757558'           # 정환님 — 시험 문자·「일정 비어 있음」 알림만 받는다
SMS_TEST = ADMIN
COURSE = {'MASTER': '마스터', 'BASIC': '베이직', 'PRO': '프로'}
WD = '월화수목금토일'

def norm(s): return re.sub(r'\([^)]*\)|\s', '', s or '')

def match(sched, sheet, gen, cls):
    """개강 일정 탭 줄들 중 이 주문에 맞는 한 줄. 옵션 「금요일 저녁반 (19:00-21:00)」 + 기수 「21기」 ↔ 탭 「21기 금요일 저녁반」."""
    rows = [r for r in sched[1:] if len(r) >= 4 and r[0].strip() == COURSE.get(sheet)]
    key = norm(gen + cls)
    hit = [r for r in rows if norm(r[1]) and key.startswith(norm(r[1]))]
    if not hit and len(rows) == 1 and sheet == 'PRO': hit = rows          # 프로는 옵션이 없다 → 한 줄뿐이면 그 줄
    return hit[0] if len(hit) == 1 else None

def when_text(s):
    m = re.match(r'\s*(\d{4})-(\d{1,2})-(\d{1,2})\s+(\d{1,2}):(\d{2})', s or '')
    if not m: return None
    y, mo, d, h, mi = map(int, m.groups())
    w = WD[datetime.date(y, mo, d).weekday()]
    return f'{y}년 {mo}월 {d}일({w}) {h}시' + (f' {mi}분' if mi else '')

def body(row):
    return ('안녕하세요 FVA아카데미 입니다!\n'
            f'{row[1].strip()} 수강 신청이 확인되었습니다.\n\n'
            f'개강 일정 : {when_text(row[2])}\n'
            f'장소 : {row[3].strip()}\n\n'
            "문의사항은 카카오채널 '피바아카데미'로 부탁드립니다.")

def send(to, text, subject='FVA아카데미 개강 안내'):
    C = json.load(open(os.path.join(HOME, 'solapi.json')))
    date = datetime.datetime.now(datetime.timezone.utc).isoformat(); salt = uuid.uuid4().hex
    sig = hmac.new(C['secret'].encode(), (date + salt).encode(), hashlib.sha256).hexdigest()
    h = {'Authorization': f"HMAC-SHA256 apiKey={C['key']}, date={date}, salt={salt}, signature={sig}", 'Content-Type': 'application/json'}
    msg = {'to': re.sub(r'\D', '', to), 'from': C['from'], 'text': text, 'type': 'LMS', 'subject': subject}
    r = urllib.request.urlopen(urllib.request.Request('https://api.solapi.com/messages/v4/send', json.dumps({'message': msg}).encode(), h), timeout=30)
    return json.loads(r.read())

def quiet(t=None):
    h = time.localtime(t).tm_hour
    return h >= 21 or h < 9

def load(name, default):
    try: return json.load(open(os.path.join(HOME, name)))
    except (OSError, ValueError): return default

def save(name, v):
    fd = os.open(os.path.join(HOME, name), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w') as f: json.dump(v, f, ensure_ascii=False)

def run(new, sched, alive, sender=send, now=None):
    """new = [{no, sheet, gen, cls, name, tel}] 이번에 명단에 새로 들어간 주문. alive(no) = 아직 취소·환불 아닌가.
    → 보낸 것 [[no, 받은번호]] (시트 표시용)."""
    now = now or time.time()
    live = os.path.exists(os.path.join(HOME, 'purchase_sms_live'))
    sent, queue, warned = load('purchase_sms_sent.json', {}), load('purchase_sms_queue.json', []), load('purchase_sms_warned.json', {})
    queue += [n for n in new if n['no'] not in sent and all(q['no'] != n['no'] for q in queue)]
    if quiet(now):
        save('purchase_sms_queue.json', queue); return []
    done, keep, today = [], [], time.strftime('%Y-%m-%d', time.localtime(now))
    for n in queue:
        if n['no'] in sent or not alive(n['no']): continue
        row = match(sched, n['sheet'], n['gen'], n['cls'])
        if not row or not when_text(row[2]) or not row[3].strip():
            k = f"{n['sheet']} {n['gen']} {n['cls']}"
            if warned.get(k) != today:
                sender(ADMIN, f'[피바 구매 문자] 「{k}」 개강 일정이 비어 있어 {n["name"]}님께 문자를 못 보냈습니다. 개강 일정 탭을 채우면 다음 확인 때 나갑니다.', '피바 구매 문자 확인 필요')
                warned[k] = today
            keep.append(n); continue
        if not n['tel']:
            if warned.get('tel' + n['no']) != today:
                sender(ADMIN, f'[피바 구매 문자] {n["name"]}님 연락처가 없어 문자를 못 보냈습니다(주문 {n["no"]}).', '피바 구매 문자 확인 필요')
                warned['tel' + n['no']] = today
            continue
        to = n['tel'] if live else SMS_TEST
        text = body(row) if live else f'[시험 · 실제 받을 사람 {n["name"]} {n["tel"]}]\n\n' + body(row)
        try: sender(to, text)
        except Exception as e: print('  문자 실패', n['no'], str(e)[:150]); keep.append(n); continue
        sent[n['no']] = {'at': time.strftime('%m/%d %H:%M', time.localtime(now)), 'to': 'live' if live else 'test'}
        done.append([n['no'], live])
        print('  문자', '보냄' if live else '시험(정환님께)', n['name'], row[1])
    save('purchase_sms_sent.json', sent); save('purchase_sms_queue.json', keep); save('purchase_sms_warned.json', warned)
    return done

def selftest():
    global HOME
    import tempfile; HOME = tempfile.mkdtemp()
    S = [['과정', '반', '개강 일시', '장소', '메모'], ['마스터', '21기 금요일 저녁반', '2027-01-08 19:00', '마포', ''],
         ['마스터', '21기 토요일 점심반', '', '마포', ''], ['프로', 'PROFESSIONAL CLASS', '2026-12-19 09:00', '종로', '']]
    assert match(S, 'MASTER', '21기', '금요일 저녁반 (19:00-21:00)')[1] == '21기 금요일 저녁반'
    assert match(S, 'MASTER', '20기', '금요일 저녁반 (19:00-21:00)') is None
    assert match(S, 'PRO', '', '')[1] == 'PROFESSIONAL CLASS'
    assert when_text('2027-01-08 19:00') == '2027년 1월 8일(금) 19시' and when_text('2026-12-19 09:30') == '2026년 12월 19일(토) 9시 30분'
    out = []
    snd = lambda to, t, s='': out.append((to, t))
    day = time.mktime((2026, 12, 10, 11, 0, 0, 0, 0, -1)); night = time.mktime((2026, 12, 10, 22, 0, 0, 0, 0, -1))
    a = {'no': '1', 'sheet': 'MASTER', 'gen': '21기', 'cls': '금요일 저녁반 (19:00-21:00)', 'name': '홍길동', 'tel': '01011112222'}
    b = dict(a, no='2', cls='토요일 점심반 (13:00-15:00)')
    assert run([a], S, lambda n: True, snd, night) == [] and not out, '밤에는 모아 둔다'
    r = run([], S, lambda n: True, snd, day)
    assert r == [['1', False]] and out[0][0] == SMS_TEST and '홍길동' in out[0][1] and '1월 8일(금) 19시' in out[0][1], '아침에 시험 번호로'
    out.clear(); assert run([a], S, lambda n: True, snd, day) == [] and not out, '같은 주문 두 번 안 보냄'
    assert run([b], S, lambda n: True, snd, day) == [] and len(out) == 1 and out[0][0] == ADMIN and '비어 있어' in out[0][1], '개강일 빈 반은 알림만'
    out.clear(); run([], S, lambda n: True, snd, day); assert not out, '알림은 하루 한 번'
    open(os.path.join(HOME, 'purchase_sms_live'), 'w').close()
    c = dict(a, no='3'); d = dict(a, no='4')
    assert run([c, d], S, lambda n: n != '4', snd, day) == [['3', True]] and out[-1][0] == '01011112222' and '[시험' not in out[-1][1], '실제 모드 · 취소 건 제외'
    print('자체 검사 통과')

if __name__ == '__main__':
    if '--selftest' in sys.argv: selftest()
