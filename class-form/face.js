/* 사진 속 얼굴을 찾아 자연스럽게 흐린다. 모두 강사님 기기 안에서 돈다(사진이 다른 회사로 나가지 않는다).
   face.onnx = YuNet(OpenCV Zoo, MIT). 얼굴 = {x,y,w,h,끔} 가운데와 크기(사진 대비 0~1), 끔 = 보이게 둔 얼굴. */
const 얼굴 = (() => {
  const V = 'https://cdn.jsdelivr.net/npm/onnxruntime-web@1.20.1/dist/', 판 = (w, h) => Object.assign(document.createElement('canvas'), { width: Math.max(1, Math.round(w)), height: Math.max(1, Math.round(h)) });
  let 준비;
  const 켜기 = () => 준비 ||= new Promise((o, x) => { const s = document.createElement('script'); s.src = V + 'ort.wasm.min.js'; s.integrity = 'sha384-6hgW9I+eQKl5CrHLstudPd4L3E2eTYHm+qNKvf4pI+RZnfBJILOHAiaalHV+trgG'; s.crossOrigin = 'anonymous'; s.onload = o; s.onerror = () => x(Error('얼굴 찾기를 불러오지 못했습니다')); document.head.append(s); })
    .then(() => { ort.env.wasm.wasmPaths = V; ort.env.wasm.numThreads = 1; return ort.InferenceSession.create('face.onnx'); }).catch(e => { 준비 = null; throw e; });
  async function 한번(s, b, X, Y, W, H) {      // 사진의 한 조각을 640 으로 줄여 찾는다
    const c = 판(640, 640), g = c.getContext('2d', { willReadFrequently: true }), r = 640 / Math.max(W, H); g.drawImage(b, X, Y, W, H, 0, 0, W * r, H * r);
    const d = g.getImageData(0, 0, 640, 640).data, n = 409600, t = new Float32Array(n * 3); for (let i = 0; i < n; i++) { t[i] = d[i * 4 + 2]; t[n + i] = d[i * 4 + 1]; t[2 * n + i] = d[i * 4]; }
    const o = await s.run({ [s.inputNames[0]]: new ort.Tensor('float32', t, [1, 3, 640, 640]) }), 찾음 = [];
    for (const k of [8, 16, 32]) { const a = o['cls_' + k].data, j = o['obj_' + k].data, q = o['bbox_' + k].data, 줄 = 640 / k;
      for (let i = 0; i < a.length; i++) { const 점수 = Math.sqrt(Math.max(0, a[i] * j[i])); if (점수 < .65) continue;      // 1/1 수업 사진 14장으로 잼: 또렷한 얼굴 .81 이상, 어두운 옆얼굴 .64~.70, 로고·뒤통수는 대부분 .65 아래
        찾음.push({ 점수, x: (i % 줄 + q[i * 4]) * k / r + X, y: (Math.floor(i / 줄) + q[i * 4 + 1]) * k / r + Y, w: Math.exp(q[i * 4 + 2]) * k / r, h: Math.exp(q[i * 4 + 3]) * k / r }); } }
    return 찾음; }
  async function 찾기(b) { const s = await 켜기(), W = b.width, H = b.height; let 다 = await 한번(s, b, 0, 0, W, H);
    if (Math.max(W, H) > 1000) for (const i of [0, .225, .45]) for (const j of [0, .45]) { const 넓 = W >= H; 다 = 다.concat(await 한번(s, b, W * (넓 ? i : j), H * (넓 ? j : i), W * .55, H * .55)); }      // 작은 얼굴은 여섯 조각으로 나눠 다시 본다
    const 남 = []; for (const f of 다.sort((a, c) => c.점수 - a.점수)) { const 겹 = 남.some(g => { const w = Math.min(f.x + f.w / 2, g.x + g.w / 2) - Math.max(f.x - f.w / 2, g.x - g.w / 2), h = Math.min(f.y + f.h / 2, g.y + g.h / 2) - Math.max(f.y - f.h / 2, g.y - g.h / 2); return w > 0 && h > 0 && w * h > .4 * Math.min(f.w * f.h, g.w * g.h); }); if (!겹) 남.push(f); }
    return 남.slice(0, 80).map(f => ({ x: f.x / W, y: f.y / H, w: f.w / W, h: f.h / H })); }
  /* 얼굴 자리를 8칸까지 줄였다가 부드럽게 키워 원본이 되살아나지 않게 하고, 가장자리는 서서히 섞는다 */
  function 그리기(b, 얼굴들, 최대) { const r = Math.min(1, 최대 / Math.max(b.width, b.height)), c = 판(b.width * r, b.height * r), g = c.getContext('2d'); g.imageSmoothingQuality = 'high'; g.fillStyle = '#fff'; g.fillRect(0, 0, c.width, c.height); g.drawImage(b, 0, 0, c.width, c.height);
    for (const f of 얼굴들) { if (f.끔) continue; const R = Math.max(f.w * b.width, f.h * b.height) * .95, x = f.x * b.width, y = f.y * b.height - R * .06; let p = 판(256, 256), q = p.getContext('2d'); q.fillStyle = '#888';
      const x0 = Math.max(0, x - R), y0 = Math.max(0, y - R), x1 = Math.min(b.width, x + R), y1 = Math.min(b.height, y + R), k = 128 / R; if (x1 <= x0 || y1 <= y0) continue;
      q.drawImage(b, x0, y0, x1 - x0, y1 - y0, 0, 0, 256, 256);      // 사진 끝에 걸린 얼굴은 그 부분만 꽉 채워 흐린 뒤 제자리에 놓는다
      for (const n of [128, 64, 32, 16, 8, 16, 32, 64, 128, 256]) { const 새 = 판(n, n), e = 새.getContext('2d'); e.imageSmoothingQuality = 'high'; e.drawImage(p, 0, 0, n, n); p = 새; }
      const m = 판(256, 256), u = m.getContext('2d'); u.drawImage(p, 0, 0, 256, 256, (x0 - x + R) * k, (y0 - y + R) * k, (x1 - x0) * k, (y1 - y0) * k);
      const w = u.createRadialGradient(128, 128, 0, 128, 128, 128); w.addColorStop(0, '#000'); w.addColorStop(.7, '#000'); w.addColorStop(.85, '#0008'); w.addColorStop(1, '#0000'); u.globalCompositeOperation = 'destination-in'; u.setTransform(.86, 0, 0, 1, 128 * .14, 0); u.fillStyle = w; u.fillRect(-64, 0, 400, 256);
      g.drawImage(m, (x - R) * r, (y - R) * r, 2 * R * r, 2 * R * r); }
    return c; }
  return { 켜기, 찾기, 그리기 };
})();
