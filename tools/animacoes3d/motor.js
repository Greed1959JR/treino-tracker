/* Motor 3D das animações de exercício.
   Copiado do "Aplicativo de GIFs animados" do autor do app e ampliado com barra, cabos e máquinas. */
const W = 500, H = 500, TOON = 0.7;
const D = Math.PI / 180, SIDES = [1, -1], lerp = (a, b, s) => a + (b - a) * s;
const V = (x, y, z) => new THREE.Vector3(x, y, z);
const STAND = () => SIDES.map(k => ({ t: V(k * 0.12, 0.085, 0), pole: V(k * 0.2, 0, 1), foot: V(k * 0.18, 0, 1) }));
const standBody = () => ({ P: V(0, 0.99, 0), rot: [0, 0, 0], spine: 0, head: 0 });
const GRUPOS = { costas: ['trapezio', 'escapula', 'dorsal'], gluteos: ['abdutores'] };
const pinta = (mus, g) => !!g && mus.some(m => m === g || (GRUPOS[m] || []).includes(g));
// pose neutra: define o comprimento de repouso de cada músculo
const REPOUSO = { mus: [], body: standBody, lim: (s, sh) => ({ arms: sh.map((S, i) => ({ t: S.clone().add(V(SIDES[i] * 0.03, -0.553, 0.012)), pole: V(SIDES[i] * 0.2, 0, -1) })), legs: STAND(), grip: V(1, 0, 0), palm: 'front' }) };
/* Corpo anatômico: cada músculo é um volume entre dois pontos de origem/inserção presos aos ossos.
   Um shader (ray marching) funde tudo em uma superfície contínua e desenha sulcos e fibras. */
let F3 = null, REST = null;
const FS = `#version 300 es
precision highp float; precision highp sampler2D;
uniform sampler2D D, I; uniform int n, row; uniform vec2 res; uniform vec3 cp, cr, cu, cf; uniform float tf, dist, tn; // tn: 0 = realista, 1 = desenho
uniform mat4 iP, iT1, iT2; uniform vec4 sa[28], sb[28]; uniform int ns; uniform bool ground;
out vec4 o;
#define T(i,j) texelFetch(D, ivec2(j,i), 0)
float smin(float a, float b, float k){ float h = max(k - abs(a-b), 0.)/k; return min(a,b) - h*h*k*.25; }
float prim(vec3 l, vec3 s, float ty, float bend){
  if (ty < .5) { float v = clamp(l.y/s.y,-1.,1.); l.z -= bend*(1.-v*v); float a = length(l/s), b = length(l/(s*s)); return a*(a-1.)/max(b,1e-4); }
  if (ty < 1.5) { float h = clamp(l.y/s.x,0.,1.); return length(l-vec3(0,h*s.x,0)) - mix(s.y,s.z,h); }
  if (ty < 2.5) { vec2 q = vec2(length(l.yz)-s.y+s.z, abs(l.x)-s.x+s.z); return min(max(q.x,q.y),0.)+length(max(q,0.))-s.z; }
  vec3 q = abs(l)-s+.014; return length(max(q,0.))+min(max(q.x,max(q.y,q.z)),0.)-.014;
}
float map(vec3 p){
  float d = 9., e = 9.;
  for (int j=0;j<n;j++){
    int i = int(texelFetch(I, ivec2(j,row),0).r);
    vec4 a = T(i,0), g = T(i,4); vec3 q = p-a.xyz;
    if (length(q)-g.z > min(d,e)+.03) continue;
    vec4 X = T(i,1), Y = T(i,2), s = T(i,3);
    float r = prim(vec3(dot(q,X.xyz),dot(q,Y.xyz),dot(q,cross(X.xyz,Y.xyz))), s.xyz, a.w, g.x);
    if (X.w < 1.5) d = smin(d,r,s.w); else e = min(e,r);
  }
  return min(d,e);
}
float h1(vec2 p){ p = fract(p*vec2(123.34,456.21)); p += dot(p,p+45.32); return fract(p.x*p.y); }
float ns2(vec2 p){ vec2 i=floor(p), f=fract(p); f=f*f*(3.-2.*f); return mix(mix(h1(i),h1(i+vec2(1,0)),f.x),mix(h1(i+vec2(0,1)),h1(i+vec2(1,1)),f.x),f.y); }
float fib(vec2 u){ return .6*ns2(vec2(u.x,u.y*1.3)) + .4*ns2(vec2(u.x*2.1+7.,u.y*2.)); }
void main(){
  vec2 uv = (2.*gl_FragCoord.xy-res)/res.y*tf; vec3 rd = normalize(cf+cr*uv.x+cu*uv.y);
  if (ground) {
    float sh = 1.;
    if (rd.y < -.001) { vec3 p = cp - rd*(cp.y/rd.y);
      for (int i=0;i<ns;i++){ vec2 a=sa[i].xz, ba=sb[i].xz-a; float h=clamp(dot(p.xz-a,ba)/max(dot(ba,ba),1e-5),0.,1.); float y=mix(sa[i].y,sb[i].y,h), r=sa[i].w+.16*y; float q=length(p.xz-a-ba*h)/r; sh *= 1.-.34*exp(-q*q*1.6)/(1.+3.5*y); } }
    o = vec4(vec3(mix(sh,1.-.17*smoothstep(.93,.80,sh),tn*.85)),1); return; }
  float t = max(dist-2.,.2); bool hit = false; vec3 p;
  for (int i=0;i<110;i++){ p = cp+rd*t; float d = map(p); if (d < .0007) { hit = true; break; } t += d*.85; if (t > dist+2.2) break; }
  if (!hit) discard;
  vec2 k = vec2(1,-1)*.0011;
  vec3 N = normalize(k.xyy*map(p+k.xyy)+k.yyx*map(p+k.yyx)+k.yxy*map(p+k.yxy)+k.xxx*map(p+k.xxx));
  // músculo mais próximo (d1) e vizinho (d2): a fronteira entre os dois é o sulco
  float d1=9., d2=9.; int b=0; float m2=0.;
  for (int j=0;j<n;j++){ int i=int(texelFetch(I,ivec2(j,row),0).r); vec4 a=T(i,0), g=T(i,4); vec3 q=p-a.xyz; if (length(q)-g.z>.03) continue;
    vec4 X=T(i,1),Y=T(i,2),s=T(i,3); float r=prim(vec3(dot(q,X.xyz),dot(q,Y.xyz),dot(q,cross(X.xyz,Y.xyz))),s.xyz,a.w,g.x);
    if (r<d1){ d2=d1; m2=T(b,1).w; d1=r; b=i; } else if (r<d2){ d2=r; m2=X.w; } }
  vec4 a=T(b,0),X=T(b,1),Y=T(b,2),s=T(b,3),g=T(b,4); vec3 q=p-a.xyz, Z=cross(X.xyz,Y.xyz); vec3 l=vec3(dot(q,X.xyz),dot(q,Y.xyz),dot(q,Z));
  float m=X.w, red=Y.w, sp=.18, gro=0.; vec3 alb=vec3(.9);
  if (m < 1.5) {
    bool sho=false; float py=(iP*vec4(p,1)).y;
    if (g.w>.5 && red<.5) sho = g.w>2.5 ? py<.078 : (g.w<1.5 ? (iT1*vec4(p,1)).y : (iT2*vec4(p,1)).y) < .185;
    gro = 1.-smoothstep(0.,.0075,d2-d1); if (m>.5 && m2>.5) gro=0.; else if (m>.5||m2>.5) gro*=.55;
    if (sho) { alb=vec3(.075); sp=.16; gro*=.3; if (g.w>2.5 && py>.058) alb=vec3(.14); }
    else if (m<.5) {
      float v=l.y/s.y; l.z-=g.x*(1.-v*v); float an=atan(l.x/s.x,l.z/s.z); vec2 u=vec2(an*g.y+float(b)*3.7, v*2.);
      float f=fib(u), df=fib(u+vec2(.25,0))-fib(u-vec2(.25,0)); float end=smoothstep(.98,.7,abs(v));
      vec3 tx=normalize(X.xyz-N*dot(N,X.xyz)+1e-4); N=normalize(N-tx*df*.55*(1.-.75*tn)*end);
      float ln=mix(smoothstep(.52,.22,f),smoothstep(.37,.30,f),tn)*end;
      alb = red>.5 ? mix(vec3(.80,.50,.43), mix(vec3(.80,.17,.085),vec3(.62,.09,.05),smoothstep(.65,.3,f)), smoothstep(1.02,.82,abs(v))) : vec3(.9);
      alb *= 1.-ln*(red>.5?.34:.26); sp=.22;
    } else alb=vec3(.88);
  } else if (m<2.5) { alb=vec3(.07); sp=.55; } else if (m<3.5) { alb=vec3(.62); sp=.8; } else if (m<4.5) { alb=vec3(.80); sp=.1; } else { alb=vec3(.085); sp=.12; }
  float ao=0.; float w=1.; for(int i=1;i<6;i++){ float h=.0032*float(i)*float(i)+.003; ao+=(h-map(p+N*h))*w; w*=.72; } ao=clamp(1.-ao*12.,0.,1.);
  vec3 L=normalize(cu*.85-cr*.55-cf*.75), L2=normalize(cr*.9+cu*.1-cf*.35); float nv=max(dot(N,-rd),0.);
  float df=max(dot(N,L)*.75+.25,0.), d3=max(dot(N,L2),0.);
  float li=.17+.80*df*df+.14*d3+.12*nv; li*=mix(.30,1.,ao);
  // desenho: sombra em poucos tons, com passagem curta entre eles
  float bd=min(li,.99)*3.+.15, st=(floor(bd)+smoothstep(.40,.60,fract(bd)))/3.; li=mix(li,st*.62+.36,tn); if (m<2.5||m>4.5) alb=mix(alb,max(alb,vec3(.115)),tn);
  if (m<1.5) li*=1.-.62*gro;
  li*=1.-.5*pow(1.-nv,2.5)*(m>3.5&&m<4.5?.4:1.);
  vec3 c=alb*li*1.24; c+=sp*(1.-.9*tn)*pow(max(dot(N,normalize(L-rd)),0.),red>.5?26.:34.)*ao*(1.-gro);
  // traço: contorno da silhueta e das divisões entre músculos
  float ink=max(smoothstep(.40,.25,nv),m<1.5?smoothstep(.35,.70,gro)*.9:0.)*tn;
  c=mix(c, m>3.5&&m<4.5?vec3(.50):red>.5?vec3(.20,.02,.015):vec3(.07), min(ink*1.15,.92));
  if (m>3.5&&m<4.5) c=mix(c,vec3(1),.12);
  c=pow(clamp(c,0.,1.),vec3(1./1.35)); o=vec4(c,1);
}`;

function build3() {
  const cv = document.createElement('canvas'), gl = cv.getContext('webgl2', { preserveDrawingBuffer: true, antialias: false });
  if (!gl) throw new Error('este navegador não tem WebGL 2.');
  const sh = (t, s) => { const x = gl.createShader(t); gl.shaderSource(x, s); gl.compileShader(x); if (!gl.getShaderParameter(x, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(x) || 'shader'); return x; };
  const p = gl.createProgram();
  gl.attachShader(p, sh(gl.VERTEX_SHADER, `#version 300 es
void main(){ gl_Position = vec4(gl_VertexID==1?3.:-1., gl_VertexID==2?3.:-1., 0, 1); }`));
  gl.attachShader(p, sh(gl.FRAGMENT_SHADER, FS)); gl.linkProgram(p);
  if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(p) || 'link');
  gl.useProgram(p); gl.bindVertexArray(gl.createVertexArray());
  const tex = u => { const t = gl.createTexture(); gl.activeTexture(gl.TEXTURE0 + u); gl.bindTexture(gl.TEXTURE_2D, t); for (const k of [gl.TEXTURE_MIN_FILTER, gl.TEXTURE_MAG_FILTER]) gl.texParameteri(gl.TEXTURE_2D, k, gl.NEAREST); for (const k of [gl.TEXTURE_WRAP_S, gl.TEXTURE_WRAP_T]) gl.texParameteri(gl.TEXTURE_2D, k, gl.CLAMP_TO_EDGE); };
  tex(0); tex(1);
  const memo = {}, u = k => memo[k] ??= gl.getUniformLocation(p, k);
  gl.uniform1i(u('D'), 0); gl.uniform1i(u('I'), 1);
  return { cv, gl, u };
}
function ik(A, T, l1, l2, pole) {
  const d0 = T.clone().sub(A), d = Math.min(Math.max(d0.length(), 0.02), l1 + l2 - 1e-3), dir = d0.normalize();
  const a = (l1 * l1 - l2 * l2 + d * d) / (2 * d), h = Math.sqrt(Math.max(0, l1 * l1 - a * a));
  const bd = pole.clone().addScaledVector(dir, -pole.dot(dir)).normalize();
  return [A.clone().addScaledVector(dir, a).addScaledVector(bd, h), A.clone().addScaledVector(dir, d), bd];
}
// matriz com origem em A, eixo y = Y e z o mais perto possível de F
function basis(A, Y, F) {
  const y = Y.clone().normalize(), z = F.clone().addScaledVector(y, -F.dot(y));
  if (z.lengthSq() < 1e-6) z.set(0, 0, 1).addScaledVector(y, -y.z); z.normalize();
  return new THREE.Matrix4().makeBasis(new THREE.Vector3().crossVectors(y, z), y, z).setPosition(A);
}

/* ---------- pose + músculos ---------- */
function figure(ex, s) {
  const b = ex.body(s), T4 = () => new THREE.Matrix4(), out = [], caps = [], lens = [];
  const P = T4().compose(b.P, new THREE.Quaternion().setFromEuler(new THREE.Euler(...b.rot, 'YXZ')), V(1, 1, 1));
  const C = P.clone().multiply(T4().makeTranslation(0, 0.1, 0)).multiply(T4().makeRotationX(b.spine || 0));
  const H = C.clone().multiply(T4().makeTranslation(0, 0.475, -0.005)).multiply(T4().makeRotationX(b.head || 0));
  const pt = (m, a) => V(...a).applyMatrix4(m), dr = (m, a) => V(...a).transformDirection(m), up = dr(C, [0, 1, 0]);
  const sh0 = SIDES.map(k => pt(C, [k * 0.188, 0.4, -0.012])), hp = SIDES.map(k => pt(P, [k * 0.088, -0.05, 0])), L = ex.lim(s, sh0, hp, { P, C, H, pt, dr }), jt = { P, C, H, pt, dr, S: [], Kn: [], An: [], F: [], hc: [], hp };

  const push = (type, pos, X, Y, size, k, mat, o = {}) => {
    const R = type === 1 ? size[0] + Math.max(size[1], size[2]) : type === 0 ? Math.max(...size) + Math.abs(o.bend || 0) : Math.hypot(...size);
    out.push({ type, pos, X, Y, size, k, mat, red: pinta(ex.mus, o.g) ? 1 : 0, bend: o.bend || 0, fib: o.fib || 4, R, sho: o.sho || 0 });
  };
  const ax = m => { const x = V(), y = V(), z = V(); m.extractBasis(x, y, z); return [x, y, z]; };
  // elipsoide liso
  const E = (m, c, size, k = 0.02, mat = 1, o) => { const [x, y] = ax(m); push(0, pt(m, c), x, y, size, k, mat, o); };
  // cone arredondado entre dois pontos do mundo
  const K = (A, B, r0, r1, k = 0.02, mat = 1, o) => { const m = basis(A, B.clone().sub(A), V(0.3, 0.2, 1)), [x, y] = ax(m); push(1, A, x, y, [A.distanceTo(B), r0, r1], k, mat, o); };
  // músculo: origem → inserção, meia-largura, meia-espessura, normal externa, curvatura
  const M = (g, m1, a, m2, c, w, d, mn, n, bend = 0, o = {}) => {
    const A = pt(m1, a), B = pt(m2, c), len = A.distanceTo(B), i = lens.push(len) - 1;
    const q = REST ? Math.min(1.3, Math.max(0.78, Math.sqrt(REST[i] / len))) : 1, f = o.flex || 1;
    const m = basis(A.clone().add(B).multiplyScalar(0.5), B.clone().sub(A), dr(mn, n)), [x, y] = ax(m);
    push(0, pt(m, [0, 0, 0]), x, y, [w * q, len / 2 * (o.ext || 1.1), d * q * f], o.k || 0.009, 0, { g, bend, fib: Math.max(2.2, w / 0.0075), sho: o.sho });
  };

  /* tronco */
  E(C, [0, 0.26, -0.005], [0.145, 0.21, 0.1], 0.02); E(C, [0, 0.05, 0], [0.124, 0.16, 0.083], 0.05, 1, { sho: 3 });
  E(P, [0, 0, -0.005], [0.145, 0.12, 0.095], 0.05, 1, { sho: 3 }); E(C, [0, 0.385, -0.015], [0.165, 0.05, 0.06], 0.04);
  K(pt(C, [0, 0.4, -0.025]), pt(H, [0, 0.07, -0.02]), 0.056, 0.05, 0.03);
  /* cabeça */
  E(H, [0, 0.14, -0.014], [0.074, 0.084, 0.094], 0.02); E(H, [0, 0.092, 0.028], [0.056, 0.085, 0.062], 0.03); E(H, [0, 0.032, 0.048], [0.036, 0.027, 0.036], 0.035);
  E(H, [0, 0.128, 0.072], [0.046, 0.011, 0.018], 0.02); K(pt(H, [0, 0.118, 0.086]), pt(H, [0, 0.083, 0.106]), 0.007, 0.0115, 0.012);
  E(H, [0, 0.057, 0.083], [0.021, 0.006, 0.009], 0.008); E(H, [0, 0.047, 0.081], [0.018, 0.006, 0.009], 0.008);

  SIDES.forEach((k, i) => {
    const o = -k, a = L.arms[i], l = L.legs[i], sho = i + 1;
    const el = Math.max(0, a.t.clone().sub(sh0[i]).normalize().dot(up)), J = sh0[i].clone().addScaledVector(up, 0.035 * el + (L.shrug || 0));
    const S = C.clone().setPosition(J);
    const [Eb, Wr, bd] = ik(J, a.t, 0.29, 0.27, a.pole), fr = bd.clone().negate();
    const U = basis(J, Eb.clone().sub(J), fr), A = basis(Eb, Wr.clone().sub(Eb), fr);
    const [Kn, An, kd] = ik(hp[i], l.t, 0.44, 0.43, l.pole), T = basis(hp[i], Kn.clone().sub(hp[i]), kd), G = basis(Kn, An.clone().sub(Kn), kd);
    const z = l.foot.clone().normalize(), sv = Kn.clone().sub(An).normalize(), y = sv.addScaledVector(z, -sv.dot(z)).normalize(), F = T4().makeBasis(new THREE.Vector3().crossVectors(y, z), y, z).setPosition(An);
    if (i === 0) out.iT1 = T.clone().invert(); else out.iT2 = T.clone().invert();
    const bendE = 1 - J.distanceTo(Wr) / 0.56, fb = 1 + 0.55 * Math.min(1, bendE * 1.6), ft = 1.12 - 0.15 * Math.min(1, bendE * 1.6);
    const BK = [0, 0, -1], FW = [0, 0, 1];

    /* rosto e pescoço */
    E(H, [k * 0.037, 0.085, 0.056], [0.02, 0.016, 0.022], 0.025); E(H, [k * 0.027, 0.108, 0.077], [0.013, 0.008, 0.01], 0.006);
    E(H, [k * 0.074, 0.103, -0.008], [0.008, 0.03, 0.018], 0.008); E(H, [k * 0.072, 0.1, -0.004], [0.013, 0.018, 0.008], 0.005);
    M('pescoco', C, [k * 0.016, 0.425, 0.048], H, [k * 0.062, 0.085, -0.02], 0.015, 0.014, C, [k, 0, 0.7], 0.004);
    M('costas', C, [k * 0.02, 0.4, -0.08], H, [k * 0.026, 0.11, -0.074], 0.023, 0.016, C, BK, 0);
    K(pt(C, [k * 0.018, 0.427, 0.06]), pt(S, [k * 0.005, 0.043, 0.012]), 0.009, 0.009, 0.014);
    /* trapézio */
    M('trapezio', C, [k * 0.022, 0.505, -0.052], S, [k * 0.01, 0.045, -0.012], 0.036, 0.024, C, [k * 0.35, 1, -0.7], -0.006);
    M('trapezio', C, [k * 0.006, 0.425, -0.092], S, [k * -0.015, 0.032, -0.042], 0.032, 0.018, C, BK, 0.012);
    M('trapezio', C, [k * 0.006, 0.355, -0.103], S, [k * -0.045, 0.018, -0.058], 0.034, 0.017, C, BK, 0.014);
    M('trapezio', C, [k * 0.006, 0.26, -0.105], S, [k * -0.07, -0.002, -0.068], 0.031, 0.016, C, BK, 0.014);
    M('trapezio', C, [k * 0.006, 0.17, -0.096], S, [k * -0.095, -0.03, -0.085], 0.024, 0.014, C, BK, 0.016);
    /* escápula */
    M('escapula', C, [k * 0.07, 0.345, -0.098], U, [o * 0.022, 0.015, -0.035], 0.026, 0.022, C, [k * 0.3, 0.2, -1], 0.012);
    M('escapula', C, [k * 0.085, 0.295, -0.1], U, [o * 0.02, 0.03, -0.035], 0.024, 0.022, C, [k * 0.35, 0, -1], 0.014);
    M('escapula', C, [k * 0.105, 0.24, -0.09], U, [0, 0.055, -0.028], 0.026, 0.025, C, [k * 0.5, 0, -1], 0.014);
    M('escapula', C, [k * 0.095, 0.2, -0.04], U, [0, 0.045, -0.008], 0.05, 0.036, C, [k, 0, -0.5], 0.012, { k: 0.02 });
    /* latíssimo em leque */
    [[0.02, 0.215, -0.1, 0.028, 0.018, 0.02], [0.025, 0.15, -0.096, 0.031, 0.019, 0.028], [0.035, 0.085, -0.088, 0.033, 0.02, 0.034], [0.06, 0.03, -0.074, 0.033, 0.021, 0.036], [0.098, 0.02, -0.045, 0.031, 0.022, 0.03]].forEach(([x, yy, zz, w, d, bn], j) =>
      M('dorsal', C, [k * x, yy, zz], U, [o * -0.012, 0.06 + j * 0.004, -0.012], w, d, C, [k * (0.45 + j * 0.16), 0, -1 + j * 0.12], bn));
    M('lombar', P, [k * 0.032, 0.05, -0.082], C, [k * 0.034, 0.2, -0.102], 0.026, 0.02, C, BK, -0.004, { sho: 3 });
    /* peitoral em leque */
    M('peito', C, [k * 0.03, 0.345, 0.072], U, [0, 0.07, 0.008], 0.062, 0.034, C, [k * 0.35, 0, 1], 0.02, { k: 0.02 });
    [[0.03, 0.408, 0.066, 0.03, 0.022, 0.09], [0.01, 0.378, 0.084, 0.031, 0.027, 0.084], [0.008, 0.342, 0.095, 0.032, 0.03, 0.076], [0.01, 0.306, 0.098, 0.031, 0.029, 0.068], [0.03, 0.278, 0.094, 0.025, 0.025, 0.062]].forEach(([x, yy, zz, w, d, uy]) =>
      M('peito', C, [k * x, yy, zz], U, [o * 0.004, uy, 0.018], w, d, C, [k * 0.35, 0, 1], 0.018, { ext: 1.16, k: 0.016 }));
    /* deltoide */
    E(S, [0, 0, 0], [0.04, 0.042, 0.042], 0.03);
    M('ombros', S, [k * -0.025, 0.045, 0.028], U, [o * 0.022, 0.155, 0.02], 0.032, 0.031, C, [k * 0.5, 0.1, 1], 0.016, { ext: 1.2, k: 0.012 });
    M('ombros', S, [k * 0.012, 0.055, 0.016], U, [o * 0.03, 0.162, 0.008], 0.028, 0.03, C, [k, 0.35, 0.45], 0.017, { ext: 1.2, k: 0.012 });
    M('ombros', S, [k * 0.014, 0.055, -0.016], U, [o * 0.03, 0.162, -0.006], 0.028, 0.03, C, [k, 0.35, -0.45], 0.017, { ext: 1.2, k: 0.012 });
    M(ex.mus.includes('ombros') ? 'ombros' : 'deltoide posterior', S, [k * -0.035, 0.036, -0.045], U, [o * 0.022, 0.155, -0.016], 0.033, 0.03, C, [k * 0.5, 0.1, -1], 0.016, { ext: 1.2, k: 0.012 });
    /* serrátil, oblíquos, abdome */
    for (let r = 0; r < 4; r++) M('serratil', C, [k * 0.148, 0.275 - r * 0.036, -0.012], C, [k * (0.122 - r * 0.004), 0.238 - r * 0.037, 0.06], 0.0165, 0.01, C, [k, 0, 0.5], 0.008, { k: 0.016 });
    for (let r = 0; r < 5; r++) M('obliquos', C, [k * (0.134 - r * 0.002), 0.155 - r * 0.036, 0.005], C, [k * 0.07, 0.088 - r * 0.036, 0.074], 0.025, 0.013, C, [k, 0, 0.8], 0.013, { sho: 3, k: 0.02, ext: 1.2 });
    M('obliquos', C, [k * 0.122, 0.13, -0.03], P, [k * 0.128, 0.055, -0.012], 0.034, 0.02, C, [k, 0, -0.2], 0.004, { sho: 3 });
    [[0.205, 0.037], [0.145, 0.036], [0.086, 0.036], [0.01, 0.058]].forEach(([yy, h], r) => E(C, [k * 0.032, yy, 0.079 - (r === 3 ? 0.004 : 0)], [0.037, h, 0.021], 0.012, 0, { g: 'abdomen', fib: 4, sho: 3 }));

    /* glúteos e coxa */
    M('gluteos', P, [k * 0.045, 0.075, -0.062], P, [k * 0.082, -0.1, -0.06], 0.056, 0.058, P, [k * 0.3, 0, -1], 0.008, { sho: 3, k: 0.02, ext: 1.15 });
    M('abdutores', P, [k * 0.085, 0.085, -0.045], T, [o * 0.062, 0.03, -0.008], 0.044, 0.028, P, [k, 0, -0.5], 0.01, { sho: 3 });
    M('gluteos', P, [k * 0.028, 0.055, -0.07], T, [o * 0.05, 0.07, -0.03], 0.05, 0.048, P, [k * 0.25, 0, -1], 0.014, { sho: 3 });
    M('gluteos', P, [k * 0.026, -0.005, -0.07], T, [o * 0.04, 0.12, -0.034], 0.048, 0.05, P, [k * 0.2, -0.2, -1], 0.012, { sho: 3 });
    K(hp[i], Kn, 0.066, 0.042, 0.03, 1, { sho });
    M('quadriceps', T, [o * 0.008, -0.01, 0.042], T, [0, 0.392, 0.032], 0.034, 0.031, T, FW, 0.02, { sho });
    M('quadriceps', T, [o * 0.05, 0.03, 0.012], T, [o * 0.026, 0.4, 0.024], 0.038, 0.036, T, [o, 0, 0.5], 0.018, { sho });
    M('quadriceps', T, [o * 0.05, 0.08, -0.018], T, [o * 0.034, 0.41, 0], 0.024, 0.026, T, [o, 0, -0.2], 0.012, { sho });
    M('quadriceps', T, [o * -0.026, 0.14, 0.03], T, [o * -0.027, 0.425, 0.024], 0.03, 0.031, T, [-o, 0, 0.9], 0.012, { sho });
    M('adutores', P, [k * 0.02, -0.06, 0.015], T, [o * -0.028, 0.3, 0.004], 0.038, 0.035, T, [-o, 0, 0.35], 0.01, { sho });
    M('adutores', P, [k * 0.022, -0.07, -0.02], T, [o * -0.032, 0.36, -0.014], 0.034, 0.033, T, [-o, 0, -0.4], 0.01, { sho });
    M('sartorio', T, [o * 0.045, -0.03, 0.05], T, [o * -0.04, 0.43, -0.006], 0.0125, 0.012, T, [-o * 0.5, 0, 1], 0.046, { sho });
    M('posterior', T, [o * 0.006, 0.07, -0.042], T, [o * 0.032, 0.45, -0.026], 0.03, 0.033, T, [o * 0.35, 0, -1], 0.016, { sho });
    M('posterior', T, [o * -0.016, 0.07, -0.042], T, [o * -0.028, 0.45, -0.026], 0.028, 0.032, T, [-o * 0.35, 0, -1], 0.016, { sho });
    /* joelho e perna */
    E(T, [0, 0.435, 0.006], [0.044, 0.045, 0.04], 0.03); E(T, [0, 0.432, 0.04], [0.023, 0.029, 0.014], 0.014);
    K(Kn, An, 0.04, 0.025, 0.03); K(pt(G, [0, 0.03, 0.034]), pt(G, [0, 0.4, 0.018]), 0.01, 0.01, 0.02);
    M('panturrilha', G, [-o * 0.02, -0.015, -0.02], G, [-o * 0.01, 0.235, -0.026], 0.032, 0.032, G, [-o * 0.45, 0, -1], 0.017);
    M('panturrilha', G, [o * 0.02, -0.015, -0.02], G, [o * 0.01, 0.21, -0.026], 0.03, 0.03, G, [o * 0.45, 0, -1], 0.016);
    M('panturrilha', G, [o * 0.022, 0.09, -0.01], G, [o * 0.006, 0.36, -0.022], 0.024, 0.022, G, [o, 0, -0.6], 0.01);
    M('panturrilha', G, [-o * 0.022, 0.09, -0.01], G, [-o * 0.006, 0.36, -0.022], 0.024, 0.022, G, [-o, 0, -0.6], 0.01);
    M('tibial', G, [o * 0.02, 0.02, 0.02], G, [o * 0.002, 0.37, 0.018], 0.019, 0.019, G, [o * 0.6, 0, 1], 0.008);
    M('tibial', G, [o * 0.033, 0.03, 0.004], G, [o * 0.02, 0.37, -0.004], 0.015, 0.016, G, [o, 0, 0.1], 0.007);
    K(pt(G, [0, 0.22, -0.034]), pt(G, [0, 0.44, -0.034]), 0.012, 0.01, 0.014);
    /* pé */
    E(G, [0.026, 0.425, 0.002], [0.011, 0.015, 0.013], 0.012); E(G, [-0.026, 0.415, 0.002], [0.011, 0.015, 0.013], 0.012);
    E(F, [0, -0.044, -0.03], [0.03, 0.035, 0.036], 0.025); K(pt(F, [0, -0.015, 0.005]), pt(F, [0, -0.056, 0.115]), 0.034, 0.02, 0.03); E(F, [0, -0.06, 0.115], [0.044, 0.018, 0.042], 0.03);
    for (let j = 0; j < 5; j++) {
      const x = k * (-0.03 + j * 0.0155), ln = 0.176 - j * 0.0085;
      K(pt(F, [x, -0.06, 0.135]), pt(F, [x * 1.08, -0.068, ln]), j ? 0.009 : 0.012, j ? 0.0085 : 0.012, 0.006);
      if (j < 4) K(pt(F, [x * 0.5, -0.02, 0.035]), pt(F, [x, -0.048, 0.13]), 0.0055, 0.0055, 0.012);
    }

    /* braço */
    K(J, Eb, 0.036, 0.03, 0.02); E(U, [0, 0.288, -0.008], [0.031, 0.03, 0.03], 0.025);
    M('biceps', U, [o * 0.013, 0.045, 0.018], U, [o * 0.008, 0.285, 0.022], 0.021, 0.026, U, [o * 0.3, 0, 1], 0.012, { flex: fb });
    M('biceps', U, [-o * 0.013, 0.045, 0.018], U, [-o * 0.004, 0.285, 0.022], 0.021, 0.026, U, [-o * 0.3, 0, 1], 0.012, { flex: fb });
    M('braquial', U, [o * 0.02, 0.14, 0.004], U, [o * 0.018, 0.3, 0.012], 0.017, 0.018, U, [o, 0, 0.3], 0.006);
    M('triceps', U, [-o * 0.014, 0.03, -0.02], U, [-o * 0.007, 0.255, -0.024], 0.026, 0.029, U, [-o * 0.5, 0, -1], 0.012, { flex: ft });
    M('triceps', U, [o * 0.018, 0.05, -0.016], U, [o * 0.01, 0.235, -0.024], 0.023, 0.027, U, [o * 0.7, 0, -1], 0.012, { flex: ft });
    M('triceps', U, [0, 0.15, -0.024], U, [0, 0.29, -0.024], 0.021, 0.014, U, BK, 0.004);
    /* antebraço */
    K(Eb, Wr, 0.031, 0.021, 0.02);
    M('antebraco', U, [o * 0.026, 0.225, 0.008], A, [o * 0.01, 0.175, 0.01], 0.02, 0.019, A, [o * 0.7, 0, 1], 0.01);
    M('antebraco', A, [o * 0.026, -0.015, -0.006], A, [o * 0.014, 0.2, -0.004], 0.018, 0.019, A, [o, 0, -0.2], 0.009);
    M('antebraco', A, [o * 0.012, 0, -0.02], A, [o * 0.002, 0.22, -0.013], 0.017, 0.017, A, [o * 0.3, 0, -1], 0.008);
    M('antebraco', A, [-o * 0.013, 0.005, -0.018], A, [-o * 0.011, 0.22, -0.011], 0.015, 0.016, A, [-o * 0.6, 0, -1], 0.007);
    M('antebraco', A, [-o * 0.026, -0.01, 0.004], A, [-o * 0.01, 0.21, 0.008], 0.021, 0.02, A, [-o, 0, 0.4], 0.009);
    M('antebraco', A, [-o * 0.005, 0.02, 0.02], A, [0, 0.23, 0.012], 0.017, 0.015, A, FW, 0.006);

    /* mão (fechada no halter ou apoiada) */
    const yd = Wr.clone().sub(Eb).normalize(); let hm;
    const gr = a.grip !== undefined ? a.grip : L.grip, pm = a.palm || L.palm, item = a.item || L.item || 'db', tb = a.thumb || L.thumb;
    if (gr) {
      const g = gr.clone().addScaledVector(yd, -gr.dot(yd)).normalize(), nrm = new THREE.Vector3().crossVectors(g, yd);
      const ref = pm === 'front' ? fr : pm === 'back' ? bd : pm ? V(...pm) : dr(A, [-o, 0, 0]);
      if (nrm.dot(ref) < 0) { g.negate(); nrm.negate(); }
      hm = T4().makeBasis(g, yd, nrm).setPosition(Wr);
    } else { const f = (a.hand ? V(...a.hand) : V(k * 0.12, 0, 1)).normalize(), d = pm ? V(...pm) : V(0, -1, 0); d.addScaledVector(f, -d.dot(f)).normalize(); hm = T4().makeBasis(new THREE.Vector3().crossVectors(f, d), f, d).setPosition(Wr); }
    const hk = (p, q, r, r2 = r, kk = 0.006) => K(pt(hm, p), pt(hm, q), r, r2, kk);
    const thumbDir = tb ? V(...tb) : !gr ? V(-k, 0, 0) : pm === 'front' ? dr(A, [o, 0, 0]) : pm ? V(-k, 0, 0) : fr;
    const th = dr(hm, [1, 0, 0]).dot(thumbDir) > 0 ? 1 : -1; // lado do polegar
    jt.S.push(J); jt.Kn.push(Kn); jt.An.push(An); jt.F.push(F); jt.hc.push(pt(hm, [0, 0.07, gr ? 0.014 : 0]));
    if (gr) {
      E(hm, [0, 0.05, -0.008], [0.04, 0.046, 0.017], 0.022);
      for (let j = 0; j < 4; j++) { const x = (j - 1.5) * 0.0195; hk([x, 0.082, -0.008], [x, 0.097, 0.018], 0.0108); hk([x, 0.097, 0.018], [x, 0.078, 0.04], 0.0102); hk([x, 0.078, 0.04], [x, 0.054, 0.032], 0.0095, 0.009); }
      hk([th * 0.026, 0.022, 0.006], [th * 0.04, 0.05, 0.026], 0.015, 0.012, 0.016); hk([th * 0.04, 0.05, 0.026], [th * 0.022, 0.066, 0.051], 0.0115, 0.0095);
      const hc = pt(hm, [0, 0.07, 0.014]), g = dr(hm, [1, 0, 0]);
      const cy = (x, h, r, rr, mat) => push(2, hc.clone().addScaledVector(g, x), g, yd, [h, r, rr], 0.01, mat);
      if (item === 'handle') { cy(0, 0.062, 0.014, 0.003, 2); for (const j of SIDES) cy(j * 0.062, 0.006, 0.02, 0.003, 3); }
      if (item === 'db') { cy(0, 0.085, 0.0135, 0.002, 3);
      for (const j of SIDES) { cy(j * 0.064, 0.005, 0.026, 0.003, 3); cy(j * 0.083, 0.0115, 0.074, 0.005, 2); cy(j * 0.108, 0.0115, 0.074, 0.005, 2); cy(j * 0.132, 0.0105, 0.062, 0.005, 2); cy(j * 0.146, 0.006, 0.024, 0.003, 3); }
      caps.push([hc.clone().addScaledVector(g, -0.1), hc.clone().addScaledVector(g, 0.1), 0.06]); }
    } else {
      E(hm, [0, 0.05, 0.012], [0.041, 0.05, 0.016], 0.022);
      [0.15, 0.165, 0.158, 0.138].forEach((e, j) => { const x = th * (0.029 - j * 0.0195); hk([x, 0.085, 0.013], [x * 1.35, e, 0.022], 0.0105, 0.0085); });
      hk([th * 0.028, 0.025, 0.014], [th * 0.07, 0.085, 0.022], 0.014, 0.0095, 0.016);
    }
    caps.push([J, Eb, 0.05], [Eb, Wr, 0.04], [hp[i], Kn, 0.08], [Kn, An, 0.05], [pt(F, [0, -0.05, -0.02]), pt(F, [0, -0.06, 0.15]), 0.045]);
  });
  caps.push([pt(P, [0, 0, 0]), pt(C, [0, 0.35, 0]), 0.14], [pt(H, [0, 0.1, 0]), pt(H, [0, 0.12, 0]), 0.09]);

  if (ex.gear) ex.gear({
    rod: (A, B, r = 0.022, mat = 4) => K(A, B, r, r, 0.01, mat),
    box: (c, X, Y, hx, hy, hz, mat = 5) => push(3, c, X.clone().normalize(), Y.clone().normalize(), [hx, hy, hz], 0.01, mat),
    cyl: (c, eixo, h, r, mat = 2) => { const x = eixo.clone().normalize(), t = Math.abs(x.y) < 0.9 ? V(0, 1, 0) : V(1, 0, 0); push(2, c, x, t.addScaledVector(x, -t.dot(x)).normalize(), [h, r, 0.005], 0.01, mat); },
    cap: (A, B, r) => caps.push([A, B, r])
  }, jt, s);
  out.iP = P.clone().invert(); out.caps = caps; out.lens = lens; return out;
}

// enquadra o movimento inteiro: acha o alvo e a distância em que nada sai do quadro
function fit3(ex) {
  const yaw = 0, key = [ex.nome, yaw, W, H].join();
  if (F3.fitKey !== key) {
    const dir = V(...ex.cam).sub(V(...ex.tgt)).applyAxisAngle(V(0, 1, 0), yaw * D).normalize(), cf = dir.clone().negate();
    const cr = new THREE.Vector3().crossVectors(cf, V(0, 1, 0)).normalize(), cu = new THREE.Vector3().crossVectors(cr, cf), t = Math.tan(15 * D) * 0.95, tx = t * W / H;
    const pts = [0, 0.25, 0.5, 0.75, 1].flatMap(s => figure(ex, s)).flatMap(p => p.type === 1 ? [[p.pos, Math.max(p.size[1], p.size[2])], [p.pos.clone().addScaledVector(p.Y, p.size[0]), Math.max(p.size[1], p.size[2])]] : p.type === 3 ? SIDES.flatMap(a => SIDES.map(b => [p.pos.clone().addScaledVector(p.X, a * p.size[0]).addScaledVector(new THREE.Vector3().crossVectors(p.X, p.Y), b * p.size[2]), 0.03])) : p.type === 0 ? SIDES.map(a => [p.pos.clone().addScaledVector(p.Y, a * p.size[1] * 0.75), Math.max(p.size[0], p.size[2]) * 0.8]) : [[p.pos, p.size[1]]]);
    const span = (ax, tt) => { let hi = -1e9, lo = -1e9; for (const [p, r] of pts) { const x = p.dot(ax), z = p.dot(cf) * tt; hi = Math.max(hi, x + r - z); lo = Math.max(lo, -x + r - z); } return [(hi - lo) / 2, (hi + lo) / 2 / tt]; };
    const [mx, dx] = span(cr, tx), [my, dy] = span(cu, t), dist = Math.max(dx, dy); // distância da câmera à origem ao longo de -cf
    const cam = cr.clone().multiplyScalar(mx).addScaledVector(cu, my).addScaledVector(cf, -dist), z0 = V(...ex.tgt).dot(cf);
    F3.fit = { tg: cam.clone().addScaledVector(cf, z0 + dist), d: cf.clone().multiplyScalar(-(z0 + dist)) }; F3.fitKey = key;
  }
  return { tg: F3.fit.tg, d: F3.fit.d.clone().multiplyScalar(100 / (ex.zoom || 100)) };
}
function render3(ex, s) {
  if (!REST) REST = figure(REPOUSO, 0).lens;
  const { cv, gl, u } = F3, SS = W * H > 4e5 ? 2 : 3, w = W * SS, h = H * SS, f = figure(ex, s), N = f.length;
  if (cv.width !== w || cv.height !== h) { cv.width = w; cv.height = h; }
  const { tg, d } = fit3(ex);
  const cp = tg.clone().add(d), cf = d.clone().negate().normalize(), cr = new THREE.Vector3().crossVectors(cf, V(0, 1, 0)).normalize(), cu = new THREE.Vector3().crossVectors(cr, cf), tf = Math.tan(15 * D);
  const data = new Float32Array(N * 20);
  f.forEach((p, i) => data.set([p.pos.x, p.pos.y, p.pos.z, p.type, p.X.x, p.X.y, p.X.z, p.mat, p.Y.x, p.Y.y, p.Y.z, p.red, ...p.size, p.k, p.bend, p.fib, p.R, p.sho], i * 20));
  gl.activeTexture(gl.TEXTURE0); gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA32F, 5, N, 0, gl.RGBA, gl.FLOAT, data);
  // divide a tela em blocos e só envia a cada um os volumes que aparecem nele
  const TS = Math.max(40, Math.ceil(Math.max(w, h) / 40)), nx = Math.ceil(w / TS), ny = Math.ceil(h / TS), lists = Array.from({ length: nx * ny }, () => []);
  f.forEach((p, i) => {
    const v = p.pos.clone().sub(cp), z = v.dot(cf), q = h / 2 / tf / z, x = w / 2 + v.dot(cr) * q, y = h / 2 + v.dot(cu) * q, r = (p.R + 0.09) * h / 2 / tf / Math.max(0.1, z - p.R - 0.09);
    for (let b = Math.max(0, Math.floor((y - r) / TS)); b <= Math.min(ny - 1, Math.floor((y + r) / TS)); b++) for (let a = Math.max(0, Math.floor((x - r) / TS)); a <= Math.min(nx - 1, Math.floor((x + r) / TS)); a++) lists[b * nx + a].push(i);
  });
  const idx = new Float32Array(N * lists.length); lists.forEach((l, r) => idx.set(l, r * N));
  gl.activeTexture(gl.TEXTURE1); gl.texImage2D(gl.TEXTURE_2D, 0, gl.R32F, N, lists.length, 0, gl.RED, gl.FLOAT, idx);
  const v3 = (k, v) => gl.uniform3f(u(k), v.x, v.y, v.z);
  v3('cp', cp); v3('cr', cr); v3('cu', cu); v3('cf', cf); gl.uniform1f(u('tf'), tf); gl.uniform1f(u('tn'), TOON); gl.uniform1f(u('dist'), d.length()); gl.uniform2f(u('res'), w, h);
  for (const k of ['iP', 'iT1', 'iT2']) gl.uniformMatrix4fv(u(k), false, f[k].elements);
  const c = f.caps.slice(0, 28), sa = new Float32Array(112), sb = new Float32Array(112);
  c.forEach(([a, b, r], i) => { sa.set([a.x, a.y, a.z, r], i * 4); sb.set([b.x, b.y, b.z, r], i * 4); });
  gl.uniform4fv(u('sa'), sa); gl.uniform4fv(u('sb'), sb); gl.uniform1i(u('ns'), c.length);
  gl.viewport(0, 0, w, h); gl.disable(gl.SCISSOR_TEST); gl.uniform1i(u('ground'), 1); gl.drawArrays(gl.TRIANGLES, 0, 3);
  gl.enable(gl.SCISSOR_TEST); gl.uniform1i(u('ground'), 0);
  lists.forEach((l, r) => { if (!l.length) return; gl.scissor(r % nx * TS, Math.floor(r / nx) * TS, TS, TS); gl.uniform1i(u('row'), r); gl.uniform1i(u('n'), l.length); gl.drawArrays(gl.TRIANGLES, 0, 3); });
  return cv;
}
