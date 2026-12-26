import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import type { Mood } from '../../core/companion';

/**
 * The assistant's body: a small desk robot built from primitives. If MODEL_URL exists (a .glb made from the
 * character art), it replaces the primitives; the robot stays as the fallback when the file is missing.
 * Paper-white shell, ink visor with marker-yellow eyes and mouth, an antenna bulb that glows while it thinks.
 *
 * Every motion is a target the parts ease towards each frame (exponential follow), so a mood change
 * mid-gesture never jumps. Reduced motion: no idle loop; one frame is drawn when something changes.
 */
const C = { paper: 0xece6d8, ink: 0x10171b, marker: 0xf4d35e, coral: 0xee8a72, seam: 0xb9b2a3 };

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
  private hands: THREE.Mesh[] = [];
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
    this.camera.position.set(0, 0.25, 6.2);
    this.camera.lookAt(0, -0.1, 0);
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
    this.scene.add(new THREE.HemisphereLight(0xf6efe0, 0x18232a, 1.15));
    const key = new THREE.DirectionalLight(0xffe4b8, 2.1);       // warm desk lamp, upper right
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

  private build() {
    const paper = this.mat(C.paper, 0.5);
    const ink = this.mat(C.ink, 0.35, 0.2);

    // body: a soft capsule with a seam band and a small marker badge
    const body = new THREE.Mesh(new THREE.CapsuleGeometry(0.46, 0.34, 8, 32), paper);
    body.scale.set(1, 0.92, 0.86);
    body.position.y = -0.92;
    const band = new THREE.Mesh(new THREE.TorusGeometry(0.47, 0.018, 12, 64), this.mat(C.seam, 0.7));
    band.rotation.x = Math.PI / 2;
    band.scale.set(1, 0.86, 1);
    band.position.y = -0.82;
    const badge = new THREE.Mesh(new THREE.CircleGeometry(0.07, 32), this.glow(C.marker, 0.6));
    badge.position.set(0.16, -0.7, 0.41);
    badge.rotation.y = 0.32;
    const neck = new THREE.Mesh(new THREE.CylinderGeometry(0.12, 0.15, 0.16, 24), ink);
    neck.position.y = -0.42;
    this.root.add(body, band, badge, neck);

    // head: rounded shell, an ink visor set into the front, ear pods
    const shell = new THREE.Mesh(new THREE.SphereGeometry(0.66, 64, 40), paper);
    shell.scale.set(1.14, 0.9, 0.96);
    const visor = new THREE.Mesh(new THREE.SphereGeometry(0.6, 64, 40), this.mat(C.ink, 0.12, 0.35));
    visor.scale.set(1.02, 0.66, 0.62);
    visor.position.set(0, -0.02, 0.27);
    this.head.add(shell, visor);
    for (const side of [-1, 1]) {
      const ear = new THREE.Mesh(new THREE.CylinderGeometry(0.15, 0.15, 0.12, 32), ink);
      ear.rotation.z = Math.PI / 2;
      ear.position.set(side * 0.74, 0, 0);
      const ring = new THREE.Mesh(new THREE.TorusGeometry(0.1, 0.014, 10, 40), this.glow(C.marker, 0.5));
      ring.rotation.y = Math.PI / 2;
      ring.position.set(side * 0.81, 0, 0);
      this.head.add(ear, ring);
    }

    // face on the visor: two eyes, a mouth bar, faint cheeks
    const face = new THREE.Group();
    face.position.set(0, -0.02, 0.62);
    const eyeGeo = new THREE.CapsuleGeometry(0.06, 0.1, 6, 16);
    for (const side of [-1, 1]) {
      const eye = new THREE.Mesh(eyeGeo, this.glow(C.marker, 2.2));
      eye.position.set(side * 0.2, 0.06, 0);
      this.eyes.push(eye);
      const cheek = new THREE.Mesh(new THREE.CircleGeometry(0.06, 24),
        new THREE.MeshBasicMaterial({ color: C.coral, transparent: true, opacity: 0 }));
      cheek.position.set(side * 0.33, -0.08, -0.02);
      this.cheeks.push(cheek);
      face.add(eye, cheek);
    }
    this.mouth = new THREE.Mesh(new THREE.CapsuleGeometry(0.026, 0.12, 6, 12), this.glow(C.marker, 1.8));
    this.mouth.rotation.z = Math.PI / 2;
    this.mouth.position.set(0, -0.15, 0);
    face.add(this.mouth);
    this.head.add(face);

    // antenna with a bulb that lights the head while thinking
    const stalk = new THREE.Mesh(new THREE.CylinderGeometry(0.018, 0.024, 0.3, 12), ink);
    stalk.position.set(0.16, 0.68, 0);
    stalk.rotation.z = -0.25;
    this.bulb = new THREE.Mesh(new THREE.SphereGeometry(0.075, 24, 16), this.glow(C.marker, 0.6));
    this.bulb.position.set(0.2, 0.86, 0);
    this.bulbLight = new THREE.PointLight(C.marker, 0.3, 2.2, 2);
    this.bulbLight.position.copy(this.bulb.position);
    this.head.add(stalk, this.bulb, this.bulbLight);
    this.head.position.y = 0.18;
    this.root.add(this.head);

    // floating hands
    for (const side of [-1, 1]) {
      const hand = new THREE.Mesh(new THREE.SphereGeometry(0.13, 32, 20), paper);
      hand.scale.set(1, 1.1, 0.9);
      hand.position.set(side * 0.72, -0.95, 0.15);
      this.hands.push(hand);
      this.root.add(hand);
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

    // hands: drift idle, come together while thinking, gesture while talking, up when happy
    this.hands.forEach((h, i) => {
      const side = i === 0 ? -1 : 1;
      let x = side * 0.72, y = -0.95 + (still ? 0 : Math.sin(t * 1.7 + i) * 0.03), z = 0.15;
      if (m === 'thinking') { x = side * 0.32; y = -0.62; z = 0.5; }
      if (m === 'talking' && i === 1) { y += Math.sin(t * 3.1) * 0.12 + 0.12; x += 0.05; }
      if (m === 'happy') { y = -0.45 + s.hop; x = side * 0.82; }
      if (m === 'listening') { z = 0.3; }
      h.position.x = follow(h.position.x, x, 6 * k, dt);
      h.position.y = follow(h.position.y, y, 6 * k, dt);
      h.position.z = follow(h.position.z, z, 6 * k, dt);
    });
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
