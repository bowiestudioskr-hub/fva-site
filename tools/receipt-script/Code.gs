/**
 * 피바 영수증 받는 창구 — fva.co.kr/receipt.html 에서 올린 영수증을
 *   드라이브 「피바 영수증/2026-12」 폴더에 저장하고, 「피바 영수증 장부」 시트에 한 줄 적는다.
 *
 * 권한은 drive.file 하나 — 이 스크립트가 만든 파일·폴더만 건드릴 수 있다.
 * 계정의 다른 드라이브 파일은 읽지도 못한다. 그래서 DriveApp 대신 REST 를 직접 친다.
 *
 * 누구나 열 수 있는 주소라 남용을 막아 둔다: 이미지·PDF 만 / 한 장 10MB / 하루 80건.
 */
const ROOT_NAME = '피바 영수증';
const SHEET_NAME = '피바 영수증 장부';
const HEAD = ['올린 때', '쓴 날', '업체', '금액', '낸 사람', '내용', '파일', '폴더'];
const OK_TYPES = ['image/jpeg', 'image/png', 'image/heic', 'image/heif', 'image/webp', 'application/pdf'];
const MAX_BYTES = 10 * 1024 * 1024;
const MAX_PER_DAY = 80;

function json(o) { return ContentService.createTextOutput(JSON.stringify(o)).setMimeType(ContentService.MimeType.JSON); }
function prop(k, v) { const p = PropertiesService.getScriptProperties(); if (v === undefined) return p.getProperty(k); p.setProperty(k, v); return v; }

function api(method, url, body, type) {
  const o = { method: method, muteHttpExceptions: true, headers: { Authorization: 'Bearer ' + ScriptApp.getOAuthToken() } };
  if (body !== undefined) { o.contentType = type || 'application/json'; o.payload = type ? body : JSON.stringify(body); }
  const r = UrlFetchApp.fetch(url, o);
  const t = r.getContentText();
  if (r.getResponseCode() >= 300) throw new Error(method + ' ' + url.slice(0, 70) + ' → ' + r.getResponseCode() + ' ' + t.slice(0, 200));
  return t ? JSON.parse(t) : {};
}

function mkdir(name, parent) {
  const meta = { name: name, mimeType: 'application/vnd.google-apps.folder' };
  if (parent) meta.parents = [parent];
  return api('post', 'https://www.googleapis.com/drive/v3/files?fields=id', meta).id;
}

/* 폴더·시트는 처음 한 번만 만들고 id 를 스크립트 속성에 적어 둔다. */
function rootId() { return prop('ROOT') || prop('ROOT', mkdir(ROOT_NAME)); }
function monthId(ym) { return prop('M_' + ym) || prop('M_' + ym, mkdir(ym, rootId())); }
function sheetId() {
  let id = prop('SHEET');
  if (id) return id;
  id = api('post', 'https://www.googleapis.com/drive/v3/files?fields=id',
    { name: SHEET_NAME, mimeType: 'application/vnd.google-apps.spreadsheet', parents: [rootId()] }).id;
  appendRow(id, HEAD);
  return prop('SHEET', id);
}
function appendRow(id, row) {
  api('post', 'https://sheets.googleapis.com/v4/spreadsheets/' + id +
    '/values/A1:append?valueInputOption=USER_ENTERED&insertDataOption=INSERT_ROWS', { values: [row] });
}

function upload(folder, name, mime, b64) {
  const bytes = Utilities.base64Decode(b64);
  if (bytes.length > MAX_BYTES) throw new Error('파일이 10MB 를 넘습니다: ' + name);
  const meta = api('post', 'https://www.googleapis.com/drive/v3/files?fields=id', { name: name, parents: [folder] });
  api('patch', 'https://www.googleapis.com/upload/drive/v3/files/' + meta.id + '?uploadType=media&fields=id', bytes, mime);
  return 'https://drive.google.com/file/d/' + meta.id + '/view';
}

function clean(s, n) { return String(s == null ? '' : s).replace(/[\u0000-\u001f\/\\:*?"<>|]/g, ' ').trim().slice(0, n); }

function doGet() {
  return json({ ok: true, 폴더: prop('ROOT') ? 'https://drive.google.com/drive/folders/' + prop('ROOT') : null,
    시트: prop('SHEET') ? 'https://docs.google.com/spreadsheets/d/' + prop('SHEET') : null });
}

function doPost(e) {
  const lock = LockService.getScriptLock();
  try {
    lock.waitLock(25000);
    const b = JSON.parse(e.postData.contents);
    const day = /^\d{4}-\d{2}-\d{2}$/.test(b.날짜) ? b.날짜 : Utilities.formatDate(new Date(), 'Asia/Seoul', 'yyyy-MM-dd');
    const 업체 = clean(b.업체, 40), 낸 = clean(b.낸사람, 20), 내용 = clean(b.내용, 120);
    const 금액 = Number(String(b.금액 || '').replace(/[^\d]/g, '')) || '';
    const files = b.파일 || [];
    if (!업체) throw new Error('업체를 적어 주세요');
    if (!files.length || files.length > 6) throw new Error('파일은 1~6개까지 올릴 수 있습니다');
    for (const f of files) if (OK_TYPES.indexOf(f.type) < 0) throw new Error('사진이나 PDF 만 올릴 수 있습니다: ' + f.name);

    const today = Utilities.formatDate(new Date(), 'Asia/Seoul', 'yyyyMMdd');
    const used = Number(prop('N_' + today) || 0);
    if (used + files.length > MAX_PER_DAY) throw new Error('오늘 올릴 수 있는 개수를 넘었습니다');

    const folder = monthId(day.slice(0, 7));
    const base = day.slice(5).replace('-', '') + '_' + 업체 + (금액 ? '_' + 금액 : '') + (낸 ? '_' + 낸 : '');
    const links = files.map(function (f, i) {
      const ext = (String(f.name).match(/\.[A-Za-z0-9]{2,5}$/) || [''])[0].toLowerCase();
      return upload(folder, base + (files.length > 1 ? '_' + (i + 1) : '') + ext, f.type, f.data);
    });
    appendRow(sheetId(), [Utilities.formatDate(new Date(), 'Asia/Seoul', 'yyyy-MM-dd HH:mm'), day, 업체, 금액, 낸, 내용,
      links.join('\n'), 'https://drive.google.com/drive/folders/' + folder]);
    prop('N_' + today, String(used + files.length));
    return json({ ok: true, 저장: links.length, 이름: base });
  } catch (err) {
    return json({ ok: false, 오류: String(err.message || err) });
  } finally {
    try { lock.releaseLock(); } catch (x) {}
  }
}
