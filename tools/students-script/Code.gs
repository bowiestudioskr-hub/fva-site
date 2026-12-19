/**
 * 피바 수강생 리스트 자동 입력 — 맥의 tools/students_sync.py 가 부른다.
 * 수강생 리스트 시트(MASTER / BASIC / PRO)마다 하나씩 묶어 둔 스크립트다. 권한이 spreadsheets.currentonly 라서
 * 자기가 묶인 시트 하나만 읽고 쓸 수 있다(계정의 다른 시트는 못 연다).
 *   read   : 시트 값 읽기
 *   append : 맨 아래에 새 줄 덧붙이기 (기존 줄은 건드리지 않는다)
 *   remove : 자동으로 넣은 줄 되돌리기(「자동입력」이 적힌 줄만)
 *   mark   : 환불 표시 — 지정한 줄의 이름이 기대한 이름과 같을 때만 한 칸을 고친다
 * 이름·연락처가 오가므로 열쇠(스크립트 속성 KEY 의 해시와 대조) 없이는 아무것도 하지 않는다.
 */
const TAB = '시트2';
const SCHED_GID = 354688540;   // MASTER 시트의 개강 일정 탭
/* 탭은 이름이 아니라 고유번호로 찾는다(12/11 정환님이 탭 이름을 바꾸자 멈춤). 명단 탭 번호는 처음 찾았을 때 기억해 둔다. */
function tabById(id) { return SpreadsheetApp.getActiveSpreadsheet().getSheets().filter(function (x) { return String(x.getSheetId()) === String(id); })[0] || null; }
function listTab(p) {
  const ss = SpreadsheetApp.getActiveSpreadsheet(), known = p.getProperty('LIST_GID');
  let t = known ? tabById(known) : null;
  if (!t && !known) {
    t = ss.getSheetByName(TAB);
    if (!t) {
      const hit = ss.getSheets().filter(function (x) { return String(x.getRange(1, 1).getDisplayValue()).trim() === '이름' && x.getSheetId() !== SCHED_GID; });
      t = hit.length === 1 ? hit[0] : null;      // 하나로 정해지지 않으면 아무 데도 쓰지 않는다
    }
    if (t) p.setProperty('LIST_GID', String(t.getSheetId()));
  }
  return t;
}

/* 개강 일정 탭에서 실제로 적힌 줄만: 과정 제목 줄(■)과 아직 안 적은 빈 줄은 뺀다. */
function schedRows(t) {
  /* 과정 이름은 그 줄이 들어 있는 칸의 제목(■)에서 가져온다. 새 클래스 칸은 제목만 고치면 된다. */
  let sec = '';
  return t.getDataRange().getDisplayValues().filter(function (r, i) {
    const a = r[0].trim();
    if (a.charAt(0) === '■') { const n = a.slice(1).trim(); sec = ['베이직', '마스터', '프로'].filter(function (k) { return n.indexOf(k) === 0; })[0] || n; return false; }
    if (i > 0 && sec) r[0] = sec;
    return i === 0 || r.slice(1, 5).some(function (c) { return c.trim(); });
  });
}

function json(o) { return ContentService.createTextOutput(JSON.stringify(o)).setMimeType(ContentService.MimeType.JSON); }
function sha(s) { return Utilities.base64Encode(Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256, s, Utilities.Charset.UTF_8)); }
/* 반구분 칸의 선택 항목(「1기 」처럼 빈칸이 붙어 있기도 하다)과 글자가 똑같아야 색이 칠해진다(12/19 감독님 지적).
   빈칸만 다른 항목이 선택 목록이나 위쪽 줄에 있으면 그 글자를 그대로 쓴다. */
function 반항목(sh) {
  const n = Math.max(sh.getLastRow() - 1, 1), rg = sh.getRange(2, 3, n, 1), out = [];
  try { rg.getDataValidations().forEach(function (r) { const v = r[0] && r[0].getCriteriaValues()[0]; if (Array.isArray(v)) v.forEach(function (x) { out.push(String(x)); }); }); } catch (x) {}
  const 목록 = out.filter(function (x, i) { return out.indexOf(x) === i; });
  return { 목록: 목록, 칸: rg.getValues().map(function (r) { return String(r[0]); }) };
}
function 반맞춤(v, 항목) {
  const 납작 = function (x) { return String(x).replace(/\s+/g, ''); }, 다 = 항목.목록.concat(항목.칸);
  if (항목.목록.indexOf(v) >= 0) return v;
  const 같은 = 다.filter(function (x) { return 납작(x) && 납작(x) === 납작(v); });
  return 같은.length ? 같은[0] : v;
}
function text(v) { return [String(v == null ? '' : v)]; }
/* 시트에 걸려 있는 필터를 그대로 다시 건다. 새로 넣은 줄도 다른 줄과 똑같이 필터를 따르게 하려는 것(조건은 바꾸지 않는다). */
function reapplyFilter(sh) {
  const out = { 필터: false, 다시건칸: 0 };
  try {
    const f = sh.getFilter(); if (!f) return out;
    out.필터 = true;
    const r = f.getRange();
    for (let c = r.getColumn(); c < r.getColumn() + r.getNumColumns(); c++) {
      const k = f.getColumnFilterCriteria(c);
      if (k) { f.setColumnFilterCriteria(c, k.copy().build()); out.다시건칸++; }
    }
    SpreadsheetApp.flush();
  } catch (x) { out.오류 = String(x.message || x); }
  return out;
}
function doGet() { return json({ ok: true }); }

function doPost(e) {
  const lock = LockService.getScriptLock();
  try {
    lock.waitLock(25000);
    const b = JSON.parse(e.postData.contents);
    const p = PropertiesService.getScriptProperties();
    if (!b.key || String(b.key).length < 24) return json({ ok: false, 오류: '열쇠 없음' });
    if (!p.getProperty('KEY')) p.setProperty('KEY', sha(b.key));
    else if (p.getProperty('KEY') !== sha(b.key)) return json({ ok: false, 오류: '열쇠가 다름' });
    const sh = listTab(p);
    if (!sh) return json({ ok: false, 오류: '탭 없음', 탭: SpreadsheetApp.getActiveSpreadsheet().getSheets().map(function (x) { return x.getName() + '=' + x.getSheetId() + '/' + x.getRange(1, 1).getDisplayValue(); }) });

    if (b.action === 'read') return json({ ok: true, rows: sh.getDataRange().getDisplayValues() });

    if (b.action === 'append') {
      const rows = (b.rows || []).slice(0, 60);
      if (!rows.length) return json({ ok: true, 넣음: 0 });
      // 이름 칸 기준 마지막 줄 다음부터. 글자 그대로 넣는다(수식으로 읽히지 않게, 전화번호 앞 0 이 사라지지 않게).
      const names = sh.getRange(1, 1, Math.max(sh.getLastRow(), 1), 1).getDisplayValues();
      let last = names.length; while (last > 1 && !names[last - 1][0]) last--;
      const w = Math.max.apply(null, rows.map(function (r) { return r.length; }));
      // 연락처 칸(2번째)은 시트가 「숫자」 칸이라 글자를 넣으면 ## 로 보인다 → 기존 줄들처럼 숫자만 넣는다(앞의 0 은 시트에서 안 보인다).
      const vals = rows.map(function (r) { const o = []; for (let i = 0; i < w; i++) o.push(String(r[i] == null ? '' : r[i]));
        const d = o[1].replace(/\D/g, ''); o[1] = d ? Number(d) : ''; return o; });
      if (w >= 3) { const 항목 = 반항목(sh); vals.forEach(function (o) { o[2] = 반맞춤(o[2], 항목); }); }
      const rg = sh.getRange(last + 1, 1, vals.length, w);
      // 세 시트 모두 「표」라서 칸 종류가 정해져 있다. 서식은 건드리지 않고 값만 넣는다. 수식으로 읽히지 않게 = + - @ 로 시작하는 글자는 앞에 ' 를 붙인다.
      vals.forEach(function (o) { for (let i = 0; i < o.length; i++) if (typeof o[i] === 'string' && /^[=+\-@]/.test(o[i])) o[i] = "'" + o[i]; });
      rg.setValues(vals);
      SpreadsheetApp.flush();
      // 정말 들어갔는지 다시 읽어 본다. 안 들어갔으면 성공이라고 답하지 않는다.
      const back = sh.getRange(last + 1, 1, vals.length, 1).getDisplayValues();
      for (let i = 0; i < vals.length; i++) if (back[i][0] !== String(vals[i][0]).replace(/^'/, '')) return json({ ok: false, 오류: '쓴 줄이 시트에 남지 않음', 줄: last + 1 + i, 마지막줄: sh.getLastRow(), 최대줄: sh.getMaxRows() });
      return json({ ok: true, 넣음: vals.length, 첫줄: last + 1, 필터: reapplyFilter(sh) });
    }

    if (b.action === 'refilter') return json({ ok: true, 필터: reapplyFilter(sh), 숨은줄: (function () { let n = 0; for (let i = 2; i <= sh.getLastRow(); i++) if (sh.isRowHiddenByFilter(i)) n++; return n; })() });

    /* 반구분 글자가 선택 항목과 빈칸만 다른 줄. fix=true 면 그 칸만 항목 글자로 바꾼다. */
    if (b.action === 'class_check') {
      const 항목 = 반항목(sh), 다른 = [];
      항목.칸.forEach(function (v, i) { const 맞 = 반맞춤(v, 항목); if (v && 맞 !== v) { 다른.push([i + 2, v, 맞]); if (b.fix) sh.getRange(i + 2, 3).setValue(맞); } });
      SpreadsheetApp.flush();
      return json({ ok: true, 목록: 항목.목록, 다른: 다른, 목록밖: 항목.칸.filter(function (v, i, a) { return v && 항목.목록.indexOf(v) < 0 && a.indexOf(v) === i; }), 지금: b.fix ? 반항목(sh).칸 : undefined });
    }

    if (b.action === 'mark') {
      const row = Number(b.row), col = Number(b.col);
      if (!(row > 1) || !(col >= 3 && col <= 8)) return json({ ok: false, 오류: '줄·칸 범위 밖' });
      if (sh.getRange(row, 1).getDisplayValue().trim() !== String(b.name).trim()) return json({ ok: false, 오류: '줄의 이름이 다름 — 건드리지 않음' });
      const c = sh.getRange(row, col), cur = c.getDisplayValue();
      if (cur.indexOf(b.value) >= 0) return json({ ok: true, 이미: true });
      try { c.setNumberFormat('@'); SpreadsheetApp.flush(); } catch (x) {}
      c.setValue(cur ? cur + ' / ' + b.value : String(b.value));
      SpreadsheetApp.flush();
      if (c.getDisplayValue().indexOf(b.value) < 0) return json({ ok: false, 오류: '쓴 값이 남지 않음' });
      return json({ ok: true });
    }
    /* 개강 일정 탭(12/10) — 구매 문자가 옵션별 개강 일시·장소를 여기서 읽는다.
       없을 때만 만들고 처음 줄들을 채운다. 이미 있으면 사람이 적은 값을 절대 덮지 않고 읽기만 한다. */
    /* 개강 일정 탭 통째로 고쳐 쓰기 — 지금 내용이 expect 와 글자 하나까지 같을 때만(사람이 그새 고쳤으면 안 건드림). */
    if (b.action === 'schedule_set') {
      const t = tabById(SCHED_GID);
      if (!t) return json({ ok: false, 오류: '개강 일정 탭 없음' });
      if (JSON.stringify(t.getDataRange().getDisplayValues()) !== JSON.stringify(b.expect)) return json({ ok: false, 오류: '탭 내용이 그새 바뀜 — 건드리지 않음' });
      const vals = b.rows.map(function (r) { return r.map(function (v) { return String(v == null ? '' : v); }); });
      const old = t.getDataRange();
      t.getRange(2, 1, Math.max(old.getNumRows() - 1, 1), old.getNumColumns()).clearContent();
      t.getRange(1, 1, vals.length, vals[0].length).setNumberFormat('@').setValues(vals);
      SpreadsheetApp.flush();
      return json({ ok: true, rows: t.getDataRange().getDisplayValues() });
    }

    /* 개강 일정 탭에서 칸 몇 개만 바꾸기(12/17 베이직 장소 층수). cells=[[줄,칸,지금값,새값]] 지금 값이 모두 같을 때만. */
    if (b.action === 'schedule_cells') {
      const t = tabById(SCHED_GID);
      if (!t) return json({ ok: false, 오류: '개강 일정 탭 없음' });
      if (!b.cells.every(function (c) { return c[0] > 1 && t.getRange(c[0], c[1]).getDisplayValue() === c[2]; })) return json({ ok: false, 오류: '칸 내용이 다름 — 건드리지 않음' });
      b.cells.forEach(function (c) { t.getRange(c[0], c[1]).setValue(c[3]); });
      SpreadsheetApp.flush();
      return json({ ok: true, rows: t.getDataRange().getDisplayValues() });
    }

    /* 과정별 칸으로 나눠 다시 쓰기(12/13 정환님 「엑셀에서도 안 섞이게」). 적힌 줄은 글자 그대로 옮긴다. 지금 내용이 expect 와 같을 때만. */
    if (b.action === 'schedule_split') {
      const t = tabById(SCHED_GID);
      if (!t) return json({ ok: false, 오류: '개강 일정 탭 없음' });
      const raw = t.getDataRange().getDisplayValues();
      if (JSON.stringify(raw) !== JSON.stringify(b.expect)) return json({ ok: false, 오류: '탭 내용이 그새 바뀜 — 건드리지 않음' });
      const W = raw[0].length, rows = schedRows(t).slice(1), pad = function (a) { while (a.length < W) a.push(''); return a; };
      const SEC = [['베이직', '베이직 클래스', '#1E7B34', '#EAF6EC'], ['마스터', '마스터 클래스', '#1F4E9E', '#EAF0FA'], ['프로', '프로페셔널 클래스', '#8A4B08', '#FBF1E4']];
      const etc = raw.map(function (r) { return r[0].trim(); }).filter(function (a) { return a.charAt(0) === '■' && !/^■ *(베이직|마스터|프로)/.test(a); }).map(function (a) { return a.slice(1).trim(); });
      (etc.length ? etc : ['OO 클래스']).forEach(function (n) { SEC.push([n, n, '#5B3A8E', '#F2EDFA', true]); });      // 새 클래스용
      if (rows.some(function (r) { return !SEC.some(function (s) { return s[0] === r[0].trim(); }); })) return json({ ok: false, 오류: '과정 이름이 다른 줄이 있음' });
      const vals = [raw[0]], at = [];
      SEC.forEach(function (s) {
        const mine = rows.filter(function (r) { return r[0].trim() === s[0]; }), from = vals.length + 1;
        const spare = s[0] === '프로' ? Math.max(3 - mine.length, 2) : Math.max(6 - mine.length, 3);      // 한 칸에 6줄(프로는 3줄), 빈 줄은 최소 3줄(프로 2줄)
        vals.push(pad(['■ ' + s[1]])); mine.forEach(function (r) { vals.push(r); });
        for (let i = 0; i < spare; i++) vals.push(pad([s[0]]));      // 다음 기수를 적을 빈 줄
        at.push([from, mine.length + spare, s[2], s[3], s[4]]); vals.push(pad([]));
      });
      if (t.getFilter()) t.getFilter().remove();
      if (t.getMaxRows() < vals.length) t.insertRowsAfter(t.getMaxRows(), vals.length - t.getMaxRows());
      const all = t.getRange(1, 1, vals.length, W);
      t.getDataRange().clearContent(); t.getRange(2, 1, t.getMaxRows() - 1, t.getMaxColumns()).clearFormat().clearDataValidations();
      all.setNumberFormat('@').setValues(vals).setVerticalAlignment('middle');
      at.forEach(function (a) {
        t.getRange(a[0], 1, 1, W).setBackground(a[2]).setFontColor('#FFFFFF').setFontWeight('bold').setFontSize(12);
        t.getRange(a[0] + 1, 1, a[1], W).setBackground(a[3]).setBorder(true, true, true, true, true, true, '#D5D9DE', SpreadsheetApp.BorderStyle.SOLID);
        if (a[4]) t.getRange(a[0] + 1, 1, a[1], 1).setNumberFormat('General').setFormula('=TRIM(SUBSTITUTE($A$' + a[0] + ',"■",""))');      // 제목을 고치면 과정 칸도 따라온다
        const c = t.getRange(a[0] + 1, 3, a[1], 1), one = 'C' + (a[0] + 1);
        c.setDataValidation(SpreadsheetApp.newDataValidation().requireFormulaSatisfied('=REGEXMATCH(' + one + '&"","^\\d{4}-\\d{2}-\\d{2} \\d{2}:\\d{2}$")').setAllowInvalid(false).setHelpText('2027-01-08 19:00 처럼 적어 주세요').build());
      });
      const past = t.getRange(2, 1, t.getMaxRows() - 1, W);
      t.setConditionalFormatRules([SpreadsheetApp.newConditionalFormatRule().whenFormulaSatisfied('=AND(REGEXMATCH($C2&"","^\\d{4}-"),LEFT($C2&"",10)<TEXT(TODAY(),"yyyy-mm-dd"))').setFontColor('#A6ABB2').setRanges([past]).build()]);
      SpreadsheetApp.flush();
      return json({ ok: true, rows: schedRows(t), raw: t.getDataRange().getDisplayValues() });
    }

    /* 한 과정 칸의 맨 아래에 빈 줄 늘리기(12/15 정환님). 적힌 줄은 안 건드린다. 지금 내용이 expect 와 같을 때만. */
    if (b.action === 'schedule_more') {
      const t = tabById(SCHED_GID), n = Number(b.n);
      if (!t || !(n >= 1 && n <= 10)) return json({ ok: false, 오류: '탭·줄 수 확인' });
      const raw = t.getDataRange().getDisplayValues(), W = raw[0].length;
      if (JSON.stringify(raw) !== JSON.stringify(b.expect)) return json({ ok: false, 오류: '탭 내용이 그새 바뀜 — 건드리지 않음' });
      const h = raw.map(function (r) { return r[0].trim(); }).findIndex(function (a) { return a.charAt(0) === '■' && a.slice(1).trim().indexOf(b.course) === 0; });
      if (h < 0) return json({ ok: false, 오류: '과정 칸 없음' });
      let last = h; while (last + 1 < raw.length && raw[last + 1][0].trim() === b.course) last++;
      if (last === h) return json({ ok: false, 오류: '과정 줄 없음' });
      t.insertRowsAfter(last + 1, n);
      t.getRange(last + 1, 1, 1, W).copyTo(t.getRange(last + 2, 1, n, W));      // 색·테두리·날짜 형식 검사까지 같은 줄로
      if (W > 1) t.getRange(last + 2, 2, n, W - 1).clearContent();
      SpreadsheetApp.flush();
      return json({ ok: true, 첫줄: last + 2, rows: t.getDataRange().getDisplayValues(), 색: t.getRange(last + 1, 1, n + 1, 1).getBackgrounds(), 검사: t.getRange(last + 1, 3, n + 1, 1).getDataValidations().map(function (r) { return r[0] ? r[0].getCriteriaValues()[0] : null; }), 높이: [t.getRowHeight(last + 1), t.getRowHeight(last + 2)] });
    }

    if (b.action === 'schedule') {
      const ss = SpreadsheetApp.getActiveSpreadsheet();
      let t = tabById(SCHED_GID) || ss.getSheetByName('개강 일정'), 새로 = false;
      if (!t && b.rows && b.rows.length) {
        t = ss.insertSheet('개강 일정'); 새로 = true;
        const vals = b.rows.map(function (r) { return r.map(function (v) { return String(v == null ? '' : v); }); });
        t.getRange(1, 1, vals.length, vals[0].length).setNumberFormat('@').setValues(vals);
        t.getRange(1, 1, 1, vals[0].length).setFontWeight('bold').setBackground('#EEF3EE');
        t.setFrozenRows(1);
        [150, 230, 280, 260, 220].forEach(function (w, i) { if (i < vals[0].length) t.setColumnWidth(i + 1, w); });
        SpreadsheetApp.flush();
      }
      if (!t) return json({ ok: false, 오류: '개강 일정 탭 없음' });
      /* 12/13 과정별 칸으로 나눔. 정렬하면 다시 섞이므로 필터는 걸지 않는다. */
      return json({ ok: true, 새로: 새로, gid: t.getSheetId(), url: ss.getUrl() + '#gid=' + t.getSheetId(), rows: b.raw ? t.getDataRange().getDisplayValues() : schedRows(t) });
    }

    if (b.action === 'paint') {    // 환불한 사람 줄 전체에 바탕색 — 줄의 이름이 같을 때만
      const row = Number(b.row);
      if (!(row > 1) || !/^#[0-9A-Fa-f]{6}$/.test(String(b.color))) return json({ ok: false, 오류: '줄·색 형식' });
      if (sh.getRange(row, 1).getDisplayValue().trim() !== String(b.name).trim()) return json({ ok: false, 오류: '줄의 이름이 다름 — 건드리지 않음' });
      const f = sh.getFilter(); const w = f ? f.getRange().getNumColumns() : sh.getLastColumn();
      const rg = sh.getRange(row, 1, 1, w); rg.setBackground(String(b.color)); SpreadsheetApp.flush();
      return json({ ok: true, 칸: w, 색: rg.getBackgrounds()[0] });
    }
    if (b.action === 'remove') {   // 자동으로 넣은 줄을 되돌릴 때만: 이름이 같고 그 줄에 「자동입력」이 적혀 있어야 지운다
      const row = Number(b.row); if (!(row > 1)) return json({ ok: false, 오류: '줄 범위 밖' });
      const v = sh.getRange(row, 1, 1, sh.getLastColumn()).getDisplayValues()[0];
      if (v[0].trim() !== String(b.name).trim() || v.join(' ').indexOf('자동입력') < 0) return json({ ok: false, 오류: '자동으로 넣은 줄이 아님 — 지우지 않음' });
      sh.deleteRow(row); return json({ ok: true });
    }
    if (b.action === 'note') {     // 자동으로 넣은 줄의 표시 문구만 바꾼다(「자동입력」이 적힌 칸만)
      const c = sh.getRange(Number(b.row), Number(b.col));
      if (!(Number(b.row) > 1) || sh.getRange(Number(b.row), 1).getDisplayValue().trim() !== String(b.name).trim() || c.getDisplayValue().indexOf('자동입력') < 0) return json({ ok: false, 오류: '자동으로 넣은 줄이 아님 — 건드리지 않음' });
      c.setValue(String(b.value)); SpreadsheetApp.flush(); return json({ ok: true });
    }
    if (b.action === 'fixtel') {   // 자동으로 넣은 줄의 빈 연락처 칸이 ## 로 보이는 것 고치기(일회용)
      const all = sh.getDataRange().getDisplayValues(); let n = 0;
      for (let i = 1; i < all.length; i++) if (all[i].join(' ').indexOf('자동입력') >= 0) {
        const c = sh.getRange(i + 1, 2); c.clearContent(); n++; }
      SpreadsheetApp.flush(); return json({ ok: true, 고침: n });
    }
    return json({ ok: false, 오류: '모르는 동작' });
  } catch (err) {
    return json({ ok: false, 오류: String(err.message || err) });
  } finally {
    try { lock.releaseLock(); } catch (x) {}
  }
}
