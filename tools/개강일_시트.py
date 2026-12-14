#!/usr/bin/env python3
"""마스터 시트 「모든 수업 개강 일정(자동문자용)」 탭 → 카톡 채널 자동응답 「개강일이 궁금해요」(12/11 정환님).
맥 launchd kr.fva.kakao-open 이 10분마다 부른다. 같은 내용이 두 번 연속 읽혔을 때(=고치는 중이 아닐 때)만 바꾼다.
문안이 그대로면 브라우저를 안 켠다(하루 한 번만 채널과 대조). 바꾸면/못 바꾸면 메일(못 바꿈은 하루 한 번).
  --문안  지금 시트로 만든 문안만 출력   --selftest  규칙 검사"""
import datetime, json, os, re, subprocess, sys, time
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import purchase_sms as ps
WD = '월화수목금토일'
HEAD = [('베이직', 'BASIC CLASS · 왕초보 · 주 1회'), ('마스터', 'MASTER CLASS{기수} · 주 1회'), ('프로', 'PROFESSIONAL CLASS · 주말 이틀 캠프')]
LINK = '\n\n최신 일정 보기\nhttps://litt.ly/bowiestudios'
OUT = os.path.join(ps.HOME, '개강일_시트문안.txt')      # 개강일.mjs --문안만 이 이걸 읽는다

def make(sched, today):
    """탭 내용 → 문안. 이상한 줄이 하나라도 있으면 ValueError(반쯤 맞은 안내를 내보내지 않는다). 지난 개강은 뺀다."""
    by = {}; sched = ps.current(sched, today)
    for r in [x + [''] * 5 for x in sched[1:] if any(c.strip() for c in x)]:
        course, ban, when, place, memo = (c.strip() for c in r[:5])
        if not ban or not place: raise ValueError(f'과정·반·장소 확인: {course} {ban}')
        m = re.fullmatch(r'(\d{4})-(\d{1,2})-(\d{1,2})\s+(\d{1,2}):(\d{2})', when)
        if not m: raise ValueError(f'개강 일시 확인: {ban} {when}')
        y, mo, d, h, mi = map(int, m.groups()); t = datetime.datetime(y, mo, d, h, mi)
        if t.date() >= today: by.setdefault(course, []).append((t, ban, place, memo))
    blocks = []
    for course, head in HEAD + [(c, c.replace('{', '').replace('}', '')) for c in by if c not in dict(HEAD)]:
        rows = sorted(by.get(course, []))
        if not rows: continue
        places = list(dict.fromkeys(x[2] for x in rows))
        if len(places) > 1: raise ValueError(f'{course} 장소가 줄마다 다름')
        gens = list(dict.fromkeys(re.findall(r'\d+기', ' '.join(x[1] for x in rows))))
        one = len(gens) == 1 and all(x[1].startswith(gens[0]) for x in rows)
        lines = ['▪ ' + head.format(기수=' ' + gens[0] if one else ''), places[0]]
        for t, ban, _, memo in rows:
            day = f'{t.month}/{t.day}({WD[t.weekday()]})'
            if course == '프로':
                lines.append(f'· {day} {t:%H:%M} 시작'); continue
            e = re.search(r'(\d{1,2}:\d{2})\s*[-~–]\s*(\d{1,2}:\d{2})', memo)
            span = f'{t:%H:%M}' + (f' - {e.group(2)}' if e and e.group(1).zfill(5) == f'{t:%H:%M}' else '')
            lines.append(f'· {ban[len(gens[0]):].strip() if one else ban} {span} → {day} 개강')
        blocks.append('\n'.join(lines))
    if not blocks: raise ValueError('앞으로 열릴 반이 하나도 없음')
    tail = [x for x in ('베이직', '마스터') if x in by]
    text = '📅 개강일 안내\n\n' + '\n\n'.join(blocks) + (f"\n\n{'베이직과 마스터는' if len(tail) == 2 else tail[0] + (' 클래스는')} 다른 요일로 보강 가능합니다." if tail else '')
    text += LINK      # 맥이 꺼져 문구가 늦어도 손님은 최신 일정을 볼 수 있다(리틀리는 서버가 바꾼다)
    # 길면 뜻이 안 바뀌는 것부터 차례로 줄인다. 주소·반·시간·날짜는 절대 안 뺀다(12/13 정환님 「주소 줄 빠지면 안되는데」)
    for a, b in ((r'(\d\d:\d\d) - (\d\d:\d\d)', r'\1-\2'), (r'(→ \S+) 개강', r'\1'), (r' · (왕초보|주 1회|주말 이틀 캠프)', ''), (r'\n\n[^\n]*보강 가능합니다\.', ''), (r'([월화수목금토일])요일 ', r'\1 '), (r'(?m)^(· ([월화수목금토일]) .*)\(\2\)$', r'\1'), (r'(?m)^· ', ''), (r' → ', ' '), (re.escape(LINK), '')):
        if len(text.encode('utf-16-le')) // 2 > 400: text = re.sub(a, b, text)
    if len(text.encode('utf-16-le')) // 2 > 400: raise ValueError('카톡 안내문이 400자를 넘음')
    return text

def main():
    import students_sync as ss
    sched = ss.post('MASTER', {'action': 'schedule'})['rows']
    stp = os.path.join(ps.HOME, '개강일_시트상태.json'); st = ps.load('개강일_시트상태.json', {})
    today = time.strftime('%Y-%m-%d')
    def warn(msg):
        print(msg)
        if st.get('warned') == [today, msg[:40]]: return
        ps.mail('[피바 개강일 카톡] ⚠️ 자동응답을 못 바꿈', msg); st['warned'] = [today, msg[:40]]
    try: text = make(sched, datetime.date.today())
    except ValueError as e:
        # 사람이 고치는 중일 수 있으니 두 번 연속 같은 문제일 때만 알린다
        if st.get('bad') == str(e): warn(f'개강 일정 탭에 확인할 곳이 있어 카톡 자동응답을 그대로 두었습니다.\n\n{e}')
        st['bad'] = str(e); ps.save('개강일_시트상태.json', st); return
    st.pop('bad', None)
    if '--문안' in sys.argv: print(text); return
    seen, st['seen'] = st.get('seen'), text; rows = [r[:5] for r in ps.current(sched, datetime.date.today())[1:]]
    if st.get('done') == text: st.setdefault('rows', rows)
    stable = seen == text
    need = stable and (st.get('done') != text or st.get('checked') != today)
    if stable and not need: st.pop('warned', None)
    if need and time.time() - st.get('tried', 0) > 1500:      # 실패하면 30분쯤 뒤 다시
        st['tried'] = time.time()
        with open(OUT, 'w') as f: f.write(text)
        try:
            r = subprocess.run(['/usr/local/bin/node', os.path.join(HERE, '개강일_카톡.mjs'), '--쓰기'], cwd=os.path.dirname(HERE), capture_output=True, text=True, timeout=240)
            ok, why = r.returncode == 0, (r.stdout + r.stderr).strip().split('\n')[-1][:200]
        except subprocess.TimeoutExpired: ok, why = False, '시간 초과'
        if ok:
            changed = '이미 같은' not in r.stdout
            st.update(done=text, checked=today, tried=0); st.pop('warned', None)
            print(time.strftime('%F %H:%M'), '자동응답', '바꿈' if changed else '이미 같음')
            if changed: ps.mail('[피바 개강일 카톡] ✅ 자동응답을 새 개강일로 바꿈', ps.shown_change(st, rows) + '카톡 채널 「개강일이 궁금해요」 답변을 이렇게 바꿨습니다.\n\n' + text)
            st['rows'] = rows
        else:
            warn('카톡 채널 자동응답을 새 개강일로 바꾸지 못했습니다.\n이유: ' + why + '\n\n로그인이 풀렸으면 어사이드에서 https://business.kakao.com 에 로그인해 주세요. 그 뒤 자동으로 다시 시도합니다.')
    ps.save('개강일_시트상태.json', st)

def selftest():
    S = [['과정', '반', '일시', '장소', '메모'], ['마스터', '21기 금요일 저녁반', '2027-01-08 19:00', '마포', '19:00-21:00'],
         ['베이직', '평일반', '2026-12-17 19:30', '연희', '목 19:30-22:30'], ['프로', 'PRO', '2026-12-19 09:00', '종로', '12/19 09시']]
    D = datetime.date
    t = make(S, D(2026, 12, 11))
    assert '· 평일반 19:30 - 22:30 → 12/17(목) 개강' in t and 'MASTER CLASS 21기' in t and '· 금요일 저녁반 19:00 - 21:00 → 1/8(금) 개강' in t and '· 12/19(토) 09:00 시작' in t
    t = make(S, D(2026, 12, 20)); assert 'BASIC' not in t and 'PROFESSIONAL' not in t and 'MASTER' in t
    for bad in (['베이직', '평일반', '내일', '연희', ''], ['마스터', '21기 X', '2027-01-09 13:00', '딴곳', '']):
        try: make(S + [bad], D(2026, 12, 11)); assert False, bad
        except ValueError: pass
    t = make(S + [['AI 클래스', '토요반', '2027-02-06 13:00', '마포', '13:00-15:00']], D(2026, 12, 11)); assert '▪ AI 클래스' in t and '· 토요반 13:00 - 15:00 → 2/6(토) 개강' in t
    L = [S[0]] + [[c, b, f'2027-01-0{i + 4} 19:00', '서울 마포구 독막로6길 6 현영빌딩 5층 ' + c, '19:00-21:00'] for c in ('베이직', '마스터', 'AI 영상 클래스') for i, b in enumerate(('금요일 저녁반', '토요일 점심반', '토요일 저녁반'))]
    t = make(L, D(2026, 12, 11)); assert len(t) <= 400 and all(r[3] in t for r in L[1:]) and t.count('19:00-21:00') == 9, '길어도 주소·반·시간은 남는다'
    print('자체 검사 통과')

if __name__ == '__main__': selftest() if '--selftest' in sys.argv else main()
