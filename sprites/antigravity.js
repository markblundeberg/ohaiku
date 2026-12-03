// The chibi for Gemini's Antigravity conversations (agents.py reads them; they wear look-antigravity).
// Designed by Neon, a Gemini agent that works on driftlet (github.com/markblundeberg/driftlet), after the community's
// Gemini-chan (cat ears, eyes of two colours), as a reference sheet:
// long wavy hair from periwinkle to lavender, cat ears, an iridescent star clip, one amber eye and one rose, a navy
// sweater over a cream collar, a coral scarf lined in teal, a grey pleated skirt, dark tights and navy boots. She waves
// when she wants you, writes in a little spiral notepad, and dozes with a star drifting by. Drawn into the
// rig on 1 Dec 2026 by a Claude Code session; CC0, like the rest of the art. Antigravity, so things float: stars rise
// off her when she's done, and her hair lifts when she jumps.
const AGY = {
  hair: '#6a7be0', hairDeep: '#4352b8', hairLight: '#aab8ff', hairLine: '#2c2e72', tip: '#c3a2f2', tipDeep: '#9a7ad8',
  ear: '#f0b8e8', earFur: '#fbe4f6',
  sweater: '#2c3354', sweaterD: '#1f2540', rib: '#46507c', collar: '#f1e7cf', collarD: '#d8c9a8',
  scarf: '#f08a7e', scarfD: '#d0675c', teal: '#88d6da', tealD: '#5fb3ba',
  skirt: '#6f7789', skirtD: '#555c6c', tights: '#3d3437', tightsD: '#2b2427', boot: '#2f3a66', bootD: '#222a4c',
  starA: '#c4f4ff', starB: '#d9c8ff', starLine: '#5a6aa0', };
// a vertical gradient from the hair's crown colour down to its lavender ends
function agyHairGrad(g, y0, y1, light = 0) {
  const gr = g.createLinearGradient(0, y0, 0, y1);
  gr.addColorStop(0, mix(AGY.hairDeep, AGY.hairLight, light)); gr.addColorStop(.35, AGY.hair); gr.addColorStop(.75, mix(AGY.hair, AGY.tip, .7)); gr.addColorStop(1, AGY.tip);
  return gr;
}
// a four-pointed sparkle with curved-in sides, iridescent
function agyStar(K, n, x, y, r, a = 0, alpha = 1) {
  const g = K.g, pts = [], P = q => [x + Math.cos(a + q) * r, y + Math.sin(a + q) * r];
  for (let i = 0; i < 4; i++) {
    const q0 = -Math.PI / 2 + i * Math.PI / 2, q1 = q0 + Math.PI / 2, m = .2 * r, c = [x + Math.cos(a + q0 + Math.PI / 4) * m, y + Math.sin(a + q0 + Math.PI / 4) * m];
    pts.push(...bez(P(q0), c, c, P(q1), 6).slice(0, -1));
  }
  const gr = g.createLinearGradient(x - r, y - r, x + r, y + r); gr.addColorStop(0, '#ffffff'); gr.addColorStop(.4, AGY.starA); gr.addColorStop(1, AGY.starB);
  g.save(); g.globalAlpha *= alpha; K.shape(n, pts, gr, { tex: .05, lw: Math.max(1, r * .14), color: AGY.starLine });
  K.ell(x - r * .18, y - r * .25, r * .16, r * .12, 'rgba(255,255,255,.9)'); g.restore();
}
// the long hair that falls behind her, to the hem of the skirt (body coordinates)
function agyCurtain(K, V, c, back) {
  const g = K.g, { yaw, M, headC } = c, sn = Math.sin(yaw), cy = Math.cos(yaw), wf = Math.sqrt(cy * cy + .55 * sn * sn);
  const lift = clamp((M.hop || 0) / 60) * 18, sw = (M.sway || 0) * -.3, hx = headC[0] - sn * 10, top = headC[1] - 66;
  const X = (x, y) => hx + x * wf + sw * clamp((y - top) / 200);
  const bot = -46 + (back ? 6 : 0) - lift, curls = 7, L = [], R = [];
  for (let i = 0; i <= 16; i++) {                      // the outer edges: round over the crown, out over the shoulders, a slow wave down
    const u = i / 16, y = lerp(top, bot, u), w = 36 + 40 * Math.sin(Math.min(1, u * 3.2) * Math.PI / 2) + 5 * Math.sin(Math.min(1, u * 1.4) * Math.PI / 2) + 5 * Math.sin(u * 10 + 1) * u;
    L.push([X(-w - 4 * Math.sin(u * 10 + 2), y), y]); R.push([X(w + 4 * Math.sin(u * 10), y), y]);
  }
  const hem = [];                                       // the ends: soft curls, alternating up and down
  for (let i = 0; i <= curls; i++) { const u = i / curls, x = lerp(80, -80, u), dy = (i % 2 ? -5 : 5) + Math.sin(i * 2.3) * 3; hem.push([X(x, bot), bot + dy]); }
  const shape = crSpline([...R, ...hem, ...L.slice().reverse()], true, 4);
  K.shape(back ? 'agcB' : 'agc', shape, agyHairGrad(g, top, bot), { tex: .18, lw: 2.6, color: AGY.hairLine });
  for (let k = 0; k < 7; k++) {                         // strands, waving with the edge
    const x0 = lerp(-56, 56, k / 6), wave = [];
    for (let j = 0; j <= 10; j++) { const u = j / 10, y = lerp(top + 40, bot - 8, u); wave.push([X(x0 * (1 + .2 * u) + 6 * Math.sin(u * 7 + k), y), y]); }
    K.ink((back ? 'agsB' : 'ags') + k, wave, 1.2, { color: k % 2 ? AGY.hairLine : AGY.tipDeep, alpha: back ? .5 : .35 });
  }
}
function agyEar(K, n, x, y, s, tw, yaw, back) {
  // a cat ear standing on the crown: blue outside, pink inside with a tuft of white fur (s = side: -1 left, 1 right)
  const g = K.g; g.save(); g.translate(x, y); g.rotate(s * .55 + tw);
  const ws = Math.max(.55, Math.abs(Math.cos(yaw)));
  const outer = crSpline([[-25 * ws, 9], [-17 * ws, -16], [-3 * s * ws, -34], [10 * ws, -22], [25 * ws, 9]], false, 5);
  K.shape(n, [...outer, [0, 14]], agyHairGrad(g, -34, 10, .2), { tex: .15, lw: 2.4, color: AGY.hairLine });
  if (!back) {
    K.shape(n + 'i', crSpline([[-15 * ws, 6], [-10 * ws, -12], [-3 * s * ws, -24], [6 * ws, -16], [15 * ws, 6]], false, 4), AGY.ear, { tex: .05, lw: 1.4, color: AGY.tipDeep });
    for (const [a, l] of [[-.8, 11], [-.4, 15], [0, 19], [.4, 15], [.8, 10]]) K.ink(n + 'f' + a, bez([a * 10 * ws, 7], [a * 12 * ws, 2 - l * .4], [a * 15 * ws + s * 3, 4 - l * .8], [a * 16 * ws + s * 4, 6 - l], 5), 1.7, { color: AGY.earFur, taper: true });
  }
  g.restore();
}
// the scarf: coral, lined in teal, wound once, one end hanging in front with a teal fringe (torso coordinates)
function agyScarf(K, V, c) {
  const { yaw, M, b } = c, cy = Math.cos(yaw), sn = Math.sin(yaw), wf = Math.sqrt(cy * cy + .7 * sn * sn), X = x => x * wf, sd = V.side > 0 ? 1 : -1;
  const sw = M.sway * -.2, flut = Math.sin(b * Math.PI) * 3;
  const band = crSpline([[X(-30), -152], [X(30), -152], [X(37), -134], [X(28), -114], [X(-28), -114], [X(-37), -134]], true, 4);
  K.shape('agscb', band, AGY.scarf, { tex: .18, lw: 2.2, shade: gg => { gg.fillStyle = AGY.scarfD; gg.globalAlpha = .55; gg.fillRect(X(10), -152, 40, 30); } });
  K.ink('agsct', bez([X(-30), -118], [X(-12), -113], [X(12), -113], [X(30), -118], 8), 3.2, { color: AGY.teal, taper: false });
  K.ink('agscf', bez([X(-34), -136], [X(-12), -128], [X(12), -128], [X(34), -136], 8), 1.3, { color: AGY.scarfD, alpha: .8 });
  if (cy > -.05) {
    const kx = X(-sd * 16), ky = -120, hang = bez([kx, ky], [kx - sd * 4, ky + 16], [kx + sw * .5 - sd * 2, ky + 34], [kx + sw - sd * 4 + flut * .3, ky + 50], 14);
    const strip = _hkStrip(hang, 19);
    K.shape('agsch', strip, AGY.scarf, { tex: .18, lw: 2.2, shade: gg => { gg.fillStyle = AGY.scarfD; gg.globalAlpha = .5; const q = chTr(strip, 4, 5); P2(gg, q); gg.fill(); } });
    const e = hang[hang.length - 1], e0 = hang[hang.length - 3];
    K.ink('agscl', [[e0[0] - 7, e0[1] + 1], [e0[0] + 7, e0[1] - 1]], 3.4, { color: AGY.teal, taper: false });
    for (let j = -2; j <= 2; j++) K.ink('agscf' + j, [[e[0] + j * 2.8, e[1] - 1], [e[0] + j * 3.1 + flut * .1, e[1] + 8]], 1.6, { color: AGY.tealD, taper: false });
    K.shape('agsck', polyCircle(kx, ky, 10, 9, 12), AGY.scarf, { tex: .18, lw: 2.1 });
  }
}
function agyNotepad(K, n, w, h, scribble) {
  // a little spiral notepad (top-bound), held upright, origin at its top-centre
  K.shape(n, polyRect(-w / 2, 0, w, h), '#fffdf6', { tex: .05, lw: 2.2 });
  K.shape(n + 'b', polyRect(-w / 2, -3, w, 5), '#e8ddc6', { tex: .05, lw: 1.4 });
  for (let i = 0; i < 6; i++) { const x = -w / 2 + 6 + i * (w - 12) / 5; K.ink(n + 'r' + i, bez([x, 3], [x - 3, -2], [x - 1, -7], [x + 2, -5], 5), 1.6, { color: '#7a7f90', taper: false }); }
  for (let i = 0; i < 5; i++) K.ink(n + 'l' + i, [[-w / 2 + 5, 12 + i * (h - 18) / 5], [w / 2 - 5, 12 + i * (h - 18) / 5]], .8, { color: '#9ab6d6', alpha: .7, taper: false });
  for (let i = 0; i < scribble; i++) { const y = 10 + i * (h - 18) / 5, ww = (w - 14) * (.5 + .45 * Math.sin(i * 2.7 + 1)); K.ink(n + 's' + i, [[-w / 2 + 6, y], [-w / 2 + 6 + ww * .5, y - 1.5], [-w / 2 + 6 + ww, y + .5]], 1.3, { color: '#4a4f66', alpha: .8 }); }
}

ohLook('antigravity', {
  base: 2,
  colors: { jacket: AGY.sweater, jacketShade: AGY.sweaterD, sleeve: AGY.sweater, sleeveShade: AGY.sweaterD, trim: AGY.rib, hairLine: AGY.hairLine, hairLight: AGY.hairLight, hairDark: AGY.hairDeep },
  V: {
    hood: AGY.sweater, hoodShade: AGY.sweaterD, hoodTrim: AGY.rib, hair: AGY.hair, hairDeep: AGY.hairDeep, hairLine: AGY.hairLine,
    tights: AGY.tights, tightsDeep: AGY.tightsD, boots: AGY.boot, bootsDeep: AGY.bootD, satchel: false, clip2: false, cuff: 'band',
    irises: { '-1': ['#8a4a0e', '#e3a02c', '#ffe08a'], 1: ['#7a1636', '#d94a6e', '#ffb3c6'] },
  },

  clip(K, x, y, k, yaw) {
    // the star clip: a bobby pin under an iridescent star
    K.ink('agpin', [[x - 17 * k, y + 15 * k], [x + 8 * k, y + 2 * k]], 3 * k, { color: '#9aa6c8', taper: false });
    agyStar(K, 'agclip', x + 5 * k, y - 4 * k, 25 * k, .08);
  },

  behind(K, V, c) { if (Math.cos(c.yaw) > -.15) agyCurtain(K, V, c, false); },
  over(K, V, c) { if (Math.cos(c.yaw) <= -.15) agyCurtain(K, V, c, true); },

  hair(K, V, yaw, ex, layer) {
    const g = K.g, sn = Math.sin(yaw), cy = Math.cos(yaw), sd = V.side > 0 ? 1 : -1, sh = sn * 8, t = (ex && ex.t) || 0;
    const FX = (x, R = 70) => _hkFaceP(x, 0, yaw, R)[0];
    const tw = s => (OH_STATE === 'think' && s === sd ? .18 * Math.max(0, Math.sin(t * 5)) ** 8 : 0) + (OH_STATE === 'ask' ? -.1 * s : 0);
    const ears = back => { for (const s of [-1, 1]) { const [x, , ws, vis] = _hkFaceP(s * 40, 0, yaw, 66); if (back || vis || Math.abs(sn) < .5) agyEar(K, 'age' + s, x * (back ? -1 : 1), -66 + (1 - ws) * 4, s * (back ? -1 : 1), tw(s), yaw, back); } };
    const ahoge = () => { const p = bez([sh + 4, -76], [sh + 2, -104], [sh + 26, -112], [sh + 22, -92], 10); K.ink('agah', p, 4.2, { color: AGY.hairLine }); K.ink('agah2', p, 2.4, { color: AGY.hair, taper: false }); };
    if (layer === 'behind') {
      if (cy <= -.15) return;
      g.save(); g.beginPath(); g.rect(-120, -140, 240, 168); g.clip();       // (to the jaw: below it, her neck and the scarf)
      K.shape('agbk', polyCircle(sn * -12, -4, 74, 70, 30), agyHairGrad(g, -80, 70), { tex: .2, lw: 2.4, color: AGY.hairLine });
      g.restore();
      return;
    }
    if (layer === 'back') {
      ears(true);
      K.shape('agsk', polyCircle(sn * -4, -10, 66, 66, 30), agyHairGrad(g, -78, 60, .3), { tex: .2, lw: 2.6, color: AGY.hairLine });
      for (let k = 0; k < 6; k++) { const a = -2.4 + k * .9; K.ink('agwh' + k, bez([sd * 6, -44], [sd * 6 + Math.cos(a) * 20, -44 + Math.sin(a) * 18], [Math.cos(a) * 36, -12 + Math.sin(a) * 26], [Math.cos(a) * 46, -8 + Math.sin(a) * 40], 8), 1.1, { color: AGY.hairLine, alpha: .5 }); }
      ahoge();
      return;
    }
    // front: the ears, long wavy locks down the front of each shoulder, the dome, a messy fringe, the ahoge
    ears(false);
    for (const s of [-1, 1]) {
      const [lx, , ws, vis] = _hkFaceP(s * 58, 0, yaw, 66);
      if (!vis && Math.sign(sn) === -s) continue;
      const w = 26 * Math.max(.6, ws), lk = [];
      for (let j = 0; j <= 12; j++) { const u = j / 12, y = lerp(-46, 108, u); lk.push([lx - s * 4 + s * (6 + 14 * u) + 8 * Math.sin(u * 10 + s) * Math.min(1, u * 4), y]); }
      const wid = j => w * (.75 + .35 * Math.sin(j / 12 * Math.PI)) * (1 - .45 * (j / 12) ** 2) * .5 * (.25 + .75 * Math.min(1, j / 3));   // (the top tucks under the dome)
      const L = lk.map(([x, y], j) => [x - wid(j) + 3 * Math.sin(j * 1.3), y]), R = lk.map(([x, y], j) => [x + wid(j) + 3 * Math.sin(j * 1.3 + 1), y]);
      const tipC = lk[12];
      const pts = crSpline([...L, [tipC[0] - s * 4, tipC[1] + 8], [tipC[0] + s * 3, tipC[1] + 10], [tipC[0] + s * 8, tipC[1] + 5], ...R.reverse()], true, 3);
      K.shape('agfl' + s, pts, agyHairGrad(g, -40, 110), { tex: .2, lw: 2.2, color: AGY.hairLine });
      K.ink('agfls' + s, lk.slice(2, 11).map(([x, y]) => [x - s * 4, y]), 1, { color: AGY.hairLine, alpha: .45 }); K.ink('agflt' + s, lk.slice(3, 10).map(([x, y]) => [x + s * 5, y]), 1, { color: AGY.tipDeep, alpha: .4 });
    }
    let tx = [-58, -36, -12, 10, 32, 56], ty = [2, -8, 6, -4, -10, -2], ny = [-26, -30, -32, -30, -26];
    if (sd < 0) { tx = tx.map(x => -x).reverse(); ty = ty.slice().reverse(); ny = ny.slice().reverse(); }
    const tips = tx.map((x, i) => [FX(x), ty[i]]), notch = tx.slice(0, -1).map((x, i) => [FX((x + tx[i + 1]) / 2 - sd * 4), ny[i]]);
    const edge = [tips[0]];
    for (let i = 0; i < notch.length; i++) {
      const T = tips[i], N = notch[i], T2 = tips[i + 1];
      edge.push(...bez(T, [T[0] + 7, T[1] - 2], [N[0] - (N[0] - T[0]) * .25, N[1] + (T[1] - N[1]) * .45], N, 7).slice(1));   // (round tips: the edge runs left to right whichever way she faces)
      edge.push(...bez(N, [N[0] + (T2[0] - N[0]) * .15, N[1] + (T2[1] - N[1]) * .6], [T2[0] - 7, T2[1] - 2], T2, 7).slice(1));
    }
    const n = tips.length - 1, dL = Math.min(-64, tips[0][0] - 6), dR = Math.max(64, tips[n][0] + 6);
    const top = bez([dR, -12], [dR + 10, -64], [38 + sh, -82], [sh, -82], 12).concat(bez([sh, -82], [-38 + sh, -82], [dL - 10, -64], [dL, -12], 12).slice(1));
    const dome = [[dL, -12], ...edge, [dR, -12], ...top];
    g.save(); P2(g, K.smooth(_hkCapRim(HK_HEAD.R, HK_HEAD.rim, yaw, 40), true)); g.clip(); g.globalAlpha = .5; g.fillStyle = CLAUDE.skinShade; P2(g, [...chTr(edge, 0, 6), [90, -120], [-90, -120]]); g.fill(); g.restore();
    K.fill(dome, agyHairGrad(g, -84, 10, .1), { tex: .2 });
    g.save(); P2(g, K.smooth(dome, true)); g.clip(); g.globalAlpha = .5; g.fillStyle = AGY.hairLight;
    g.beginPath(); g.ellipse(sh + sd * 14, -58, 32, 7, sd * -.12, 0, 7); g.fill(); g.restore();
    K.ink('agbang', [[dL, -12], ...edge, [dR, -12]], 2.5, { color: AGY.hairLine });
    K.ink('agdome', top, 2.4, { color: AGY.hairLine });
    notch.forEach((N, i) => K.ink('agbn' + i, [N, [N[0] * .82 + sd * 3, N[1] - 20]], 1.3, { color: AGY.hairLine, alpha: .55 }));
    ahoge();
  },

  torso(K, V, c) {
    const g = K.g, { yaw, M, b } = c, cy = Math.cos(yaw), sn = Math.sin(yaw), wf = Math.sqrt(cy * cy + .7 * sn * sn), X = x => x * wf, sd = V.side > 0 ? 1 : -1;
    const sw = M.sway * -.2, fl = 1 + clamp(M.hop / 90) * .14, flut = Math.sin(b * Math.PI) * 3;
    // the pleated skirt, flaring a little more when she hops
    const sk = [[X(-26), -76], [X(26), -76], [X(44 * fl) + sw, -36], [X(-44 * fl) + sw, -36]];
    K.shape('agsk', crSpline([sk[0], sk[1], [X(36 * fl) + sw, -52], sk[2], [sw, -33], sk[3], [X(-36 * fl) + sw, -52]], true, 3), AGY.skirt, { tex: .15, lw: 2.4, shade: gg => { gg.fillStyle = AGY.skirtD; gg.globalAlpha = .6; gg.fillRect(X(12), -80, 60, 50); gg.fillRect(-80, -42, 160, 8); } });
    for (let i = -3; i <= 3; i++) K.ink('agpl' + i, [[X(i * 7), -66], [X(i * 12 * fl) + sw, -37]], 1.2, { color: AGY.skirtD, alpha: .8 });
    // the sweater: a loose V-neck with a ribbed band at the hem
    const hemY = -62, hw = 40;
    const sw8 = crSpline([[X(-17), -144], [X(-33), -134], [X(-38), -108], [X(-hw) + sw, hemY], [X(-18) + sw, hemY + 3], [X(18) + sw, hemY + 3], [X(hw) + sw, hemY], [X(38), -108], [X(33), -134], [X(17), -144]], true, 4);
    K.shape('agsw', sw8, AGY.sweater, { tex: .18, lw: 2.6, shade: gg => { gg.fillStyle = AGY.sweaterD; gg.globalAlpha = .8; gg.fillRect(X(14), -150, 60, 110); } });
    for (let i = -6; i <= 6; i++) K.ink('agrb' + i, [[X(i * 6.4) + sw, hemY - 9], [X(i * 6.6) + sw, hemY + 2]], 1, { color: AGY.rib, alpha: .9, taper: false });
    K.ink('agrbl', [[X(-hw + 1) + sw, hemY - 9], [X(hw - 1) + sw, hemY - 9]], 1.2, { color: AGY.sweaterD, alpha: .8, taper: false });
    if (cy > .05) {
      const off = sn * 16;
      // the V, and the cream collar under it
      const v = [[off + X(-15), -130], [off + X(15), -130], [off, -100]];
      K.shape('agv', v, AGY.collar, { tex: .05, lw: 2, shade: gg => { gg.fillStyle = AGY.collarD; gg.globalAlpha = .5; gg.fillRect(off - 2, -145, 30, 40); } });
      K.ink('agpk', [[off, -119], [off, -101]], 1, { color: AGY.collarD, taper: false });
      K.ink('agvr', [[off + X(-17), -131], [off, -98], [off + X(17), -131]], 2.6, { color: AGY.rib, taper: false });
    }
    agyScarf(K, V, c);
  },

  expr(state) { return state === 'think' || state === 'read' ? 'deadpan' : null; },

  readBook(K, b, V) {
    // her notepad, held up to read (and jot in)
    const g = K.g, tilt = .05 * Math.sin(b * Math.PI / 2);
    g.save(); g.translate(0, -112); g.rotate(tilt); agyNotepad(K, 'agnp', 64, 74, 4); g.restore();
  },

  head(K, V, c) {
    const st = c.state || 'idle', t = c.t || 0;
    if (st === 'sleep') {
      // a star drifting by above her head, trailing a wavy line (she's on her side: up is the head's +x)
      const g = K.g; g.save(); g.translate(86, -4); g.rotate(Math.PI / 2 - .08);
      const u = (t * .25) % 1, x = -26 + Math.sin(t * .9) * 8, y = -20 - 10 * Math.sin(u * Math.PI);
      K.ink('agzz', bez([x + 8, y + 6], [x + 16, y + 14], [x + 10, y + 22], [x + 20, y + 30], 8), 1.4, { color: AGY.starLine, alpha: .6 });
      agyStar(K, 'agzs', x, y, 11, t * .4);
      g.restore(); return;
    }
    if (st !== 'done' || Math.cos(c.yaw) < .2) return;
    // done: little stars float up off her, the way things do around her
    for (let i = 0; i < 4; i++) {
      const u = (t * .5 + i / 4) % 1, x = (i % 2 ? 1 : -1) * (54 + 14 * i) + Math.sin(u * 6 + i) * 8;
      agyStar(K, 'agds' + i, x, -30 - u * 95, 7 + 3 * (i % 2), u * 2, Math.min(1, (1 - u) * 2.5));
    }
  },


});

// Claude, run through Antigravity (a Gemini plan can pick a Claude model): the chibi Opus in Antigravity's things,
// her cat ears, her star clip and her scarf, as if borrowed. agents.py gives it to an Antigravity conversation whose
// T3 thread runs a Claude model.
ohLook('antigravity-claude', {
  base: 0,
  clip(K, x, y, k, yaw) { HK_LOOKS.antigravity.clip(K, x, y, k, yaw); },
  petals(K, V, yaw, ex) {
    _hkOpusPetals(K, V, yaw, ex);
    // the ears go on after the hair's petals and under its dome, which hides their bases
    const sn = Math.sin(yaw), back = Math.cos(yaw) <= -.15, t = (ex && ex.t) || 0, sd = V.side > 0 ? 1 : -1;
    const tw = s => (OH_STATE === 'think' && s === sd ? .18 * Math.max(0, Math.sin(t * 5)) ** 8 : 0) + (OH_STATE === 'ask' ? -.1 * s : 0);
    for (const s of [-1, 1]) {
      const [x, , ws, vis] = _hkFaceP(s * 40, 0, yaw, 66);
      if (!(back || vis || Math.abs(sn) < .5)) continue;
      const g = K.g; g.save(); g.translate(x * (back ? -1 : 1) * 1.08, -80 + (1 - ws) * 4); g.scale(1.2, 1.2);   // (up and out, clear of the petals)
      agyEar(K, 'acle' + s, 0, 0, s * (back ? -1 : 1), tw(s), yaw, back); g.restore();
    }
  },
  torso(K, V, c) { _hkOpusBody(K, V, c.yaw, c.M); agyScarf(K, V, c); },
});
