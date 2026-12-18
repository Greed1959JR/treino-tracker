/* Cada exercício: músculos em destaque, câmera, pose do corpo em função de s (0 = início, 1 = fim)
   e os aparelhos. Unidades em metros; o boneco olha para +z e o chão é y = 0. */
const R = Math.PI, X1 = () => V(1, 0, 0), Y1 = () => V(0, 1, 0), Z1 = () => V(0, 0, 1);
const add = (a, ...v) => a.clone().add(V(...v)), mid = (a, b) => a.clone().add(b).multiplyScalar(0.5);
const along = (a, d, n) => a.clone().addScaledVector(d, n);
const mir = f => SIDES.map(f);

/* ---------- aparelhos ---------- */
// barra passando pelas duas mãos (ou num ponto), com anilhas
function barra(g, c, { half = 0.62, r = 0.15, dir = X1(), plates = true } = {}) {
  g.rod(along(c, dir, -half), along(c, dir, half), 0.0135, 3);
  if (plates) for (const k of SIDES) { g.cyl(along(c, dir, k * (half - 0.15)), dir, 0.016, r, 2); g.cyl(along(c, dir, k * (half - 0.11)), dir, 0.014, r * 0.8, 2); g.cyl(along(c, dir, k * (half - 0.08)), dir, 0.01, 0.03, 3); }
  g.cap(along(c, dir, -half), along(c, dir, half), 0.07);
}
const barraMaos = o => (g, j) => barra(g, mid(j.hc[0], j.hc[1]), o);
function halter(g, c, dir) {
  g.cyl(c, dir, 0.085, 0.0135, 3);
  for (const k of SIDES) { g.cyl(along(c, dir, k * 0.083), dir, 0.0115, 0.074, 2); g.cyl(along(c, dir, k * 0.108), dir, 0.0115, 0.074, 2); g.cyl(along(c, dir, k * 0.132), dir, 0.0105, 0.062, 2); }
  g.cap(c, add(c, 0, 0.01, 0), 0.08);
}
// estofado plano ao longo de z, com pés
function banco(g, z0, z1, top = 0.435, x = 0) {
  g.box(V(x, top - 0.035, (z0 + z1) / 2), X1(), Y1(), 0.14, 0.035, (z1 - z0) / 2);
  g.rod(V(x, top - 0.085, z0 + 0.1), V(x, top - 0.085, z1 - 0.1));
  for (const z of [z0 + 0.14, z1 - 0.14]) { g.rod(V(x, top - 0.085, z), V(x, 0.03, z), 0.02); g.rod(V(x - 0.2, 0.026, z), V(x + 0.2, 0.026, z), 0.024); }
  g.cap(V(x, 0.2, z0), V(x, 0.2, z1), 0.1);
}
// banco atravessado (ao longo de x)
function bancoX(g, z, half, w = 0.15) {
  g.box(V(0, 0.4, z), X1(), Y1(), half, 0.035, w);
  for (const k of SIDES) { const x = k * (half - 0.12); g.rod(V(x, 0.35, z), V(x, 0.03, z), 0.02); g.rod(V(x, 0.026, z - 0.16), V(x, 0.026, z + 0.16), 0.024); }
  g.cap(V(-half, 0.2, z), V(half, 0.2, z), 0.1);
}
const travessa = (g, z, w = 0.22) => g.rod(V(-w, 0.026, z), V(w, 0.026, z), 0.024);
// assento + encosto (ang = inclinação do encosto em relação ao chão)
function poltrona(g, P, ang, { len = 0.74, seat = 0.2, base = true } = {}) {
  const a = V(0, Math.sin(ang), -Math.cos(ang)), n = V(0, Math.cos(ang), Math.sin(ang)), y = P.y - 0.125;
  g.box(V(0, y - 0.035, P.z + 0.1), X1(), Y1(), 0.17, 0.035, seat);
  const c0 = along(along(P, a, 0.02 + len / 2), n, -0.16);
  g.box(c0, X1(), n, 0.145, 0.035, len / 2);
  if (!base) return;
  const b = along(c0, n, -0.06);
  g.rod(V(0, y - 0.09, P.z + 0.2), V(0, 0.03, P.z + 0.2)); g.rod(b, V(0, 0.03, b.z - 0.06));
  g.rod(V(0, 0.03, P.z + 0.24), V(0, 0.03, b.z - 0.1), 0.024); g.rod(V(0, y - 0.09, P.z + 0.22), V(0, y - 0.09, P.z - 0.14));
  travessa(g, P.z + 0.22); travessa(g, b.z - 0.08);
  g.cap(V(0, 0.2, P.z + 0.2), V(0, 0.2, b.z), 0.12);
}
// torre com pilha de pesos; lift = quanto a pilha subiu
function torre(g, c, h, lift = 0, ax = X1(), wx = 0.15) {
  const p = (d, y) => along(c, ax, d).setY(y);
  for (const k of SIDES) g.rod(p(k * wx, 0.03), p(k * wx, h), 0.02);
  g.rod(p(-wx, h), p(wx, h), 0.024); g.rod(p(-wx - 0.06, 0.03), p(wx + 0.06, 0.03), 0.028);
  g.box(p(0, 0.2), ax, Y1(), wx - 0.035, 0.13, 0.05, 2); g.box(p(0, 0.46 + lift), ax, Y1(), wx - 0.035, 0.11, 0.05, 2);
  g.rod(p(0, 0.56 + lift), p(0, h), 0.006, 2); g.cap(p(0, 0.1), p(0, 0.2), 0.16);
}
const cabo = (g, a, b) => g.rod(a, b, 0.0055, 2);
const polia = (g, c, ax = X1()) => { g.cyl(c, ax, 0.014, 0.048, 2); g.cyl(c, ax, 0.02, 0.014, 3); };
function poliaAlta(g, z, tz, lift) { const t = V(0, 1.95, z); polia(g, t); g.rod(add(t, 0, 0.07, 0), V(0, 2.02, tz), 0.024); torre(g, V(0, 0, tz), 2.02, lift); return t; }
function corda(g, j, t, solta) {
  const m = mid(j.hc[0], j.hc[1]), d = t.clone().sub(m).normalize(), n = along(m, d, 0.17);
  for (const h of j.hc) { const e = along(h, solta || d, solta ? 0.07 : -0.06); g.rod(n, h, 0.0125, 2); g.rod(h, e, 0.0125, 2); g.rod(along(h, solta || d, solta ? 0.055 : -0.045), e, 0.021, 2); }
  g.cyl(n, d, 0.018, 0.016, 3); cabo(g, n, t);
}

/* ---------- poses ---------- */
// pé apoiado na ponta: p = inclinação do calcanhar
const naPonta = (b, p) => ({ t: add(b, 0, 0.085 * Math.cos(p) + 0.115 * Math.sin(p), -0.115 * Math.cos(p) + 0.085 * Math.sin(p)), foot: V(0, -Math.sin(p), Math.cos(p)) });
const sentado = (pz, w = 0.16) => mir(k => ({ t: V(k * w, 0.085, pz + 0.44), pole: V(k * 0.15, 1, 0.8), foot: V(k * 0.2, 0, 1) }));
const supino = (pz, w = 0.25) => mir(k => ({ t: V(k * w, 0.085, pz + 0.44), pole: V(k * 0.25, 1, 0.8), foot: V(k * 0.25, 0, 1) }));
const pend = (S, k, x = 0.08, z = 0.02) => ({ t: add(S, k * x, -0.54, z), pole: V(k * 0.3, 0, -1), grip: Z1() });
const naCintura = (j, k) => ({ t: j.pt(j.P, [k * 0.2, 0.07, 0.03]), pole: V(k, 0.1, -0.5), grip: null, hand: [-k * 0.3, -0.75, 0.5], palm: [-k, 0, 0] });
// rosca: cotovelo fixo, antebraço gira (th = 0 para baixo, 90° à frente)
const rosca = (S, k, th, dx = 0.03, ez = -0.01) => ({ t: add(S, k * dx, -0.285 - 0.27 * Math.cos(th), ez + 0.27 * Math.sin(th)), pole: V(k * 0.12, -0.25, -1) });
const curv = (a, z = -0.2, y = 0.93) => ({ P: V(0, y, z), rot: [a, 0, 0], spine: 0.08, head: -0.55 });
const pesCurv = () => mir(k => ({ t: V(k * 0.15, 0.085, 0), pole: V(k * 0.25, 0, 1), foot: V(k * 0.2, 0, 1) }));

// supino em qualquer inclinação
function supinoEx(ang, bar, extra) {
  const a = V(0, Math.sin(ang), -Math.cos(ang)), n = V(0, Math.cos(ang), Math.sin(ang)), flat = Math.abs(ang) < 0.05, dec = ang < -0.05;
  const P = V(0, dec ? 0.74 : 0.56, dec ? 0.3 : 0.12);
  return {
    mus: ['peito', 'triceps'], cam: [1.9, 1.5, 1.9], tgt: [0, 0.7, -0.1],
    body: () => ({ P: P.clone(), rot: [ang - R / 2, 0, 0], spine: 0, head: flat || dec ? 0.05 : 0.15 }),
    lim: (s, sh) => ({
      arms: sh.map((S, i) => {
        const k = SIDES[i], b = along(a.clone().multiplyScalar(-0.1), n, 0.15);
        return { t: add(S, k * (bar ? 0.19 : lerp(0.2, 0, s)), lerp(b.y - 0.07, 0.515, s), lerp(b.z, 0.02, s)), pole: V(k * 0.7, -1, 0) };
      }),
      legs: dec ? mir(k => ({ t: V(k * 0.13, 0.6, 1.0), pole: V(0, 1, 0.2), foot: V(0, 0.5, 0.85) })) : supino(P.z),
      grip: X1(), palm: [0, 0, 1], item: bar ? 'none' : 'db'
    }),
    gear: (g, j) => {
      if (flat) banco(g, P.z - 0.86, P.z + 0.16);
      else if (dec) {
        const c = along(along(P, a, 0.34), n, -0.16); g.box(c, X1(), n, 0.145, 0.035, 0.5);
        g.rod(along(c, n, -0.06), V(0, 0.03, c.z), 0.024); g.rod(V(0, 0.03, c.z - 0.35), V(0, 0.03, 1.0), 0.024);
        g.rod(along(along(P, a, -0.12), n, -0.2), V(0, 0.5, 0.95)); g.rod(V(0, 0.71, 0.95), V(0, 0.03, 0.95));
        g.rod(V(-0.2, 0.71, 0.95), V(0.2, 0.71, 0.95), 0.045, 5);
        travessa(g, c.z - 0.35); travessa(g, 1.0); g.cap(V(0, 0.2, c.z), V(0, 0.2, 0.9), 0.12);
      } else poltrona(g, P, ang);
      if (bar) barraMaos({ half: 0.72, r: 0.17 })(g, j);
    }, ...extra
  };
}
function crucifixo(ang) {
  const base = supinoEx(ang, false);
  return { ...base, mus: ['peito'], cam: ang ? [1.5, 1.2, 2.4] : [1.7, 1.7, 2.0],
    lim: (s, sh) => ({ ...base.lim(s, sh),
      arms: sh.map((S, i) => { const k = SIDES[i], f = lerp(0.12, 1.72, s); return { t: add(S, k * 0.52 * Math.cos(f), 0.52 * Math.sin(f), 0.03), pole: V(k * 0.3 * Math.sin(f), -1, 0.15), grip: Z1(), palm: [-k * Math.sin(f), Math.cos(f), 0], thumb: [0, 0, -1] }; }) }) };
}
// cadeira com alavanca no tornozelo (extensora e flexora)
function cadeira(c0, c1, flex) {
  const P = () => V(0, 0.64, 0), u = c => V(0, -Math.cos(c), Math.sin(c)), fr = c => V(0, Math.sin(c), Math.cos(c));
  return {
    mus: flex ? ['posterior'] : ['quadriceps'], cam: flex ? [2.9, 0.62, 1.1] : [2.4, 1.2, 2.1], tgt: [0, 0.7, 0.1],
    body: () => ({ P: P(), rot: [-0.22, 0, 0], spine: 0, head: 0.12 }),
    lim: (s, sh, hp) => { const c = lerp(c0, c1, s); return {
      arms: mir(k => ({ t: V(k * 0.27, 0.66, 0.02), pole: V(k * 0.4, 0, -1), grip: Z1() })), item: 'handle',
      legs: hp.map((h, i) => ({ t: along(add(h, SIDES[i] * 0.03, 0.02, 0.437), u(c), 0.429), pole: V(0, 1, 0.35), foot: along(fr(c).multiplyScalar(0.85), u(c), 0.45) })) }; },
    gear: (g, j, s) => {
      const c = lerp(c0, c1, s), K0 = mid(j.Kn[0], j.Kn[1]), E0 = V(-0.24, K0.y, K0.z), A0 = along(along(mid(j.An[0], j.An[1]), u(c), -0.07), fr(c), flex ? -0.085 : 0.08);
      poltrona(g, P(), R / 2 - 0.22);
      g.rod(add(A0, -0.2, 0, 0), add(A0, 0.2, 0, 0), 0.045, 5); g.rod(add(A0, -0.24, 0, 0), E0, 0.02); g.rod(add(A0, -0.24, 0, 0), add(A0, -0.2, 0, 0), 0.02);
      g.cyl(E0, X1(), 0.03, 0.05, 3); g.rod(E0, V(-0.24, 0.43, 0.1)); g.rod(V(-0.24, 0.43, 0.1), V(0, 0.43, 0.1));
      if (flex) { g.rod(V(-0.2, K0.y + 0.115, K0.z - 0.1), V(0.2, K0.y + 0.115, K0.z - 0.1), 0.045, 5); g.rod(V(-0.2, K0.y + 0.115, K0.z - 0.1), E0, 0.018); }
      for (const k of SIDES) g.rod(V(k * 0.27, 0.6, 0.02), V(k * 0.17, 0.46, 0.02), 0.014);
      torre(g, V(0, 0, -0.62), 1.45, 0.25 * s);
    }
  };
}
function abdAdu(fecha) {
  const P = () => V(0, 0.6, 0);
  return {
    mus: fecha ? ['adutores'] : ['gluteos'], cam: fecha ? [0.5, 1.5, 2.6] : [2.1, 1.9, 1.9], tgt: [0, 0.7, 0.1],
    body: () => ({ P: P(), rot: [-0.2, 0, 0], spine: 0, head: 0.1 }),
    lim: (s, sh, hp) => { const q = lerp(0.1, 0.72, fecha ? 1 - s : s); return {
      arms: mir(k => ({ t: V(k * 0.26, 0.62, 0), pole: V(k * 0.4, 0, -1), grip: Z1() })), item: 'handle',
      legs: hp.map((h, i) => { const k = SIDES[i], x = k * Math.sin(q), z = Math.cos(q); return { t: add(h, k * 0.04 + 0.44 * x, -0.4, 0.44 * z + 0.03), pole: V(x, 1, z), foot: V(x, 0.05, z) }; }) }; },
    gear: (g, j, s) => {
      poltrona(g, P(), R / 2 - 0.2); torre(g, V(0, 0, -0.6), 1.4, 0.22 * s);
      mir((k, i) => {
        const d = j.Kn[i].clone().sub(j.hp[i]).setY(0).normalize(), n = V(d.z, 0, -d.x).multiplyScalar(k * (fecha ? -1 : 1)), c = along(along(j.Kn[i], d, -0.04), n, 0.115);
        const e = along(c, n, 0.045).setY(0.36);
        g.box(c, n, Y1(), 0.028, 0.085, 0.11); g.rod(e.clone().setY(c.y), e, 0.018); g.rod(e, V(k * 0.12, 0.36, 0.14), 0.02);
        g.box(along(add(j.An[i], 0, -0.1, 0), d, 0.04), n, Y1(), 0.06, 0.016, 0.13, 5); g.rod(add(j.An[i], 0, -0.1, 0), e, 0.014);
      });
    }
  };
}
function legPress(pant) {
  const d = V(0, Math.SQRT1_2, Math.SQRT1_2), up = V(0, Math.SQRT1_2, -Math.SQRT1_2), P = () => V(0, 0.36, -0.1);
  return {
    mus: pant ? ['panturrilha'] : ['quadriceps', 'gluteos'], cam: [2.9, 1.1, 0.9], tgt: [0, 0.6, 0.2],
    body: () => ({ P: P(), rot: [-0.95, 0, 0], spine: 0.05, head: 0.35 }),
    lim: (s, sh, hp) => ({
      arms: mir(k => ({ t: V(k * 0.27, 0.36, 0.02), pole: V(k * 0.5, -0.2, -1), grip: Z1() })), item: 'handle',
      legs: hp.map((h, i) => { const k = SIDES[i], p = pant ? lerp(-0.3, 0.55, s) : 0;
        return { t: along(add(h, k * 0.05, 0, 0), d, pant ? 0.835 : lerp(0.47, 0.84, s)), pole: V(k * 0.3, 0.8, -0.8), foot: along(up.clone().multiplyScalar(Math.cos(p)), d, Math.sin(p)) }; }) }),
    gear: (g, j) => {
      const c = along(along(j.pt(j.F[0], [0, -0.082, 0.12]).setX(0), d, 0.03), up, -0.05), b = k => V(k * 0.31, 0.2, 0.05);
      g.box(c, X1(), d, 0.27, 0.02, 0.2, 5); g.box(along(c, d, 0.05), X1(), d, 0.2, 0.025, 0.14, 4); for (const k of SIDES) g.rod(along(c, d, 0.05).setX(k * 0.16), along(c, d, 0.3).setX(k * 0.16), 0.018);
      for (const k of SIDES) {
        g.rod(b(k), along(b(k), d, 1.35), 0.024); g.rod(along(b(k), d, 1.31), V(k * 0.31, 0.03, 1.1)); g.rod(V(k * 0.31, 0.03, 1.1), V(k * 0.31, 0.03, -0.4));
        const q = along(c, d, 0.3), w = x => q.clone().setX(k * x); g.rod(w(0), w(0.43), 0.016, 3); g.cyl(w(0.37), X1(), 0.018, 0.15); g.cyl(w(0.41), X1(), 0.016, 0.15);
        g.rod(V(k * 0.27, 0.3, 0.02), V(k * 0.2, 0.2, 0.02), 0.014);
      }
      poltrona(g, P(), R / 2 - 0.95, { base: false, seat: 0.17 });
      g.rod(V(0, 0.2, 0.05), V(0, 0.03, 0.05), 0.024); g.rod(V(0, 0.45, -0.62), V(0, 0.03, -0.4), 0.024); travessa(g, -0.4, 0.31); travessa(g, 1.1, 0.31); g.rod(V(0, 0.03, 0.05), V(0, 0.03, -0.4));
      g.cap(V(0, 0.1, -0.4), V(0, 0.1, 1.1), 0.2);
    }
  };
}
// puxada na polia alta
function puxada(nuca) {
  const P = () => V(0, 0.565, 0), pz = nuca ? -0.06 : 0.16;
  return {
    mus: ['dorsal', 'escapula', 'biceps'], cam: [-1.5, 1.5, -2.5], tgt: [0, 1, 0.1],
    body: s => ({ P: P(), rot: [nuca ? 0.1 : lerp(-0.05, -0.24, s), 0, 0], spine: 0, head: nuca ? lerp(0, 0.35, s) : -0.1 }),
    lim: (s, sh) => ({
      arms: sh.map((S, i) => { const k = SIDES[i]; return { t: add(S, k * 0.2, lerp(0.485, nuca ? 0.035 : -0.03, s), nuca ? lerp(-0.02, -0.14, s) : lerp(0.1, 0.19, s)), pole: V(k * 0.5, -1, nuca ? -0.1 : -0.35) }; }),
      legs: sentado(0), grip: X1(), palm: [0, 0, 1], item: 'none'
    }),
    gear: (g, j, s) => {
      const c = mid(j.hc[0], j.hc[1]), top = V(0, 1.92, pz);
      g.rod(add(c, -0.46, 0, 0), add(c, 0.46, 0, 0), 0.0145, 3); for (const k of SIDES) g.rod(add(c, k * 0.46, 0, 0), add(c, k * 0.55, -0.06, 0), 0.0145, 3);
      cabo(g, c, top); polia(g, add(top, 0, 0.03, 0)); g.rod(add(top, 0, 0.09, -0.05), V(0, 2.01, 0.78), 0.024); torre(g, V(0, 0, 0.78), 2.01, 0.4 * s);
      g.box(V(0, 0.405, 0), X1(), Y1(), 0.17, 0.035, 0.18); g.rod(V(0, 0.36, 0), V(0, 0.03, 0), 0.026); g.rod(V(0, 0.03, -0.12), V(0, 0.03, 0.78), 0.026); travessa(g, -0.12);
      g.rod(V(-0.23, 0.645, 0.3), V(0.23, 0.645, 0.3), 0.046, 5); g.rod(V(0, 0.645, 0.3), V(0, 0.645, 0.78), 0.02); g.rod(V(0, 0.645, 0.78), V(0, 0.03, 0.78), 0.02);
    }
  };
}
function remadaBaixa(larga) {
  return {
    mus: ['dorsal', 'escapula', 'biceps'], cam: [-2.3, 1.2, -1.0], tgt: [0, 0.7, 0.4],
    body: s => ({ P: V(0, 0.46, 0), rot: [lerp(0.28, -0.1, s), 0, 0], spine: 0, head: lerp(-0.25, 0.05, s) }),
    lim: (s, sh) => ({
      arms: sh.map((S, i) => { const k = SIDES[i]; return { t: V(k * (larga ? 0.27 : 0.035), S.y + lerp(-0.1, -0.27, s), S.z + lerp(0.48, larga ? 0.1 : 0.16, s)), pole: larga ? V(k * 0.9, -0.5, -0.6) : V(k * 0.25, -0.6, -1), palm: larga ? [0, -1, 0.01] : [-k, 0, 0], thumb: larga ? undefined : [0, 1, 0] }; }),
      legs: mir(k => ({ t: V(k * 0.11, 0.34, 0.78), pole: V(k * 0.1, 1, 0.1), foot: V(0, 1, 0.12) })),
      grip: larga ? X1() : Y1(), item: 'none'
    }),
    gear: (g, j, s) => {
      const c = mid(j.hc[0], j.hc[1]), q = V(0, 0.72, 1.2);
      if (larga) g.rod(add(c, -0.4, 0, 0), add(c, 0.4, 0, 0), 0.0145, 3);
      else for (const h of j.hc) { g.rod(add(h, 0, -0.06, 0), add(h, 0, 0.06, 0), 0.0135, 2); for (const y of SIDES) g.rod(add(h, 0, y * 0.06, 0), add(c, 0, 0, 0.12), 0.008, 3); }
      cabo(g, larga ? c : add(c, 0, 0, 0.12), q); polia(g, q); g.rod(q, V(0, 0.72, 1.3), 0.02); torre(g, V(0, 0, 1.3), 1.6, 0.35 * s);
      banco(g, -0.3, 0.42, 0.335); g.rod(V(0, 0.03, 0.2), V(0, 0.03, 1.3), 0.026);
      for (const k of SIDES) { g.box(V(k * 0.12, 0.38, 0.895), X1(), Z1(), 0.06, 0.016, 0.13, 5); g.rod(V(k * 0.12, 0.3, 0.92), V(0, 0.05, 1.0), 0.018); }
    }
  };
}

const emPe = { body: standBody, tgt: [0, 1, 0], cam: [1.7, 1.25, 2.8] };
const deitado = () => ({ P: V(0, 0.56, 0.12), rot: [-R / 2, 0, 0], spine: 0, head: 0 });
const EX = {
  /* ---------- abdômen ---------- */
  abdominal_supra: {
    mus: ['abdomen'], cam: [2.3, 1.9, 1.1], tgt: [0, 0.3, 0],
    body: s => ({ P: V(0, 0.125, 0), rot: [-R / 2 + 0.06 * s, 0, 0], spine: lerp(0.02, 0.72, s), head: lerp(0.02, 0.28, s) }),
    lim: (s, sh, hp, j) => ({
      arms: mir(k => ({ t: j.pt(j.H, [k * 0.115, 0.12, -0.065]), pole: j.dr(j.C, [k, 0.25, lerp(-0.1, 0.25, s)]), hand: j.dr(j.H, [-k, 0.15, -0.15]).toArray(), palm: j.dr(j.H, [0, 0, 1]).toArray() })),
      legs: mir(k => ({ t: V(k * 0.13, 0.085, 0.52), pole: V(k * 0.1, 1, 0), foot: V(k * 0.1, 0, 1) })), grip: null
    })
  },
  elevacao_pernas: {
    mus: ['abdomen'], cam: [2.4, 2.1, 0.9], tgt: [0, 0.8, 0],
    body: s => ({ P: V(0, 0.56 + 0.02 * s, 0.1), rot: [-R / 2 - 0.12 * s, 0, 0], spine: 0.12 * s, head: 0.08 }),
    lim: (s, sh, hp) => { const f = lerp(0.12, 1.5, s), u = V(0, Math.sin(f), Math.cos(f)), n = V(0, Math.cos(f), -Math.sin(f)); return {
      arms: sh.map((S, i) => ({ t: V(SIDES[i] * 0.205, 0.43, S.z + 0.42), pole: V(SIDES[i], -0.1, 0), grip: Z1(), palm: [-SIDES[i], 0, 0] })), item: 'none',
      legs: hp.map(h => ({ t: along(h, u, 0.86), pole: n, foot: along(u.clone().multiplyScalar(0.8), n, 0.55) })) }; },
    gear: g => banco(g, -0.78, 0.26)
  },
  prancha: {
    mus: ['abdomen', 'obliquos'], cam: [2.6, 0.75, 1.0], tgt: [0, 0.3, -0.2],
    body: s => { const hy = lerp(0.5, 0.275, s); return { P: V(0, hy, -0.97 + Math.sqrt(0.83 - (hy - 0.15) ** 2)), rot: [R / 2 - lerp(-0.36, 0.1, s), 0, 0], spine: 0, head: lerp(-0.1, -0.4, s) }; },
    lim: () => ({ arms: mir(k => ({ t: V(k * 0.15, 0.055, 0.70), pole: V(k * 0.1, -1, -0.45), palm: [-k, 0, 0], thumb: [0, 1, 0] })), grip: Y1(), item: 'none',
      legs: mir(k => ({ t: V(k * 0.1, 0.15, -0.95), pole: V(0, -1, 0), foot: V(0, -0.75, 0.66) })) })
  },
  /* ---------- bíceps ---------- */
  rosca_concentrada: {
    mus: ['biceps'], cam: [1.4, 1.05, 2.6], tgt: [0, 0.7, 0.1],
    body: () => ({ P: V(0, 0.565, 0), rot: [0.82, 0, 0], spine: 0.08, head: -0.1 }),
    lim: (s, sh) => { const th = lerp(0.25, 2.35, s); return {
      arms: [{ t: add(sh[0], -0.04 - 0.1 * Math.sin(th), -0.28 - 0.25 * Math.cos(th), 0.03 + 0.25 * Math.sin(th)), pole: V(0.5, -0.2, -1), grip: X1(), palm: 'front' },
        { t: V(-0.27, 0.655, 0.34), pole: V(-1, 0.2, -0.2), grip: null, hand: [-0.1, -0.15, 1], palm: [0, -1, 0] }],
      legs: mir(k => ({ t: V(k * 0.36, 0.085, 0.4), pole: V(k * 0.35, 1, 0.8), foot: V(k * 0.45, 0, 1) })) }; },
    gear: g => bancoX(g, -0.06, 0.48)
  },
  rosca_direta: { ...emPe, mus: ['biceps'], lim: (s, sh) => ({ arms: sh.map((S, i) => rosca(S, SIDES[i], lerp(0.5, 2.35, s))), legs: STAND(), grip: X1(), palm: 'front', item: 'none' }), gear: barraMaos() },
  rosca_inversa: { ...emPe, mus: ['antebraco', 'braquial', 'biceps'], lim: (s, sh) => ({ arms: sh.map((S, i) => rosca(S, SIDES[i], lerp(0.5, 2.2, s))), legs: STAND(), grip: X1(), palm: 'back', item: 'none' }), gear: barraMaos({ r: 0.13 }) },
  rosca_martelo: { ...emPe, mus: ['biceps', 'braquial', 'antebraco'], lim: (s, sh) => ({ arms: sh.map((S, i) => { const th = lerp(0.12, 2.25, s); return { ...rosca(S, SIDES[i], th, 0.06), grip: V(0, Math.sin(th), Math.cos(th)), palm: [-SIDES[i], 0, 0], thumb: [0, Math.sin(th), Math.cos(th)] }; }), legs: STAND() }) },
  rosca_alternada: { ...emPe, ciclo: true, mus: ['biceps'], lim: (u, sh) => ({ arms: sh.map((S, i) => { const s = (i ? u >= 0.5 : u < 0.5) ? (1 - Math.cos(4 * R * u)) / 2 : 0; return rosca(S, SIDES[i], lerp(0.2, 2.35, s), 0.06); }), legs: STAND(), grip: X1(), palm: 'front' }) },
  rosca_inclinada: {
    mus: ['biceps'], cam: [2.2, 1.1, 2.0], tgt: [0, 0.8, -0.1],
    body: () => ({ P: V(0, 0.565, 0.05), rot: [-0.62, 0, 0], spine: 0, head: 0.2 }),
    lim: (s, sh) => ({ arms: sh.map((S, i) => rosca(S, SIDES[i], lerp(0.1, 2.2, s), 0.07, -0.02)), legs: sentado(0.05, 0.2), grip: X1(), palm: 'front' }),
    gear: g => poltrona(g, V(0, 0.565, 0.05), R / 2 - 0.62)
  },
  rosca_scott: {
    mus: ['biceps', 'braquial'], cam: [2.2, 1.15, 1.7], tgt: [0, 0.8, 0.2],
    body: () => ({ P: V(0, 0.6, 0), rot: [0.3, 0, 0], spine: 0.1, head: 0 }),
    lim: (s, sh) => { const t = lerp(1.0, 2.7, s); return { arms: sh.map((S, i) => ({ t: add(S, -SIDES[i] * 0.02, -0.185 - 0.27 * Math.cos(t), 0.222 + 0.27 * Math.sin(t)), pole: V(0, -1, -0.6 + t * 0.35) })),
      legs: sentado(0, 0.24), grip: X1(), palm: 'front', item: 'none' }; },
    gear: (g, j) => {
      const S = mid(j.S[0], j.S[1]), d = V(0, -0.64, 0.768), n = V(0, 0.768, 0.64), c = along(along(S, d, 0.2), n, -0.095), z = c.z + 0.1;
      g.box(c, X1(), n, 0.25, 0.035, 0.17); g.rod(along(c, n, -0.05), V(0, 0.03, c.z + 0.03), 0.026); g.rod(V(0, 0.03, z), V(0, 0.03, -0.16), 0.026);
      g.box(V(0, 0.44, 0), X1(), Y1(), 0.16, 0.035, 0.16); g.rod(V(0, 0.4, 0), V(0, 0.03, 0), 0.026); travessa(g, -0.16); travessa(g, z);
      g.cap(V(0, 0.2, 0), V(0, 0.2, c.z), 0.12); barraMaos({ half: 0.5, r: 0.12 })(g, j);
    }
  },
  /* ---------- costas ---------- */
  pull_over: {
    mus: ['dorsal', 'peito', 'serratil'], cam: [2.5, 1.2, 1.2], tgt: [0, 0.7, -0.2], body: deitado,
    lim: (s, sh) => { const f = lerp(-0.12, 1.5, s), n = V(0, Math.cos(f), Math.sin(f)); return { arms: sh.map((S, i) => ({ t: V(SIDES[i] * 0.022, S.y + 0.48 * Math.sin(f), S.z - 0.48 * Math.cos(f)), pole: V(SIDES[i], 0.1, 0.1), grip: n, palm: [-SIDES[i], 0, 0], thumb: n.toArray() })), legs: supino(0.12), item: 'none' }; },
    gear: (g, j, s) => { const f = lerp(-0.12, 1.5, s); banco(g, -0.74, 0.28); halter(g, mid(j.hc[0], j.hc[1]), V(0, Math.cos(f), Math.sin(f))); }
  },
  puxada_frontal: puxada(false), puxada_nuca: puxada(true),
  remada_baixa: remadaBaixa(false), remada_baixa_barra: remadaBaixa(true),
  remada_curvada: {
    mus: ['costas', 'biceps'], cam: [-2.0, 1.5, -1.7], tgt: [0, 0.8, 0], body: () => curv(1.02),
    lim: (s, sh) => ({ arms: sh.map((S, i) => ({ t: add(S, SIDES[i] * 0.06, lerp(-0.53, -0.2, s), lerp(0.04, -0.15, s)), pole: V(SIDES[i] * 0.45, 1, -0.6) })), legs: pesCurv(), grip: X1(), palm: [0, 0, -1], item: 'none' }), gear: barraMaos()
  },
  remada_unilateral: {
    mus: ['dorsal', 'escapula', 'deltoide posterior'], cam: [2.2, 1.4, 1.2], tgt: [0, 0.7, 0],
    body: s => ({ P: V(0, 0.93, -0.28), rot: [1.46, 0, 0.06 * s], spine: 0, head: -0.45 }),
    lim: (s, sh) => ({
      arms: [{ t: add(sh[0], 0.04, lerp(-0.53, -0.14, s), lerp(0.03, -0.2, s)), pole: V(0.2, 1, -0.6), grip: Z1(), palm: [-1, 0, 0], thumb: [0, 0, 1] }, { t: V(-0.2, 0.47, sh[1].z + 0.02), pole: V(-0.6, 0, -1), grip: null }],
      legs: [{ t: V(0.2, 0.085, -0.3), pole: V(0.2, 0, 1), foot: V(0.2, 0, 1) }, { t: V(-0.13, 0.5, -0.72), pole: V(0, -1, 1), foot: V(0, -0.2, -1) }]
    }),
    gear: g => banco(g, -0.72, 0.5, 0.435, -0.17)
  },
  /* ---------- glúteos ---------- */
  elevacao_quadril: {
    mus: ['gluteos', 'posterior'], cam: [2.4, 1.0, 1.4], tgt: [0, 0.4, 0.3],
    body: s => { const a = lerp(0.6, 0, s); return { P: V(0, 0.55 - 0.5 * Math.sin(a), -0.12 + 0.5 * Math.cos(a)), rot: [a - R / 2, 0, 0], spine: 0, head: lerp(0.2, 0.3, s) }; },
    lim: (s, sh, hp, j) => ({ arms: mir((k, i) => { const b = j.pt(j.P, [k * 0.27, -0.01, 0.155]); return { t: along(b, b.clone().sub(sh[i]).normalize(), -0.07), pole: V(k, -0.2, -0.2) }; }), legs: mir(k => ({ t: V(k * 0.17, 0.085, 0.86), pole: V(k * 0.15, 1, 0.3), foot: V(k * 0.2, 0, 1) })), grip: X1(), palm: [0, -1, 0], item: 'none' }),
    gear: (g, j) => { const c = j.pt(j.P, [0, -0.01, 0.165]); bancoX(g, -0.22, 0.46); barra(g, c, { half: 0.7, r: 0.17 }); g.rod(add(c, -0.16, 0, 0), add(c, 0.16, 0, 0), 0.032, 5); }
  },
  elevacao_pelvica_unilateral: {
    mus: ['gluteos', 'posterior'], cam: [2.6, 0.85, 1.1], tgt: [0, 0.3, 0.2],
    body: s => { const b = lerp(0.02, 0.5, s); return { P: V(0, 0.115 + 0.5 * Math.sin(b), -0.4 + 0.5 * Math.cos(b)), rot: [-R / 2 - b, 0, 0], spine: 0, head: lerp(0, 0.45, s) }; },
    lim: (s, sh, hp) => ({ arms: mir((k, i) => ({ t: V(k * 0.3, 0.035, sh[i].z + 0.46), pole: V(k, 0.1, 0) })), grip: null,
      legs: [{ t: V(0.11, 0.085, 0.52), pole: V(0.1, 1, 0.2), foot: V(0.1, 0, 1) }, { t: along(hp[1], V(0, lerp(0.75, 0.55, s), 1).normalize(), 0.86), pole: V(0, 1, -0.6), foot: V(0, 1, 0.35) }] })
  },
  gluteo_maquina: {
    mus: ['gluteos', 'posterior'], cam: [2.6, 1.3, -0.6], tgt: [0, 0.8, 0],
    body: () => ({ P: V(0, 0.94, 0), rot: [1.15, 0, 0], spine: 0.05, head: -0.45 }),
    lim: (s, sh, hp) => { const q = lerp(0, 1.05, s); return {
      arms: mir(k => ({ t: V(k * 0.19, 0.86, 0.72), pole: V(k * 0.5, -1, -0.4), palm: [-k, 0, 0], thumb: [0, 1, 0] })), grip: Y1(), item: 'handle',
      legs: [{ t: along(hp[0], V(0, -Math.cos(q), -Math.sin(q)), lerp(0.6, 0.84, s)), pole: V(0.1, -0.2, 1), foot: V(0, lerp(-0.25, -1, s), lerp(1, 0.25, s)) }, { t: V(-0.13, 0.085, 0), pole: V(-0.1, 0, 1), foot: V(-0.1, 0, 1) }] }; },
    gear: (g, j) => {
      const c = j.pt(j.F[0], [0, -0.105, 0.05]), e = c.clone().setX(0.33), pv = V(0.33, 0.98, 0.04); g.box(c, X1(), j.dr(j.F[0], [0, 1, 0]), 0.09, 0.018, 0.14, 5);
      g.rod(c, e, 0.02); g.rod(e, pv); g.cyl(pv, X1(), 0.03, 0.055, 3); g.rod(pv, V(0.33, 0.03, 0.2)); g.rod(V(0.33, 0.03, -0.1), V(0.33, 0.03, 0.75), 0.024); g.rod(V(-0.3, 0.03, 0.75), V(0.33, 0.03, 0.75), 0.024);
      const a = V(0, Math.cos(1.2), Math.sin(1.2)), m = V(0, -Math.sin(1.2), Math.cos(1.2)), p = along(along(V(0, 0.94, 0), a, 0.36), m, 0.175); g.box(p, X1(), m, 0.14, 0.035, 0.17); g.rod(along(p, m, 0.05), V(0, 0.03, 0.6), 0.026); g.rod(V(0, 0.03, 0.6), V(0, 0.03, 0.75), 0.024);
      for (const h of j.hc) g.rod(add(h, 0, -0.06, 0), V(h.x, 0.62, 0.62), 0.016); g.rod(V(-0.2, 0.62, 0.62), V(0.2, 0.62, 0.62), 0.018);
    }
  },
  gluteo_cross: {
    mus: ['gluteos', 'posterior'], cam: [2.7, 1.2, -0.5], tgt: [0, 0.9, 0.2],
    body: s => ({ P: V(0, 0.975, 0), rot: [lerp(0.2, 0.42, s), 0, 0], spine: 0, head: -0.3 }),
    lim: (s, sh, hp) => { const q = lerp(-0.3, 0.68, s); return { arms: mir(k => ({ t: V(k * 0.15, 1.12, 0.63), pole: V(k * 0.6, -1, 0), palm: [-k, 0, 0], thumb: [0, 1, 0] })), grip: Y1(), item: 'none',
      legs: [{ t: along(hp[0], V(0.04, -Math.cos(q), -Math.sin(q)), 0.83), pole: V(0.1, 0, 1), foot: V(0, -0.35 * s, 1) }, { t: V(-0.1, 0.085, 0.02), pole: V(-0.1, 0, 1), foot: V(-0.1, 0, 1) }] }; },
    gear: (g, j, s) => {
      const q = V(0.06, 0.14, 0.72), d = j.Kn[0].clone().sub(j.An[0]).normalize(), a = along(j.An[0], d, 0.06); polia(g, q); g.rod(q, V(0, 0.14, 0.82), 0.018); torre(g, V(0, 0, 0.82), 1.75, 0.25 * s);
      for (const k of SIDES) { g.rod(V(k * 0.15, 0.9, 0.72), V(k * 0.15, 1.35, 0.72), 0.0145, 3); for (const y of [0.9, 1.35]) g.rod(V(k * 0.15, y, 0.72), V(k * 0.15, y, 0.82), 0.0145, 3); }
      g.cyl(a, d, 0.03, 0.05); cabo(g, a, q);
    }
  },
  /* ---------- ombros ---------- */
  elevacao_frontal: { ...emPe, cam: [2.3, 1.2, 2.0], mus: ['ombros'], lim: (s, sh) => ({ arms: sh.map((S, i) => { const k = SIDES[i], f = lerp(0.2, 1.52, s); return { t: add(S, -k * 0.03, -0.54 * Math.cos(f), 0.54 * Math.sin(f)), pole: V(k * 0.7, -0.35, -0.7), palm: [0, -Math.sin(f), -Math.cos(f)] }; }), legs: STAND(), grip: X1() }) },
  elevacao_lateral: { ...emPe, mus: ['ombros'], cam: [0.7, 1.25, 3.3], lim: (s, sh) => ({ arms: sh.map((S, i) => { const f = lerp(0.18, 1.5, s); return { t: add(S, SIDES[i] * 0.53 * Math.sin(f), -0.53 * Math.cos(f), 0.03), pole: V(0, 0.3, -1) }; }), legs: STAND(), grip: Z1() }) },
  desenvolvimento_halteres: {
    mus: ['ombros', 'triceps'], cam: [1.5, 1.2, 2.8], tgt: [0, 0.9, 0], body: () => ({ P: V(0, 0.565, 0), rot: [-0.08, 0, 0], spine: 0, head: 0 }),
    lim: (s, sh) => ({ arms: sh.map((S, i) => { const k = SIDES[i]; return { t: add(S, k * lerp(0.19, 0, s), lerp(0.02, 0.545, s), 0.03), pole: V(k, -1, 0) }; }), legs: sentado(0, 0.22), grip: X1(), palm: [0, 0, 1] }),
    gear: g => poltrona(g, V(0, 0.565, 0), R / 2 - 0.08, { len: 0.62 })
  },
  ombro_maquina: {
    mus: ['ombros', 'triceps'], cam: [1.9, 1.3, 2.5], tgt: [0, 0.9, 0], body: () => ({ P: V(0, 0.565, 0), rot: [-0.08, 0, 0], spine: 0, head: 0 }),
    lim: (s, sh) => ({ arms: sh.map((S, i) => { const k = SIDES[i]; return { t: V(k * 0.36, S.y + lerp(0.03, 0.5, s), S.z + 0.07), pole: V(k, -1, 0) }; }), legs: sentado(0, 0.22), grip: X1(), palm: [0, 0, 1], item: 'handle' }),
    gear: (g, j, s) => { poltrona(g, V(0, 0.565, 0), R / 2 - 0.08, { len: 0.62 }); torre(g, V(0, 0, -0.56), 1.75, 0.3 * s); mir((k, i) => { const h = j.hc[i], e = V(k * 0.47, h.y, h.z), q = V(k * 0.47, h.y * 0.5 + 0.48, -0.5); g.rod(h, e, 0.0145, 3); g.rod(e, q); g.rod(q, V(k * 0.15, q.y, -0.56)); g.cyl(q, X1(), 0.03, 0.045, 3); }); }
  },
  encolhimento: {
    ...emPe, mus: ['trapezio'], cam: [-1.2, 1.35, -3.0],
    lim: (s, sh) => ({ shrug: 0.062 * s, arms: sh.map((S, i) => ({ t: add(S, SIDES[i] * 0.07, -0.54 + 0.062 * s, 0.02), pole: V(SIDES[i] * 0.3, 0, -1) })), legs: STAND(), grip: Z1() })
  },
  /* ---------- panturrilha ---------- */
  panturrilha: {
    mus: ['panturrilha'], cam: [2.4, 1.0, 1.4], tgt: [0, 0.6, 0.2], body: () => ({ P: V(0, 0.64, 0), rot: [0.06, 0, 0], spine: 0, head: 0 }),
    lim: s => { const p = naPonta(V(0, 0.1, 0.52), lerp(-0.3, 0.6, s)), ky = p.t.y + 0.43; return { arms: mir(k => ({ t: V(k * 0.17, ky + 0.17, 0.33), pole: V(k * 0.8, -0.6, -0.6) })), legs: mir(k => ({ t: add(p.t, k * 0.14, 0, 0), foot: p.foot, pole: V(0, 1, 0.8) })), grip: X1(), palm: [0, -1, 0], item: 'none' }; },
    gear: (g, j) => {
      const c = add(mid(j.Kn[0], j.Kn[1]), 0, 0.105, -0.05), hb = mid(j.hc[0], j.hc[1]), e = V(0, c.y - 0.02, 0.8); g.box(c, X1(), Y1(), 0.25, 0.035, 0.075); g.rod(add(hb, -0.27, 0, 0), add(hb, 0.27, 0, 0), 0.0145, 3); g.rod(hb, add(c, 0, 0.05, 0), 0.016);
      g.rod(add(c, 0, 0.02, 0), e, 0.024); g.rod(add(e, -0.2, 0, 0), add(e, 0.2, 0, 0), 0.014, 3); for (const k of SIDES) g.cyl(add(e, k * 0.12, 0, 0), X1(), 0.018, 0.13); g.rod(e, V(0, 0.4, 0.98)); g.rod(V(0, 0.4, 0.98), V(0, 0.03, 0.98), 0.024);
      g.box(V(0, 0.48, 0), X1(), Y1(), 0.17, 0.035, 0.17); g.rod(V(0, 0.44, 0), V(0, 0.03, 0), 0.026); g.rod(V(0, 0.03, -0.1), V(0, 0.03, 0.98), 0.026); g.box(V(0, 0.07, 0.54), X1(), Y1(), 0.25, 0.026, 0.055, 2); travessa(g, -0.1); travessa(g, 0.98); g.cap(V(0, 0.1, 0), V(0, 0.1, 0.9), 0.14);
    }
  },
  panturrilha_leg_press: legPress(true),
  panturrilha_em_pe: {
    mus: ['panturrilha'], cam: [-1.9, 1.1, -2.2], tgt: [0, 1, 0.2], body: s => ({ P: V(0, 0.9 + naPonta(V(0, 0.12, 0.1), lerp(-0.3, 0.65, s)).t.y, 0.02), rot: [0, 0, 0], spine: 0, head: 0 }),
    lim: (s, sh) => { const p = naPonta(V(0, 0.12, 0.1), lerp(-0.3, 0.65, s)); return { arms: sh.map((S, i) => ({ t: add(S, SIDES[i] * 0.05, 0.06, 0.26), pole: V(SIDES[i] * 0.8, -1, 0) })), legs: mir(k => ({ t: add(p.t, k * 0.1, 0, 0), foot: p.foot, pole: V(0, 0, 1) })), grip: X1(), palm: [0, 0, 1], item: 'handle' }; },
    gear: (g, j, s) => {
      mir((k, i) => { const c = add(j.S[i], -k * 0.02, 0.095, 0), y = c.y + 0.045, h = j.hc[i], e = V(h.x, y, h.z); g.box(c, X1(), Y1(), 0.06, 0.035, 0.12); g.rod(V(c.x, y, c.z), V(k * 0.17, y, 0.6)); g.rod(h, e, 0.0145, 3); g.rod(e, V(k * 0.17, y, h.z), 0.0145, 3); });
      torre(g, V(0, 0, 0.6), 1.95, 0.12 * s); g.box(V(0, 0.085, 0.12), X1(), Y1(), 0.25, 0.03, 0.06, 2); g.box(V(0, 0.03, 0.2), X1(), Y1(), 0.27, 0.025, 0.4, 4);
    }
  },
  /* ---------- peito ---------- */
  crossover: {
    mus: ['peito'], cam: [0.9, 1.4, 3.2], tgt: [0, 1, 0], body: () => ({ P: V(0, 0.95, -0.05), rot: [0.2, 0, 0], spine: 0.05, head: -0.15 }),
    lim: (s, sh) => ({ arms: sh.map((S, i) => { const k = SIDES[i], f = lerp(0.1, 1.8, s), y = lerp(0.12, -0.24, s), h = Math.sqrt(0.27 - y * y); return { t: add(S, k * h * Math.cos(f), y, h * Math.sin(f)), pole: V(k * 0.5, 0.5, -1), grip: Y1(), palm: [-k * Math.sin(f), 0, Math.cos(f)], thumb: [0, 1, 0] }; }), item: 'handle',
      legs: [{ t: V(0.11, 0.085, 0.2), pole: V(0.1, 0, 1), foot: V(0.1, 0, 1) }, { ...naPonta(V(-0.12, 0, -0.18), 0.4), pole: V(-0.1, 0, 1) }] }),
    gear: (g, j, s) => { mir((k, i) => { const t = V(k * 0.93, 1.85, -0.25), x = k * 0.98; cabo(g, j.hc[i], t); polia(g, t, Z1()); g.rod(V(x, 0.03, -0.32), V(x, 2.0, -0.32), 0.026); g.box(V(x, 0.38 + 0.2 * s, -0.4), X1(), Y1(), 0.07, 0.15, 0.05, 2); g.rod(V(x, 0.026, -0.5), V(x, 0.026, 0.05), 0.026); }); g.rod(V(-0.98, 2.0, -0.32), V(0.98, 2.0, -0.32), 0.026); }
  },
  crucifixo: crucifixo(0), crucifixo_inclinado: crucifixo(0.7),
  crucifixo_invertido: {
    mus: ['deltoide posterior', 'escapula', 'trapezio'], cam: [-1.7, 1.7, -2.1], tgt: [0, 0.9, 0], body: () => curv(1.2),
    lim: (s, sh) => ({ arms: sh.map((S, i) => { const k = SIDES[i], f = lerp(0.05, 1.4, s); return { t: add(S, k * 0.52 * Math.sin(f), -0.52 * Math.cos(f), 0.03), pole: V(k * 0.2, 1, -0.5), palm: [-k * Math.cos(f), -Math.sin(f), 0], thumb: [0, 0, 1] }; }), legs: pesCurv(), grip: Z1() })
  },
  supino_reto: supinoEx(0, true), supino_reto_halter: supinoEx(0, false), supino_inclinado: supinoEx(0.6, true),
  supino_inclinado_halter: supinoEx(0.6, false, { cam: [1.3, 1.1, 2.7] }), supino_declinado: supinoEx(-0.3, true, { cam: [2.2, 1.4, 1.5] }),
  mergulho_paralela: {
    mus: ['peito', 'triceps'], cam: [2.0, 1.2, 2.2], tgt: [0, 1.1, 0],
    body: s => ({ P: V(0, lerp(1.25, 0.99, s), lerp(0, -0.12, s)), rot: [lerp(0.06, 0.42, s), 0, 0], spine: 0, head: lerp(0, -0.2, s) }),
    lim: (s, sh, hp) => ({ arms: mir(k => ({ t: V(k * 0.27, 1.22, 0.03), pole: V(k * 0.35, 0.2, -1), palm: [-k, 0, 0], thumb: [0, 0, 1] })), grip: Z1(), item: 'none', legs: hp.map(h => ({ t: add(h, 0, -0.56, -0.38), pole: V(0, 0, 1), foot: V(0, -0.75, -0.6) })) }),
    gear: g => { for (const k of SIDES) { g.rod(V(k * 0.285, 1.15, -0.4), V(k * 0.285, 1.15, 0.3), 0.02, 3); for (const z of [-0.4, 0.3]) g.rod(V(k * 0.285, 1.15, z), V(k * 0.36, 0.03, z * 1.15)); g.rod(V(k * 0.36, 0.03, -0.5), V(k * 0.36, 0.03, 0.4), 0.024); } travessa(g, -0.46, 0.36); g.cap(V(-0.3, 0.3, 0), V(0.3, 0.3, 0), 0.2); }
  },
  /* ---------- pernas ---------- */
  abdutora_cross: {
    mus: ['gluteos'], cam: [1.3, 1.2, -3.0], tgt: [0, 0.95, 0], body: s => ({ P: V(0, 0.985, 0), rot: [0, 0, lerp(0, 0.09, s)], spine: 0, head: 0 }),
    lim: (s, sh, hp, j) => { const q = lerp(-0.06, 0.62, s); return { arms: [naCintura(j, 1), { t: V(-0.585, 1.22, 0.02), pole: V(0, -1, -0.5), grip: Y1(), palm: [0, 0, -1], thumb: [0, 1, 0] }], item: 'none',
      legs: [{ t: along(hp[0], V(Math.sin(q), -Math.cos(q), 0.06), 0.845), pole: V(0.1, 0, 1), foot: V(0.15, -0.15 * s, 1) }, { t: V(-0.1, 0.085, 0), pole: V(-0.1, 0, 1), foot: V(-0.15, 0, 1) }] }; },
    gear: (g, j, s) => {
      const q = V(-0.62, 0.13, 0.1), d = j.Kn[0].clone().sub(j.An[0]).normalize(), a = along(j.An[0], d, 0.06); g.cyl(a, d, 0.03, 0.05); cabo(g, a, q); polia(g, q, Z1()); g.rod(q, V(-0.76, 0.13, 0), 0.018); torre(g, V(-0.78, 0, 0), 1.8, 0.2 * s, Z1());
      g.rod(V(-0.655, 0.95, 0.005), V(-0.655, 1.5, 0.005), 0.0145, 3); for (const y of [0.95, 1.5]) g.rod(V(-0.655, y, 0.005), V(-0.78, y, 0.14), 0.0145, 3);
    }
  },
  agachamento: {
    mus: ['quadriceps', 'gluteos'], cam: [2.5, 1.1, 1.9], tgt: [0, 0.9, 0],
    body: s => ({ P: V(0, lerp(0.99, 0.55, s), lerp(0, -0.24, s)), rot: [lerp(0.04, 0.68, s), 0, 0], spine: lerp(0, 0.05, s), head: lerp(0, -0.5, s) }),
    lim: (s, sh, hp, j) => { const b = j.pt(j.C, [0, 0.425, -0.135]); return { arms: mir(k => ({ t: V(k * 0.33, b.y - 0.065, b.z + 0.02), pole: V(k * 0.35, -1, -0.5) })), legs: mir(k => ({ t: V(k * 0.17, 0.085, 0.02), pole: V(k * 0.4, 0, 1), foot: V(k * 0.35, 0, 1) })), grip: X1(), palm: [0, 0, 1], item: 'none' }; },
    gear: barraMaos({ half: 0.74, r: 0.18 })
  },
  agachamento_maquina: {
    mus: ['quadriceps', 'gluteos'], cam: [2.7, 1.2, 1.2], tgt: [0, 0.9, 0],
    body: s => ({ P: along(V(0, 0.24, 0.5), V(0, Math.cos(0.5), -Math.sin(0.5)), lerp(0.9, 0.47, s)), rot: [-0.5, 0, 0], spine: 0, head: 0.2 }),
    lim: (s, sh) => ({ arms: sh.map((S, i) => ({ t: add(S, SIDES[i] * 0.07, 0.07, 0.2), pole: V(SIDES[i] * 0.7, -1, 0) })), legs: mir(k => ({ t: V(k * 0.16, 0.24, 0.55), pole: V(k * 0.3, 0.3, 1), foot: V(k * 0.2, Math.sin(0.5), Math.cos(0.5)) })), grip: X1(), palm: [0, 0, 1], item: 'handle' }),
    gear: (g, j) => {
      const d = V(0, Math.cos(0.5), -Math.sin(0.5)), n = V(0, Math.sin(0.5), Math.cos(0.5)), P = j.pt(j.P, [0, 0, 0]), c = along(along(P, d, 0.3), n, -0.16), f = along(along(V(0, 0.24, 0.55), d, -0.105), n, 0.05);
      g.box(c, X1(), n, 0.16, 0.035, 0.42);
      mir((k, i) => {
        const b = along(V(k * 0.24, 0.1, 0.1), n, -0.02), S = j.S[i], w = x => along(c, d, -0.15).setX(k * x);
        g.rod(b, along(b, d, 1.75), 0.024); g.rod(along(b, d, 1.7), V(k * 0.24, 0.03, -0.75)); g.rod(V(k * 0.24, 0.03, 0.7), V(k * 0.24, 0.03, -0.75), 0.024); g.rod(c.clone().setX(k * 0.12), along(c, n, -0.03).setX(k * 0.24), 0.02);
        g.box(along(S, d, 0.1), X1(), d, 0.055, 0.03, 0.09); g.rod(along(along(S, d, 0.1), n, -0.07), along(c, d, 0.3).setX(S.x * 0.7), 0.018); g.rod(j.hc[i], along(S, d, 0.12), 0.0145, 3);
        g.rod(w(0.2), w(0.38), 0.016, 3); g.cyl(w(0.34), X1(), 0.02, 0.15);
      });
      g.box(f, X1(), d, 0.28, 0.018, 0.19, 5); g.rod(f, V(0, 0.03, 0.65), 0.026); travessa(g, 0.7, 0.24); travessa(g, -0.75, 0.24); g.cap(V(0, 0.1, -0.6), V(0, 0.1, 0.6), 0.2);
    }
  },
  sumo: {
    mus: ['adutores', 'quadriceps', 'gluteos'], cam: [0.9, 1.1, 3.0], tgt: [0, 0.8, 0], body: s => ({ P: V(0, lerp(0.94, 0.56, s), lerp(0, -0.1, s)), rot: [lerp(0.05, 0.28, s), 0, 0], spine: 0.03, head: lerp(0, -0.2, s) }),
    lim: (s, sh) => ({ arms: sh.map((S, i) => ({ t: V(SIDES[i] * 0.045, S.y - 0.51, S.z + 0.12), pole: V(SIDES[i], 0, -0.5) })), grip: X1(), palm: [0, 0, -1], item: 'none', legs: mir(k => ({ t: V(k * 0.37, 0.085, 0), pole: V(k, 0, 0.75), foot: V(k * 0.75, 0, 1) })) }),
    gear: (g, j) => halter(g, add(mid(j.hc[0], j.hc[1]), 0, -0.07, 0), Y1())
  },
  bulgaro: {
    mus: ['quadriceps', 'gluteos'], cam: [2.6, 1.1, 1.1], tgt: [0, 0.8, 0], body: s => ({ P: V(0, lerp(0.95, 0.6, s), lerp(0, -0.1, s)), rot: [lerp(0.08, 0.22, s), 0, 0], spine: 0, head: -0.1 }),
    lim: (s, sh) => ({ arms: sh.map((S, i) => pend(S, SIDES[i], 0.09)), legs: [{ t: V(0.1, 0.085, 0.2), pole: V(0.05, 0, 1), foot: V(0.05, 0, 1) }, { t: V(-0.1, 0.505, -0.66), pole: V(0, -1, 0.7), foot: V(0, -0.25, -1) }] }),
    gear: g => bancoX(g, -0.76, 0.36, 0.14)
  },
  passada: {
    mus: ['quadriceps', 'gluteos'], cam: [2.5, 1.15, 1.6], tgt: [0, 0.8, 0.3], body: s => ({ P: V(0, lerp(0.99, 0.56, s), lerp(0, 0.44, s)), rot: [0.04, 0, 0], spine: 0, head: 0 }),
    lim: (s, sh) => ({ arms: sh.map((S, i) => pend(S, SIDES[i])), legs: [{ t: V(0.1, 0.085 + 0.13 * Math.sin(R * s), lerp(0, 0.88, s)), pole: V(0.05, 0, 1), foot: V(0.06, 0.25 * Math.sin(R * s), 1) }, { ...naPonta(V(-0.1, 0, 0.115), s), pole: V(0, 0, 1) }] })
  },
  cadeira_extensora: cadeira(0.02, 1.42, false), cadeira_flexora: cadeira(1.38, -0.12, true),
  cadeira_abdutora: abdAdu(false), cadeira_adutora: abdAdu(true), leg_press: legPress(false),
  mesa_flexora: {
    mus: ['posterior'], cam: [2.5, 1.2, 0.2], tgt: [0, 0.7, -0.1], body: () => ({ P: V(0, 0.72, 0), rot: [R / 2, 0, 0], spine: 0, head: -0.35 }),
    lim: (s, sh, hp) => { const c = lerp(0.08, 1.95, s), u = V(0, Math.sin(c), -Math.cos(c)), f = V(0, -Math.cos(c), -Math.sin(c)); return { arms: sh.map((S, i) => ({ t: add(S, SIDES[i] * 0.02, -0.24, 0.1), pole: V(SIDES[i], 0.1, -0.3) })), grip: X1(), palm: [0, 0, -1], item: 'handle', legs: hp.map(h => ({ t: along(add(h, 0, 0, -0.438), u, 0.429), pole: V(0, -1, -0.4), foot: along(f.clone().multiplyScalar(0.8), u, 0.5) })) }; },
    gear: (g, j, s) => {
      const c = lerp(0.08, 1.95, s), u = V(0, Math.sin(c), -Math.cos(c)), f = V(0, -Math.cos(c), -Math.sin(c)), K0 = V(-0.24, j.Kn[0].y, j.Kn[0].z), A = along(along(mid(j.An[0], j.An[1]), u, -0.06), f, -0.09), B = add(A, -0.24, 0, 0);
      g.box(V(0, 0.55, 0.13), X1(), Y1(), 0.17, 0.035, 0.5); g.rod(add(A, -0.2, 0, 0), add(A, 0.2, 0, 0), 0.045, 5); g.rod(B, add(A, -0.2, 0, 0), 0.02); g.rod(B, K0, 0.02); g.cyl(K0, X1(), 0.03, 0.05, 3); g.rod(K0, V(-0.24, 0.49, -0.2)); g.rod(V(-0.24, 0.49, -0.2), V(0, 0.49, -0.2));
      g.rod(V(0, 0.49, -0.3), V(0, 0.49, 0.55), 0.024); for (const z of [-0.22, 0.48]) { g.rod(V(0, 0.49, z), V(0, 0.03, z), 0.024); travessa(g, z); } for (const h of j.hc) g.rod(h, V(h.x * 0.5, 0.5, 0.5), 0.0145, 3); g.cap(V(0, 0.3, -0.3), V(0, 0.3, 0.5), 0.14); torre(g, V(-0.5, 0, 0.1), 1.25, 0.25 * s, Z1());
    }
  },
  stiff: {
    mus: ['posterior', 'gluteos', 'lombar'], cam: [2.2, 1.2, -1.7], tgt: [0, 0.8, 0], body: s => ({ P: V(0, lerp(0.985, 0.92, s), lerp(0, -0.2, s)), rot: [lerp(0.02, 1.2, s), 0, 0], spine: 0.04, head: lerp(0, -0.4, s) }),
    lim: (s, sh) => ({ arms: sh.map((S, i) => ({ t: add(S, SIDES[i] * 0.04, -0.53, lerp(0.14, -0.02, s)), pole: V(SIDES[i] * 0.4, 0, -1) })), legs: mir(k => ({ t: V(k * 0.12, 0.085, 0), pole: V(k * 0.2, 0, 1), foot: V(k * 0.15, 0, 1) })), grip: X1(), palm: [0, 0, -1], item: 'none' }), gear: barraMaos({ half: 0.68, r: 0.17 })
  },
  /* ---------- tríceps ---------- */
  triceps_banco: {
    mus: ['triceps'], cam: [2.3, 1.1, -1.2], tgt: [0, 0.6, 0.1], body: s => ({ P: V(0, lerp(0.53, 0.31, s), 0.06), rot: [lerp(0.02, 0.06, s), 0, 0], spine: 0, head: 0 }),
    lim: () => ({ arms: mir(k => ({ t: V(k * 0.21, 0.478, -0.1), pole: V(k * 0.12, 0.1, -1), hand: [k * 0.1, -0.25, 1], palm: [0, -1, -0.2] })), grip: null, legs: mir(k => ({ t: V(k * 0.1, 0.07, 0.84), pole: V(0, 1, 0.1), foot: V(0, 0.75, 0.7) })) }),
    gear: g => bancoX(g, -0.2, 0.42, 0.14)
  },
  triceps_corda: {
    mus: ['triceps'], cam: [2.6, 1.2, 0.9], tgt: [0, 1, 0.2], body: () => ({ P: V(0, 0.975, -0.04), rot: [0.14, 0, 0], spine: 0, head: 0 }),
    lim: (s, sh) => ({ arms: sh.map((S, i) => { const k = SIDES[i], th = lerp(1.95, 0.28, s), n = V(0, Math.sin(th), Math.cos(th)); return { t: add(S, k * lerp(-0.08, 0, s), -0.283 - 0.27 * Math.cos(th), 0.03 + 0.27 * Math.sin(th)), pole: V(k * 0.15, -0.5, -1), grip: n, palm: [-k, 0, 0], thumb: n.toArray() }; }), legs: STAND(), item: 'none' }),
    gear: (g, j, s) => corda(g, j, poliaAlta(g, 0.42, 0.75, 0.3 * s), V(0, -1, 0))
  },
  triceps_corda_costas: {
    mus: ['triceps'], cam: [2.6, 1.2, 0.8], tgt: [0, 1, 0], body: () => ({ P: V(0, 0.93, 0), rot: [0.55, 0, 0], spine: 0.05, head: -0.25 }),
    lim: (s, sh) => { const t = lerp(-1.15, 1.2, s); return { arms: sh.map((S, i) => { const k = SIDES[i]; return { t: V(k * lerp(0.1, 0.12, s), S.y + 0.15 + 0.27 * Math.cos(t), S.z + 0.245 + 0.27 * Math.sin(t)), pole: V(k * 0.35, 0.1 + 0.5 * s, 1), grip: V(0, -Math.sin(t), Math.cos(t)), palm: [-k, 0, 0], thumb: [0, Math.sin(t), -Math.cos(t)] }; }), item: 'none',
      legs: [{ t: V(0.11, 0.085, 0.3), pole: V(0.1, 0, 1), foot: V(0.1, 0, 1) }, { ...naPonta(V(-0.11, 0, -0.22), 0.45), pole: V(-0.1, 0, 1) }] }; },
    gear: (g, j, s) => corda(g, j, poliaAlta(g, -0.55, -0.85, 0.3 * s))
  },
  triceps_unilateral: {
    mus: ['triceps'], cam: [2.5, 1.2, 1.4], tgt: [0, 1, 0.2], body: () => ({ P: V(0, 0.975, -0.04), rot: [0.12, 0, 0], spine: 0, head: 0 }),
    lim: (s, sh, hp, j) => { const th = lerp(1.95, 0.28, s); return { arms: [{ t: add(sh[0], -0.06, -0.283 - 0.27 * Math.cos(th), 0.03 + 0.27 * Math.sin(th)), pole: V(0.1, -0.5, -1), grip: X1(), palm: 'back', item: 'handle' }, naCintura(j, -1)], legs: STAND() }; },
    gear: (g, j, s) => { const t = poliaAlta(g, 0.42, 0.75, 0.3 * s), h = j.hc[0], n = along(h, t.clone().sub(h).normalize(), 0.11); for (const k of SIDES) g.rod(add(h, k * 0.062, 0, 0), n, 0.007, 3); cabo(g, n, t); }
  },
  triceps_testa: {
    mus: ['triceps'], cam: [2.2, 1.4, 1.6], tgt: [0, 0.8, -0.2], body: deitado,
    lim: (s, sh) => { const t = lerp(1.75, 0.12, s); return { arms: sh.map((S, i) => ({ t: V(SIDES[i] * 0.165, S.y + 0.28 + 0.27 * Math.cos(t), S.z - 0.05 - 0.27 * Math.sin(t)), pole: V(SIDES[i] * 0.25, 1, 1), palm: [0, Math.sin(t), Math.cos(t)] })), legs: supino(0.12), grip: X1(), item: 'none' }; },
    gear: (g, j) => { banco(g, -0.74, 0.28); barraMaos({ half: 0.55, r: 0.13 })(g, j); }
  }
};
for (const k in EX) EX[k].nome = k;
