/* Exercícios com o peso do corpo e os mais pedidos que faltavam. Mesmas regras do exercicios.js. */
const CANELA = 0.86;
// corpo reto apoiado na ponta dos pés: e = inclinação do corpo, (ay, az) = tornozelo
const reto = (e, ay = 0.15, az = -0.95) => ({ P: V(0, ay + CANELA * Math.sin(e), az + CANELA * Math.cos(e)), rot: [R / 2 - e, 0, 0], spine: 0 });
const pesReto = (ay = 0.15, az = -0.95) => mir(k => ({ t: V(k * 0.09, ay, az), pole: V(0, -1, 0), foot: V(0, -0.75, 0.66) }));
const maoChao = (k, x, y, z, abre = 0.1) => ({ t: V(k * x, y, z), hand: [k * abre, -0.25, 1], palm: [0, -1, -0.2] });
// barra fixa na estrutura, para pendurar
function estrutura(g, y, z = 0, w = 0.62) {
  g.rod(V(-w, y, z), V(w, y, z), 0.016, 3);
  for (const k of SIDES) { g.rod(V(k * w, 0.03, z), V(k * w, y + 0.05, z), 0.026); g.rod(V(k * w, 0.026, z - 0.35), V(k * w, 0.026, z + 0.35), 0.026); }
  g.cap(V(-w, 0.3, z), V(w, 0.3, z), 0.14);
}
function flexao({ e0 = 0.315, e1 = 0.05, x = 0.27, y = 0.045, z = 0.35, pole = [0.9, 0.5, -0.7], abre, ...extra } = {}) {
  return {
    mus: ['peito', 'triceps'], cam: [2.5, 1.0, 1.5], tgt: [0, 0.35, -0.2],
    body: s => ({ ...reto(lerp(e0, e1, s)), head: -0.25 }),
    lim: () => ({ arms: mir(k => ({ ...maoChao(k, x, y, z, abre), pole: V(k * pole[0], pole[1], pole[2]) })), grip: null, legs: pesReto() }), ...extra
  };
}
function barraFixa(supinada) {
  const B = 2.16, x = supinada ? 0.16 : 0.34;
  return {
    mus: supinada ? ['biceps', 'dorsal'] : ['dorsal', 'escapula', 'biceps'], cam: supinada ? [1.9, 1.5, 2.5] : [-1.6, 1.5, -2.6], tgt: [0, 1.3, 0],
    body: s => ({ P: V(0, lerp(1.16, 1.55, s), lerp(0, -0.1, s)), rot: [lerp(0.02, -0.16, s), 0, 0], spine: 0, head: lerp(0.1, -0.1, s) }),
    lim: (s, sh, hp) => ({ arms: mir(k => ({ t: V(k * x, B - 0.012, 0.0), pole: supinada ? V(k * 0.2, -1, 0.5) : V(k * 0.8, -1, 0) })), grip: X1(), palm: supinada ? [0, 0, -1] : [0, 0, 1], item: 'none',
      legs: hp.map((h, i) => ({ t: add(h, -SIDES[i] * 0.02, -0.7, -0.4), pole: V(0, 0, 1), foot: V(0, -0.8, -0.55) })) }),
    gear: g => estrutura(g, B)
  };
}
const ajoelhaPe = V(0, -0.2, -1);

Object.assign(EX, {
  /* ---------- peito e tríceps ---------- */
  flexao: flexao(),
  flexao_diamante: flexao({ x: 0.06, z: 0.3, pole: [1, 0.4, -0.9], abre: -0.45, mus: ['triceps', 'peito'] }),
  flexao_inclinada: flexao({ e0: 0.66, e1: 0.42, y: 0.478, z: 0.17, cam: [2.5, 1.1, 1.3], tgt: [0, 0.5, -0.2], gear: g => bancoX(g, 0.2, 0.46, 0.14) }),
  flexao_joelhos: {
    mus: ['peito', 'triceps'], cam: [2.5, 1.0, 1.5], tgt: [0, 0.35, 0],
    body: s => { const e = lerp(0.48, 0.19, s); return { P: V(0, 0.07 + 0.43 * Math.sin(e), -0.5 + 0.43 * Math.cos(e)), rot: [R / 2 - e, 0, 0], spine: 0, head: -0.2 }; },
    lim: () => ({ arms: mir(k => ({ ...maoChao(k, 0.27, 0.045, 0.34), pole: V(k * 0.9, 0.5, -0.7) })), grip: null, legs: mir(k => ({ t: V(k * 0.09, 0.26, -0.88), pole: V(0, -1, 0), foot: V(0, 0.55, -0.8) })) })
  },
  flexao_pike: {
    mus: ['ombros', 'triceps'], cam: [2.5, 0.95, 1.1], tgt: [0, 0.5, 0],
    body: s => ({ P: V(0, lerp(0.85, 0.74, s), lerp(-0.05, 0.02, s)), rot: [lerp(2.35, 2.42, s), 0, 0], spine: 0, head: 0.1 }),
    lim: () => ({ arms: mir(k => ({ ...maoChao(k, 0.25, 0.045, 0.52), pole: V(k * 0.9, 0.2, -0.8) })), grip: null, legs: mir(k => ({ t: V(k * 0.1, 0.14, -0.5), pole: V(0, 0, 1), foot: V(0, -0.65, 0.75) })) })
  },
  triceps_frances: {
    mus: ['triceps'], cam: [2.2, 1.35, -1.9], tgt: [0, 1.2, 0], body: standBody,
    lim: (s, sh) => { const t = lerp(2.45, 0.12, s); return { arms: sh.map((S, i) => ({ t: V(SIDES[i] * 0.03, S.y + 0.265 + 0.27 * Math.cos(t), S.z + 0.05 - 0.27 * Math.sin(t)), pole: V(SIDES[i] * 0.45, 1, 0.9), hand: [0, Math.cos(t), -Math.sin(t)], palm: [0, Math.sin(t), Math.cos(t)] })), legs: STAND(), grip: null, item: 'none' }; },
    gear: (g, j, s) => { const t = lerp(2.45, 0.12, s), d = V(0, Math.cos(t), -Math.sin(t)); halter(g, along(mid(j.hc[0], j.hc[1]), d, -0.02), d); }
  },
  triceps_coice: {
    mus: ['triceps'], cam: [2.6, 1.2, 0.5], tgt: [0, 0.85, -0.1], body: () => curv(1.1),
    lim: (s, sh) => { const t = lerp(0.1, 1.5, s); return { arms: sh.map((S, i) => ({ t: add(S, SIDES[i] * 0.05, -0.05 - 0.27 * Math.cos(t), -0.275 - 0.27 * Math.sin(t)), pole: V(SIDES[i] * 0.1, 1, -0.9), grip: V(0, -Math.sin(t), Math.cos(t)), palm: [-SIDES[i], 0, 0], thumb: [0, -Math.sin(t), Math.cos(t)] })), legs: pesCurv() }; }
  },
  /* ---------- costas ---------- */
  barra_fixa: barraFixa(false), barra_fixa_supinada: barraFixa(true),
  remada_invertida: {
    mus: ['costas', 'biceps'], cam: [2.4, 1.0, 1.4], tgt: [0, 0.6, 0.2],
    body: s => { const e = lerp(0.25, 0.5, s); return { P: V(0, 0.1 + CANELA * Math.sin(e), 0.95 - CANELA * Math.cos(e)), rot: [e - R / 2, 0, 0], spine: 0, head: 0.1 }; },
    lim: () => ({ arms: mir(k => ({ t: V(k * 0.3, 0.97, -0.28), pole: V(k * 0.7, -1, 0.3) })), grip: X1(), palm: [0, 0, 1], item: 'none', legs: mir(k => ({ t: V(k * 0.1, 0.1, 0.95), pole: V(0, 1, 0), foot: V(0, 1, 0.45) })) }),
    gear: g => estrutura(g, 0.982, -0.28)
  },
  super_homem: {
    mus: ['lombar', 'gluteos'], cam: [2.5, 1.0, 1.0], tgt: [0, 0.2, 0],
    body: s => ({ P: V(0, 0.115, -0.1), rot: [R / 2 - 0.1 * s, 0, 0], spine: -0.3 * s, head: -0.25 }),
    lim: (s, sh, hp) => ({ arms: sh.map((S, i) => ({ t: add(S, SIDES[i] * 0.04, lerp(-0.06, 0.1, s), 0.52), pole: V(SIDES[i], 0, 0), hand: [0, 0.1 * s, 1], palm: [-SIDES[i] * 0.4, -1, 0] })), grip: null,
      legs: hp.map((h, i) => ({ t: add(h, SIDES[i] * 0.03, lerp(-0.03, 0.22, s), -0.82), pole: V(0, -1, 0), foot: V(0, -0.1, -1) })) })
  },
  remada_alta: {
    ...emPe, mus: ['ombros', 'trapezio'], cam: [1.5, 1.25, 2.9],
    lim: (s, sh) => ({ arms: sh.map((S, i) => ({ t: V(SIDES[i] * 0.15, S.y + lerp(-0.52, -0.06, s), S.z + lerp(0.14, 0.17, s)), pole: V(SIDES[i], lerp(0, 0.9, s), -0.15) })), legs: STAND(), grip: X1(), palm: 'back', item: 'none' }), gear: barraMaos({ half: 0.55, r: 0.12 })
  },
  levantamento_terra: {
    mus: ['gluteos', 'posterior', 'lombar'], cam: [2.5, 1.1, 1.6], tgt: [0, 0.8, 0],
    body: s => ({ P: V(0, lerp(0.63, 0.99, s), lerp(-0.34, 0, s)), rot: [lerp(1.02, 0.0, s), 0, 0], spine: 0.03, head: lerp(-0.5, 0, s) }),
    lim: (s, sh) => ({ arms: sh.map((S, i) => ({ t: V(SIDES[i] * 0.24, S.y - 0.54, lerp(0.1, 0.12, s)), pole: V(SIDES[i] * 0.4, 0, -1) })), legs: mir(k => ({ t: V(k * 0.13, 0.085, 0), pole: V(k * 0.25, 0, 1), foot: V(k * 0.2, 0, 1) })), grip: X1(), palm: [0, 0, -1], item: 'none' }), gear: barraMaos({ half: 0.72, r: 0.2 })
  },
  /* ---------- pernas e glúteos ---------- */
  agachamento_sem_peso: {
    ...EX.agachamento, body: s => ({ P: V(0, lerp(0.99, 0.53, s), lerp(0, -0.27, s)), rot: [lerp(0.02, 0.66, s), 0, 0], spine: lerp(0, 0.05, s), head: lerp(0, -0.45, s) }),
    lim: (s, sh) => ({ arms: sh.map((S, i) => { const f = lerp(0.12, 1.5, s); return { t: add(S, -SIDES[i] * 0.06 * s, -0.53 * Math.cos(f), 0.53 * Math.sin(f)), pole: V(SIDES[i] * 0.6, -0.4, -0.7), hand: [0, -Math.cos(f), Math.sin(f)], palm: [-SIDES[i], 0, 0] }; }), legs: mir(k => ({ t: V(k * 0.17, 0.085, 0.02), pole: V(k * 0.4, 0, 1), foot: V(k * 0.35, 0, 1) })), grip: null }),
    gear: undefined
  },
  agachamento_goblet: {
    ...EX.agachamento, cam: [2.0, 1.15, 2.4], body: s => ({ P: V(0, lerp(0.99, 0.5, s), lerp(0, -0.2, s)), rot: [lerp(0.02, 0.42, s), 0, 0], spine: 0.03, head: lerp(0, -0.3, s) }),
    lim: (s, sh, hp, j) => ({ arms: mir(k => { const b = j.pt(j.C, [k * 0.05, 0.27, 0.27]); return { t: b, pole: V(k * 0.5, -1, 0), hand: [0, 1, 0.1], palm: [-k, 0, 0] }; }), legs: mir(k => ({ t: V(k * 0.19, 0.085, 0.02), pole: V(k * 0.5, 0, 1), foot: V(k * 0.45, 0, 1) })), grip: null, item: 'none' }),
    gear: (g, j) => halter(g, add(mid(j.hc[0], j.hc[1]), 0, -0.04, 0), Y1())
  },
  cadeira_parede: {
    mus: ['quadriceps', 'gluteos'], cam: [2.5, 1.1, 1.9], tgt: [0, 0.8, 0],
    body: s => ({ P: V(0, lerp(0.8, 0.53, s), 0), rot: [0, 0, 0], spine: 0, head: 0 }),
    lim: (s, sh, hp, j) => ({ arms: sh.map((S, i) => ({ t: add(S, SIDES[i] * 0.07, -0.53, 0.05), pole: V(SIDES[i] * 0.3, 0, -1), hand: [0, -1, 0.05], palm: [-SIDES[i], 0, 0] })), grip: null, legs: mir(k => ({ t: V(k * 0.13, 0.085, 0.46), pole: V(k * 0.1, 0.4, 1), foot: V(k * 0.1, 0, 1) })) }),
    gear: g => { g.box(V(0, 0.85, -0.2), X1(), Z1(), 0.55, 0.03, 0.85, 3); g.cap(V(-0.5, 0.1, -0.2), V(0.5, 0.1, -0.2), 0.14); }
  },
  subida_banco: {
    mus: ['quadriceps', 'gluteos'], cam: [2.6, 1.1, 1.4], tgt: [0, 0.95, 0.1],
    body: s => ({ P: V(0, lerp(0.94, 1.42, s), lerp(-0.12, 0.28, s)), rot: [lerp(0.24, 0.02, s), 0, 0], spine: 0, head: lerp(-0.15, 0, s) }),
    lim: (s, sh) => ({ arms: sh.map((S, i) => ({ t: add(S, SIDES[i] * 0.07, -0.53, 0.04), pole: V(SIDES[i] * 0.3, 0, -1), hand: [0, -1, 0.05], palm: [-SIDES[i], 0, 0] })), grip: null,
      legs: [{ t: V(0.1, 0.52, 0.28), pole: V(0.05, 0.2, 1), foot: V(0.05, 0, 1) }, { t: V(-0.1, lerp(0.1, 0.52, s) + 0.12 * Math.sin(R * s), lerp(-0.22, 0.26, s * s)), pole: V(0, 0, 1), foot: V(0, -0.35 * (1 - s), 1) }] }),
    gear: g => bancoX(g, 0.34, 0.4, 0.2)
  },
  panturrilha_livre: {
    mus: ['panturrilha'], cam: [-1.9, 1.0, -2.3], tgt: [0, 0.9, 0.1], body: s => ({ P: V(0, 0.905 + naPonta(V(0, 0, 0.1), lerp(0, 0.75, s)).t.y, 0.02), rot: [0.02, 0, 0], spine: 0, head: 0 }),
    lim: (s, sh, hp, j) => { const p = naPonta(V(0, 0, 0.1), lerp(0, 0.75, s)); return { arms: [naCintura(j, 1), naCintura(j, -1)], legs: mir(k => ({ t: add(p.t, k * 0.1, 0, 0), foot: p.foot, pole: V(0, 0, 1) })) }; }
  },
  ponte_gluteo: {
    ...EX.elevacao_pelvica_unilateral,
    lim: (s, sh) => ({ arms: mir((k, i) => ({ t: V(k * 0.3, 0.035, sh[i].z + 0.46), pole: V(k, 0.1, 0) })), grip: null, legs: mir(k => ({ t: V(k * 0.13, 0.085, 0.52), pole: V(k * 0.12, 1, 0.2), foot: V(k * 0.12, 0, 1) })) })
  },
  coice_gluteo: {
    mus: ['gluteos', 'posterior'], cam: [2.6, 1.0, 0.5], tgt: [0, 0.45, 0],
    body: () => ({ P: V(0, 0.5, -0.12), rot: [1.5, 0, 0], spine: 0, head: -0.35 }),
    lim: (s, sh, hp) => { const q = lerp(0, 1.6, s), c = V(0, -Math.cos(q), -Math.sin(q)), n = V(0, Math.sin(q), -Math.cos(q)); return {
      arms: sh.map((S, i) => ({ ...maoChao(SIDES[i], 0.2, 0.045, S.z + 0.02), pole: V(SIDES[i] * 0.4, 0, -1) })), grip: null,
      legs: [{ t: along(along(hp[0], c, 0.42), n, 0.42), pole: c.clone().sub(n), foot: along(c.clone().multiplyScalar(0.25), n, 1 - 0.6 * s).addScaledVector(V(0, 0, 1), 0.0001) }, { t: V(-0.1, 0.075, hp[1].z - 0.43), pole: V(0, -1, 1), foot: ajoelhaPe }] }; }
  },
  /* ---------- abdômen e cardio ---------- */
  prancha_lateral: {
    mus: ['obliquos', 'abdomen'], cam: [0.9, 1.0, 2.8], tgt: [0, 0.35, 0],
    body: s => { const e = lerp(0.12, 0.3, s); return { P: V(-0.82 + CANELA * Math.cos(e), 0.14 + CANELA * Math.sin(e), 0), rot: [0, 0, lerp(0.36, 0.27, s) - R / 2], spine: 0, head: 0 }; },
    lim: (s, sh, hp, j) => ({ arms: [{ t: V(sh[0].x, 0.055, 0.27), pole: V(0, -1, -0.6), hand: [0, 0, 1], palm: [0, -1, 0] }, naCintura(j, -1)], grip: null,
      legs: [{ t: V(-0.82, 0.07, 0.03), pole: V(0, 0, 1), foot: V(0.1, 0, 1) }, { t: V(-0.82, 0.2, -0.02), pole: V(0, 0, 1), foot: V(0.1, 0, 1) }] })
  },
  abdominal_bicicleta: {
    ciclo: true, mus: ['abdomen', 'obliquos'], cam: [2.4, 1.5, 1.0], tgt: [0, 0.3, 0.1],
    body: () => ({ P: V(0, 0.125, -0.1), rot: [-R / 2 + 0.05, 0, 0], spine: 0.62, head: 0.25 }),
    lim: (u, sh, hp, j) => ({
      arms: mir(k => ({ t: j.pt(j.H, [k * 0.115, 0.12, -0.065]), pole: j.dr(j.C, [k, 0.25, 0.2]), hand: j.dr(j.H, [-k, 0.15, -0.15]).toArray(), palm: j.dr(j.H, [0, 0, 1]).toArray() })), grip: null,
      legs: hp.map((h, i) => { const s = (1 + SIDES[i] * Math.cos(2 * R * u)) / 2; return { t: add(h, 0, lerp(0.16, 0.36, s), lerp(0.83, 0.28, s)), pole: V(0, 1, -0.25), foot: V(0, 0.5, 0.9) }; }) })
  },
  inseto_morto: {
    ciclo: true, mus: ['abdomen'], cam: [2.4, 1.4, 0.9], tgt: [0, 0.35, 0.1],
    body: () => ({ P: V(0, 0.12, -0.05), rot: [-R / 2, 0, 0], spine: 0, head: 0.05 }),
    lim: (u, sh, hp) => { const a = i => Math.max(0, SIDES[i] * Math.sin(2 * R * u)); return {
      arms: sh.map((S, i) => { const f = lerp(R / 2, 0.25, a(1 - i)); return { t: add(S, 0, 0.53 * Math.sin(f), -0.53 * Math.cos(f)), pole: V(SIDES[i], 0, 0.1), hand: [0, Math.sin(f), -Math.cos(f)], palm: [-SIDES[i], 0, 0] }; }), grip: null,
      legs: hp.map((h, i) => ({ t: add(h, 0, lerp(0.43, 0.1, a(i)), lerp(0.43, 0.84, a(i))), pole: V(0, 1, -0.3), foot: V(0, 0.9, 0.5) })) }; }
  },
  escalador: {
    ciclo: true, mus: ['abdomen', 'quadriceps'], cam: [2.5, 0.95, 1.2], tgt: [0, 0.4, -0.2],
    body: () => ({ ...reto(0.33), head: -0.25 }),
    lim: (u, sh, hp) => ({ arms: mir(k => ({ ...maoChao(k, 0.21, 0.045, 0.35), pole: V(k * 0.6, 0.2, -1) })), grip: null,
      legs: hp.map((h, i) => { const s = (1 + SIDES[i] * Math.cos(2 * R * u)) / 2; return { t: V(SIDES[i] * 0.09, 0.15 + 0.1 * Math.sin(R * s), lerp(-0.95, -0.2, s)), pole: V(0, -0.6, 1), foot: V(0, -0.75, 0.66) }; }) })
  },
  polichinelo: {
    mus: ['ombros', 'panturrilha', 'quadriceps'], cam: [0.5, 1.2, 3.3], tgt: [0, 1.1, 0],
    body: s => ({ P: V(0, lerp(0.99, 0.94, s) + 0.07 * Math.sin(R * s), 0), rot: [0.02, 0, 0], spine: 0, head: 0 }),
    lim: (s, sh) => { const y = 0.07 * Math.sin(R * s); return { arms: sh.map((S, i) => { const f = lerp(0.15, 2.85, s); return { t: add(S, SIDES[i] * 0.53 * Math.sin(f), -0.53 * Math.cos(f), 0.03), pole: V(0, 0.2, -1), hand: [SIDES[i] * Math.sin(f), -Math.cos(f), 0], palm: [-SIDES[i] * Math.cos(f), -Math.sin(f), 0] }; }), grip: null,
      legs: mir(k => ({ t: V(k * lerp(0.08, 0.36, s), 0.085 + y, 0), pole: V(k * 0.3, 0, 1), foot: V(k * 0.3, -6 * y * 0.5, 1) })) }; }
  },
  elevacao_joelhos_barra: {
    mus: ['abdomen'], cam: [2.2, 1.4, 1.9], tgt: [0, 1.2, 0],
    body: s => ({ P: V(0, 1.16, 0.02 * s), rot: [-0.1 * s, 0, 0], spine: 0.15 * s, head: 0 }),
    lim: (s, sh, hp) => { const q = lerp(0.05, 1.75, s), c = V(0, -Math.cos(q), Math.sin(q)); return { arms: mir(k => ({ t: V(k * 0.24, 2.148, 0), pole: V(k * 0.6, -1, 0) })), grip: X1(), palm: [0, 0, 1], item: 'none',
      legs: hp.map(h => ({ t: add(along(h, c, 0.43), 0, -0.43 * Math.cos(0.25), -0.43 * Math.sin(0.25)), pole: V(0, 0.3, 1), foot: V(0, -0.5, 0.85) })) }; },
    gear: g => estrutura(g, 2.16)
  }
});
/* ---------- os que a IA mais sugere (o app liga pelo nome: _GIF_DA_IA no app.py) ---------- */
const bracosSoltos = (sh, f, abre = 0.08) => sh.map((S, i) => ({ t: add(S, SIDES[i] * abre, -0.53 * Math.cos(f), 0.53 * Math.sin(f)), pole: V(SIDES[i] * 0.5, -0.3, -1), hand: [0, -Math.cos(f), Math.sin(f)], palm: [-SIDES[i], 0, 0] }));
Object.assign(EX, {
  abdominal_canivete: {
    mus: ['abdomen'], cam: [2.5, 1.2, 0.7], tgt: [0, 0.4, 0],
    body: s => ({ P: V(0, 0.125, 0), rot: [-R / 2 + 0.75 * s, 0, 0], spine: 0.3 * s, head: 0.1 }),
    lim: (s, sh, hp) => { const f = lerp(0.06, 0.85, s), a = lerp(-0.05, 2.45, s); return { grip: null,
      arms: sh.map((S, i) => ({ t: add(S, 0, 0.53 * Math.sin(Math.min(a, 2.45)) + 0.03, -0.53 * Math.cos(a)), pole: V(SIDES[i], 0, 0.1), hand: [0, Math.sin(a), -Math.cos(a)], palm: [-SIDES[i], 0, 0] })),
      legs: hp.map(h => ({ t: add(h, 0, 0.85 * Math.sin(f), 0.85 * Math.cos(f)), pole: V(0, 1, -0.3), foot: V(0, Math.cos(f) * 0.6 + Math.sin(f), Math.cos(f) - Math.sin(f) * 0.6) })) }; }
  },
  prancha_toque_ombro: {
    ciclo: true, mus: ['abdomen', 'ombros'], cam: [1.9, 1.1, 2.1], tgt: [0, 0.4, -0.2],
    body: () => ({ ...reto(0.315), head: -0.25 }),
    lim: (u, sh) => ({ grip: null, legs: mir(k => ({ t: V(k * 0.16, 0.15, -0.95), pole: V(0, -1, 0), foot: V(0, -0.75, 0.66) })),
      arms: sh.map((S, i) => { const k = SIDES[i], s = Math.max(0, k * Math.sin(2 * R * u)), o = sh[1 - i], m = maoChao(k, 0.2, 0.045, 0.37), q = add(o, k * 0.02, -0.1, 0.1);
        return { t: m.t.clone().lerp(q, s), pole: V(k * 0.7, -0.4 * s, -1 + 0.8 * s), hand: s > 0.3 ? [-k, 0.35, 0.1] : m.hand, palm: s > 0.3 ? [0, 0.5, -1] : m.palm }; }) })
  },
  agachamento_salto: {
    mus: ['quadriceps', 'gluteos', 'panturrilha'], cam: [2.5, 1.1, 1.9], tgt: [0, 0.9, 0],
    body: s => { const a = Math.min(1, s / 0.6), v = Math.max(0, (s - 0.6) / 0.4); return { P: V(0, lerp(0.56, 0.99, a) + 0.3 * v, lerp(-0.25, 0, a)), rot: [lerp(0.66, 0.02, a), 0, 0], spine: 0.03, head: lerp(-0.4, 0, a) }; },
    lim: (s, sh) => { const a = Math.min(1, s / 0.6), v = Math.max(0, (s - 0.6) / 0.4), p = naPonta(V(0, 0.3 * v, 0.1), 0.95 * v); return { grip: null, arms: bracosSoltos(sh, lerp(1.35, -0.45, a)),
      legs: mir(k => ({ t: add(p.t, k * 0.16, 0, 0), foot: p.foot, pole: V(k * 0.35, 0, 1) })) }; }
  },
  flexao_pes_elevados: flexao({ mus: ['peito', 'ombros', 'triceps'], cam: [2.5, 1.0, 1.4], tgt: [0, 0.4, -0.2], gear: g => bancoX(g, -0.98, 0.42, 0.16),
    body: s => ({ ...reto(lerp(-0.02, -0.3, s), 0.56, -0.92), head: -0.3 }),
    lim: () => ({ arms: mir(k => ({ ...maoChao(k, 0.27, 0.045, 0.4), pole: V(k * 0.9, 0.5, -0.7) })), grip: null, legs: pesReto(0.56, -0.92) }) }),
  corrida_parada: {
    ciclo: true, mus: ['quadriceps', 'panturrilha', 'abdomen'], cam: [2.4, 1.2, 1.9], tgt: [0, 0.95, 0],
    body: u => ({ P: V(0, 1.0 + 0.04 * Math.abs(Math.sin(2 * R * u)), 0), rot: [0.06, 0, 0], spine: 0, head: 0 }),
    lim: (u, sh, hp) => { const a = i => Math.max(0, SIDES[i] * Math.sin(2 * R * u)); return { grip: null,
      arms: sh.map((S, i) => { const f = 0.75 * (a(1 - i) - a(i)); return { t: add(S, SIDES[i] * 0.03, -0.27 * Math.cos(f) + 0.27 * Math.sin(f), 0.27 * Math.sin(f) + 0.27 * Math.cos(f)), pole: V(SIDES[i] * 0.2, -0.6, -1), hand: [0, Math.sin(f), Math.cos(f)], palm: [-SIDES[i], 0, 0] }; }),
      legs: hp.map((h, i) => { const s = a(i), q = 1.5 * s, p = naPonta(V(0, 0, 0.08), 0.35); return { t: V(SIDES[i] * 0.1, lerp(p.t.y + 0.04 * a(1 - i), h.y - 0.43 * Math.cos(q) - 0.42, s), 0.43 * Math.sin(q) - 0.05 * s), pole: V(0, 0.2, 1), foot: V(0, -0.35, 1) }; }) }; }
  }
});
for (const k in EX) EX[k].nome = k;
