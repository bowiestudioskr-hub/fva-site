/**
 * 피바 수강생 명단(자동) — 맥의 tools/students_sync.py 가 스마트스토어 주문을 읽어 보내면
 * 「피바 수강생 명단(자동)」 시트의 과정별 탭을 통째로 다시 쓴다. 손으로 쓰는 수강생 리스트 시트는 건드리지 않는다.
 *
 * 이름·연락처가 들어가므로 열쇠 없이는 받지도 보여주지도 않는다.
 * 열쇠는 처음 보낸 값을 해시로 기억하고(스크립트 속성 KEY), 그 뒤로는 같은 값만 받는다.
 * 권한은 drive.file — 이 스크립트가 만든 시트만 건드린다.
 */
const SHEET_NAME = '피바 수강생 명단(자동)';

function json(o) { return ContentService.createTextOutput(JSON.stringify(o)).setMimeType(ContentService.MimeType.JSON); }
function prop(k, v) { const p = PropertiesService.getScriptProperties(); if (v === undefined) return p.getProperty(k); p.setProperty(k, v); return v; }
function sha(s) { return Utilities.base64Encode(Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256, s, Utilities.Charset.UTF_8)); }

function api(method, url, body) {
  const o = { method: method, muteHttpExceptions: true, headers: { Authorization: 'Bearer ' + ScriptApp.getOAuthToken() } };
  if (body !== undefined) { o.contentType = 'application/json'; o.payload = JSON.stringify(body); }
  const r = UrlFetchApp.fetch(url, o), t = r.getContentText();
  if (r.getResponseCode() >= 300) throw new Error(method + ' → ' + r.getResponseCode() + ' ' + t.slice(0, 200));
  return t ? JSON.parse(t) : {};
}
const SS = 'https://sheets.googleapis.com/v4/spreadsheets/';

function sheetId() {
  return prop('SHEET') || prop('SHEET', api('post', 'https://www.googleapis.com/drive/v3/files?fields=id',
    { name: SHEET_NAME, mimeType: 'application/vnd.google-apps.spreadsheet' }).id);
}

function doGet() { return json({ ok: true }); }      // 열쇠 없이는 아무것도 알려주지 않는다

function doPost(e) {
  const lock = LockService.getScriptLock();
  try {
    lock.waitLock(25000);
    const b = JSON.parse(e.postData.contents);
    if (!b.key || String(b.key).length < 24) return json({ ok: false, 오류: '열쇠 없음' });
    const saved = prop('KEY');
    if (!saved) prop('KEY', sha(b.key));
    else if (saved !== sha(b.key)) return json({ ok: false, 오류: '열쇠가 다름' });

    const id = sheetId();
    const have = {};
    api('get', SS + id + '?fields=sheets.properties').sheets.forEach(function (s) { have[s.properties.title] = s.properties.sheetId; });
    const names = Object.keys(b.tabs || {});
    const add = names.filter(function (n) { return !(n in have); })
      .map(function (n) { return { addSheet: { properties: { title: n } } }; });
    if (add.length) api('post', SS + id + ':batchUpdate', { requests: add });
    names.forEach(function (n) {
      const range = encodeURIComponent("'" + n + "'");
      api('post', SS + id + '/values/' + range + ':clear', {});
      api('put', SS + id + '/values/' + range + '!A1?valueInputOption=RAW', { values: b.tabs[n] });   // RAW — 수식으로 읽히지 않게
    });
    return json({ ok: true, 시트: 'https://docs.google.com/spreadsheets/d/' + id, 탭: names.map(function (n) { return n + ' ' + (b.tabs[n].length - 1); }) });
  } catch (err) {
    return json({ ok: false, 오류: String(err.message || err) });
  } finally {
    try { lock.releaseLock(); } catch (x) {}
  }
}
