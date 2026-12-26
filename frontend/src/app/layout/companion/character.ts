import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import type { Mood } from '../../core/companion';

/**
 * The assistant's body: Thursday, a robot cat built from primitives (no model file needed). Ivory armour,
 * ink visor with cyan eyes, a gold crystal horn that glows while it thinks, crossed arms, a segmented tail and
 * a floating data cube. If MODEL_URL exists (a .glb made from the character art) it replaces the primitives.
 *
 * Every motion is a target the parts ease towards each frame (exponential follow), so a mood change
 * mid-gesture never jumps. Reduced motion: no idle loop; one frame is drawn when something changes.
 */
const C = {
  ivory: 0xf1ede4, ink: 0x07090b, dark: 0x22282d, teal: 0x1d6b5c, gold: 0xd7a13b,
  cyan: 0x5ee8ff, amber: 0xf5a21f, coral: 0xee8a72,
};

const MODEL_URL = 'companion/thursday.glb';   // frontend/public/companion/thursday.glb
const FLOOR = -1.62, MODEL_HEIGHT = 3.0;

const follow = (cur: number, target: number, rate: number, dt: number) => cur + (target - cur) * (1 - Math.exp(-rate * dt));

export class Character {
  private renderer: THREE.WebGLRenderer;
  private scene = new THREE.Scene();
  private camera = new THREE.PerspectiveCamera(28, 1, 0.1, 30);
  private timer = new THREE.Timer();
  private root = new THREE.Group();
  private head = new THREE.Group();
  private eyes: THREE.Mesh[] = [];
  private mouth!: THREE.Mesh;
  private bulb!: THREE.Mesh;
  private bulbLight!: THREE.PointLight;
  private hands: THREE.Object3D[] = [];
  private tail = new THREE.Group();
  private cube = new THREE.Group();
  private sparks: THREE.Mesh[] = [];
  private model?: THREE.Object3D;
  private cheeks: THREE.Mesh[] = [];
  private mood: Mood = 'idle';
  private moodSince = 0;
  private pointer = new THREE.Vector2();
  private nextBlink = 2;
  private blinkUntil = 0;
  private frame = 0;
  private running = false;
  private disposed = false;
  // eased state
  private s = { yaw: 0, pitch: 0, lean: 0, eyeH: 1, eyeW: 1, mouthW: 0.55, mouthH: 0.6, glow: 0.35, hop: 0, cheek: 0 };

  constructor(private canvas: HTMLCanvasElement, private reducedMotion: boolean) {
    this.renderer = new THREE.WebGLRenderer({ canvas, alpha: true, antialias: true, powerPreference: 'low-power' });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 1.5));
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1.05;
    this.camera.position.set(0, 0.3, 6.9);
    this.camera.lookAt(0, -0.05, 0);
    this.light();
    this.build();
    this.scene.add(this.root);
    void this.loadModel();
  }

  /** Swap the primitives for the .glb when it loads; any failure (404, SPA fallback HTML) keeps the robot. */
  private async loadModel() {
    let gltf;
    try { gltf = await new GLTFLoader().loadAsync(MODEL_URL); }
    catch { return; }
    if (this.disposed) return;
    const m = gltf.scene;
    // shortcut: unrigged mesh assumed (image-to-3D export); moods move the whole body. Use gltf.animations + AnimationMixer once the model is rigged.
    const box = new THREE.Box3().setFromObject(m);
    const size = box.getSize(new THREE.Vector3());
    const k = MODEL_HEIGHT / (size.y || 1);
    m.scale.setScalar(k);
    const c = box.getCenter(new THREE.Vector3());
    m.position.set(-c.x * k, FLOOR - box.min.y * k, -c.z * k);
    for (const o of [...this.root.children]) o.visible = false;
    this.model = new THREE.Group();
    this.model.add(m);
    this.root.add(this.model);
    this.renderStill();
  }

  private light() {
    this.scene.add(new THREE.HemisphereLight(0xffffff, 0x1a2a30, 1.2));
    const key = new THREE.DirectionalLight(0xfff3e4, 2.0);       // soft desk lamp, upper right
    key.position.set(2.6, 3.2, 3.5);
    this.scene.add(key);
    const rim = new THREE.DirectionalLight(0x8fb7d4, 1.2);       // cool night window behind, left
    rim.position.set(-3, 1.8, -2.5);
    this.scene.add(rim);
  }

  private mat(color: number, rough = 0.55, metal = 0): THREE.MeshStandardMaterial {
    return new THREE.MeshStandardMaterial({ color, roughness: rough, metalness: metal });
  }

  private glow(color: number, intensity = 1.6): THREE.MeshStandardMaterial {
    return new THREE.MeshStandardMaterial({ color, emissive: color, emissiveIntensity: intensity, roughness: 0.4 });
  }

  private crystal(color: number, intensity: number): THREE.MeshStandardMaterial {
    return new THREE.MeshStandardMaterial({ color, emissive: color, emissiveIntensity: intensity, roughness: 0.15, metalness: 0.1, flatShading: true });
  }

  private build() {
    const ivory = this.mat(C.ivory, 0.42);
    const dark = this.mat(C.dark, 0.5, 0.2);
    const teal = this.mat(C.teal, 0.45, 0.25);
    const gold = this.mat(C.gold, 0.3, 0.75);
    const cyan = this.glow(C.cyan, 1.1);
    const add = (parent: THREE.Object3D, geo: THREE.BufferGeometry, mat: THREE.Material,
                 pos: [number, number, number], rot: [number, number, number] = [0, 0, 0], scale?: [number, number, number]) => {
      const m = new THREE.Mesh(geo, mat);
      m.position.set(...pos);
      m.rotation.set(...rot);
      if (scale) m.scale.set(...scale);
      parent.add(m);
      return m;
    };

    // torso, belt, collar, shoulder pads, hex badge
    add(this.root, new THREE.CapsuleGeometry(0.34, 0.3, 8, 32), ivory, [0, -0.86, 0], [0, 0, 0], [1, 1, 0.84]);
    add(this.root, new THREE.TorusGeometry(0.33, 0.035, 10, 48), dark, [0, -1.04, 0], [Math.PI / 2, 0, 0], [1, 0.84, 1]);
    for (const side of [-1, 1]) add(this.root, new THREE.CapsuleGeometry(0.012, 0.22, 4, 8), cyan, [side * 0.19, -0.9, 0.27], [0, 0, side * 0.15]);
    add(this.root, new THREE.CylinderGeometry(0.2, 0.3, 0.16, 6), teal, [0, -0.4, 0], [0, Math.PI / 6, 0], [1, 1, 0.8]);
    add(this.root, new THREE.CylinderGeometry(0.31, 0.31, 0.03, 6), gold, [0, -0.47, 0], [0, Math.PI / 6, 0], [1, 1, 0.8]);
    for (const side of [-1, 1]) {
      add(this.root, new THREE.SphereGeometry(0.17, 24, 16), teal, [side * 0.36, -0.5, 0], [0, 0, side * -0.4], [1, 0.62, 0.95]);
      add(this.root, new THREE.TorusGeometry(0.15, 0.018, 8, 32), gold, [side * 0.37, -0.47, 0], [Math.PI / 2, 0, side * -0.4], [1, 0.95, 1]);
    }
    add(this.root, new THREE.CylinderGeometry(0.1, 0.1, 0.035, 6), this.mat(0x123f45, 0.3, 0.3), [0, -0.56, 0.31], [Math.PI / 2, 0, 0]);
    add(this.root, new THREE.TorusGeometry(0.068, 0.011, 6, 6), cyan, [0, -0.56, 0.33]);

    // upper arms down the sides; forearms crossed over the chest are the "hands" the moods move
    for (const side of [-1, 1]) {
      add(this.root, new THREE.CapsuleGeometry(0.1, 0.2, 6, 16), ivory, [side * 0.42, -0.68, 0.06], [0.3, 0, side * 0.25]);
      add(this.root, new THREE.TorusGeometry(0.085, 0.022, 8, 24), gold, [side * 0.44, -0.8, 0.14], [Math.PI / 2, 0, 0]);
    }
    for (const [i, side] of [[0, -1], [1, 1]] as const) {
      const arm = new THREE.Group();
      add(arm, new THREE.CapsuleGeometry(0.095, 0.4, 6, 16), ivory, [0, 0, 0], [0, 0, Math.PI / 2 + side * 0.12]);
      add(arm, new THREE.SphereGeometry(0.1, 20, 14), ivory, [side * -0.28, side * 0.03, 0.02]);
      add(arm, new THREE.CapsuleGeometry(0.01, 0.2, 4, 8), cyan, [0, 0.07, 0.07], [0, 0, Math.PI / 2 + side * 0.12]);
      arm.position.set(0, i === 0 ? -0.68 : -0.79, i === 0 ? 0.34 : 0.4);
      this.hands.push(arm);
      this.root.add(arm);
    }

    // legs, knee pads, paws
    for (const side of [-1, 1]) {
      add(this.root, new THREE.CapsuleGeometry(0.14, 0.2, 6, 16), ivory, [side * 0.2, -1.3, 0]);
      add(this.root, new THREE.BoxGeometry(0.17, 0.12, 0.08), teal, [side * 0.2, -1.33, 0.13]);
      add(this.root, new THREE.TorusGeometry(0.035, 0.012, 6, 16), gold, [side * 0.27, -1.33, 0.15]);
      add(this.root, new THREE.SphereGeometry(0.17, 24, 16), ivory, [side * 0.21, -1.54, 0.06], [0, 0, 0], [1, 0.52, 1.25]);
    }

    // tail: an ivory tube curling up behind, cyan rings at the joints, a glowing crystal tip
    const curve = new THREE.CatmullRomCurve3([
      new THREE.Vector3(0, 0, 0), new THREE.Vector3(0.3, -0.06, 0.02),
      new THREE.Vector3(0.58, 0.12, 0.05), new THREE.Vector3(0.7, 0.45, 0.06),
    ]);
    add(this.tail, new THREE.TubeGeometry(curve, 48, 0.075, 16), ivory, [0, 0, 0]);
    for (const u of [0.25, 0.5, 0.75]) {
      const ring = add(this.tail, new THREE.TorusGeometry(0.08, 0.014, 8, 24), cyan, curve.getPoint(u).toArray() as [number, number, number]);
      ring.quaternion.setFromUnitVectors(new THREE.Vector3(0, 0, 1), curve.getTangent(u));
    }
    const tip = add(this.tail, new THREE.ConeGeometry(0.11, 0.34, 5), this.crystal(C.cyan, 0.9), [0.72, 0.6, 0.06]);
    tip.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), curve.getTangent(1));
    this.tail.position.set(0.28, -1.08, -0.2);
    this.root.add(this.tail);

    // head: ivory helmet, ink visor, cat ears with cyan rings, side pods with fins
    add(this.head, new THREE.SphereGeometry(0.66, 64, 40), ivory, [0, 0, 0], [0, 0, 0], [1.1, 0.95, 1]);
    // visor: an ellipsoid bulging out of the helmet front; the oval outline is where the two surfaces meet
    add(this.head, new THREE.SphereGeometry(1, 64, 40), new THREE.MeshPhysicalMaterial({
      color: C.ink, roughness: 0.12, metalness: 0.3, clearcoat: 1, clearcoatRoughness: 0.08 }),
      [0, -0.06, 0.3], [0, 0, 0], [0.6, 0.42, 0.4]);
    for (const side of [-1, 1]) {
      add(this.head, new THREE.ConeGeometry(0.27, 0.46, 32), ivory, [side * 0.42, 0.6, -0.04], [0, 0, side * -0.42], [1, 1, 0.8]);
      add(this.head, new THREE.ConeGeometry(0.17, 0.32, 32), dark, [side * 0.42, 0.59, 0.1], [0, 0, side * -0.42], [1, 1, 0.45]);
      add(this.head, new THREE.TorusGeometry(0.07, 0.014, 8, 32), cyan, [side * 0.41, 0.55, 0.19], [0, 0, 0]);
      add(this.head, new THREE.CylinderGeometry(0.2, 0.2, 0.14, 32), teal, [side * 0.71, -0.02, 0], [0, 0, Math.PI / 2]);
      add(this.head, new THREE.TorusGeometry(0.17, 0.022, 10, 40), gold, [side * 0.78, -0.02, 0], [0, Math.PI / 2, 0]);
      add(this.head, new THREE.CircleGeometry(0.1, 32), cyan, [side * 0.79, -0.02, 0], [0, side * Math.PI / 2, 0]);
      add(this.head, new THREE.ConeGeometry(0.1, 0.46, 4), ivory, [side * 0.88, 0.2, -0.02], [0, Math.PI / 4, side * -0.55], [1, 1, 0.45]);
    }

    // face on the visor: almond eyes, stern brows, nose, whisker dots; mouth only shows while talking
    const face = new THREE.Group();
    face.position.set(0, -0.05, 0.69);
    const eyeGeo = new THREE.SphereGeometry(0.1, 24, 16);
    eyeGeo.scale(1.65, 0.78, 0.3);
    for (const side of [-1, 1]) {
      const eye = add(face, eyeGeo, this.glow(C.cyan, 1.2), [side * 0.21, 0.03, -0.03], [0, 0, side * 0.15]) as THREE.Mesh;
      this.eyes.push(eye);
      add(face, new THREE.CapsuleGeometry(0.012, 0.13, 4, 8), cyan, [side * 0.22, 0.17, -0.04], [0, 0, Math.PI / 2 + side * 0.3]);
      for (const k of [0, 1, 2]) add(face, new THREE.CircleGeometry(0.011, 10), cyan, [side * (0.36 + k * 0.035), -0.1 - k * 0.012, -0.06]);
      const cheek = add(face, new THREE.CircleGeometry(0.06, 24),
        new THREE.MeshBasicMaterial({ color: C.coral, transparent: true, opacity: 0 }), [side * 0.33, -0.12, -0.05]);
      this.cheeks.push(cheek);
    }
    add(face, new THREE.CircleGeometry(0.04, 3), cyan, [0, -0.1, 0], [0, 0, -Math.PI / 2]);
    this.mouth = add(face, new THREE.CapsuleGeometry(0.02, 0.1, 6, 12), cyan, [0, -0.19, -0.01], [0, 0, Math.PI / 2]);
    this.head.add(face);

    // gold crown and the amber crystal horn: it glows and lights the head while thinking
    add(this.head, new THREE.CylinderGeometry(0.12, 0.17, 0.08, 6), gold, [0, 0.62, 0.14], [-0.2, 0, 0]);
    this.bulb = add(this.head, new THREE.OctahedronGeometry(0.18), this.crystal(C.amber, 0.3), [0, 0.9, 0.12], [-0.1, 0.35, 0], [0.8, 2.1, 0.62]);
    this.bulbLight = new THREE.PointLight(C.amber, 0.3, 2.4, 2);
    this.bulbLight.position.set(0, 0.95, 0.25);
    this.head.add(this.bulbLight);
    this.head.position.y = 0.3;
    this.root.add(this.head);

    // floating data cube in an orbit ring, and a few crystal sparks
    add(this.cube, new THREE.BoxGeometry(0.22, 0.22, 0.22), new THREE.MeshStandardMaterial({
      color: C.cyan, emissive: C.cyan, emissiveIntensity: 0.5, transparent: true, opacity: 0.45, roughness: 0.1 }), [0, 0, 0]);
    const edges = new THREE.LineSegments(new THREE.EdgesGeometry(new THREE.BoxGeometry(0.22, 0.22, 0.22)),
      new THREE.LineBasicMaterial({ color: 0xc8f7ff }));
    this.cube.add(edges);
    add(this.cube, new THREE.TorusGeometry(0.24, 0.006, 6, 64), cyan, [0, 0, 0], [Math.PI / 2 - 0.3, 0, 0.2], [1.35, 1, 1]);
    this.cube.position.set(-1.0, -0.4, 0.1);
    this.root.add(this.cube);
    for (const [x, y, z, c] of [[-1.15, 0.25, 0, C.cyan], [-0.75, -1.05, 0.2, C.cyan], [0.95, 0.35, 0, 0x3fd6a4], [1.05, -0.95, 0.1, 0x3fd6a4]] as const) {
      this.sparks.push(add(this.scene, new THREE.OctahedronGeometry(0.05), this.glow(c, 1.4), [x, y, z], [0, 0, 0], [0.7, 1.2, 0.7]));
    }

    // soft contact shadow
    const tex = this.shadowTexture();
    const shadow = new THREE.Mesh(new THREE.PlaneGeometry(1.9, 0.7),
      new THREE.MeshBasicMaterial({ map: tex, transparent: true, depthWrite: false }));
    shadow.rotation.x = -Math.PI / 2;
    shadow.position.y = -1.62;
    this.scene.add(shadow);
  }

  private shadowTexture(): THREE.Texture {
    const c = document.createElement('canvas');
    c.width = 128; c.height = 64;
    const g = c.getContext('2d')!;
    const grad = g.createRadialGradient(64, 32, 2, 64, 32, 60);
    grad.addColorStop(0, 'rgba(0,0,0,0.55)');
    grad.addColorStop(1, 'rgba(0,0,0,0)');
    g.fillStyle = grad;
    g.scale(1, 0.5);
    g.fillRect(0, 0, 128, 128);
    return new THREE.CanvasTexture(c);
  }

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
    // the body is ~0.8 wide per 1 tall: in a narrow box widen the vertical FOV so the hands stay in frame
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

  dispose() {
    this.stop();
    this.disposed = true;
    this.scene.traverse(o => {
      const m = o as THREE.Mesh;
      m.geometry?.dispose();
      const mat = m.material as THREE.Material | THREE.Material[] | undefined;
      (Array.isArray(mat) ? mat : mat ? [mat] : []).forEach(x => x.dispose());
    });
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
    const since = t - this.moodSince;
    const m = this.mood;

    // targets per mood
    let yaw = this.pointer.x * 0.38, pitch = -this.pointer.y * 0.18, lean = 0;
    let eyeH = 1, eyeW = 1, mouthW = 0.55, mouthH = 0.6, glow = 0.35, hop = 0, cheek = 0;
    if (m === 'listening') { lean = 0.1; eyeH = 1.18; eyeW = 1.1; mouthW = 0.4; }
    if (m === 'thinking') {
      yaw = 0.3; pitch = 0.22; eyeH = 0.8; mouthW = 0.35; mouthH = 0.5;
      glow = 0.6 + 0.4 * Math.sin(t * 5);
    }
    if (m === 'talking') {
      const syll = Math.abs(Math.sin(t * 13.0) * Math.sin(t * 7.3 + 1.1));   // two beats → uneven syllables
      mouthW = 0.7 + syll * 0.35; mouthH = 0.8 + syll * 2.4;
      pitch += Math.sin(t * 4.2) * 0.05;
    }
    if (m === 'happy') {
      eyeH = 0.32; eyeW = 1.25; mouthW = 1.1; mouthH = 1.1; cheek = 0.55; glow = 0.8;
      hop = since < 0.9 ? Math.abs(Math.sin(since * Math.PI * 2.2)) * 0.18 * (1 - since / 0.9) : 0;
    }

    // blink (not while happy: the eyes are already arcs)
    if (!still && t > this.nextBlink && m !== 'happy') {
      this.blinkUntil = t + 0.12;
      this.nextBlink = t + 2.4 + Math.random() * 3.6;
    }
    const blinking = t < this.blinkUntil;

    const k = still ? 60 : 1;
    s.yaw = follow(s.yaw, yaw, 4 * k, dt);
    s.pitch = follow(s.pitch, pitch, 4 * k, dt);
    s.lean = follow(s.lean, lean, 3 * k, dt);
    s.eyeH = blinking ? 0.08 : follow(s.eyeH, eyeH, 14 * k, dt);
    s.eyeW = follow(s.eyeW, eyeW, 10 * k, dt);
    s.mouthW = follow(s.mouthW, mouthW, 18 * k, dt);
    s.mouthH = follow(s.mouthH, mouthH, 22 * k, dt);
    s.glow = follow(s.glow, glow, 6 * k, dt);
    s.hop = follow(s.hop, hop, 20 * k, dt);
    s.cheek = follow(s.cheek, cheek, 5 * k, dt);

    const bob = still ? 0 : Math.sin(t * 1.7) * 0.045;
    this.root.position.y = bob + s.hop;
    this.root.rotation.x = s.lean;
    this.root.rotation.z = still ? 0 : Math.sin(t * 0.9) * 0.015;
    this.head.rotation.y = s.yaw;
    this.head.rotation.x = -s.pitch;
    this.head.rotation.z = m === 'thinking' ? 0.08 : 0;
    if (this.model) {
      // whole body turns (less than a head would) and breathes; talking adds a small syllable pulse
      this.model.rotation.y = s.yaw * 0.6;
      this.model.rotation.x = -s.pitch * 0.4;
      this.model.rotation.z = m === 'thinking' ? 0.06 : 0;
      this.model.scale.y = 1 + (m === 'talking' ? (s.mouthH - 0.8) * 0.012 : 0);
    }
    for (const e of this.eyes) e.scale.set(s.eyeW, s.eyeH, 1);
    this.mouth.scale.set(s.mouthH, s.mouthW, 1);     // capsule lies on its side: x = height, y = width
    (this.bulb.material as THREE.MeshStandardMaterial).emissiveIntensity = s.glow * 2;
    this.bulbLight.intensity = s.glow * 0.8;
    for (const c of this.cheeks) (c.material as THREE.MeshBasicMaterial).opacity = s.cheek;

    this.mouth.visible = m === 'talking' || m === 'happy';

    // forearms: crossed at rest, the top one lifts to the chin while thinking, gestures while talking, both up when happy
    this.hands.forEach((h, i) => {
      let x = 0, y = i === 0 ? -0.68 : -0.79, z = i === 0 ? 0.34 : 0.4;
      if (m === 'thinking' && i === 0) { x = 0.12; y = -0.5; z = 0.42; }
      if (m === 'talking' && i === 0) { y += Math.sin(t * 3.1) * 0.05 + 0.04; }
      if (m === 'happy') { y += 0.14 + s.hop; }
      if (m === 'listening') { z += 0.04; }
      h.position.x = follow(h.position.x, x, 6 * k, dt);
      h.position.y = follow(h.position.y, y, 6 * k, dt);
      h.position.z = follow(h.position.z, z, 6 * k, dt);
    });

    // tail sways (faster when happy), cube spins and floats, sparks turn
    const wag = m === 'happy' ? 4.5 : 1.3;
    this.tail.rotation.y = still ? 0 : Math.sin(t * wag) * 0.25;
    this.tail.rotation.z = still ? 0 : Math.sin(t * wag * 0.7 + 1) * 0.08;
    this.cube.rotation.y = still ? 0.6 : t * 0.8;
    this.cube.rotation.x = still ? 0.4 : t * 0.5;
    this.cube.position.y = -0.4 + (still ? 0 : Math.sin(t * 1.3 + 2) * 0.06);
    if (!still) this.sparks.forEach((p, i) => { p.rotation.y = t * (0.8 + i * 0.3); });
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
