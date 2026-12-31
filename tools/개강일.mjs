/**
 * 개강일 한 곳에서 관리하기 — 사이트·리틀리·카톡 자동응답을 맞춘다.
 *
 *   node tools/개강일.mjs              지금 상태를 보고 카톡 문안을 뽑는다
 *   node tools/개강일.mjs --set "화·목=2026-10-27,토·일=2026-11-01,일요일=2026-11-15,수요일=2026-11-18"
 *                                       사이트(basic·offline)의 날짜를 한 번에 갈아 끼운다
 *   node tools/개강일.mjs --카톡          카카오 자동응답까지 갈아 끼운다
 *
 * 개강일이 바뀌는 달에는 이 두 줄이면 끝난다 (리틀리 그림은 사람이 새로 만든다).
 *
 * ⚠ 카카오는 자동응답을 고치는 **공개 API 를 안 준다.** 그래서 파트너센터 화면을
 *   디버그 크롬(9222)으로 직접 조작한다 — 맥이 켜져 있고 로그인돼 있어야 한다.
 *
 * ⚠ 리틀리의 개강일은 **그림(JPEG)** 이라 기계가 못 읽는다.
 *   리틀리에 개강일 텍스트 블록을 만들면 이 도구가 그걸 원본으로 삼는다(아래 리틀리읽기 참고).
 *   그전까지는 사이트(basic.html·offline.html)의 개강 배열이 원본이다.
 */
import { readFileSync, writeFileSync, existsSync } from 'fs';
import { join, dirname } from 'path';
import { fileURLToPath } from 'url';

const HERE = dirname(fileURLToPath(import.meta.url));
const SITE = join(HERE, '..');
const 요일 = ['일', '월', '화', '수', '목', '금', '토'];

const 판 = [
  { 파일: 'basic.html',   반이름: 'BASIC CLASS',  꼬리: '왕초보 · 주 1회',
    터: '서울 마포구 독막로6길 6 현영빌딩 5층' },
  { 파일: 'offline.html', 반이름: 'MASTER CLASS', 꼬리: null,      // 기수를 파일에서 읽어 붙인다
    터: '서울 마포구 독막로6길 6 현영빌딩 5F' },
  /* 프로페셔널(촬영&조명 캠프) — 페이지가 있을 때만. 머리글에 「CAMP N기」를 파일에서 읽어 붙인다. */
  { 파일: 'professional.html', 반이름: 'PROFESSIONAL CLASS', 꼬리: null, 캠프: true,
    터: '서울 종로구 종로35길 12 BS타워 지하 1층' },
].filter(x => existsSync(join(SITE, x.파일)));

/* ── 사이트에서 읽기 ─────────────────────────────────
   화면에 적힌 문구(개강 9월 29일 (화))와 스크립트 배열(2026-09-29)이 **둘 다** 있다.
   둘이 어긋나면 카운트다운이 거짓말을 한다 — 그래서 같이 읽어 대조한다. */
function 읽기(파일) {
  const s = readFileSync(join(SITE, 파일), 'utf8');
  const 배열 = [...s.matchAll(/\{\s*반:\s*'([^']+)'\s*,\s*날:\s*'(\d{4}-\d{2}-\d{2})'\s*\}/g)]
    .map(m => ({ 반: m[1], 날: m[2] }));
  const 줄 = [...s.matchAll(
    /<span class="cls">([^<]+)<\/span>\s*<span class="time">([^<]+)<\/span>\s*<(?:span|a)[^>]*class="start"[^>]*>개강\s*([^<]+)<\/(?:span|a)>/g)]
    .map(m => ({ 반: m[1].replace(/&middot;/g, '·').trim(),
                 때: m[2].replace(/&ndash;/g, '–').replace(/&nbsp;/g, ' ').trim(),
                 적힌개강: m[3].trim() }));
  const 기수 = (s.match(/id="nt-h">\s*([^<]*?)\s*(?:수강신청중|모집중)/) || [])[1] || '';
  return { s, 배열, 줄, 기수 };
}

function 한글날(iso) {
  const d = new Date(iso + 'T00:00:00+09:00');
  return `${d.getMonth() + 1}월 ${d.getDate()}일 (${요일[d.getDay()]})`;
}
function 짧은날(iso) {
  const d = new Date(iso + 'T00:00:00+09:00');
  return `${d.getMonth() + 1}/${d.getDate()}(${요일[d.getDay()]})`;
}

/* ── 리틀리에 개강일 텍스트 블록이 있으면 그걸 원본으로 ──
   블록 본문에 「개강」과 날짜가 들어 있는 text 블록을 찾는다. 없으면 null. */
async function 리틀리읽기() {
  const F = join(process.env.HOME, 'Library', 'Application Support', 'fva', 'littly.env');
  if (!existsSync(F)) return null;
  const env = Object.fromEntries(readFileSync(F, 'utf8').split('\n').filter(l => l.includes('='))
    .map(l => [l.slice(0, l.indexOf('=')), l.slice(l.indexOf('=') + 1).trim()]));
  if (!env.LITTLY_TOKEN) return null;
  try {
    const r = await fetch(`https://api.litt.ly/v0/page/${env.LITTLY_PAGE_ID || '62819'}`,
                          { headers: { Authorization: 'Bearer ' + env.LITTLY_TOKEN } });
    if (!r.ok) return { 오류: 'HTTP ' + r.status };
    const j = await r.json();
    const 블록 = (j.data && j.data.blocks) || [];
    const 글 = 블록.filter(b => b.type === 'text' && b.use && /개강/.test(b.body || ''))
                   .map(b => b.body).join('\n');
    const 공지 = 블록.filter(b => b.type === 'text' && b.use && /워크샵|파티/.test(b.body || ''))
                     .map(b => b.body).join('\n');
    const 그림 = 블록.filter(b => b.type === 'gallery' && b.use).length;
    return { 개강글: 글 || null, 공지, 그림 };
  } catch (e) { return { 오류: String(e.message).slice(0, 80) }; }
}

/* ── 카톡 자동응답 문안 ──────────────────────────────
   ⚠ 카카오 자동응답은 400자 제한이다. 넘으면 잘린다 — 마지막에 세어 본다. */
function 카톡문안(모음) {
  const 토막 = 모음.map(({ 판, 정보 }) => {
    /* 두 반의 머리글 모양을 맞춘다 — 한쪽만 괄호를 쓰면 눈에 걸린다. */
    const 머리 = 판.꼬리 ? `${판.반이름} · ${판.꼬리}`
               : 판.캠프 ? `${판.반이름} ${정보.기수} · 주말 이틀 캠프`
                          : `${판.반이름} ${정보.기수} · 주 1회`;
    const 줄 = 정보.줄.map((r, i) => {
      const 날 = (정보.배열[i] || {}).날;
      return `· ${r.반} ${r.때.replace(/–/g, '-')} → ${날 ? 짧은날(날) : r.적힌개강} 개강`;
    });
    return [`▪ ${머리}`, 판.터, ...줄].join('\n');
  });
  /* ⚠ 「자세히 보기」는 자동응답의 **링크 버튼**으로 따로 붙어 있다. 본문에 또 쓰면 두 번 나온다. */
  return ['📅 개강일 안내', '', ...토막.join('\n\n').split('\n'), '',
          '베이직과 마스터는 다른 요일로 보강 가능합니다.'].join('\n');
}

/* ── --set 으로 날짜 갈아 끼우기 ─────────────────────
   화면 문구와 스크립트 배열을 **같이** 바꾼다. 하나만 바꾸면 카운트다운이 어긋난다. */
function 갈아끼우기(고칠것) {
  for (const 판하나 of 판) {
    const p = join(SITE, 판하나.파일);
    let s = readFileSync(p, 'utf8');
    let 손댐 = 0;
    for (const [키, iso] of Object.entries(고칠것)) {
      const 앞 = s;
      /* ⚠ 화면 마크업에는 가운뎃점이 `&middot;` 로 들어 있고 스크립트 배열에는 `·` 그대로다.
           키를 한쪽에만 맞추면 **스크립트만 바뀌고 화면 문구는 남아** 카운트다운이 거짓말을 한다
           (2026-09-02 실측 — 아래 대조 검사가 잡아냈다). 둘 다 받도록 푼다. */
      const K = 키.replace(/[.*+?^${}()|[\]\\]/g, '\\$&').replace(/·/g, '(?:·|&middot;)');
      s = s.replace(new RegExp(`(\\{\\s*반:\\s*'[^']*${K}[^']*'\\s*,\\s*날:\\s*')\\d{4}-\\d{2}-\\d{2}(')`, 'g'),
                    `$1${iso}$2`);
      s = s.replace(new RegExp(`(<span class="cls">[^<]*${K}[^<]*</span>\\s*<span class="time">[^<]*</span>\\s*<span class="start">개강\\s*)[^<]+(</span>)`, 'g'),
                    `$1${한글날(iso)}$2`);
      if (s !== 앞) 손댐++;
    }
    if (손댐) { writeFileSync(p, s); console.log(`  ${판하나.파일} — ${손댐}개 반 갱신`); }
  }
}

/* ── 실행 ───────────────────────────────────────── */
const set아규 = process.argv.find(a => a.startsWith('--set='))
             || (process.argv[process.argv.indexOf('--set') + 1] || '');
if (process.argv.includes('--set') || set아규.startsWith('--set=')) {
  const 값 = set아규.replace(/^--set=/, '') || process.argv[process.argv.indexOf('--set') + 1];
  const 고칠것 = Object.fromEntries(String(값).split(',').map(x => {
    const [k, v] = x.split('='); return [k.trim(), v.trim()];
  }));
  console.log('날짜 갈아 끼우는 중…');
  갈아끼우기(고칠것);
  console.log('');
}

const 모음 = 판.map(판하나 => ({ 판: 판하나, 정보: 읽기(판하나.파일) }));

/* 카톡 갱신 도구가 문안만 가져갈 때 쓴다. 다른 말은 한 줄도 찍지 않는다. */
/* ⚠ 2026-11-16부터 사이트에는 개강일을 안 적는다. 카톡 날짜는 감시 도구가 리틀리 그림에서 읽어 둔 파일에서 가져온다. */
function 카톡문안_리틀리() {
  const F = join(process.env.HOME, 'Library', 'Application Support', 'fva', '개강일_리틀리.json');
  if (!existsSync(F)) return null;
  const j = JSON.parse(readFileSync(F, 'utf8'));
  const 줄 = (rs) => rs.map(r => `· ${r.반} ${r.때.replace(/\s*–\s*/g, ' - ')} → ${짧은날(r.날)} 개강`);
  const 토막 = [
    ['▪ BASIC CLASS · 왕초보 · 주 1회', '서울 마포구 독막로6길 6 현영빌딩 5층', ...줄(j.베이직)],
    [`▪ MASTER CLASS ${j.마스터.기수}기 · 주 1회`, '서울 마포구 독막로6길 6 현영빌딩 5F', ...줄(j.마스터.반목록)],
  ];
  if (j.프로) {
    const r = j.프로.반목록[0];
    토막.push([`▪ PROFESSIONAL CLASS CAMP ${j.프로.기}기 · 주말 이틀`, '서울 종로구 종로35길 12 BS타워 B1',
              `· ${짧은날(r.날)}부터 이틀, ${r.때.replace(/\s*–\s*/g, ' - ')}`]);
  }
  return ['📅 개강일 안내', '', ...토막.map(t => t.join('\n')).join('\n\n').split('\n'), '',
          '베이직과 마스터는 다른 요일로 보강 가능합니다.'].join('\n');
}
if (process.argv.includes('--문안만')) {
  /* 12/11 정환님: 개강일 원본은 마스터 시트의 개강 일정 탭(개강일_시트.py 가 문안을 만들어 둔다). 없을 때만 리틀리. */
  const 시트 = join(process.env.HOME, 'Library', 'Application Support', 'fva', '개강일_시트문안.txt');
  const 문 = (existsSync(시트) && readFileSync(시트, 'utf8').trim()) || 카톡문안_리틀리() || 카톡문안(모음);
  if ([...문].length > 400) { console.error('400자 넘음: ' + [...문].length); process.exit(1); }
  process.stdout.write(문);
  process.exit(0);
}

console.log('══ 사이트에 적힌 개강일');
let 어긋남 = 0;
for (const { 판: 판하나, 정보 } of 모음) {
  console.log(`  ${판하나.파일}  ${정보.기수 ? '['+정보.기수+']' : ''}`);
  정보.줄.forEach((r, i) => {
    const 날 = (정보.배열[i] || {}).날;
    const 맞나 = 날 && 한글날(날).replace(/\s/g, '') === r.적힌개강.replace(/\s/g, '');
    if (!맞나) 어긋남++;
    console.log(`    ${r.반.padEnd(9)} ${r.때.padEnd(15)} 화면「${r.적힌개강}」 · 스크립트「${날 || '없음'}」 ${맞나 ? '○' : '✗ 어긋남'}`);
  });
}

/* ⚠ 리틀리 API 는 **읽기만** 된다(PUT 404, 2026-09-02 실측). 그래서 리틀리는 사람이 고치고
     이 도구가 읽어 사이트·카톡으로 퍼뜨린다. 리틀리에 아래 꼴로 텍스트 블록을 하나 두면 원본이 된다:
       BASIC 화·목 평일반 19:30-21:30 2026-09-29
       BASIC 토·일 주말반 13:30-15:30 2026-10-03
       MASTER 일요일 반 13:00-15:00 2026-10-18
       MASTER 수요일 반 19:00-21:00 2026-10-21 */
const L = await 리틀리읽기();
if (L && L.개강글) {
  const 줄 = L.개강글.split('\n').map(x => x.trim())
    .map(x => x.match(/^(BASIC|MASTER)\s+(.+?)\s+(\d{1,2}:\d{2}\s*-\s*\d{1,2}:\d{2})\s+(\d{4}-\d{2}-\d{2})$/))
    .filter(Boolean);
  if (줄.length) {
    console.log('\n══ 리틀리가 원본이다 — 사이트와 대조');
    for (const [, , 반, , iso] of 줄) {
      const 있나 = 모음.some(({ 정보 }) => 정보.배열.some(b => b.반 === 반 && b.날 === iso));
      console.log(`  ${반.padEnd(9)} ${iso}  ${있나 ? '○ 사이트와 같다' : '✗ 사이트와 다르다 — --set 으로 맞출 것'}`);
    }
  }
}
console.log('\n══ 리틀리');
if (!L) console.log('  토큰이 없어 못 읽었다 (광고_네이버/littly_report.mjs --refresh-token)');
else if (L.오류) console.log('  못 읽음:', L.오류);
else {
  console.log('  개강일 텍스트 블록:', L.개강글 ? '○ 있음' : '✗ 없음 — 개강일이 그림 안에만 있다');
  if (L.개강글) console.log('   ', L.개강글.replace(/\n/g, ' / ').slice(0, 160));
  console.log('  공지 블록:', (L.공지 || '(없음)').replace(/\n/g, ' / ').slice(0, 120));
  console.log('  쓰는 그림 블록:', L.그림, '개');
}

/* --카톡 을 붙이면 카카오 자동응답까지 한 번에 갈아 끼운다.
   ⚠ 맥이 켜져 있고 크롬(9222)이 파트너센터에 로그인돼 있어야 한다. */
if (process.argv.includes('--카톡')) {
  const { execFileSync } = await import('child_process');
  const { fileURLToPath } = await import('url');
  console.log('\n══ 카카오 자동응답 갱신');
  try {
    const 답 = execFileSync('node',
      [fileURLToPath(new URL('./개강일_카톡.mjs', import.meta.url)), '--쓰기'], { encoding: 'utf8' });
    console.log(답.split('\n').filter(l => /저장 확인|이미 같은|✗/.test(l)).join('\n') || '  (결과 확인 필요)');
  } catch (e) {
    console.log('  ✗ 못 바꿨다 — 크롬(9222)이 꺼졌거나 카카오 로그인이 풀렸다');
  }
  process.exit(0);
}

const 문안 = 카톡문안(모음);
console.log('\n══ 카카오톡 자동응답 문안  (' + 문안.length + '자 / 한도 400자)' +
            (문안.length > 400 ? '  ✗ 넘침!' : '  ○'));
console.log('─'.repeat(46));
console.log(문안);
console.log('─'.repeat(46));
console.log('\n붙여넣을 곳: 카카오톡 채널 관리자센터 → 채팅 → 자동응답(또는 채팅방 메뉴)');
if (어긋남) console.log(`\n⚠ 화면 문구와 스크립트 날짜가 ${어긋남}군데 어긋난다. 먼저 맞출 것.`);
