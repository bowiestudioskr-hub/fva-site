#!/usr/bin/env python3
"""피바 구매 안내 문자 — 명단 자동입력(students_sync.py)이 새 줄을 넣은 직후 부른다.
마스터 시트 「개강 일정」 탭에서 옵션에 맞는 줄을 찾아 「배정 반 / 개강 일시 / 장소」를 솔라피 문자로 보낸다.
  - 시험 모드(기본): 손님 대신 SMS_TEST 번호로만 보낸다. HOME/purchase_sms_live 파일이 있으면 실제 손님에게.
  - 개강일이 비었거나 맞는 줄이 없으면 보내지 않고 정환님께 알림(하루 한 번).
  - 밤에도 바로 보낸다(12/11 정환님). 같은 주문은 두 번 안 보낸다. 보내기 전 취소된 건은 뺀다.
  --selftest 규칙 검사
"""
import json, os, re, sys, time, hmac, hashlib, uuid, datetime, urllib.request
HOME = os.environ.get('FVA_HOME') or os.path.expanduser('~/Library/Application Support/fva')
ADMIN = '01062757558'           # 정환님 — 시험 문자·「일정 비어 있음」 알림만 받는다
SMS_TEST = ADMIN
COURSE = {'MASTER': '마스터', 'BASIC': '베이직', 'PRO': '프로'}
WD = '월화수목금토일'

def norm(s): return re.sub(r'\([^)]*\)|\s', '', s or '')

def day_of(s):
    m = re.match(r'\s*(\d{4})-(\d{1,2})-(\d{1,2})', s or '')
    return datetime.date(*map(int, m.groups())) if m else None

def current(sched, today=None):
    """과정마다 지금 보여줄 기수의 줄만(12/13 정환님: 21기가 끝나면 엑셀에 적힌 22기로 저절로). 리틀리 그림·카톡 자동응답이 같이 쓴다.
    아직 안 열린 기수 중 가장 빠른 것. 다음 기수가 아직 안 적혔으면 마지막 기수를 그대로 둔다. 일시가 빈 줄은 아직 안 정해진 것으로 보고 건너뛴다.
    기수 = 마스터는 「21기」, 나머지는 개강일이 13일 안으로 붙어 있는 줄끼리."""
    today = today or datetime.date.today(); out = [sched[0]]
    by = {c: [] for c in ('베이직', '마스터', '프로')}
    for r in [list(x) + [''] * 5 for x in sched[1:] if any(c.strip() for c in x)]:
        c = r[0].strip()
        if not c: raise ValueError(f'과정 이름 확인: {r[1].strip()}')
        if 'OO' in c: continue      # 아직 이름을 안 정한 새 클래스 칸
        by.setdefault(c, [])
        if not r[2].strip() or '마감' in r[4]: continue      # 메모에 「마감」 = 안내에서만 뺀다(구매 문자는 그대로)
        try: d = day_of(r[2]) if when_text(r[2]) else None
        except ValueError: d = None
        if not d: raise ValueError(f'개강 일시 확인: {r[1].strip()} 「{r[2].strip()}」')
        by[c].append((d, r))
    for c, rows in by.items():
        groups = []
        for d, r in sorted(rows, key=lambda x: x[0]):
            g = re.match(r'\d+기', r[1].strip()) if c == '마스터' else None
            hit = next((x for x in groups if x['g'] == g.group(0)), None) if g else (groups[-1] if groups and not groups[-1]['g'] and (d - groups[-1]['end']).days <= 13 else None)
            if not hit: groups.append(hit := {'g': g and g.group(0), 'rows': []})
            hit['rows'].append(r); hit['end'] = d
        if groups: out += next((x for x in groups if x['end'] >= today), groups[-1])['rows']
    return out

def match(sched, sheet, gen, cls, today=None):
    """개강 일정 탭 줄들 중 이 주문에 맞는 한 줄. 옵션 「금요일 저녁반 (19:00-21:00)」 + 기수 「21기」 ↔ 탭 「21기 금요일 저녁반」."""
    rows = [r for r in sched[1:] if len(r) >= 4 and r[0].strip() == COURSE.get(sheet)]
    key = norm(gen + cls)
    hit = [r for r in rows if norm(r[1]) and key.startswith(norm(r[1]))]
    if not hit and sheet == 'PRO': hit = rows          # 프로는 옵션이 없다
    if len(hit) > 1:      # 같은 반의 지난 줄·다음 줄이 같이 있으면 앞으로 열릴 것 중 가장 빠른 줄
        hit = sorted((r for r in hit if when_text(r[2]) and day_of(r[2]) >= (today or datetime.date.today())), key=lambda r: day_of(r[2]))[:1]
    return hit[0] if len(hit) == 1 else None

def new_class(sched, product):
    """새 클래스(엑셀 보라색 칸): 스토어 상품 이름에 들어 있는 과정 이름. 없으면 None. 여럿이면 가장 긴 이름."""
    names = {r[0].strip() for r in sched[1:] if r[0].strip() and 'OO' not in r[0] and r[0].strip() not in COURSE.values()}
    return max((c for c in names if norm(c).lower() in norm(product).lower()), key=len, default=None)

def match_new(sched, course, gen, cls, today=None):
    """새 클래스 주문에 맞는 한 줄. 반 이름이 옵션에 들어 있어야 하고, 옵션이 없으면 반이 하나뿐일 때만. 헷갈리면 None(안 보냄)."""
    bare = lambda b: re.sub(r'^\d+기', '', norm(b))
    def ok(r):
        g = re.match(r'\d+기', norm(r[1]))
        return r[0].strip() == course and r[1].strip() and not (g and gen and g.group(0) != gen) and (not norm(cls) or bare(r[1]) in norm(cls))
    hit = [r for r in sched[1:] if ok(r)]
    if len({bare(r[1]) for r in hit}) != 1: return None
    if len(hit) > 1: hit = sorted((r for r in hit if when_text(r[2]) and day_of(r[2]) >= (today or datetime.date.today())), key=lambda r: day_of(r[2]))[:1]
    return hit[0] if hit else None

def when_text(s):
    m = re.match(r'\s*(\d{4})-(\d{1,2})-(\d{1,2})\s+(\d{1,2}):(\d{2})', s or '')
    if not m: return None
    y, mo, d, h, mi = map(int, m.groups())
    w = WD[datetime.date(y, mo, d).weekday()]
    return f'{y}년 {mo}월 {d}일({w}) {h}시' + (f' {mi}분' if mi else '')

def body(row):
    return ('안녕하세요 FVA아카데미 입니다!\n'
            f"{('베이직 클래스 ' if row[0].strip() == '베이직' else '' if row[0].strip() in COURSE.values() or row[0].strip() in row[1] else row[0].strip() + ' ') + row[1].strip()} 수강 신청이 확인되었습니다.\n\n"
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

MAIL_URL = 'https://script.google.com/macros/s/AKfycbxWKkz5rS112O8ePWYgFqEl9S5Cb-gZjLcxS3eTpnhzloGA2dtr3rN00rOso-0Mwo0/exec'   # 501 스크립트의 메일 통로(같은 피바 계정, 받는 주소 고정)

def mail(subject, text):
    k = open(os.path.join(HOME, 'oh501_admin_key')).read().strip()
    r = urllib.request.urlopen(urllib.request.Request(MAIL_URL, json.dumps({'install': k, 'fvamail': 1, 'subject': subject, 'body': text}).encode(), {'Content-Type': 'text/plain'}), timeout=60)
    res = json.loads(r.read())
    if not res.get('ok'): raise RuntimeError('메일 실패: ' + str(res)[:150])

def status_of(mid):
    """솔라피에서 메시지 하나의 지금 상태 → (코드, 이유). 4000 = 수신 완료, 2000·3000 = 아직 가는 중."""
    C = json.load(open(os.path.join(HOME, 'solapi.json')))
    date = datetime.datetime.now(datetime.timezone.utc).isoformat(); salt = uuid.uuid4().hex
    sig = hmac.new(C['secret'].encode(), (date + salt).encode(), hashlib.sha256).hexdigest()
    h = {'Authorization': f"HMAC-SHA256 apiKey={C['key']}, date={date}, salt={salt}, signature={sig}"}
    d = json.loads(urllib.request.urlopen(urllib.request.Request('https://api.solapi.com/messages/v4/list?messageId=' + mid, None, h), timeout=30).read())
    m = next(iter((d.get('messageList') or {}).values()), {})
    return str(m.get('statusCode') or ''), m.get('reason') or m.get('statusMessage') or ''

def solapi(path, body=None):
    C = json.load(open(os.path.join(HOME, 'solapi.json')))
    date = datetime.datetime.now(datetime.timezone.utc).isoformat(); salt = uuid.uuid4().hex
    sig = hmac.new(C['secret'].encode(), (date + salt).encode(), hashlib.sha256).hexdigest()
    h = {'Authorization': f"HMAC-SHA256 apiKey={C['key']}, date={date}, salt={salt}, signature={sig}", 'Content-Type': 'application/json'}
    return json.loads(urllib.request.urlopen(urllib.request.Request('https://api.solapi.com' + path, json.dumps(body).encode() if body else None, h), timeout=30).read())

def approved(tpl, name, label, now, mailer, api):
    """카카오 심사 상태. 승인됐으면 켜진 시각, 아니면 None. 10분마다만 묻고, 승인·반려 때 메일 1통."""
    st = load(name, {})
    if st.get('status') == 'APPROVED': return st['on']
    if now - st.get('at', 0) < 600: return None
    new = api('/kakao/v2/templates/' + tpl).get('status') or ''
    if new in ('APPROVED', 'REJECTED') and new != st.get('status'):
        try: mailer(f'[{label}] ' + ('✅ 카카오 승인, 켜졌습니다' if new == 'APPROVED' else '⚠️ 카카오 심사 반려'), '이제 네 명에게 카톡이 갑니다.' if new == 'APPROVED' else '문구를 고쳐 다시 심사를 넣어야 합니다.')
        except Exception as x: print('  메일 실패', str(x)[:120]); return None
    st = {'status': new, 'at': now, 'on': now if new == 'APPROVED' else None}; save(name, st)
    return st['on']

def moved(conf, key, label, now, mailer, api):
    """새 문구·새 채널(conf['next_'+key] = {tpl, pf})이 승인되면 그쪽으로 저절로 넘어간다. 그전까지는 쓰던 것으로 계속 보낸다(12/14 501 → 피바 채널)."""
    nx = conf.get('next_' + key)
    if nx and approved(nx['tpl'], f'next_{key}_state.json', label, now, mailer, api):
        conf = load('team_alert.json', conf); conf[key] = nx['tpl']; conf['pf_' + key] = nx['pf']; conf.pop('next_' + key, None)
        if nx.get('full'): conf['full'] = True
        save('team_alert.json', conf); save(f'next_{key}_state.json', {})      # 다음에 또 바꿀 때 옛 승인이 남아 있지 않게
        save({'tpl': 'team_state.json', 'tpl_sched': 'team_sched_state.json'}[key], {'status': 'APPROVED', 'at': now, 'on': now})      # 새 채널로 켜진 때부터만 보낸다(밀린 것 몰아 보내지 않음)
    return conf

def deliver(e, conf, tpl, variables, now, look, api, keep):
    """e 한 건을 팀 네 명에게 한 번씩. 사람마다 기록(e['team'])하고 한 사람이 실패해도 나머지는 보낸다. keep() = 기록 저장."""
    T = e.setdefault('team', {})
    for to in conf['to']:
        r = T.setdefault(to, {'n': 0, 'at': 0, 'ok': None})
        if r['ok'] is not None or now - r['at'] <= 60: continue
        if r.get('mid'):      # 정말 도착했는지 한 번 더 본다
            try: code, why = look(r['mid'])
            except Exception: continue
            if code in ('2000', '3000', '') and now - r['at'] < 1800: continue
            r['ok'] = code == '4000'; r['why'] = '' if r['ok'] else (code + ' ' + why).strip() or '응답 없음'; keep(); continue
        r['n'] += 1; r['at'] = now; keep()      # 보내기 전에 적는다
        try:
            r['mid'] = (api('/messages/v4/send', {'message': {'to': to, 'from': load('solapi.json', {}).get('from', ''), 'kakaoOptions': {'pfId': conf.get('pf_tpl_sched' if tpl == conf.get('tpl_sched') else 'pf_tpl') or conf['pf'], 'templateId': tpl, 'disableSms': True, 'variables': variables}}}) or {}).get('messageId') or ''
            if not r['mid']: raise RuntimeError('발송 번호 없음')
        except Exception as x:
            print('  팀 카톡 실패', str(x)[:120])
            if r['n'] >= 3: r['ok'] = False; r['why'] = str(x)[:80]
        keep()

def team(now=None, look=status_of, mailer=mail, api=solapi, excel=None):
    """구매 문자 결과가 나오면 팀 네 명에게 카톡(알림톡) 1통씩(12/13 정환님). 받는 번호·템플릿은 HOME/team_alert.json(저장소에 안 올림).
    excel(e) = 그 사람 줄이 명단 엑셀에 정말 있는지(12/14 「엑셀 기입 완료」). 못 읽으면 30분까지 다시 보고, 그래도 안 되면 「확인 필요」."""
    now = now or time.time(); conf = load('team_alert.json', None)
    if conf: conf = moved(conf, 'tpl', '피바 문자 카톡 알림', now, mailer, api)
    if conf and conf.get('stop_old') and not conf.get('pf_tpl'): return      # 12/14 정환님 「오공일 방에 오는건 중지해줘」: 피바 채널 승인 전엔 안 보낸다
    on = conf and approved(conf['tpl'], 'team_state.json', '피바 문자 카톡 알림', now, mailer, api)
    if not on: return
    log = load('purchase_sms_log.json', [])
    for e in log:
        if e.get('live') and e.get('mailed') and e['t'] >= on - 1800:      # 켜지기 전 것은 몰아서 보내지 않는다
            V = {'#{이름}': e['name'], '#{반}': e['ban'], '#{개강일시}': e['when'], '#{결과}': e['status']}
            if conf.get('pf_tpl'):      # 짧은 문구
                if 'xl' not in e and not e.get('team'):
                    try: e['xl'] = '완료' if excel and excel(e) else '확인 필요'
                    except (Exception, SystemExit) as x:
                        print('  엑셀 확인 실패', str(x)[:100])
                        if now - e['t'] < 1800: continue
                        e['xl'] = '확인 필요'
                V = {'#{이름}': e['name'], '#{반}': e['ban'], '#{결과}': e['status'] + ('' if e['status'] == '수신 완료' else ' (직접 안내 필요)'), '#{엑셀}': e.get('xl', '확인 필요')}
                if conf.get('full'):      # 12/15 감독님 「개강일이랑 시간 장소 잘 보내졌는지 더블체크」: 엑셀이 아니라 실제로 나간 문자에서 꺼낸다
                    pick = lambda k: (re.search(rf'(?m)^{k} : (.+)$', e.get('text') or '') or ['', '확인 필요'])[1].strip()
                    V.update({'#{개강일시}': pick('개강 일정'), '#{장소}': pick('장소')})
            deliver(e, conf, conf['tpl'], V, now, look, api, lambda: save('purchase_sms_log.json', log[-200:]))

def check(now=None, look=status_of, mailer=mail):
    """보낸 문자의 최종 결과를 확인해 건마다 메일 1통. 501 안내 확인 메일과 같은 방식. 기록은 purchase_sms_log.json(비서실장 피바 탭이 읽음)."""
    now = now or time.time()
    log = load('purchase_sms_log.json', [])
    changed = False
    for e in log:
        if e.get('mailed') or not e.get('mid'): continue
        try: code, why = look(e['mid'])
        except Exception as x: print('  문자 결과 확인 실패', str(x)[:120]); continue
        late = now - e['t'] > 1800
        if code in ('2000', '3000', '') and not late: continue
        e['status'] = '수신 완료' if code == '4000' else ('결과 안 나옴(30분)' if code in ('2000', '3000', '') else f'실패 {code} {why}'.strip())
        head = '✅' if code == '4000' else '⚠️'
        try:
            mailer(f"[피바 구매 문자] {head} {e['name']} · {e['ban']} · {e['status']}",
                   f"받는 사람 : {e['name']} {e['tel']}\n반 : {e['ban']}\n개강 : {e['when']}\n보낸 시각 : {e['at']}\n결과 : {e['status']}" + ('' if e['live'] else '\n\n(시험 모드 — 실제로는 정환님 번호로 감)') + '\n\n보낸 내용\n' + e['text'])
            e['mailed'] = True
        except Exception as x: print('  확인 메일 실패', str(x)[:120])
        changed = True
    if changed: save('purchase_sms_log.json', log[-200:])

def problems(sched, now=None):
    """개강 일정 탭에서 지금 고쳐야 할 것 목록(메일 점검과 비서실장이 같이 쓴다)."""
    now = now or time.time(); rows = [r + [''] * 5 for r in sched if any(c.strip() for c in r)]; probs = []
    for r in rows:
        name = f"{r[0].strip()} {r[1].strip()}".strip()
        if not r[1].strip() or not r[0].strip() or 'OO' in r[0]: probs.append(f'{name}: 반 이름이 비었거나 새 클래스 제목이 아직 「OO」임')
        elif not when_text(r[2]): probs.append(f'{name}: 개강 일시 형식이 「2027-01-08 19:00」 꼴이 아님 → 이 반 결제는 문자가 안 나감')
        elif not r[3].strip(): probs.append(f'{name}: 장소가 비어 있음 → 이 반 결제는 문자가 안 나감')
        # 개강일이 지난 반은 문제로 안 본다(12/15 정환님 「일정이 빠져도 됨」). 그 반이 팔리면 run()이 문자를 멈추고 알린다
    return probs

def audit(sched, now=None, mailer=None):
    """「개강 일정」 탭 하루 한 번 점검(12/10 정환님 「엑셀도 주기적으로 체크」). 문제가 있으면 메일 1통. 바뀐 내용은 notice()가 바로 알린다.
    ponytail: 스토어에서 지금 파는 반 목록과 맞춰 보진 못한다(커머스API 열쇠에 상품 읽기 권한 없음). 권한 추가하면 그때 비교."""
    mailer = mailer or mail
    now = now or time.time(); today = time.strftime('%Y-%m-%d', time.localtime(now))
    st = load('schedule_audit.json', {})
    if st.get('day') == today: return st
    rows = [r + [''] * 5 for r in sched[1:] if any(c.strip() for c in r)]
    probs = problems(sched[1:], now)
    sig = json.dumps(rows, ensure_ascii=False)
    if probs and (probs != st.get('probs') or time.localtime(now).tm_wday == 0):      # 같은 문제는 월요일에만 다시 알림
        body = '확인할 것\n' + '\n'.join('· ' + p for p in probs) + '\n\n' + \
               '지금 탭 내용\n' + '\n'.join(f'· {r[0]} | {r[1]} | {r[2]} | {r[3]}' for r in rows) + \
               '\n\nhttps://docs.google.com/spreadsheets/d/1taHd_PEIlT5_BlrlyhEB5AisMJLBtXKPO-UgflIhHMg/edit#gid=354688540'
        try: mailer(f'[피바 개강 일정] ⚠️ 확인 {len(probs)}건', body)
        except Exception as x: print('  일정 점검 메일 실패', str(x)[:120]); return st
    st = {'day': today, 'sig': sig, 'probs': probs, 'rows': [r[:4] for r in rows]}
    save('schedule_audit.json', st)
    return st

def diff(old, new):
    """개강 일정 줄들을 비교해 [{what, kind, before, after, text}]. 추가·빠짐은 전/후가 없다 (12/14 정환님 「어떤게 어떻게 바꼈는지도」). 바뀐 칸만 적는다."""
    cut = lambda rs: [[str(c).strip() for c in (list(r) + [''] * 5)[:5]] for r in rs if any(str(c).strip() for c in r) and 'OO' not in str(r[0])]
    old, new = cut(old), cut(new)
    for r in list(old):
        if r in new: old.remove(r); new.remove(r)
    name = lambda r: f'{r[0]} {r[1]}'.strip()
    tell = lambda r, i: ('개강 ' + (when_text(r[2]) or r[2] or '미정'), '장소 ' + (r[3] or '비어 있음'), '메모 ' + (r[4] or '없음'))[i - 2] if i > 1 else '반 이름 ' + r[1]
    out, pairs = [], []
    for same in (lambda a, b: a[:2] == b[:2], lambda a, b: a[0] == b[0] and a[2] == b[2] and a[2]):      # 같은 반 먼저, 다음은 시각이 같은 반(이름만 고침)
        for a in list(old):
            b = next((b for b in new if same(a, b)), None)
            if b: old.remove(a); new.remove(b); pairs.append((a, b))
    for a, b in pairs:
        ch = [i for i in range(1, 5) if a[i] != b[i]]
        out.append({'what': name(b), 'kind': '변경', 'before': ', '.join(tell(a, i) for i in ch), 'after': ', '.join(tell(b, i) for i in ch),
                    'text': ', '.join(tell(a, i) + ' → ' + re.sub(r'^(개강|장소|메모|반 이름) ', '', tell(b, i)) for i in ch)})
    full = lambda r: ', '.join(tell(r, i) for i in (2, 3))
    return out + [{'what': name(r), 'kind': '빠짐', 'text': full(r)} for r in old] + [{'what': name(r), 'kind': '새로 추가', 'text': full(r)} for r in new]

def diff_text(ch): return '\n\n'.join(f"■ {c['what']} ({c['kind']})\n" + (f"전 : {c['before']}\n후 : {c['after']}" if c['kind'] == '변경' else c['text']) for c in ch)

def shown_change(st, rows):
    """리틀리·카톡 자동답변 메일 앞에 붙일 「바뀐 내용」. st['rows'] = 지난번에 걸린 줄들."""
    ch = diff(st['rows'], rows) if st.get('rows') is not None else []
    return '바뀐 내용\n' + diff_text(ch) + '\n\n' if ch else ''

def notice(rows, now=None, mailer=None, api=None, look=None):
    """엑셀 개강 일정이 바뀌면 5분 동안 더 안 바뀔 때 한 번만 메일 1통 + 팀 카톡. 리틀리 자동화(서버 2분마다)가 부른다."""
    now = now or time.time(); st = load('schedule_change.json', {})
    rows = [[str(c) for c in r[:5]] for r in rows]
    if not any(any(r) for r in rows): return      # 엑셀을 빈 채로 읽은 것 — 「전부 빠짐」으로 잘못 알리지 않는다
    if 'base' not in st: st = {'base': rows, 'seen': rows, 'since': now, 'q': []}
    elif rows != st['seen']: st.update(seen=rows, since=now)
    elif rows != st['base'] and now - st['since'] >= 300:
        ch = diff(st['base'], rows)
        if ch:
            (mailer or mail)(f"[피바 개강 일정] {ch[0]['what']}" + (f" 외 {len(ch) - 1}건 바뀜" if len(ch) > 1 else ' ' + ch[0]['kind']),
                   diff_text(ch) + ('\n\n이미 등록한 수강생이 있으면 직접 안내가 필요합니다.' if any(c['kind'] != '새로 추가' for c in ch) else '') + '\n\n지금 엑셀 내용\n' + '\n'.join('· ' + ' | '.join(r[:4]) for r in rows if any(r)) +
                   '\n\nhttps://docs.google.com/spreadsheets/d/1taHd_PEIlT5_BlrlyhEB5AisMJLBtXKPO-UgflIhHMg/edit#gid=354688540')
            if len(ch) > 3: ch = ch[:2] + [{'what': f'그 외 {len(ch) - 2}건', 'kind': '변경', 'text': '메일이나 개강 일정 엑셀에서 확인'}]
            st['q'] = (st['q'] + [dict(c, t=now) for c in ch])[-30:]
        st['base'] = rows
    save('schedule_change.json', st)
    conf = load('team_alert.json', None) or {}
    conf = moved(conf, 'tpl_sched', '피바 개강 일정 카톡 알림', now, mailer or mail, api or solapi)
    on = conf.get('tpl_sched') and not (conf.get('stop_old') and not conf.get('pf_tpl_sched')) and approved(conf['tpl_sched'], 'team_sched_state.json', '피바 개강 일정 카톡 알림', now, mailer or mail, api or solapi)
    for e in st['q'] if on else []:
        if e['t'] >= on - 1800: deliver(e, conf, conf['tpl_sched'], {'#{과정}': e['what'], '#{구분}': e['kind'], '#{내용}': e['text']}, now, look or status_of, api or solapi, lambda: save('schedule_change.json', st))

def load(name, default):
    try: return json.load(open(os.path.join(HOME, name)))
    except (OSError, ValueError): return default

def save(name, v):
    fd = os.open(os.path.join(HOME, name), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w') as f: json.dump(v, f, ensure_ascii=False)

def hold(new):
    sent, queue = load('purchase_sms_sent.json', {}), load('purchase_sms_queue.json', [])
    save('purchase_sms_queue.json', queue + [n for n in new if n['no'] not in sent and all(q['no'] != n['no'] for q in queue)])

def run(new, sched, alive, sender=send, now=None):
    """new = [{no, sheet, gen, cls, name, tel}] 이번에 명단에 새로 들어간 주문. alive(no) = 아직 취소·환불 아닌가.
    → 보낸 것 [[no, 받은번호]] (시트 표시용)."""
    now = now or time.time()
    live = os.path.exists(os.path.join(HOME, 'purchase_sms_live'))
    sent, queue, warned = load('purchase_sms_sent.json', {}), load('purchase_sms_queue.json', []), load('purchase_sms_warned.json', {})
    queue += [n for n in new if n['no'] not in sent and all(q['no'] != n['no'] for q in queue)]
    done, keep, today = [], [], time.strftime('%Y-%m-%d', time.localtime(now))
    for n in queue:
        if n['no'] in sent or not alive(n['no']): continue
        if n['sheet'] == 'NEW':
            c = new_class(sched, n['product'])
            if not c:      # 엑셀에 없는 상품: 상품마다 한 번만 알리고, 제목을 맞추면 나가게 14일 들고 있는다
                k = 'new' + n['product']
                if k not in warned:
                    try:
                        mail('[피바 구매 문자] ⚠️ 엑셀에 없는 새 상품 · ' + n['product'][:40], f"{n['name']}님이 「{n['product']}」을 샀는데, 개강 일정 탭에 이 상품 이름에 들어 있는 클래스 제목이 없어 문자를 안 보냈습니다.\n수업이면 보라색 칸 제목을 상품 이름과 맞춰 주세요. 14일 안에 맞추면 저절로 나갑니다. 수업이 아니면 그냥 두시면 됩니다.")
                        sender(ADMIN, f"[피바 구매 문자] {n['name']}님이 산 「{n['product'][:40]}」이 개강 일정 엑셀에 없어 안내 문자를 안 보냈습니다. 수업이면 엑셀 제목을 상품 이름과 맞춰 주세요(14일 안이면 저절로 나갑니다).", '피바 구매 문자 확인 필요')      # 12/17 메일을 꺼서 문자로
                        warned[k] = today
                    except Exception as x: print('  메일 실패', str(x)[:100])
                if now - n['t'] < 14 * 86400: keep.append(n)
                continue
            row = match_new(sched, c, n['gen'], n['cls'])
        else: row = match(sched, n['sheet'], n['gen'], n['cls'])
        if not row or not when_text(row[2]) or not row[3].strip():
            k = f"{n.get('product') or n['sheet']} {n['gen']} {n['cls']}"
            if warned.get(k) != today:
                msg = f'[피바 구매 문자] 「{k}」 개강 일정에서 맞는 반을 못 찾아(비었거나 반 이름이 다름) {n["name"]}님께 문자를 못 보냈습니다. 개강 일정 탭을 채우면 다음 확인 때 나갑니다.'
                try: sender(ADMIN, msg, '피바 구매 문자 확인 필요')
                except Exception as x: print('  알림 문자 실패', str(x)[:100])
                try: mail('[피바 구매 문자] ⚠️ 개강 일정 비어 있음 · ' + n['name'], msg)
                except Exception as x: print('  메일 실패', str(x)[:100])
                warned[k] = today
            keep.append(n); continue
        if day_of(row[2]) < datetime.date.fromtimestamp(now):      # 12/15 다음 일정이 아직 없을 때 지난 개강일로 안내하지 않는다. 주문마다 한 번만 알리고 30일 들고 있는다
            if 'past' + n['no'] not in warned:
                msg = f'[피바 구매 문자] {n["name"]}님이 「{row[0].strip()} {row[1].strip()}」을 샀는데 엑셀의 개강일({row[2].strip()[:10]})이 지나 안내 문자를 안 보냈습니다. 직접 안내해 주세요. 30일 안에 새 개강일을 적으면 그 날짜로 문자가 저절로 나갑니다.'
                try:
                    mail('[피바 구매 문자] ⚠️ 개강일이 지나 안 보냄 · ' + n['name'], msg); warned['past' + n['no']] = today
                    sender(ADMIN, msg, '피바 구매 문자 확인 필요')
                except Exception as x: print('  알림 실패', str(x)[:100])
            if now - n.setdefault('t', now) < 30 * 86400: keep.append(n)
            continue
        if not n['tel']:
            if warned.get('tel' + n['no']) != today:
                msg = f'[피바 구매 문자] {n["name"]}님 연락처가 없어 문자를 못 보냈습니다(주문 {n["no"]}).'
                try: sender(ADMIN, msg, '피바 구매 문자 확인 필요')
                except Exception as x: print('  알림 문자 실패', str(x)[:100])
                try: mail('[피바 구매 문자] ⚠️ 연락처 없음 · ' + n['name'], msg)
                except Exception as x: print('  메일 실패', str(x)[:100])
                warned['tel' + n['no']] = today
            continue
        to = n['tel'] if live else SMS_TEST
        text = body(row) if live else f'[시험 · 실제 받을 사람 {n["name"]} {n["tel"]}]\n\n' + body(row)
        try: res = sender(to, text) or {}
        except Exception as e: print('  문자 실패', n['no'], str(e)[:150]); keep.append(n); continue
        sent[n['no']] = {'at': time.strftime('%m/%d %H:%M', time.localtime(now)), 'to': 'live' if live else 'test'}
        save('purchase_sms_sent.json', sent)      # 보내자마자 적는다 — 뒤에서 멈춰도 같은 사람에게 두 번 안 가게
        log = load('purchase_sms_log.json', [])
        log.append({'t': now, 'at': time.strftime('%m/%d %H:%M', time.localtime(now)), 'no': n['no'], 'name': n['name'], 'tel': n['tel'],
                    'ban': row[1].strip(), 'when': when_text(row[2]), 'live': live, 'mid': res.get('messageId', ''), 'status': '보내는 중', 'text': text})
        save('purchase_sms_log.json', log[-200:])
        done.append([n['no'], live])
        print('  문자', '보냄' if live else '시험(정환님께)', n['name'], row[1])
    save('purchase_sms_sent.json', sent); save('purchase_sms_queue.json', keep); save('purchase_sms_warned.json', warned)
    return done

def selftest():
    global HOME, mail
    import tempfile; HOME = tempfile.mkdtemp(); mails = []; mail = lambda s, b: mails.append(s)
    S = [['과정', '반', '개강 일시', '장소', '메모'], ['마스터', '21기 금요일 저녁반', '2027-01-08 19:00', '마포', ''],
         ['마스터', '21기 토요일 점심반', '', '마포', ''], ['프로', 'PROFESSIONAL CLASS', '2026-12-19 09:00', '종로', '']]
    assert match(S, 'MASTER', '21기', '금요일 저녁반 (19:00-21:00)')[1] == '21기 금요일 저녁반'
    assert match(S, 'MASTER', '20기', '금요일 저녁반 (19:00-21:00)') is None
    assert match(S, 'PRO', '', '')[1] == 'PROFESSIONAL CLASS'
    assert match(S + [['베이직', '평일반', '2026-12-17 19:30', '연희', '']], 'BASIC', '', '평일반 (목 19:30-22:30)')[1] == '평일반'
    assert '베이직 클래스 평일반 수강' in body(['베이직', '평일반', '2026-12-17 19:30', '연희', ''])
    assert when_text('2027-01-08 19:00') == '2027년 1월 8일(금) 19시' and when_text('2026-12-19 09:30') == '2026년 12월 19일(토) 9시 30분'
    out = []
    snd = lambda to, t, s='': out.append((to, t))
    day = time.mktime((2026, 12, 10, 11, 0, 0, 0, 0, -1)); night = time.mktime((2026, 12, 10, 22, 0, 0, 0, 0, -1))
    a = {'no': '1', 'sheet': 'MASTER', 'gen': '21기', 'cls': '금요일 저녁반 (19:00-21:00)', 'name': '홍길동', 'tel': '01011112222'}
    b = dict(a, no='2', cls='토요일 점심반 (13:00-15:00)')
    r = run([a], S, lambda n: True, snd, night)
    assert r == [['1', False]] and out[0][0] == SMS_TEST and '홍길동' in out[0][1] and '1월 8일(금) 19시' in out[0][1], '밤에도 바로(시험 번호로)'
    out.clear(); assert run([a], S, lambda n: True, snd, day) == [] and not out, '같은 주문 두 번 안 보냄'
    assert run([b], S, lambda n: True, snd, day) == [] and len(out) == 1 and out[0][0] == ADMIN and '못 찾아' in out[0][1], '개강일 빈 반은 알림만'
    out.clear(); run([], S, lambda n: True, snd, day); assert not out, '알림은 하루 한 번'
    open(os.path.join(HOME, 'purchase_sms_live'), 'w').close()
    c = dict(a, no='3'); d = dict(a, no='4')
    assert run([c, d], S, lambda n: n != '4', snd, day) == [['3', True]] and out[-1][0] == '01011112222' and '[시험' not in out[-1][1], '실제 모드 · 취소 건 제외'
    # 개강일이 지난 반: 손님께 안 보내고 한 번만 알림 → 새 날짜가 적히면 나감. 개강 당일은 그대로 보냄
    W = S[:1] + [['베이직', '평일반', '2026-12-17 19:30', '연희', '']]; w = dict(a, no='9', sheet='BASIC', gen='', cls='평일반 (목 19:30-22:30)', tel='01099998888'); d17 = time.mktime((2026, 12, 17, 20, 0, 0, 0, 0, -1)); w['t'] = d17 + 86400
    save('purchase_sms_queue.json', []); out.clear(); assert run([w], W, lambda n: True, snd, d17 + 86400) == [] and [o[0] for o in out] == [ADMIN] and '지나' in out[0][1]
    assert run([], W, lambda n: True, snd, d17 + 2 * 86400) == [] and len(out) == 1, '한 번만 알림'
    assert run([], S[:1] + [['베이직', '평일반', '2027-02-04 19:30', '연희', '']], lambda n: True, snd, d17 + 3 * 86400) == [['9', True]] and out[-1][0] == '01099998888' and '2월 4일' in out[-1][1]
    assert run([dict(w, no='10')], W, lambda n: True, snd, d17) == [['10', True]], '당일은 보냄'
    save('purchase_sms_log.json', [e for e in load('purchase_sms_log.json', []) if e['no'] not in ('9', '10')])
    # 결과 확인: 가는 중이면 기다리고, 수신 완료면 메일 1통, 다시는 안 보냄
    ms = []; mailer = lambda s, b: ms.append(s)
    L = load('purchase_sms_log.json', []); L[-1]['mid'] = 'M1'; save('purchase_sms_log.json', L)
    check(day + 60, lambda m: ('3000', ''), mailer); assert not ms, '가는 중이면 메일 안 함'
    check(day + 60, lambda m: ('4000', ''), mailer); assert len(ms) == 1 and '수신 완료' in ms[0]
    check(day + 60, lambda m: ('4000', ''), mailer); assert len(ms) == 1, '한 번만'
    L = load('purchase_sms_log.json', []); L.append(dict(L[-1], mid='M2', mailed=False, t=day)); save('purchase_sms_log.json', L)
    check(day + 4000, lambda m: ('3000', ''), mailer); assert '30분' in ms[-1], '오래 안 끝나면 알림'
    # 팀 카톡: 승인 전엔 안 보냄 → 승인되면 켜짐 → 네 명에게 한 번씩, 실패는 그 사람만
    team(day, None, mailer, None)
    save('team_alert.json', {'to': ['01', '02', '03', '04'], 'tpl': 'T', 'pf': 'P'}); got = []; state = ['INSPECTING']
    def api(p, b=None):
        if not b: return {'status': state[0]}
        to = b['message']['to']; got.append(to)
        if to == '03': raise OSError('x')
        return {'messageId': 'K' + to}
    ok = lambda m: ('4000', '')
    team(day, ok, mailer, api); assert not got; state[0] = 'APPROVED'
    team(day + 60, ok, mailer, api); assert not got, '10분마다만 확인'
    team(day + 700, ok, mailer, api); assert got == ['01', '02', '03', '04'] * 2, (got, '로그 두 건')
    for i in range(6): team(day + 800 + i * 100, ok, mailer, api)
    assert got.count('01') == 2 and got.count('03') == 6, got
    assert [load('purchase_sms_log.json', [])[-1]['team'][k]['ok'] for k in ('01', '02', '03', '04')] == [True, True, False, True]
    # 개강 일정 점검: 지난 개강일·빈 장소를 잡고, 하루 한 번만, 바뀌면 알림
    am = []; ml = lambda s, b: am.append((s, b))
    st = audit(S, day, ml); assert len(am) == 1 and '장소' not in am[0][1].split('지금 탭')[0] and '형식' in am[0][1], am
    audit(S, day + 60, ml); assert len(am) == 1, '하루 한 번'
    S2 = S + [['프로', 'PRO 2기', '2026-12-25 09:00', '', ''], ['베이직', '평일반', '2026-12-01 09:00', '종로', '']]
    audit(S2, day + 86400, ml); assert len(am) == 2 and '지남' not in am[1][1]
    assert '장소가 비어' in am[1][1]
    # 바뀐 내용: 전→후, 5분 안정 뒤 메일 1통, 카톡은 승인 뒤 네 명에게
    A = [['베이직', '평일반', '2026-12-17 19:30', '연희', 'm'], ['프로', 'PRO', '2026-12-19 09:00', '종로', ''], ['마스터', '21기 금', '2027-01-08 19:00', '마포', '']]
    B = [A[0], ['프로', 'PRO', '2027-01-16 09:00', '종로', ''], ['마스터', '21기 금요일', '2027-01-08 19:00', '마포', ''], ['마스터', '22기 금', '', '마포', '']]
    assert diff(A, A[::-1]) == [] and diff(A, B)[0]['text'] == '개강 2026년 12월 19일(토) 9시 → 2027년 1월 16일(토) 9시'
    assert diff(A, B)[1]['before'] == '반 이름 21기 금' and diff(A, B)[2]['kind'] == '새로 추가' and '미정' in diff(A, B)[2]['text'] and diff(A, A[1:])[0]['kind'] == '빠짐' and '전 :' not in diff_text(diff(A, A[1:]))
    save('team_alert.json', {'to': ['01', '02', '03', '04'], 'tpl': 'T', 'pf': 'P', 'tpl_sched': 'S'}); got.clear(); nm = []; nml = lambda s, b: nm.append((s, b))
    for t, rs in ((0, A), (120, B), (240, B), (430, B), (560, B), (2000, B), (2200, B)): notice(rs, day + t, nml, api, ok)
    assert [x for x in nm if '바뀜' in x[0]] == [nm[1]] and '외 2건 바뀜' in nm[1][0] and '전 : 개강 2026년 12월 19일(토) 9시\n후 : 개강 2027년 1월 16일(토) 9시' in nm[1][1], nm
    assert got.count('01') == 3 and [q['team']['01']['ok'] for q in load('schedule_change.json', {})['q']] == [True] * 3, got
    notice(A, day + 3000, nml, api, ok); notice(B, day + 3100, nml, api, ok); notice(B, day + 3500, nml, api, ok); assert len(nm) == 2, '고쳤다 되돌리면 알리지 않는다'
    # 채널 옮기기: 심사 중엔 옛 문구, 승인되면 새 채널·짧은 문구·엑셀 확인
    st8 = ['INSPECTING']; out = []
    def api2(p, b=None):
        if b: out.append(b['message']); return {'messageId': 'm%d' % len(out)}
        return {'status': st8[0] if p.endswith('N') else 'APPROVED'}
    save('team_alert.json', {'to': ['01'], 'tpl': 'T', 'pf': 'P', 'next_tpl': {'tpl': 'N', 'pf': 'Q'}}); save('team_state.json', {'status': 'APPROVED', 'at': 0, 'on': 1})
    E1 = {'t': day, 'live': True, 'mailed': True, 'name': '가', 'ban': '반', 'when': 'w', 'status': '수신 완료', 'tel': '01'}
    save('purchase_sms_log.json', [dict(E1)]); team(day, ok, nml, api2, lambda e: True); k0 = out[0]['kakaoOptions']; assert (k0['pfId'], k0['templateId']) == ('P', 'T') and '#{개강일시}' in k0['variables']
    save('team_alert.json', dict(load('team_alert.json', {}), stop_old=True)); save('purchase_sms_log.json', [dict(E1)]); team(day + 60, ok, nml, api2, lambda e: True); assert len(out) == 1, '중지했으면 옛 채널로 안 보낸다'
    st8[0] = 'APPROVED'; save('purchase_sms_log.json', [dict(E1, t=day - 9000), dict(E1), dict(E1, name='나', status='실패 3104')]); team(day + 700, ok, nml, api2, lambda e: e['name'] == '가')
    assert len(out) == 3, '밀린 것은 안 보낸다'; k1, k2 = out[1]['kakaoOptions'], out[2]['kakaoOptions']; assert (k1['pfId'], k1['templateId'], k1['variables']['#{엑셀}']) == ('Q', 'N', '완료') and '#{개강일시}' not in k1['variables']
    assert k2['variables']['#{엑셀}'] == '확인 필요' and '직접 안내' in k2['variables']['#{결과}'] and 'next_tpl' not in load('team_alert.json', {})
    # 짧은 문구 → 개강일·장소 넣은 문구: 옛 승인 기록에 속지 않고, 승인되면 실제 문자에 적힌 값으로
    st8[0] = 'INSPECTING'; out.clear(); save('team_alert.json', dict(load('team_alert.json', {}), next_tpl={'tpl': 'FN', 'pf': 'Q', 'full': True}))
    E2 = dict(E1, t=day + 5000, text=body(['마스터', '21기 금요일 저녁반', '2027-01-08 19:00', '마포 5층', '']))
    save('purchase_sms_log.json', [dict(E2)]); team(day + 5000, ok, nml, api2, lambda e: True); assert out[0]['kakaoOptions']['templateId'] == 'N' and '#{장소}' not in out[0]['kakaoOptions']['variables']
    st8[0] = 'APPROVED'; save('purchase_sms_log.json', [dict(E2, t=day + 6000)]); team(day + 6000, ok, nml, api2, lambda e: True); k3 = out[1]['kakaoOptions']
    assert (k3['pfId'], k3['templateId'], k3['variables']['#{개강일시}'], k3['variables']['#{장소}']) == ('Q', 'FN', '2027년 1월 8일(금) 19시', '마포 5층'), k3
    # 기수 넘어가기
    D = datetime.date; H = S[0]
    T = [H, ['마스터', '21기 금', '2027-01-08 19:00', '', ''], ['마스터', '21기 토', '2027-01-09 13:00', '', ''], ['마스터', '22기 금', '2027-04-02 19:00', '', ''], ['마스터', '23기 금', '', '', ''],
         ['베이직', '평일반', '2026-12-17 19:30', '', ''], ['베이직', '주말반', '2026-12-19 13:30', '', ''], ['프로', 'P', '2027-01-16 09:00', '', ''], ['', '', '', '', '']]
    pick = lambda t, d: [(r[1], r[2][5:10]) for r in current(t, d)[1:]]
    assert pick(T, D(2026, 12, 18)) == [('평일반', '12-17'), ('주말반', '12-19'), ('21기 금', '01-08'), ('21기 토', '01-09'), ('P', '01-16')]
    assert ('21기 금', '01-08') in pick(T, D(2027, 1, 9)) and ('22기 금', '04-02') in pick(T, D(2027, 1, 10)) and ('21기 토', '01-09') not in pick(T, D(2027, 1, 10))
    assert ('평일반', '12-17') in pick(T, D(2027, 3, 1)) and ('22기 금', '04-02') in pick(T, D(2027, 6, 1)), '다음 기수가 없으면 마지막 기수 유지'
    assert pick([r[:4] + ['토 13:30-16:30 마감'] if r[1] == '주말반' else r for r in T], D(2026, 12, 13))[:2] == [('평일반', '12-17'), ('21기 금', '01-08')], '마감은 뺀다'
    assert pick(T + [['AI 클래스', '토요반', '2027-02-06 13:00', '', ''], ['OO 클래스', 'x', '2027-02-06 13:00', '', '']], D(2026, 12, 13))[-2:] == [('P', '01-16'), ('토요반', '02-06')], '새 클래스'
    N = T + [['AI 영상 클래스', '1기 토요일 점심반', '2027-02-06 13:00', '마포', ''], ['AI 영상 클래스', '1기 수요일 저녁반', '2027-02-03 19:00', '마포', ''], ['AI 영상 클래스', '2기 토요일 점심반', '2027-05-01 13:00', '마포', ''], ['OO 클래스', 'x', '2027-02-06 13:00', 'a', '']]
    assert new_class(N, '[피바] ai 영상클래스 (4주)') == 'AI 영상 클래스' and new_class(N, 'OO 클래스') is None and new_class(N, 'FVA 티셔츠') is None
    mn = lambda g, c, t=D(2026, 12, 13): (match_new(N, 'AI 영상 클래스', g, c, t) or ['', None])[1]
    assert mn('', '토요일 점심반 (13:00-15:00)') == '1기 토요일 점심반' and mn('', '토요일 점심반', D(2027, 2, 7)) == '2기 토요일 점심반' and mn('2기', '토요일 점심반') == '2기 토요일 점심반'
    assert mn('', '') is None and mn('', '일요일반') is None and mn('3기', '토요일 점심반') is None, '헷갈리면 안 보낸다'
    assert 'AI 영상 클래스 1기 토요일 점심반 수강' in body(N[-4]) and '\n21기 금 수강' in body(['마스터', '21기 금', '2027-01-08 19:00', 'a'])
    U = T + [['베이직', '평일반', '2027-02-11 19:30', '', ''], ['프로', 'P 2기', '2027-03-06 09:00', '', '']]
    assert pick(U, D(2026, 12, 19))[:2] == [('평일반', '12-17'), ('주말반', '12-19')] and pick(U, D(2026, 12, 20))[0] == ('평일반', '02-11') and pick(U, D(2027, 1, 17))[-1] == ('P 2기', '03-06')
    assert match(U, 'BASIC', '', '평일반 (목 19:30-22:30)', D(2026, 12, 18))[2][:7] == '2027-02' and match(U, 'BASIC', '', '평일반 (목)', D(2026, 12, 17))[2][:7] == '2026-12'
    assert match(U, 'PRO', '', '', D(2027, 1, 20))[1] == 'P 2기' and match(U, 'MASTER', '22기', '금 (19:00)')[2][:7] == '2027-04'
    print('자체 검사 통과')

if __name__ == '__main__':
    if '--selftest' in sys.argv: selftest()
