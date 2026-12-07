/**
 * 피바 수강생 명단 — Apps Script 에 올리고 웹앱으로 배포한다.
 *
 *   node deploy.mjs              올리고 배포 (프로젝트가 없으면 만든다)
 *
 * ⚠ clasp 는 쓰지 않는다 — 501·유입현황 쪽과 같은 이유. REST 몇 번이면 된다.
 *
 * ⚠ 배포는 처음 한 번만 만든다. 그 뒤로는 「버전만 올린다」 —
 *   새 배포를 만들면 주소가 바뀌어 students_sync.py 가 못 보낸다.
 */
import { readFileSync, writeFileSync, existsSync } from 'fs';
import { dirname, join } from 'path';
import { fileURLToPath } from 'url';

const HERE = dirname(fileURLToPath(import.meta.url));
const PARENTS = { MASTER: '1taHd_PEIlT5_BlrlyhEB5AisMJLBtXKPO-UgflIhHMg', BASIC: '1fsgooesEyTRb2MWIMlmZyk2GuSW6f6KaRJ0nVTaF_0k', PRO: '1xz4gzas2f2k-ytSA2aQgOtiPEiaLU9NnUSbRRWJj030' };
const WHICH = process.argv[2];
if (!PARENTS[WHICH]) { console.error('사용: node deploy.mjs MASTER|BASIC|PRO'); process.exit(1); }
const IDFILE = join(HERE, '.scriptid-' + WHICH);

const MANIFEST = {
  timeZone: 'Asia/Seoul',
  runtimeVersion: 'V8',
  exceptionLogging: 'STACKDRIVER',
  /* 고급 서비스로 적어 두면 스크립트의 기본 GCP 프로젝트에 Drive·Sheets API 가 켜진다.
     안 적으면 REST 호출이 「API has not been used in project」 403 으로 죽는다. */
  oauthScopes: [
    'https://www.googleapis.com/auth/spreadsheets.currentonly',   // 묶인 시트 하나만
  ],
  webapp: { executeAs: 'USER_DEPLOYING', access: 'ANYONE_ANONYMOUS' },
};

async function token() {
  const c = JSON.parse(readFileSync(process.env.HOME + '/.clasprc.json', 'utf8')).tokens.default;
  const r = await fetch('https://oauth2.googleapis.com/token', {
    method: 'POST', headers: { 'content-type': 'application/x-www-form-urlencoded' },
    body: new URLSearchParams({
      client_id: c.client_id, client_secret: c.client_secret,
      refresh_token: c.refresh_token, grant_type: 'refresh_token',
    }),
  });
  const t = await r.json();
  if (!t.access_token) throw new Error('구글 토큰 발급 실패: ' + JSON.stringify(t).slice(0, 200));
  return t.access_token;
}

const tok = await token();
const call = async (path, opt = {}) => {
  const r = await fetch('https://script.googleapis.com/v1/' + path, {
    ...opt, headers: { authorization: 'Bearer ' + tok, 'content-type': 'application/json', ...opt.headers },
  });
  const j = await r.json();
  if (j.error) throw new Error((j.error.message || JSON.stringify(j)).slice(0, 400));
  return j;
};

/* ── 프로젝트 ─────────────────────────────────────────────── */
let id = existsSync(IDFILE) ? readFileSync(IDFILE, 'utf8').trim() : '';
if (!id) {
  const p = await call('projects', { method: 'POST', body: JSON.stringify({ title: '수강생 리스트 자동 입력 ' + WHICH, parentId: PARENTS[WHICH] }) });
  id = p.scriptId;
  writeFileSync(IDFILE, id + '\n');
  console.log('프로젝트 새로 만듦', id);
} else {
  console.log('프로젝트', id);
}

/* ── 올릴 파일 ─────────────────────────────────────────────── */
const files = [
  { name: 'appsscript', type: 'JSON', source: JSON.stringify(MANIFEST, null, 2) },
  { name: 'Code', type: 'SERVER_JS', source: readFileSync(join(HERE, 'Code.gs'), 'utf8') },
];

await call(`projects/${id}/content`, { method: 'PUT', body: JSON.stringify({ files }) });
console.log('올림 완료 ·', files.map(f => f.name).join(', '));

/* ── 버전 + 배포 ──────────────────────────────────────────── */
const ver = await call(`projects/${id}/versions`, {
  method: 'POST', body: JSON.stringify({ description: '배포 ' + new Date().toISOString().slice(0, 16) }),
});
console.log('버전 v' + ver.versionNumber);

const { deployments = [] } = await call(`projects/${id}/deployments`);
const live = deployments.filter(d => d.deploymentConfig?.versionNumber);

let dep;
if (live.length) {
  dep = live[0];
  await call(`projects/${id}/deployments/${dep.deploymentId}`, {
    method: 'PUT',
    body: JSON.stringify({
      deploymentConfig: { scriptId: id, versionNumber: ver.versionNumber,
        manifestFileName: 'appsscript', description: '피바 수강생 명단' },
    }),
  });
  console.log('기존 배포 갱신 → v' + ver.versionNumber);
} else {
  dep = await call(`projects/${id}/deployments`, {
    method: 'POST',
    body: JSON.stringify({ versionNumber: ver.versionNumber,
      manifestFileName: 'appsscript', description: '피바 수강생 명단' }),
  });
  console.log('배포 새로 만듦');
}

console.log('\n웹앱 주소');
console.log('  https://script.google.com/macros/s/' + dep.deploymentId + '/exec');
console.log('편집기');
console.log('  https://script.google.com/home/projects/' + id + '/edit');
