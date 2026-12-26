import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { RoomEnvironment } from 'three/examples/jsm/environments/RoomEnvironment.js';
import { RoundedBoxGeometry } from 'three/examples/jsm/geometries/RoundedBoxGeometry.js';
import type { Mood } from '../../core/companion';

/**
 * The assistant's body: Thursday, a robot cat built from primitives (no model file needed).
 * Powder-coated ivory armour (clearcoat), metal gold trim, translucent crystals, a two-layer face:
 * an LED screen drawn on a CanvasTexture under a thin curved glass. Lit by a RoomEnvironment PMREM plus
 * hemisphere, soft-shadow key and a cyan rim. If MODEL_URL exists (a .glb) it replaces the primitives.
 *
 * Every motion is a target the parts ease towards each frame (exponential follow), so a mood change
 * mid-gesture never jumps. Reduced motion: no idle loop; one frame is drawn when something changes.
 */
const C = {
  ivory: 0xf1ede4, ink: 0x05080a, dark: 0x22282d, teal: 0x15584b, gold: 0xd7a13b,
  cyan: 0x5ee8ff, amber: 0xf5a21f,
};
const MODEL_URL = 'companion/thursday.glb';   // frontend/public/companion/thursday.glb
const FLOOR = -1.62, MODEL_HEIGHT = 3.0;
const SHOW_CUBE = true;                       // the floating data cube on the left
// face canvas: its pixels are about square on the visor (patch is ~1.56 x 1.0 world units)
const FACE_W = 512, FACE_H = 328;

const follow = (cur: number, target: number, rate: number, dt: number) => cur + (target - cur) * (1 - Math.exp(-rate * dt));
type V3 = [number, number, number];

export class Character {
  private renderer: THREE.WebGLRenderer;
  private scene = new THREE.Scene();
  private camera = new THREE.PerspectiveCamera(28, 1, 0.1, 30);
  private timer = new THREE.Timer();
  private envTex?: THREE.Texture;
  private key!: THREE.DirectionalLight;
  private root = new THREE.Group();
  private head = new THREE.Group();
  private face!: CanvasRenderingContext2D;
  private faceTex!: THREE.CanvasTexture;
  private faceKey = '';
  private bulb!: THREE.Mesh;
  private bulbLight!: THREE.PointLight;
  private hands: THREE.Group[] = [];          // arm pivots at the shoulders
  private tail = new THREE.Group();
  private cube = new THREE.Group();
  private sparks: THREE.Mesh[] = [];
  private model?: THREE.Object3D;
  private mood: Mood = 'idle';
  private moodSince = 0;
  private pointer = new THREE.Vector2();
  private nextBlink = 2;
  private blinkUntil = 0;
  private frame = 0;
  private running = false;
  private disposed = false;
  // eased state
  private s = { yaw: 0, pitch: 0, lean: 0, eyeH: 1, eyeW: 1, mouthW: 0.55, mouthH: 0.6, glow: 0.35, hop: 0, cheek: 0, happy: 0, lookY: 0 };

  constructor(private canvas: HTMLCanvasElement, private reducedMotion: boolean) {
    this.renderer = new THREE.WebGLRenderer({ canvas, alpha: true, antialias: true, powerPreference: 'low-power' });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 1.5));
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1.0;
    // soft shadows cost a depth pass per frame: off on touch devices
    this.renderer.shadowMap.enabled = !window.matchMedia?.('(pointer: coarse)').matches;
    this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    this.camera.position.set(0, 0.3, 6.9);
    this.camera.lookAt(0, -0.05, 0);
    this.environment();
    this.light();
    this.build();
    this.scene.add(this.root);
    void this.loadModel();
  }

  /** Reflections for the clearcoat, metal and glass, without an HDRI file. */
  private environment() {
    const pmrem = new THREE.PMREMGenerator(this.renderer);
    const room = new RoomEnvironment();
    this.envTex = pmrem.fromScene(room, 0.04).texture;
    this.scene.environment = this.envTex;
    this.scene.environmentIntensity = 0.55;   // reflections, not a second key light
    room.dispose();
    pmrem.dispose();
  }

  private light() {
    this.scene.add(new THREE.HemisphereLight(0xffffff, 0xcfeef4, 0.55));   // lifts the shade under the chin
    this.key = new THREE.DirectionalLight(0xfff6ea, 1.45);                   // soft key, upper right
    this.key.position.set(2.4, 3.6, 3.4);
    this.key.castShadow = true;
    this.key.shadow.mapSize.set(1024, 1024);
    Object.assign(this.key.shadow.camera, { left: -1.8, right: 1.8, top: 2, bottom: -2, near: 1, far: 10 });
    this.key.shadow.bias = -0.0006;
    this.key.shadow.normalBias = 0.02;
    this.scene.add(this.key);
    const rim = new THREE.DirectionalLight(0x7fe6ef, 1.4);                  // cyan rim from behind, separates the outline
    rim.position.set(-2.6, 2.0, -3.2);
    this.scene.add(rim);
  }

  // ---- materials ----------------------------------------------------------------------------------------------
  private armour(color: number): THREE.MeshPhysicalMaterial {
    return new THREE.MeshPhysicalMaterial({ color, roughness: 0.38, metalness: 0, clearcoat: 0.45, clearcoatRoughness: 0.25 });
  }
  private metal(color: number): THREE.MeshStandardMaterial {
    return new THREE.MeshStandardMaterial({ color, roughness: 0.22, metalness: 0.95 });
  }
  private glow(color: number, intensity = 1.1): THREE.MeshStandardMaterial {
    return new THREE.MeshStandardMaterial({ color, emissive: color, emissiveIntensity: intensity, roughness: 0.4 });
  }
  /** Translucent, faintly lit from inside. transparent + emissive, not transmission: no extra render pass. */
  private crystal(color: number, intensity: number): THREE.MeshPhysicalMaterial {
    return new THREE.MeshPhysicalMaterial({
      color, emissive: color, emissiveIntensity: intensity, roughness: 0.05, metalness: 0, ior: 1.6,
      clearcoat: 1, transparent: true, opacity: 0.86, flatShading: true,
    });
  }

  private add(parent: THREE.Object3D, geo: THREE.BufferGeometry, mat: THREE.Material, pos: V3, rot: V3 = [0, 0, 0], scale?: V3) {
    const m = new THREE.Mesh(geo, mat);
    m.position.set(...pos);
    m.rotation.set(...rot);
    if (scale) m.scale.set(...scale);
    parent.add(m);
    return m;
  }

  /** A ring around a curve at u, facing along it. */
  private ringOn(parent: THREE.Object3D, curve: THREE.Curve<THREE.Vector3>, u: number, r: number, tube: number, mat: THREE.Material) {
    const ring = this.add(parent, new THREE.TorusGeometry(r, tube, 8, 28), mat, curve.getPoint(u).toArray() as V3);
    ring.quaternion.setFromUnitVectors(new THREE.Vector3(0, 0, 1), curve.getTangent(u));
    return ring;
  }

  // ---- body ---------------------------------------------------------------------------------------------------
  private build() {
    const ivory = this.armour(C.ivory);
    const teal = this.armour(C.teal);
    const dark = new THREE.MeshStandardMaterial({ color: C.dark, roughness: 0.5, metalness: 0.3 });
    const gold = this.metal(C.gold);
    const cyan = this.glow(C.cyan);
    const add = this.add.bind(this);

    // torso, belt, collar, shoulder pads, hex badge
    add(this.root, new THREE.CapsuleGeometry(0.34, 0.3, 10, 32), ivory, [0, -0.86, 0], [0, 0, 0], [1, 1, 0.84]);
    add(this.root, new THREE.TorusGeometry(0.33, 0.035, 12, 48), dark, [0, -1.04, 0], [Math.PI / 2, 0, 0], [1, 0.84, 1]);
    for (const side of [-1, 1]) add(this.root, new THREE.CapsuleGeometry(0.011, 0.2, 4, 8), cyan, [side * 0.19, -0.94, 0.27], [0, 0, side * 0.15]);
    add(this.root, new THREE.CylinderGeometry(0.2, 0.3, 0.16, 6), teal, [0, -0.4, 0], [0, Math.PI / 6, 0], [1, 1, 0.8]);
    add(this.root, new THREE.CylinderGeometry(0.31, 0.31, 0.03, 6), gold, [0, -0.47, 0], [0, Math.PI / 6, 0], [1, 1, 0.8]);
    for (const side of [-1, 1]) {
      add(this.root, new THREE.SphereGeometry(0.17, 32, 20), teal, [side * 0.37, -0.5, 0], [0, 0, side * -0.4], [1, 0.62, 0.95]);
      add(this.root, new THREE.TorusGeometry(0.15, 0.016, 10, 40), gold, [side * 0.38, -0.47, 0], [Math.PI / 2, 0, side * -0.4], [1, 0.95, 1]);
    }
    // badge: a slim hex plate with a gold bezel and a cyan glyph
    add(this.root, new THREE.CylinderGeometry(0.095, 0.095, 0.03, 6), this.armour(0x123f45), [0, -0.56, 0.3], [Math.PI / 2, 0, 0]);
    add(this.root, new THREE.TorusGeometry(0.095, 0.009, 6, 6), gold, [0, -0.56, 0.315], [0, 0, Math.PI / 6]);
    add(this.root, new THREE.TorusGeometry(0.05, 0.008, 6, 6), cyan, [0, -0.56, 0.32], [0, 0, Math.PI / 6]);

    this.arms(ivory, gold, cyan);

    // legs, rounded knee pads, paws
    for (const side of [-1, 1]) {
      add(this.root, new THREE.CapsuleGeometry(0.14, 0.2, 8, 20), ivory, [side * 0.2, -1.3, 0]);
      add(this.root, new RoundedBoxGeometry(0.18, 0.13, 0.09, 3, 0.035), teal, [side * 0.2, -1.33, 0.12]);
      add(this.root, new THREE.TorusGeometry(0.03, 0.01, 6, 16), gold, [side * 0.27, -1.33, 0.165]);
      add(this.root, new THREE.SphereGeometry(0.17, 32, 20), ivory, [side * 0.21, -1.54, 0.06], [0, 0, 0], [1, 0.52, 1.25]);
    }

    this.buildTail(ivory, dark, cyan);
    this.buildHead(ivory, teal, dark, gold, cyan);
    if (SHOW_CUBE) this.buildCube(gold);
    for (const [x, y, z, c] of [[-1.15, 0.25, 0, C.cyan], [-0.75, -1.05, 0.2, C.cyan], [0.95, 0.35, 0, 0x3fd6a4], [1.05, -0.95, 0.1, 0x3fd6a4]] as const) {
      this.sparks.push(add(this.scene, new THREE.OctahedronGeometry(0.05), this.glow(c, 1.4), [x, y, z], [0, 0, 0], [0.7, 1.2, 0.7]));
    }

    // opaque armour casts and takes the soft key shadow; glows, glass and crystals do not
    this.root.traverse(o => {
      const m = o as THREE.Mesh;
      const mat = m.material as THREE.MeshStandardMaterial | undefined;
      if (m.isMesh && mat && !mat.transparent && !(mat.emissiveIntensity > 0)) { m.castShadow = true; m.receiveShadow = true; }
    });

    // soft contact shadow
    const shadow = new THREE.Mesh(new THREE.PlaneGeometry(1.9, 0.7),
      new THREE.MeshBasicMaterial({ map: this.shadowTexture(), transparent: true, depthWrite: false }));
    shadow.rotation.x = -Math.PI / 2;
    shadow.position.y = FLOOR;
    this.scene.add(shadow);
  }

  /** Crossed arms: one smooth tube per arm, shoulder > elbow > across the chest, hugging the torso front. */
  private arms(ivory: THREE.Material, gold: THREE.Material, cyan: THREE.Material) {
    const paths: V3[][] = [
      // top arm: right shoulder, across to the left side
      [[0.4, -0.52, 0.02], [0.45, -0.79, 0.15], [0.2, -0.71, 0.37], [-0.16, -0.67, 0.35]],
      // lower arm: left shoulder, across to the right side
      [[-0.4, -0.52, 0.02], [-0.45, -0.83, 0.15], [-0.2, -0.83, 0.39], [0.16, -0.79, 0.39]],
    ];
    for (const pts of paths) {
      const pivot = new THREE.Group();
      pivot.position.set(...pts[0]);
      const local = pts.map(p => new THREE.Vector3(p[0] - pts[0][0], p[1] - pts[0][1], p[2] - pts[0][2]));
      const curve = new THREE.CatmullRomCurve3(local, false, 'centripetal');
      this.add(pivot, new THREE.TubeGeometry(curve, 48, 0.092, 16), ivory, [0, 0, 0]);
      this.add(pivot, new THREE.SphereGeometry(0.092, 20, 14), ivory, [0, 0, 0]);
      const end = curve.getPoint(1);
      this.add(pivot, new THREE.SphereGeometry(0.105, 24, 16), ivory, end.toArray() as V3, [0, 0, 0], [1, 0.95, 1.05]);   // fist
      this.ringOn(pivot, curve, 0.36, 0.093, 0.02, gold);    // elbow joint
      this.ringOn(pivot, curve, 0.86, 0.094, 0.008, cyan);   // wrist light
      this.hands.push(pivot);
      this.root.add(pivot);
    }
  }

  /** Tail: a dark core with tapering ivory pods, cyan joints, a rounded crystal tip. */
  private buildTail(ivory: THREE.Material, dark: THREE.Material, cyan: THREE.Material) {
    const curve = new THREE.CatmullRomCurve3([
      new THREE.Vector3(0, 0, 0), new THREE.Vector3(0.3, -0.06, 0.02),
      new THREE.Vector3(0.58, 0.12, 0.05), new THREE.Vector3(0.7, 0.45, 0.06),
    ]);
    this.add(this.tail, new THREE.TubeGeometry(curve, 48, 0.05, 12), dark, [0, 0, 0]);
    const n = 6, len = curve.getLength() / n;
    const pod = new THREE.SphereGeometry(1, 24, 16);
    for (let i = 0; i < n; i++) {
      const u = (i + 0.5) / n;
      const r = 0.088 - i * 0.007;
      const m = this.add(this.tail, pod, ivory, curve.getPoint(u).toArray() as V3, [0, 0, 0], [r, len * 0.6, r]);
      m.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), curve.getTangent(u));
      if (i > 0) this.ringOn(this.tail, curve, i / n, r + 0.004, 0.009, cyan);
    }
    const tipDir = curve.getTangent(1);
    const tip = this.add(this.tail, new THREE.OctahedronGeometry(1, 1), this.crystal(C.cyan, 0.7),
      curve.getPoint(1).addScaledVector(tipDir, 0.1).toArray() as V3, [0, 0, 0], [0.085, 0.2, 0.07]);
    tip.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), tipDir);
    this.tail.position.set(0.28, -1.08, -0.2);
    this.root.add(this.tail);
  }

  private buildHead(ivory: THREE.Material, teal: THREE.Material, dark: THREE.Material, gold: THREE.Material, cyan: THREE.Material) {
    const add = this.add.bind(this);
    add(this.head, new THREE.SphereGeometry(0.66, 64, 48), ivory, [0, 0, 0], [0, 0, 0], [1.1, 0.95, 1]);
    for (const side of [-1, 1]) {
      add(this.head, new THREE.ConeGeometry(0.27, 0.46, 32), ivory, [side * 0.42, 0.6, -0.04], [0, 0, side * -0.42], [1, 1, 0.8]);
      add(this.head, new THREE.ConeGeometry(0.17, 0.32, 32), dark, [side * 0.42, 0.59, 0.1], [0, 0, side * -0.42], [1, 1, 0.45]);
      add(this.head, new THREE.TorusGeometry(0.07, 0.014, 8, 32), cyan, [side * 0.41, 0.55, 0.19]);
      add(this.head, new THREE.CylinderGeometry(0.2, 0.2, 0.14, 40), teal, [side * 0.71, -0.02, 0], [0, 0, Math.PI / 2]);
      add(this.head, new THREE.TorusGeometry(0.17, 0.022, 12, 48), gold, [side * 0.78, -0.02, 0], [0, Math.PI / 2, 0]);
      add(this.head, new THREE.CircleGeometry(0.1, 32), cyan, [side * 0.79, -0.02, 0], [0, side * Math.PI / 2, 0]);
      add(this.head, new THREE.ConeGeometry(0.1, 0.46, 4), ivory, [side * 0.88, 0.2, -0.02], [0, Math.PI / 4, side * -0.55], [1, 1, 0.45]);
    }

    // face, three layers sharing one ellipsoid frame (it bulges out of the helmet front; the oval outline is
    // where the surfaces meet): matte black screen, the LED canvas on a patch over it, thin curved glass on top
    const vis: V3 = [0, -0.06, 0.3];
    add(this.head, new THREE.SphereGeometry(1, 64, 40), new THREE.MeshPhysicalMaterial({ color: C.ink, roughness: 0.35, metalness: 0.2 }),
      vis, [0, 0, 0], [0.6, 0.42, 0.4]);
    const cv = document.createElement('canvas');
    cv.width = FACE_W; cv.height = FACE_H;
    this.face = cv.getContext('2d')!;
    this.faceTex = new THREE.CanvasTexture(cv);
    this.faceTex.colorSpace = THREE.SRGBColorSpace;
    this.faceTex.anisotropy = 4;
    add(this.head, new THREE.SphereGeometry(1, 48, 32, Math.PI / 2 - 1.3, 2.6, Math.PI / 2 - 1.2, 2.4),
      new THREE.MeshBasicMaterial({ map: this.faceTex, transparent: true, blending: THREE.AdditiveBlending, depthWrite: false, toneMapped: false }),
      vis, [0, 0, 0], [0.603, 0.423, 0.403]);
    add(this.head, new THREE.SphereGeometry(1, 64, 40), new THREE.MeshPhysicalMaterial({
      color: 0xffffff, roughness: 0.03, metalness: 0, clearcoat: 1, clearcoatRoughness: 0.02,
      transparent: true, opacity: 0.05, envMapIntensity: 2.2, depthWrite: false }),
      vis, [0, 0, 0], [0.615, 0.435, 0.415]);

    // gold crown and the amber crystal horn: it glows and lights the head while thinking
    add(this.head, new THREE.CylinderGeometry(0.12, 0.17, 0.08, 6), gold, [0, 0.62, 0.14], [-0.2, 0, 0]);
    this.bulb = add(this.head, new THREE.OctahedronGeometry(0.18), this.crystal(C.amber, 0.3), [0, 0.9, 0.12], [-0.1, 0.35, 0], [0.8, 2.1, 0.62]);
    this.bulbLight = new THREE.PointLight(C.amber, 0.3, 2.4, 2);
    this.bulbLight.position.set(0, 0.95, 0.25);
    this.head.add(this.bulbLight);
    this.head.position.y = 0.3;
    this.root.add(this.head);
  }

  /** Floating data cube: a glowing core inside a glass cube with fine edges, in a slim orbit ring. */
  private buildCube(gold: THREE.Material) {
    this.add(this.cube, new THREE.IcosahedronGeometry(0.06, 1), this.glow(C.cyan, 2.2), [0, 0, 0]);
    this.add(this.cube, new THREE.BoxGeometry(0.22, 0.22, 0.22), new THREE.MeshPhysicalMaterial({
      color: 0xbff6ff, roughness: 0.05, metalness: 0, clearcoat: 1, transparent: true, opacity: 0.22, depthWrite: false }), [0, 0, 0]);
    this.cube.add(new THREE.LineSegments(new THREE.EdgesGeometry(new THREE.BoxGeometry(0.22, 0.22, 0.22)),
      new THREE.LineBasicMaterial({ color: 0xc8f7ff })));
    const ring = this.add(this.cube, new THREE.TorusGeometry(0.25, 0.004, 6, 96), gold, [0, 0, 0], [Math.PI / 2 - 0.3, 0, 0.2], [1.35, 1, 1]);
    ring.name = 'orbit';
    this.cube.position.set(-1.0, -0.4, 0.1);
    this.root.add(this.cube);
  }

  // ---- LED face -----------------------------------------------------------------------------------------------
  /**
   * Draws the face into the canvas: elegant cat eyes with a winged outer corner and a soft upward tilt,
   * thin arched brows, nose, whisker dots; happy turns the eyes into arcs, talking opens a small mouth.
   * Redraws only when the quantised expression changes.
   */
  private drawFace(open: number, wide: number, happy: boolean, talk: number, blush: number, lookX: number, lookY: number) {
    const keyStr = [open, wide, talk, blush, lookX, lookY].map(v => v.toFixed(2)).join() + happy;
    if (keyStr === this.faceKey) return;
    this.faceKey = keyStr;
    const g = this.face;
    g.clearRect(0, 0, FACE_W, FACE_H);
    const ink = '#86f3ff';
    g.save();
    g.shadowColor = 'rgba(94,232,255,0.9)';
    g.shadowBlur = 22;
    g.fillStyle = ink;
    g.strokeStyle = ink;
    g.lineCap = 'round';
    g.lineJoin = 'round';
    for (const side of [-1, 1]) {
      const cx = 256 + side * 82 + lookX * 9, cy = 150 + lookY * 6;
      const w = 86 * wide, h = Math.max(2, 34 * open);
      const inner = cx - side * w / 2, outer = cx + side * w / 2;
      if (happy) {
        g.lineWidth = 7;
        g.beginPath();
        g.moveTo(inner, cy + 6);
        g.quadraticCurveTo(cx, cy - 22, outer, cy - 2);
        g.stroke();
      } else {
        g.beginPath();
        g.moveTo(inner, cy + 5);
        g.quadraticCurveTo(cx - side * 4, cy - h, outer, cy - 9);                        // upper lid, rising outward
        g.lineTo(outer + side * 18, cy - 20);                                           // winged outer corner
        g.lineTo(outer - side * 2, cy - 2);
        g.quadraticCurveTo(cx, cy + h * 0.7 + 4, inner, cy + 5);                        // lower lid
        g.fill();
        if (h > 9) {
          g.save();
          g.shadowBlur = 0;
          g.fillStyle = '#0c4450';
          g.beginPath();
          g.ellipse(cx + lookX * 6, cy - 2 + lookY * 3, 7, h * 0.42, 0, 0, Math.PI * 2);   // slit pupil
          g.fill();
          g.fillStyle = '#ffffff';
          g.beginPath();
          g.arc(cx + lookX * 6 - side * 11, cy - h * 0.3, 4, 0, Math.PI * 2);             // catch light
          g.fill();
          g.restore();
        }
      }
      // brow: thin, high and arched (poised, not frowning)
      g.lineWidth = 4.5;
      g.beginPath();
      g.moveTo(cx - side * w * 0.42, cy - 40);
      g.quadraticCurveTo(cx + side * 6, cy - 58, cx + side * w * 0.6, cy - 47);
      g.stroke();
      for (let k = 0; k < 3; k++) {
        g.beginPath();
        g.arc(cx + side * (w / 2 + 2 + k * 12), cy + 40 + k * 5, 3.4, 0, Math.PI * 2);
        g.fill();
      }
    }
    // nose
    g.beginPath();
    g.moveTo(248, 196); g.lineTo(264, 196); g.lineTo(256, 206); g.closePath();
    g.fill();
    // mouth
    if (talk > 0.04) {
      g.beginPath();
      g.ellipse(256, 224, 7 + talk * 6, 2 + talk * 10, 0, 0, Math.PI * 2);
      g.fill();
    } else if (happy) {
      g.lineWidth = 4;
      g.beginPath();
      g.moveTo(244, 218); g.quadraticCurveTo(250, 226, 256, 219); g.quadraticCurveTo(262, 226, 268, 218);
      g.stroke();
    }
    g.restore();
    if (blush > 0.02) {
      g.fillStyle = `rgba(255,140,170,${(blush * 0.55).toFixed(2)})`;
      for (const side of [-1, 1]) { g.beginPath(); g.ellipse(256 + side * 112, 206, 24, 10, 0, 0, Math.PI * 2); g.fill(); }
    }
    this.faceTex.needsUpdate = true;
  }

  // ---- model file ---------------------------------------------------------------------------------------------
  /** Swap the primitives for the .glb when it loads; any failure (404, SPA fallback HTML) keeps Thursday. */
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

  /** Frees every geometry, material, texture (face canvas, shadow), the PMREM env target and the shadow map. */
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
    this.key.shadow.map?.dispose();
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

    // targets per mood (eyes rest a little lidded: poised, not wide-eyed)
    let yaw = this.pointer.x * 0.38, pitch = -this.pointer.y * 0.18, lean = 0;
    let eyeH = 0.88, eyeW = 1, mouthW = 0.55, mouthH = 0.6, glow = 0.35, hop = 0, cheek = 0, happy = 0, lookY = this.pointer.y * 0.6;
    if (m === 'listening') { lean = 0.1; eyeH = 1.05; eyeW = 1.05; }
    if (m === 'thinking') {
      yaw = 0.3; pitch = 0.22; eyeH = 0.7; lookY = -1;
      glow = 0.6 + 0.4 * Math.sin(t * 5);
    }
    if (m === 'talking') {
      const syll = Math.abs(Math.sin(t * 13.0) * Math.sin(t * 7.3 + 1.1));   // two beats → uneven syllables
      mouthW = 0.7 + syll * 0.35; mouthH = 0.8 + syll * 2.4;
      pitch += Math.sin(t * 4.2) * 0.05;
    }
    if (m === 'happy') {
      happy = 1; cheek = 0.6; glow = 0.8;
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
    s.eyeH = blinking ? 0.06 : follow(s.eyeH, eyeH, 14 * k, dt);
    s.eyeW = follow(s.eyeW, eyeW, 10 * k, dt);
    s.mouthW = follow(s.mouthW, mouthW, 18 * k, dt);
    s.mouthH = follow(s.mouthH, mouthH, 22 * k, dt);
    s.glow = follow(s.glow, glow, 6 * k, dt);
    s.hop = follow(s.hop, hop, 20 * k, dt);
    s.cheek = follow(s.cheek, cheek, 5 * k, dt);
    s.happy = follow(s.happy, happy, 10 * k, dt);
    s.lookY = follow(s.lookY, lookY, 6 * k, dt);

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
    const talk = m === 'talking' ? Math.max(0, Math.min(1, (s.mouthH - 0.8) / 2.4)) : 0;
    this.drawFace(s.eyeH, s.eyeW, s.happy > 0.5, talk, s.cheek, s.yaw / 0.38, s.lookY);
    (this.bulb.material as THREE.MeshStandardMaterial).emissiveIntensity = s.glow * 1.6;
    this.bulbLight.intensity = s.glow * 0.8;

    // arms pivot at the shoulders: crossed at rest, the top forearm lifts to the chin while thinking,
    // gestures while talking, both lift a little when happy
    this.hands.forEach((h, i) => {
      let rx = 0;
      if (m === 'thinking' && i === 0) rx = -0.55;
      if (m === 'talking' && i === 0) rx = -0.08 - Math.sin(t * 3.1) * 0.06;
      if (m === 'happy') rx = -0.18 - s.hop;
      if (m === 'listening') rx = -0.04;
      h.rotation.x = follow(h.rotation.x, rx, 6 * k, dt);
    });

    // tail sways (faster when happy), cube spins and floats, sparks turn
    const wag = m === 'happy' ? 4.5 : 1.3;
    this.tail.rotation.y = still ? 0 : Math.sin(t * wag) * 0.25;
    this.tail.rotation.z = still ? 0 : Math.sin(t * wag * 0.7 + 1) * 0.08;
    if (SHOW_CUBE) {
      this.cube.rotation.y = still ? 0.6 : t * 0.6;
      this.cube.rotation.x = still ? 0.4 : t * 0.35;
      this.cube.position.y = -0.4 + (still ? 0 : Math.sin(t * 1.3 + 2) * 0.06);
      const orbit = this.cube.getObjectByName('orbit');
      if (orbit && !still) orbit.rotation.z = 0.2 - t * 0.9;
    }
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
