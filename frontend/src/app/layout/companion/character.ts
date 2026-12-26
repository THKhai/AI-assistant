import * as THREE from 'three';
import { RoomEnvironment } from 'three/examples/jsm/environments/RoomEnvironment.js';
import type { Mood } from '../../core/companion';

/**
 * The assistant's body: Thursday, a "Mochi-Bot" cat. One soft cream blob (head and body overlap, no joints),
 * hovering above the floor; a glossy black visor whose LED face is drawn on a CanvasTexture; cyan-lined ears,
 * an amber crystal horn on a gold base, two round flaps (one waves), a short fat tail, a THURSDAY tag, and a
 * small cyan crystal floating by the waving flap. Lit by a RoomEnvironment PMREM, a hemisphere and a rim.
 *
 * Every motion is a target the parts ease towards each frame (exponential follow), so a mood change
 * mid-gesture never jumps. Reduced motion: no idle loop; one frame is drawn when something changes.
 */
const C = { cream: 0xefe9dc, teal: 0x1f7a78, visor: 0x111115, cyan: 0x00f0ff, cyanGlow: 0x00d2ff, gold: 0xe5a93c, amber: 0xffa800 };
const FLOOR = -1.62;
const FACE_W = 512, FACE_H = 328;   // ~square pixels on the visor patch

const follow = (cur: number, target: number, rate: number, dt: number) => cur + (target - cur) * (1 - Math.exp(-rate * dt));
type V3 = [number, number, number];

export class Character {
  private renderer: THREE.WebGLRenderer;
  private scene = new THREE.Scene();
  private camera = new THREE.PerspectiveCamera(28, 1, 0.1, 30);
  private timer = new THREE.Timer();
  private envTex?: THREE.Texture;
  private root = new THREE.Group();      // hovers and tilts
  private head = new THREE.Group();      // turns towards the pointer
  private flaps: THREE.Group[] = [];     // [lowered, waving], pivots at the shoulders
  private tail = new THREE.Group();
  private gem = new THREE.Group();
  private gemOrbit = new THREE.Group();
  private horn!: THREE.Mesh;
  private hornLight!: THREE.PointLight;
  private shadow!: THREE.Mesh;
  private face!: CanvasRenderingContext2D;
  private faceTex!: THREE.CanvasTexture;
  private faceKey = '';
  private mood: Mood = 'idle';
  private moodSince = 0;
  private pointer = new THREE.Vector2();
  private nextBlink = 2;
  private blinkUntil = 0;
  private frame = 0;
  private running = false;
  private disposed = false;
  // eased state
  private s = { yaw: 0, pitch: 0, tilt: 0, open: 1, lookX: 0, lookY: 0, talk: 0, happy: 0, blush: 0, glow: 0.35, hop: 0, wave: 0, raise: 0 };

  constructor(private canvas: HTMLCanvasElement, private reducedMotion: boolean) {
    this.renderer = new THREE.WebGLRenderer({ canvas, alpha: true, antialias: true, powerPreference: 'low-power' });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 1.5));
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.camera.position.set(0, 0.2, 6.9);
    this.camera.lookAt(0, -0.12, 0);

    const pmrem = new THREE.PMREMGenerator(this.renderer);
    const room = new RoomEnvironment();
    this.envTex = pmrem.fromScene(room, 0.04).texture;
    this.scene.environment = this.envTex;
    this.scene.environmentIntensity = 0.45;
    room.dispose();
    pmrem.dispose();
    this.scene.add(new THREE.HemisphereLight(0xffffff, 0xd6eef2, 0.5));
    const key = new THREE.DirectionalLight(0xfff1e0, 1.1);
    key.position.set(2.2, 3.4, 3.6);
    const rim = new THREE.DirectionalLight(0x7fe6ef, 1.2);           // cyan rim from behind
    rim.position.set(-2.6, 2, -3.2);
    this.scene.add(key, rim);

    this.build();
    this.scene.add(this.root);
  }

  private add(parent: THREE.Object3D, geo: THREE.BufferGeometry, mat: THREE.Material, pos: V3, rot: V3 = [0, 0, 0], scale?: V3) {
    const m = new THREE.Mesh(geo, mat);
    m.position.set(...pos);
    m.rotation.set(...rot);
    if (scale) m.scale.set(...scale);
    parent.add(m);
    return m;
  }

  private canvasTexture(w: number, h: number): [CanvasRenderingContext2D, THREE.CanvasTexture] {
    const c = document.createElement('canvas');
    c.width = w; c.height = h;
    const tex = new THREE.CanvasTexture(c);
    tex.colorSpace = THREE.SRGBColorSpace;
    return [c.getContext('2d')!, tex];
  }

  private build() {
    const cream = new THREE.MeshPhysicalMaterial({ color: C.cream, roughness: 0.42, clearcoat: 0.25, clearcoatRoughness: 0.35 });
    const visor = new THREE.MeshPhysicalMaterial({ color: C.visor, roughness: 0.08, metalness: 0.1, clearcoat: 0.5, clearcoatRoughness: 0.3, envMapIntensity: 0.45 });
    const teal = new THREE.MeshPhysicalMaterial({ color: C.teal, roughness: 0.4, clearcoat: 0.3 });
    const glowCyan = (e: number) => new THREE.MeshPhysicalMaterial({ color: C.cyan, emissive: C.cyanGlow, emissiveIntensity: e, roughness: 0.2, clearcoat: 1 });
    const cyan = new THREE.MeshStandardMaterial({ color: C.cyan, emissive: C.cyanGlow, emissiveIntensity: 1.5, roughness: 0.3 });
    const gold = new THREE.MeshStandardMaterial({ color: C.gold, metalness: 0.85, roughness: 0.25 });
    const crystal = (color: number, e: number) => new THREE.MeshPhysicalMaterial({
      color, emissive: color, emissiveIntensity: e, roughness: 0.05, clearcoat: 1, transparent: true, opacity: 0.95, flatShading: true });
    const add = this.add.bind(this);
    const sphere = new THREE.SphereGeometry(1, 64, 48);

    // body: a soft egg; the head overlaps it so the blob reads as one piece
    add(this.root, sphere, cream, [0, -0.78, 0], [0, 0, 0], [0.6, 0.66, 0.56]);

    // flaps: round buds pivoting at the shoulders (0 lowered, 1 waving)
    for (const side of [-1, 1]) {
      const pivot = new THREE.Group();
      pivot.position.set(side * 0.5, -0.62, 0.05);
      add(pivot, sphere, cream, [0, -0.2, 0], [0, 0, 0], [0.15, 0.27, 0.15]);
      this.flaps.push(pivot);
      this.root.add(pivot);
    }

    // tail: short, fat, curling up behind
    const curve = new THREE.CatmullRomCurve3([new THREE.Vector3(0, 0, 0), new THREE.Vector3(0.3, 0.02, -0.05), new THREE.Vector3(0.45, 0.28, -0.04)]);
    add(this.tail, new THREE.TubeGeometry(curve, 32, 0.1, 20), cream, [0, 0, 0]);
    for (const u of [0.38, 0.62]) {   // thin segment grooves
      const ring = add(this.tail, new THREE.TorusGeometry(0.1, 0.007, 8, 32), new THREE.MeshStandardMaterial({ color: 0xcfc6b2, roughness: 0.6 }),
        curve.getPoint(u).toArray() as V3);
      ring.quaternion.setFromUnitVectors(new THREE.Vector3(0, 0, 1), curve.getTangent(u));
    }
    add(this.tail, sphere, glowCyan(0.6), curve.getPoint(1).toArray() as V3, [0, 0, 0], [0.11, 0.115, 0.11]);
    this.tail.position.set(0.32, -1.15, -0.32);
    this.root.add(this.tail);

    // collar: a slim teal band with gold edges, hugging the body where the head meets it
    for (const [y, r, tube, mat] of [[-0.38, 0.482, 0.03, teal], [-0.35, 0.49, 0.009, gold], [-0.41, 0.478, 0.009, gold]] as const) {
      add(this.root, new THREE.TorusGeometry(r, tube, 12, 72), mat, [0, y, 0], [Math.PI / 2, 0, 0], [1, 0.935, 1]);
    }
    // THURSDAY tag: a hex plate with a thick gold rim, hung from the collar by a ring
    add(this.root, new THREE.TorusGeometry(0.032, 0.009, 8, 24), gold, [0, -0.43, 0.465], [0, Math.PI / 2, 0]);
    const tag = new THREE.Group();
    tag.position.set(0, -0.56, 0.535);
    tag.rotation.x = -0.32;
    add(tag, new THREE.CylinderGeometry(0.13, 0.13, 0.03, 6), crystal(0x9ff6ff, 0.2), [0, 0, 0], [Math.PI / 2, Math.PI / 2, 0], [1, 1, 0.68]);
    add(tag, new THREE.TorusGeometry(0.13, 0.016, 8, 6), gold, [0, 0, 0.004], [0, 0, 0], [1, 0.68, 1]);
    const [tg, tagTex] = this.canvasTexture(256, 96);
    tg.fillStyle = '#0b3d47';
    tg.font = '800 44px system-ui, sans-serif';
    tg.textAlign = 'center';
    tg.textBaseline = 'middle';
    tg.fillText('THURSDAY', 128, 50);
    tagTex.needsUpdate = true;
    tagTex.anisotropy = 4;
    add(tag, new THREE.PlaneGeometry(0.2, 0.075), new THREE.MeshBasicMaterial({ map: tagTex, transparent: true, depthWrite: false }), [0, 0, 0.018]);
    add(tag, new THREE.CylinderGeometry(0.006, 0.006, 0.05, 8), gold, [0, 0.105, -0.01]);   // link up to the ring
    this.root.add(tag);

    // head: helmet, ears with glowing inner, visor with the LED face, horn
    this.head.position.y = 0.12;
    add(this.head, sphere, cream, [0, 0, 0], [0, 0, 0], [0.74, 0.62, 0.66]);
    const earShape = (w: number, h: number) => {
      const sh = new THREE.Shape();
      sh.moveTo(-w, 0);
      sh.quadraticCurveTo(-w * 0.55, h * 0.55, -w * 0.12, h * 0.95);
      sh.quadraticCurveTo(0, h * 1.05, w * 0.12, h * 0.95);
      sh.quadraticCurveTo(w * 0.55, h * 0.55, w, 0);
      sh.quadraticCurveTo(0, -h * 0.08, -w, 0);
      return sh;
    };
    const ear = (w: number, h: number, depth: number, bevel: number) => {
      const g = new THREE.ExtrudeGeometry(earShape(w, h), { depth, bevelEnabled: true, bevelSize: bevel, bevelThickness: bevel, bevelSegments: 4, curveSegments: 16 });
      g.translate(0, 0, -depth / 2);
      return g;
    };
    const earGeo = ear(0.22, 0.42, 0.06, 0.035), rimGeo = ear(0.15, 0.3, 0.01, 0.012), liningGeo = ear(0.12, 0.25, 0.01, 0.01);
    const recess = new THREE.MeshStandardMaterial({ color: 0x0d3f46, roughness: 0.6 });
    for (const side of [-1, 1]) {
      const e = new THREE.Group();
      e.position.set(side * 0.42, 0.4, -0.02);
      e.rotation.set(-0.1, side * 0.28, side * -0.36);
      add(e, earGeo, cream, [0, 0, 0]);
      add(e, rimGeo, recess, [0, 0.03, 0.055]);        // dark recess around the lining reads as depth
      add(e, liningGeo, glowCyan(0.9), [0, 0.05, 0.062]);
      this.head.add(e);
    }
    const vis: V3 = [0, -0.04, 0.3];
    add(this.head, sphere, visor, vis, [0, 0, 0], [0.64, 0.47, 0.42]);
    [this.face, this.faceTex] = this.canvasTexture(FACE_W, FACE_H);
    add(this.head, new THREE.SphereGeometry(1, 48, 32, Math.PI / 2 - 1.3, 2.6, Math.PI / 2 - 1.2, 2.4),
      new THREE.MeshBasicMaterial({ map: this.faceTex, transparent: true, blending: THREE.AdditiveBlending, depthWrite: false, toneMapped: false }),
      vis, [0, 0, 0], [0.643, 0.473, 0.423]);
    add(this.head, new THREE.CylinderGeometry(0.1, 0.14, 0.07, 48), gold, [0, 0.6, 0.06], [-0.12, 0, 0]);
    add(this.head, new THREE.TorusGeometry(0.105, 0.02, 12, 48), gold, [0, 0.64, 0.065], [Math.PI / 2 - 0.12, 0, 0]);
    const hornProfile = [[0, 0], [0.085, 0.02], [0.1, 0.1], [0.075, 0.22], [0.035, 0.31], [0, 0.36]].map(([r, y]) => new THREE.Vector2(r, y));
    this.horn = add(this.head, new THREE.LatheGeometry(hornProfile, 7), new THREE.MeshPhysicalMaterial({
      color: C.amber, emissive: 0xff8a00, emissiveIntensity: 0.6, roughness: 0.06, metalness: 0.1, clearcoat: 1, ior: 1.7,
      transparent: true, opacity: 0.93, flatShading: true }), [0, 0.64, 0.065], [-0.12, 0.2, 0], [1.2, 1.25, 1.2]);
    this.hornLight = new THREE.PointLight(C.amber, 0.3, 2.2, 2);
    this.hornLight.position.set(0, 0.85, 0.25);
    this.head.add(this.hornLight);
    this.root.add(this.head);

    // floating cyan crystal by the waving flap: faceted shell, bright core, fine edges, two orbiting sparks
    const gemGeo = new THREE.OctahedronGeometry(0.1);
    add(this.gem, gemGeo, crystal(0x7ff4ff, 0.35), [0, 0, 0], [0, 0, 0], [0.8, 1.3, 0.8]);
    add(this.gem, new THREE.OctahedronGeometry(0.04), glowCyan(2.2), [0, 0, 0], [0, 0, 0], [0.8, 1.3, 0.8]);
    const edges = new THREE.LineSegments(new THREE.EdgesGeometry(gemGeo), new THREE.LineBasicMaterial({ color: 0xd8fbff }));
    edges.scale.set(0.8, 1.3, 0.8);
    this.gem.add(edges);
    for (const a of [0, Math.PI]) add(this.gemOrbit, new THREE.SphereGeometry(0.014, 10, 8), glowCyan(2), [Math.cos(a) * 0.2, 0, Math.sin(a) * 0.2]);
    this.gemOrbit.rotation.x = 0.35;
    this.gem.add(this.gemOrbit);
    this.gem.position.set(0.98, -0.05, 0.2);
    this.root.add(this.gem);

    // soft contact shadow on the floor; shrinks as the body rises
    const [sg, shTex] = this.canvasTexture(128, 64);
    const sgrad = sg.createRadialGradient(64, 32, 2, 64, 32, 60);
    sgrad.addColorStop(0, 'rgba(0,0,0,0.5)');
    sgrad.addColorStop(1, 'rgba(0,0,0,0)');
    sg.fillStyle = sgrad;
    sg.scale(1, 0.5);
    sg.fillRect(0, 0, 128, 128);
    shTex.needsUpdate = true;
    this.shadow = this.add(this.scene, new THREE.PlaneGeometry(1.6, 0.6),
      new THREE.MeshBasicMaterial({ map: shTex, transparent: true, depthWrite: false }), [0, FLOOR, 0], [-Math.PI / 2, 0, 0]);
  }

  /**
   * LED face: round eyes under a heavy slanted lid with a winged outer flick (poised, a little sassy),
   * arched brows, a small nose, three cheek dots; happy arcs, a talking mouth, blush. Redraws on change only.
   */
  private drawFace(open: number, lookX: number, lookY: number, talk: number, happy: boolean, blush: number) {
    const k = [open, lookX, lookY, talk, blush].map(v => v.toFixed(2)).join() + happy;
    if (k === this.faceKey) return;
    this.faceKey = k;
    const g = this.face;
    g.clearRect(0, 0, FACE_W, FACE_H);
    const ink = '#7ff4ff';
    g.lineCap = 'round';
    g.lineJoin = 'round';
    for (const side of [-1, 1]) {
      const cx = 256 + side * 92, cy = 158;
      const rx = 52, ry = 44;
      g.save();
      g.shadowColor = 'rgba(0,224,255,0.9)';
      g.shadowBlur = 18;
      g.strokeStyle = ink;
      g.fillStyle = ink;
      if (happy) {
        g.lineWidth = 9;
        g.beginPath();
        g.moveTo(cx - rx * 0.8, cy + 6);
        g.quadraticCurveTo(cx, cy - 36, cx + rx * 0.8, cy + 6);
        g.stroke();
      } else {
        // eye body, clipped to the almond, then erase above the lid (additive canvas: erased = black visor)
        const lidIn = cy - ry + (1 - open) * ry * 2 + 8, lidOut = cy - ry + (1 - open) * ry * 2 - 4;
        g.save();
        g.beginPath();
        g.ellipse(cx, cy, rx, ry, 0, 0, Math.PI * 2);
        g.clip();
        g.fillStyle = 'rgba(0,240,255,0.22)';
        g.fillRect(cx - rx, cy - ry, rx * 2, ry * 2);
        const ix = cx + lookX * 12, iy = cy + 4 + lookY * 8;
        g.fillStyle = ink;
        g.beginPath(); g.arc(ix, iy, 31, 0, Math.PI * 2); g.fill();
        g.fillStyle = '#063a44';
        g.beginPath(); g.arc(ix, iy, 14, 0, Math.PI * 2); g.fill();
        g.fillStyle = '#ffffff';
        g.beginPath(); g.arc(ix - side * 9, iy - 10, 6, 0, Math.PI * 2); g.fill();
        g.globalCompositeOperation = 'destination-out';
        g.beginPath();
        g.moveTo(cx - side * (rx + 2), lidIn);
        g.lineTo(cx + side * (rx + 2), lidOut);
        g.lineTo(cx + side * (rx + 2), cy - ry - 4);
        g.lineTo(cx - side * (rx + 2), cy - ry - 4);
        g.closePath();
        g.fill();
        g.restore();
        // lower rim, lid line with the winged flick
        g.lineWidth = 5;
        g.beginPath(); g.ellipse(cx, cy, rx, ry, 0, 0.15 * Math.PI, 0.85 * Math.PI); g.stroke();
        g.lineWidth = 7;
        g.beginPath();
        g.moveTo(cx - side * rx * 0.95, lidIn);
        g.lineTo(cx + side * rx, lidOut);
        g.lineTo(cx + side * (rx + 16), lidOut - 14);
        g.stroke();
      }
      // brow: thick, arched, inner end lower
      g.lineWidth = 7;
      g.beginPath();
      g.moveTo(cx - side * 34, cy - 66 - (happy ? 8 : 0));
      g.quadraticCurveTo(cx + side * 2, cy - 88 - (happy ? 8 : 0), cx + side * 46, cy - 72 - (happy ? 8 : 0));
      g.stroke();
      for (let i = 0; i < 3; i++) { g.beginPath(); g.arc(cx + side * (38 + i * 13), cy + 64 - i * 6, 4, 0, Math.PI * 2); g.fill(); }
      g.restore();
    }
    g.save();
    g.shadowColor = 'rgba(0,224,255,0.9)';
    g.shadowBlur = 14;
    g.fillStyle = ink;
    g.beginPath(); g.moveTo(244, 214); g.quadraticCurveTo(256, 210, 268, 214); g.quadraticCurveTo(262, 228, 256, 230); g.quadraticCurveTo(250, 228, 244, 214); g.fill();
    if (talk > 0.04) { g.beginPath(); g.ellipse(256, 252, 9 + talk * 6, 3 + talk * 11, 0, 0, Math.PI * 2); g.fill(); }
    g.restore();
    if (blush > 0.02) {
      g.fillStyle = `rgba(255,140,175,${(blush * 0.5).toFixed(2)})`;
      for (const side of [-1, 1]) { g.beginPath(); g.ellipse(256 + side * 120, 222, 28, 12, 0, 0, Math.PI * 2); g.fill(); }
    }
    this.faceTex.needsUpdate = true;
  }

  // ---- public API (unchanged) ---------------------------------------------------------------------------------
  setMood(mood: Mood) {
    if (mood === this.mood) return;
    this.mood = mood;
    this.moodSince = this.timer.getElapsed();
    if (this.reducedMotion) this.renderStill();
  }

  /** Pointer in -1..1 over the viewport; the head turns towards it. */
  setPointer(x: number, y: number) {
    this.pointer.set(Math.max(-1, Math.min(1, x)), Math.max(-1, Math.min(1, y)));
  }

  resize(width: number, height: number) {
    if (!width || !height) return;
    this.renderer.setSize(width, height, false);
    const aspect = width / height;
    this.camera.aspect = aspect;
    // the figure is ~0.8 wide per 1 tall: in a narrow box widen the vertical FOV so the gem stays in frame
    const fit = 0.8;
    this.camera.fov = aspect >= fit ? 28 : (2 * Math.atan(Math.tan((28 * Math.PI) / 360) * (fit / aspect)) * 180) / Math.PI;
    this.camera.updateProjectionMatrix();
    this.renderStill();
  }

  start() {
    if (this.running || this.disposed) return;
    if (this.reducedMotion) { this.renderStill(); return; }
    this.running = true;
    this.timer.reset();
    const loop = (now: number) => {
      if (!this.running) return;
      this.timer.update(now);
      this.tick(Math.min(this.timer.getDelta(), 0.05));
      this.renderer.render(this.scene, this.camera);
      this.frame = requestAnimationFrame(loop);
    };
    this.frame = requestAnimationFrame(loop);
  }

  stop() {
    this.running = false;
    cancelAnimationFrame(this.frame);
  }

  /** Frees every geometry, material and texture (face, tag, halo, shadow) and the PMREM env target. */
  dispose() {
    this.stop();
    this.disposed = true;
    const textures = new Set<THREE.Texture>();
    this.scene.traverse(o => {
      const m = o as THREE.Mesh;
      m.geometry?.dispose();
      const mat = m.material as THREE.Material | THREE.Material[] | undefined;
      for (const x of Array.isArray(mat) ? mat : mat ? [mat] : []) {
        for (const v of Object.values(x)) if ((v as THREE.Texture)?.isTexture) textures.add(v as THREE.Texture);
        x.dispose();
      }
    });
    textures.forEach(t => t.dispose());
    this.envTex?.dispose();
    this.scene.environment = null;
    this.timer.dispose();
    this.renderer.dispose();
  }

  /** Reduced motion: settle every part on its target, draw once. */
  private renderStill() {
    if (this.disposed) return;
    for (let i = 0; i < 40; i++) this.tick(0.05, true);
    this.renderer.render(this.scene, this.camera);
  }

  private tick(dt: number, still = false) {
    const t = this.timer.getElapsed();
    const s = this.s;
    const m = this.mood;
    const since = t - this.moodSince;

    // targets per mood
    let yaw = this.pointer.x * 0.4, pitch = -this.pointer.y * 0.16, tilt = 0;
    let open = 0.9, lookX = this.pointer.x, lookY = this.pointer.y * 0.6, talk = 0, happy = 0, blush = 0, glow = 0.35, hop = 0;
    let wave = 0.25, raise = 0.55;                        // waving flap: amplitude, height (0 down .. 1 up)
    if (m === 'listening') { open = 1; pitch -= 0.06; raise = 0.4; wave = 0.1; }
    if (m === 'thinking') { yaw = 0.25; pitch = 0.2; tilt = 0.12; open = 0.7; lookX = 0.7; lookY = -1; glow = 0.6 + 0.4 * Math.sin(t * 5); raise = 0.95; wave = 0; }
    if (m === 'talking') {
      talk = Math.abs(Math.sin(t * 13) * Math.sin(t * 7.3 + 1.1));   // two beats → uneven syllables
      pitch += Math.sin(t * 4.2) * 0.05; wave = 0.35; raise = 0.65;
    }
    if (m === 'happy') {
      happy = 1; blush = 0.6; glow = 0.8; wave = 0.6; raise = 1;
      hop = since < 0.9 ? Math.abs(Math.sin(since * Math.PI * 2.2)) * 0.2 * (1 - since / 0.9) : 0;
    }

    // blink: the lid drops for 120 ms every few seconds
    if (!still && t > this.nextBlink && m !== 'happy') {
      this.blinkUntil = t + 0.12;
      this.nextBlink = t + 2.4 + Math.random() * 3.6;
    }
    const k = still ? 60 : 1;
    s.yaw = follow(s.yaw, yaw, 4 * k, dt);
    s.pitch = follow(s.pitch, pitch, 4 * k, dt);
    s.tilt = follow(s.tilt, tilt, 3 * k, dt);
    s.open = t < this.blinkUntil ? 0.02 : follow(s.open, open, 14 * k, dt);
    s.lookX = follow(s.lookX, lookX, 6 * k, dt);
    s.lookY = follow(s.lookY, lookY, 6 * k, dt);
    s.talk = follow(s.talk, talk, 22 * k, dt);
    s.happy = follow(s.happy, happy, 10 * k, dt);
    s.blush = follow(s.blush, blush, 5 * k, dt);
    s.glow = follow(s.glow, glow, 6 * k, dt);
    s.hop = follow(s.hop, hop, 20 * k, dt);
    s.wave = follow(s.wave, wave, 4 * k, dt);
    s.raise = follow(s.raise, raise, 5 * k, dt);

    // hover: bob, slight lean, the floor shadow tightens as the body rises
    const bob = still ? 0 : Math.sin(t * 1.6) * 0.06;
    this.root.position.y = 0.06 + bob + s.hop;
    this.root.rotation.z = s.tilt + (still ? 0 : Math.sin(t * 0.8) * 0.03) - 0.04;
    this.root.rotation.x = still ? 0 : Math.sin(t * 1.6 + 1) * 0.02;
    const lift = this.root.position.y;
    this.shadow.scale.setScalar(1 - lift * 0.8);
    (this.shadow.material as THREE.MeshBasicMaterial).opacity = 1 - lift * 1.5;
    this.head.rotation.y = s.yaw * 0.7;
    this.head.rotation.x = -s.pitch;

    // flaps: index 0 rests low and swings a little, index 1 raises by the gem and waves
    const breathe = still ? 0 : Math.sin(t * 1.6) * 0.06;
    this.flaps[0].rotation.z = -0.55 + breathe;
    this.flaps[1].rotation.z = 0.6 + s.raise * 1.6 + (still ? 0 : Math.sin(t * 6) * s.wave);

    // tail wags (faster when happy); gem floats and turns; horn glows while thinking
    const wag = m === 'happy' ? 5 : 1.4;
    this.tail.rotation.y = still ? 0 : Math.sin(t * wag) * 0.3;
    this.tail.rotation.z = still ? 0 : Math.sin(t * wag * 0.6 + 1) * 0.1;
    this.gem.position.y = -0.05 + (still ? 0 : Math.sin(t * 1.3 + 2) * 0.07);
    this.gem.rotation.y = still ? 0.5 : t * 0.5;
    this.gemOrbit.rotation.y = still ? 0 : -t * 1.6;   // sparks circle against the gem's turn
    (this.horn.material as THREE.MeshStandardMaterial).emissiveIntensity = s.glow * 1.4;
    this.hornLight.intensity = s.glow * 0.8;

    this.drawFace(s.open, s.lookX, s.lookY, s.talk, s.happy > 0.5, s.blush);
  }
}

export function webglAvailable(): boolean {
  try {
    const c = document.createElement('canvas');
    return !!(window.WebGLRenderingContext && (c.getContext('webgl2') || c.getContext('webgl')));
  } catch {
    return false;
  }
}
