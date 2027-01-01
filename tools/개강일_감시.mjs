/**
 * 마스터 시트 「모든 수업 개강 일정」 탭 → 홈페이지(베이직·마스터·프로)의 반 이름·시간·기수를 맞춘다.
 *
 *   node tools/개강일_감시.mjs           보기만 한다 (다르면 알려주고 끝)
 *   node tools/개강일_감시.mjs --적용     같은 내용이 두 번 연속 읽히면 사이트를 고쳐 밀어넣는다(launchd 가 10분마다)
 *
 * 12/13 전에는 리틀리 그림을 글자 인식으로 읽었다 → 「토 점심반」을 「토점심반」으로 잘못 올려서 시트를 바로 읽게 바꿨다.
 * 해석·검증은 리틀리 그림과 같은 함수(리틀리_개강일_자동화/littly_schedule.py parse)를 쓴다. 이상하면 아무것도 하지 않는다.
 * 카톡 자동응답은 개강일_시트.py 한 곳에서만 바꾼다.
 * ⚠ 밀어넣기는 bowiestudioskr-hub 계정 토큰으로 한 번만 쓴다 — gh 의 기본 계정은 건드리지 않는다.
 */
import { readFileSync, writeFileSync, existsSync, appendFileSync } from 'fs';
import { execFileSync } from 'child_process';
import { dirname, join } from 'path';
import { fileURLToPath } from 'url';

const HERE = dirname(fileURLToPath(import.meta.url));
const SITE = join(HERE, '..');
const 폴더 = process.env.FVA_HOME || join(process.env.HOME, 'Library', 'Application Support', 'fva');      // 2027-01-01 부터 피바 서버(fva-site.timer)에서 돈다 — 맥이 꺼져도 됨
const 기록 = join(폴더, '개강일_감시.log');
const 적용 = process.argv.includes('--적용') || process.argv.includes('--미리');
const 이제 = new Date(Date.now() + 9 * 3600e3).toISOString().slice(0, 16).replace('T', ' ');
const 남기기 = (s) => { console.log(s); try { appendFileSync(기록, `[${이제}] ${s}\n`); } catch {} };

/* ── 1. 시트 읽기 + 검증 ─────────────────────────── */
const 파이썬 = `
import sys, json, re, datetime
sys.path[:0] = [${JSON.stringify(HERE)}, ${JSON.stringify(join(SITE, '..', '리틀리_개강일_자동화'))}]
import students_sync as s, littly_schedule as L
sched = s.post('MASTER', {'action': 'schedule'})['rows']
p = L.parse(sched, datetime.date.today())
row = lambda x: {'반': x[1], '때': x[2].replace(' - ', ' – '), '날': x[0].strftime('%Y-%m-%d')}
t, label, g = p['프로'][0]
kor = lambda t, l: (lambda d: f"{t.year}년 {t.month}월 {t.day}일({'월화수목금토일'[t.weekday()]}) {l.split(' ~ ')[0].split('일 ', 1)[1]} ~ {d.month}월 {d.day}일({'월화수목금토일'[d.weekday()]}) {l.rsplit(' ', 1)[1]}.")(t + datetime.timedelta(days=1))
print(json.dumps({'베이직': [row(x) for x in p['베이직']], '마스터': {'기수': p['마스터'][0][4][:-1], '반목록': [row(x) for x in p['마스터']]},
  '프로': {'기': g[:-1], '시작': t.strftime('%Y-%m-%dT%H:%M:00+09:00'), '끝': (t + datetime.timedelta(days=1)).strftime('%Y-%m-%dT') + f"{int(re.search('([0-9]+)시$', label).group(1)):02d}:00:00+09:00", '기간': kor(t, label), '반목록': [{'반': '주말 캠프', '때': f"{t:%H:%M} – {int(re.search('([0-9]+)시$', label).group(1)):02d}:00", '날': t.strftime('%Y-%m-%d')}]}}, ensure_ascii=False))`;
const 상태파일 = join(폴더, '개강일_감시상태.json');
const 상태 = existsSync(상태파일) ? JSON.parse(readFileSync(상태파일, 'utf8')) : {};
const 상태쓰기 = (o) => writeFileSync(상태파일, JSON.stringify(Object.assign(상태, o)));
let 원문;
try { 원문 = execFileSync(process.env.FVA_PY || '/opt/miniconda3/bin/python3', ['-B', '-c', 파이썬], { encoding: 'utf8', timeout: 120000, stdio: 'pipe' }).trim(); }
catch (e) {
  const 왜 = String(e.stderr || e.message).trim().split('\n').pop().slice(0, 160);
  if (상태.오류 !== 왜) 남기기('건너뜀: 개강 일정을 못 읽었다 — ' + 왜);      // 같은 이유는 한 번만 적는다
  상태쓰기({ 오류: 왜, 오류부터: 상태.오류 ? 상태.오류부터 || Date.now() : Date.now() }); process.exit(0);
}
const 연속 = 상태.본것 === 원문; 상태쓰기({ 본것: 원문, 확인: 이제 });
const 멈춤 = (왜, 코드 = 0) => { 남기기('멈춤: ' + 왜); 상태쓰기({ 오류: 왜, 오류부터: 1 }); process.exit(코드); };      // 비서실장 피바 탭에 이유가 뜬다
const { 베이직, 마스터: { 기수, 반목록: 마스터 }, 프로 } = JSON.parse(원문);

/* 시트 글자는 공개 홈페이지에 그대로 들어간다 — 정해진 모양이 아니면 아무것도 안 한다(꺾쇠·따옴표 등 차단) */
const 이상 = [...베이직, ...마스터, ...프로.반목록].filter(r => !/^[가-힣0-9 ]{1,16}$/.test(r.반) || !/^\d{1,2}:\d{2} – \d{1,2}:\d{2}$/.test(r.때));
if (이상.length || ![기수, 프로.기].every(x => /^\d{1,3}$/.test(x))) {
  const 왜 = '홈페이지에 넣을 수 없는 글자: ' + (이상.map(r => r.반 + ' ' + r.때).join(' / ') || '기수');
  멈춤(왜);
}

/* ── 4. 사이트에 쓰기(메모리 안에서) ─────────────── */
/* ⚠ 2026-11-16 정주: 사이트에는 개강일을 적지 않는다(헷갈림 방지, 개강일은 리틀리·카톡에서만).
     사이트에는 반 이름·시간만 맞추고, 날짜는 안 적는다. */
const 칸 = (r) =>
`        <div class="nt-row">
          <span class="cls">${r.반}</span>
          <span class="time">${r.때.replace(' – ', ' &ndash; ')}</span>
        </div>`;
const 배열 = () => 'var 개강 = [];';
function 고치기(파일, 반목록, 기수값) {
  const p = join(SITE, 파일); let s = readFileSync(p, 'utf8'); const 원래 = s;
  const 표 = /(<div class="nt-table">\s*\n)([\s\S]*?)(\n\s*<\/div>\s*\n\s*<\/div>\s*\n\s*<div class="nt-how">|\n\s{4}<\/div>\s*\n\s{2}<\/div>)/;
  if (!표.test(s)) throw new Error(파일 + ': 개강 표 자리를 못 찾음');
  s = s.replace(표, (_, a, 몸, c) => {
    const 주석 = (몸.match(/^\s*<!--[\s\S]*?-->\s*\n/) || [''])[0];
    return a + 주석 + 반목록.map(칸).join('\n') + c;
  });
  const 배열규칙 = /var 개강 = \[[\s\S]*?\];/;
  if (!배열규칙.test(s)) throw new Error(파일 + ': 개강 배열을 못 찾음');
  s = s.replace(배열규칙, 배열());
  if (기수값) {
    s = s.replace(/(<strong id="nt-h">)\d+기( 수강신청중<\/strong>)/, `$1${기수값}기$2`)
         .replace(/(<strong id="nt-say">)\d+기( 수강생)/, `$1${기수값}기$2`)
         .replace(/var 기수 = '\d+기';/, `var 기수 = '${기수값}기';`);
  }
  return { p, s, 바뀜: s !== 원래 };
}
let 결과;
try {
  결과 = [고치기('basic.html', 베이직, null), 고치기('offline.html', 마스터, 기수)];
  if (프로 && existsSync(join(SITE, 'professional.html'))) {
    const r = 고치기('professional.html', 프로.반목록, null);
    r.s = r.s.replace(/(CAMP\s*)\d+(기)/g, `$1${프로.기}$2`)
      .replace(/("startDate": ")[^"]+/g, `$1${프로.시작}`).replace(/("endDate": ")[^"]+/g, `$1${프로.끝}`);      // 검색엔진용 정보(화면에는 안 보인다)
    r.바뀜 = r.s !== readFileSync(r.p, 'utf8');
    결과.push(r);
    const p = join(SITE, 'llms.txt'), 원 = readFileSync(p, 'utf8'), 줄 = /^- 기간: \*\*.*\*\*$/m;
    if (!줄.test(원)) throw new Error('llms.txt: 프로 기간 줄을 못 찾음');
    const s = 원.replace(줄, `- 기간: **${프로.기간}**`).replace(/(CAMP )\d+(기)/g, `$1${프로.기}$2`);
    결과.push({ p, s, 바뀜: s !== 원 });
  }
}
catch (e) { 멈춤(e.message); }

const 요약 = `BASIC ${베이직.map(r => r.반 + ' ' + r.날).join(', ')} · MASTER ${기수}기 ${마스터.map(r => r.반 + ' ' + r.날).join(', ')}` + (프로 ? ` · CAMP ${프로.기}기 ${프로.반목록[0].날} ${프로.반목록[0].때}` : '');
const 제목 = '반·시간·기수 갱신 — 개강 일정 시트에서 자동으로';
const git = (...a) => execFileSync('git', a, { cwd: SITE, encoding: 'utf8', stdio: 'pipe' }).trim();
function 올리기() {
  try {
    const 토큰 = readFileSync(join(폴더, 'gh_fva_token'), 'utf8').trim();
    git('push', '-q', `https://x-access-token:${토큰}@github.com/bowiestudioskr-hub/fva-site.git`, 'HEAD:main');
    git('fetch', '-q', 'origin'); 남기기('  사이트 밀어넣음');
  } catch (e) { 멈춤('홈페이지에 올리기 실패 — ' + String(e.message).replace(/x-access-token:[^@]+@/g, '***@').slice(0, 120)); }
}
/* 지난번에 올리기만 실패했으면 다시 올린다(파일은 이미 고쳐져 있어 「같음」으로 보이기 때문) */
if (적용 && !process.argv.includes('--미리') && git('log', '-1', '--format=%s') === 제목 && git('rev-list', '--count', 'origin/main..HEAD') !== '0') 올리기();
if (!결과.some(x => x.바뀜)) { 상태쓰기({ 오류: null }); console.log('○ 시트 = 사이트. (' + 요약 + ')'); process.exit(0); }
if (적용 && !연속) { console.log('달라졌다 — 한 번 더 같으면 바꾼다'); process.exit(0); }      // 시트를 고치는 중일 수 있다
남기기('▲ 달라졌다 → ' + 요약);
if (!적용) { 남기기('  (--적용 을 붙이면 사이트를 맞춘다)'); process.exit(0); }

/* ── 5. 저장·밀어넣기 ───────────────────────────── */
const 미리 = execFileSync('git', ['status', '--porcelain', '--untracked-files=no'], { cwd: SITE, encoding: 'utf8' }).trim();
if (미리) 멈춤('사이트 폴더에 커밋 안 된 손작업이 있어 자동으로 못 올림');
for (const x of 결과) if (x.바뀜) writeFileSync(x.p, x.s);
if (process.argv.includes('--미리')) { 남기기('  (--미리: 파일만 고쳐 두고 멈춤)'); process.exit(0); }
execFileSync('python3', [join(HERE, 'bust.py')], { cwd: SITE, encoding: 'utf8' });
const 손댄것 = execFileSync('git', ['diff', '--name-only'], { cwd: SITE, encoding: 'utf8' }).split('\n').filter(Boolean);
const 남는것 = 손댄것.filter(f => !['basic.html', 'offline.html', 'professional.html', 'llms.txt'].includes(f));
if (남는것.length) { execFileSync('git', ['checkout', '--', ...손댄것], { cwd: SITE });
  멈춤('예상 밖 파일이 바뀌어 되돌렸다 — ' + 남는것.join(', '), 1); }
execFileSync('git', ['add', ...손댄것], { cwd: SITE });
execFileSync('git', ['commit', '-q', '-m', 제목 + '\n\n' + 요약], { cwd: SITE });
올리기();
상태쓰기({ 오류: null });
남기기('끝');
