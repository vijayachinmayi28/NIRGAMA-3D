import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { decodeB64, fillOverlay, fromWorld } from '../lib/logic.js';

const MAX_AGENTS = 2500;
const WALL_H = 2.5;
const SPACE_COLOURS = { room: 0x243350, corridor: 0x1b2942, lobby: 0x23506b, hall: 0x34406a, stair: 0x5a4a22, service: 0x2d2d33 };
const AGENT_COLOURS = [0x4cc9f0, 0xf7b32b, 0x9aa5b1, 0xff3b30]; // moving, on stairs, pre-movement delay, affected by fire
const GATE_COLOURS = { door: 0x38bdf8, opening: 0x2dd4bf, exit: 0x22c55e, stair: 0xf59e0b, ramp: 0xf59e0b };

function makeLabel(text) {
  const canvas = document.createElement('canvas');
  canvas.width = 256; canvas.height = 64;
  const ctx = canvas.getContext('2d');
  ctx.font = '600 26px system-ui, sans-serif';
  ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
  ctx.fillStyle = 'rgba(8,12,22,0.55)';
  ctx.fillRect(0, 12, 256, 40);
  ctx.fillStyle = '#cbd5e1';
  ctx.fillText(text.length > 22 ? text.slice(0, 21) + '…' : text, 128, 33);
  const tex = new THREE.CanvasTexture(canvas);
  const spr = new THREE.Sprite(new THREE.SpriteMaterial({ map: tex, transparent: true, depthWrite: false }));
  spr.scale.set(5, 1.25, 1);
  return spr;
}

export class BuildingScene {
  constructor(container, handlers = {}) {
    this.container = container;
    this.handlers = handlers;
    this.scene = new THREE.Scene();
    this.scene.background = new THREE.Color(0x0b1220);
    this.camera = new THREE.PerspectiveCamera(45, 1, 0.1, 600);
    this.renderer = new THREE.WebGLRenderer({ antialias: true });
    this.renderer.setPixelRatio(Math.min(2, (typeof window !== 'undefined' && window.devicePixelRatio) || 1));
    container.appendChild(this.renderer.domElement);
    this.controls = new OrbitControls(this.camera, this.renderer.domElement);
    this.controls.enableDamping = true;
    this.controls.maxPolarAngle = Math.PI * 0.495;
    this.scene.add(new THREE.HemisphereLight(0xbcd2ff, 0x1a1f2e, 0.9));
    const sun = new THREE.DirectionalLight(0xffffff, 0.85);
    sun.position.set(30, 60, 20);
    this.scene.add(sun);

    this.raycaster = new THREE.Raycaster();
    this.root = new THREE.Group();
    this.scene.add(this.root);
    this.floorGroups = [];
    this.overlays = [];
    this.markers = {};
    this.stairMeshes = [];
    this.pickables = [];
    this.view = { floor: 'all', overlay: 'hazard', explode: 1, showRoutes: true };
    this.fields = null;
    this.routeLines = null;
    this.alive = new Uint8Array(MAX_AGENTS);
    this.seen = new Uint8Array(MAX_AGENTS);
    this.flag = new Uint8Array(MAX_AGENTS);
    this.pos = new Float32Array(MAX_AGENTS * 3);
    this.target = new Float32Array(MAX_AGENTS * 3);
    this.maxId = -1;

    const geo = new THREE.CylinderGeometry(0.22, 0.22, 1.1, 10);
    geo.translate(0, 0.55, 0);
    this.agentMesh = new THREE.InstancedMesh(geo, new THREE.MeshStandardMaterial({ color: 0xffffff }), MAX_AGENTS);
    this.agentMesh.count = 0;
    this.agentMesh.frustumCulled = false;
    this.agentMesh.setColorAt(0, new THREE.Color(AGENT_COLOURS[0]));
    this.scene.add(this.agentMesh);
    this.tmpM = new THREE.Matrix4();
    this.tmpC = new THREE.Color();
    this.tmpS = new THREE.Vector3(1, 1, 1);
    this.tmpQ = new THREE.Quaternion();

    this._onResize = () => this.resize();
    if (typeof ResizeObserver !== 'undefined') {
      this.ro = new ResizeObserver(this._onResize);
      this.ro.observe(container);
    }
    this.resize();
    this._down = null;
    const el = this.renderer.domElement;
    this._pd = (e) => { this._down = [e.clientX, e.clientY]; };
    this._pu = (e) => {
      if (!this._down) return;
      const moved = Math.hypot(e.clientX - this._down[0], e.clientY - this._down[1]);
      this._down = null;
      if (moved < 5) this.pick(e);
    };
    el.addEventListener('pointerdown', this._pd);
    el.addEventListener('pointerup', this._pu);
    this._raf = 0;
    this._loop = () => { this._raf = requestAnimationFrame(this._loop); this.render(); };
    this._loop();
  }

  resize() {
    const w = Math.max(10, this.container.clientWidth || 800);
    const h = Math.max(10, this.container.clientHeight || 600);
    this.renderer.setSize(w, h);
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
  }

  // ---- static building ------------------------------------------------------
  setBuilding(init) {
    this.clear();
    const { grid, building, gates } = init;
    this.grid = grid;
    const cs = grid.cell_size_m;
    this.W = grid.cols * cs;
    this.D = grid.rows * cs;
    this.centre = [grid.origin[0] + this.W / 2, grid.origin[1] + this.D / 2];
    this.floorH = grid.floors.length > 1 ? grid.floors[1].elevation_m - grid.floors[0].elevation_m : 3.6;
    this.gateInfo = {};
    gates.forEach((g) => { this.gateInfo[g.id] = g; });
    const toW = (x, y) => [x - this.centre[0], -(y - this.centre[1])];

    grid.floors.forEach((fl, fi) => {
      const group = new THREE.Group();
      group.userData.floorIndex = fi;
      const slab = new THREE.Mesh(new THREE.BoxGeometry(this.W + 0.6, 0.2, this.D + 0.6),
        new THREE.MeshStandardMaterial({ color: 0x131c2e }));
      slab.position.set(0, fl.elevation_m - 0.11, 0);
      slab.userData = { floorId: fl.id, floorIndex: fi };
      group.add(slab);
      this.pickables.push(slab);

      building.spaces.filter((s) => s.floor === fl.id).forEach((s) => {
        // plan (x, y) -> shape (x, y); rotating -90deg about X lands it on world (x, -y), matching toW()
        const pts = s.polygon.map(([x, y]) => new THREE.Vector2(x - this.centre[0], y - this.centre[1]));
        const mesh = new THREE.Mesh(new THREE.ShapeGeometry(new THREE.Shape(pts)),
          new THREE.MeshStandardMaterial({ color: SPACE_COLOURS[s.type] || 0x243350, side: THREE.DoubleSide }));
        mesh.rotation.x = -Math.PI / 2;
        mesh.position.y = fl.elevation_m + 0.01;
        group.add(mesh);
        let cx = 0, cy = 0;
        s.polygon.forEach(([x, y]) => { cx += x; cy += y; });
        cx /= s.polygon.length; cy /= s.polygon.length;
        if (s.type !== 'stair') {
          const label = makeLabel(s.name);
          const [wx, wz] = toW(cx, cy);
          label.position.set(wx, fl.elevation_m + 0.6, wz);
          group.add(label);
        }
      });

      const wallMat = new THREE.MeshStandardMaterial({ color: 0x8aa0c0, transparent: true, opacity: 0.55 });
      (grid.walls[fi] || []).forEach(([x0, y0, x1, y1]) => {
        const len = Math.hypot(x1 - x0, y1 - y0);
        const horizontal = Math.abs(y1 - y0) < 1e-6;
        const wall = new THREE.Mesh(new THREE.BoxGeometry(horizontal ? len : 0.14, WALL_H, horizontal ? 0.14 : len), wallMat);
        const [wx, wz] = toW((x0 + x1) / 2, (y0 + y1) / 2);
        wall.position.set(wx, fl.elevation_m + WALL_H / 2, wz);
        group.add(wall);
      });

      (building.obstacles || []).filter((o) => o.floor === fl.id).forEach((o) => {
        const xs = o.polygon.map((p) => p[0]); const ys = o.polygon.map((p) => p[1]);
        const w = Math.max(...xs) - Math.min(...xs); const d = Math.max(...ys) - Math.min(...ys);
        const m = new THREE.Mesh(new THREE.BoxGeometry(w, o.kind === 'column' ? WALL_H : 0.9, d),
          new THREE.MeshStandardMaterial({ color: 0x5b6577 }));
        const [wx, wz] = toW((Math.max(...xs) + Math.min(...xs)) / 2, (Math.max(...ys) + Math.min(...ys)) / 2);
        m.position.set(wx, fl.elevation_m + (o.kind === 'column' ? WALL_H : 0.9) / 2, wz);
        group.add(m);
      });

      const tex = new THREE.DataTexture(new Uint8Array(grid.rows * grid.cols * 4), grid.cols, grid.rows, THREE.RGBAFormat);
      tex.magFilter = THREE.NearestFilter; tex.minFilter = THREE.NearestFilter; tex.needsUpdate = true;
      const plane = new THREE.Mesh(new THREE.PlaneGeometry(this.W, this.D),
        new THREE.MeshBasicMaterial({ map: tex, transparent: true, depthWrite: false }));
      plane.rotation.x = -Math.PI / 2;
      plane.position.y = fl.elevation_m + 0.05;
      group.add(plane);
      this.overlays[fi] = { tex, data: tex.image.data };

      this.root.add(group);
      this.floorGroups[fi] = group;
    });

    // connection markers
    const floorIndexOf = Object.fromEntries(grid.floors.map((f, i) => [f.id, i]));
    gates.forEach((g) => {
      if (g.kind === 'stair' || g.kind === 'ramp') {
        const [a, b] = g.ends;
        const lo = building.spaces.find((s) => s.id === a); const hi = building.spaces.find((s) => s.id === b);
        const fa = floorIndexOf[lo.floor], fb = floorIndexOf[hi.floor];
        const [lower, upper] = fa < fb ? [[a, fa], [b, fb]] : [[b, fb], [a, fa]];
        const ramp = new THREE.Mesh(new THREE.BoxGeometry(Math.max(0.8, g.width_m * 0.8), 0.12, 1),
          new THREE.MeshStandardMaterial({ color: GATE_COLOURS.stair, emissive: 0x3a2400 }));
        ramp.userData = { gid: g.id, stair: { lower: [...g.at[lower[0]], lower[1]], upper: [...g.at[upper[0]], upper[1]] } };
        this.root.add(ramp);
        this.stairMeshes.push(ramp);
        this.markers[g.id] = [ramp];
        this.pickables.push(ramp);
        return;
      }
      const real = g.ends.find((e) => e !== 'OUTSIDE');
      const sp = building.spaces.find((s) => s.id === real);
      const fi = floorIndexOf[sp.floor];
      const [x, y] = g.at[real];
      const [wx, wz] = toW(x, y);
      const h = g.kind === 'exit' ? 2.6 : 2.0;
      const r = g.kind === 'exit' ? 0.4 : 0.26;
      const m = new THREE.Mesh(new THREE.CylinderGeometry(r, r, h, 14),
        new THREE.MeshStandardMaterial({ color: GATE_COLOURS[g.kind], emissive: g.kind === 'exit' ? 0x0a3d1c : 0x06202e }));
      m.position.set(wx, grid.floors[fi].elevation_m + h / 2, wz);
      m.userData = { gid: g.id };
      this.floorGroups[fi].add(m);
      this.markers[g.id] = [m];
      this.pickables.push(m);
    });
    this.applyView();
    this.frameCamera();
  }

  clear() {
    this.root.clear();
    this.floorGroups = []; this.overlays = []; this.markers = {}; this.stairMeshes = []; this.pickables = [];
    if (this.routeLines) { this.scene.remove(this.routeLines); this.routeLines = null; }
    this.alive.fill(0); this.seen.fill(0); this.maxId = -1;
  }

  frameCamera() {
    const gap = this.view.explode * 2.2;
    const n = this.floorGroups.length;
    this.controls.target.set(0, ((n - 1) * (this.floorH + gap)) / 2, 0);
    this.camera.position.set(this.W * 0.55, this.W * 0.55 + n * 2, this.D * 1.1);
    this.controls.update();
  }

  // ---- view state -------------------------------------------------------------------
  setView(patch) {
    Object.assign(this.view, patch);
    this.applyView();
    if (this.fields) this.updateFields(this.fields);
  }

  floorGap() { return this.view.explode * 2.2; }

  applyView() {
    const gap = this.floorGap();
    this.floorGroups.forEach((g, fi) => {
      g.position.y = fi * gap;
      g.visible = this.view.floor === 'all' || this.view.floor === this.grid.floors[fi].id;
    });
    this.stairMeshes.forEach((m) => {
      const { lower, upper } = m.userData.stair;
      const yl = this.grid.floors[lower[2]].elevation_m + lower[2] * gap + 0.1;
      const yu = this.grid.floors[upper[2]].elevation_m + upper[2] * gap + 0.1;
      const [lx, lz] = [lower[0] - this.centre[0], -(lower[1] - this.centre[1])];
      const [ux, uz] = [upper[0] - this.centre[0], -(upper[1] - this.centre[1])];
      const len = Math.hypot(ux - lx, uz - lz, yu - yl);
      m.geometry.dispose();
      m.geometry = new THREE.BoxGeometry(Math.max(0.8, (this.gateInfo[m.userData.gid]?.width_m || 1.4) * 0.8), 0.12, len);
      m.position.set((lx + ux) / 2, (yl + yu) / 2, (lz + uz) / 2);
      m.lookAt(ux, yu, uz);
      m.visible = this.view.floor === 'all' || [lower[2], upper[2]].some((i) => this.grid.floors[i].id === this.view.floor);
    });
  }

  // ---- live updates --------------------------------------------------------------------------
  update(frame) {
    if (!this.grid) return;
    this.alive.fill(0, 0, this.maxId + 1);
    let maxId = -1;
    for (const a of frame.agents) {
      const id = a[0];
      if (id >= MAX_AGENTS) continue;
      const k = id * 3;
      const wx = a[1] - this.centre[0], wz = -(a[2] - this.centre[1]);
      if (!this.seen[id]) {
        this.seen[id] = 1;
        this.pos[k] = wx; this.pos[k + 1] = a[3]; this.pos[k + 2] = wz;
      }
      this.target[k] = wx; this.target[k + 1] = a[3]; this.target[k + 2] = wz;
      this.alive[id] = 1;
      this.flag[id] = a[4];
      if (id > maxId) maxId = id;
    }
    this.maxId = Math.max(this.maxId, maxId);
    this.markGates(frame);
    if (frame.fields) this.updateFields(frame.fields);
    if (frame.routes) this.updateRoutes(frame.routes);
  }

  markGates(frame) {
    const blocked = new Set(frame.blocked_connections || []);
    const unsafe = new Set(frame.unsafe_connections || []);
    Object.entries(this.markers).forEach(([gid, meshes]) => {
      const g = this.gateInfo[gid];
      meshes.forEach((m) => {
        let colour = GATE_COLOURS[g.kind];
        if (unsafe.has(gid)) colour = 0xf97316;
        if (blocked.has(gid)) colour = 0xef4444;
        m.material.color.setHex(colour);
      });
    });
  }

  updateFields(raw) {
    let dec = this.decoded && this.decodedRaw === raw ? this.decoded : null;
    if (!dec) {
      dec = raw.fire.map((_, fi) => ({
        fire: decodeB64(raw.fire[fi]), smoke: decodeB64(raw.smoke[fi]),
        density: decodeB64(raw.density[fi]), congestion: decodeB64(raw.congestion[fi]),
      }));
      this.decoded = dec; this.decodedRaw = raw;
    }
    this.fields = raw;
    dec.forEach((fields, fi) => {
      const o = this.overlays[fi];
      if (!o) return;
      fillOverlay(this.view.overlay, fields, this.grid.rows, this.grid.cols, o.data);
      o.tex.needsUpdate = true;
    });
  }

  updateRoutes(routes) {
    if (this.routeLines) { this.scene.remove(this.routeLines); this.routeLines.geometry.dispose(); this.routeLines = null; }
    if (!this.view.showRoutes || !routes.links.length) return;
    const gap = this.floorGap();
    const pos = [], col = [];
    const maxN = Math.max(...routes.links.map((l) => l[6]));
    routes.links.forEach(([x1, y1, f1, x2, y2, f2, n]) => {
      const e1 = this.grid.floors[f1].elevation_m + f1 * gap + 0.25;
      const e2 = this.grid.floors[f2].elevation_m + f2 * gap + 0.25;
      pos.push(x1 - this.centre[0], e1, -(y1 - this.centre[1]), x2 - this.centre[0], e2, -(y2 - this.centre[1]));
      const k = 0.35 + 0.65 * (n / maxN);
      col.push(0.13 * k, 0.83 * k, 0.93 * k, 0.13 * k, 0.83 * k, 0.93 * k);
    });
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
    geo.setAttribute('color', new THREE.Float32BufferAttribute(col, 3));
    this.routeLines = new THREE.LineSegments(geo, new THREE.LineBasicMaterial({ vertexColors: true }));
    this.scene.add(this.routeLines);
  }

  // ---- render loop -------------------------------------------------------------------------------
  render() {
    if (this.grid) {
      const gap = this.floorGap();
      let n = 0;
      for (let id = 0; id <= this.maxId; id++) {
        if (!this.alive[id]) continue;
        const k = id * 3;
        for (let j = 0; j < 3; j++) this.pos[k + j] += (this.target[k + j] - this.pos[k + j]) * 0.35;
        const z = this.pos[k + 1];
        const fIdx = Math.max(0, Math.min(this.grid.floors.length - 1, Math.round(z / this.floorH)));
        const visible = this.view.floor === 'all' || this.grid.floors[fIdx].id === this.view.floor;
        const y = z + (z / this.floorH) * gap;
        this.tmpM.compose(new THREE.Vector3(this.pos[k], y, this.pos[k + 2]), this.tmpQ,
          visible ? this.tmpS : new THREE.Vector3(0.0001, 0.0001, 0.0001));
        this.agentMesh.setMatrixAt(n, this.tmpM);
        this.agentMesh.setColorAt(n, this.tmpC.setHex(AGENT_COLOURS[this.flag[id]] ?? AGENT_COLOURS[0]));
        n++;
      }
      this.agentMesh.count = n;
      this.agentMesh.instanceMatrix.needsUpdate = true;
      if (this.agentMesh.instanceColor) this.agentMesh.instanceColor.needsUpdate = true;
    }
    this.controls.update();
    this.renderer.render(this.scene, this.camera);
  }

  // ---- picking ------------------------------------------------------------------------------------
  pick(e) {
    const rect = this.renderer.domElement.getBoundingClientRect();
    const ndc = new THREE.Vector2(((e.clientX - rect.left) / rect.width) * 2 - 1, -((e.clientY - rect.top) / rect.height) * 2 + 1);
    this.raycaster.setFromCamera(ndc, this.camera);
    const hits = this.raycaster.intersectObjects(this.pickables.filter((m) => m.visible && m.parent && m.parent.visible !== false), false);
    if (!hits.length) return;
    const h = hits[0];
    if (h.object.userData.gid) { this.handlers.onConnection && this.handlers.onConnection(h.object.userData.gid); return; }
    if (h.object.userData.floorId) {
      const gap = this.floorGap();
      const fi = h.object.userData.floorIndex;
      const [x, y] = fromWorld(h.point.x, h.point.z, this.centre);
      this.handlers.onFloor && this.handlers.onFloor(h.object.userData.floorId, Math.round(x * 10) / 10, Math.round(y * 10) / 10, fi, gap);
    }
  }

  dispose() {
    cancelAnimationFrame(this._raf);
    if (this.ro) this.ro.disconnect();
    const el = this.renderer.domElement;
    el.removeEventListener('pointerdown', this._pd);
    el.removeEventListener('pointerup', this._pu);
    this.controls.dispose();
    this.renderer.dispose();
    if (el.parentNode) el.parentNode.removeChild(el);
  }
}
