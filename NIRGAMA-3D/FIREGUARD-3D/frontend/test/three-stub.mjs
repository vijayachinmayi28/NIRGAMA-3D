// Permissive stand-in for three.js used ONLY by the Node tests: any class/function can be constructed or
// called and any property read or written. It verifies our own code paths run, not three.js behaviour.
const make = () => new Proxy(function stub() {}, {
  get: (t, p) => (p === 'then' ? undefined : p === Symbol.toPrimitive ? () => 0 : p === 'length' ? 0 : make()),
  set: () => true,
  apply: () => make(),
  construct: () => make(),
});
const handler = { get: (t, p) => (p === '__esModule' ? true : make()) };
const ns = new Proxy({}, handler);
export default ns;
export const Scene = make(), PerspectiveCamera = make(), WebGLRenderer = function () {
  return { domElement: { addEventListener() {}, removeEventListener() {}, parentNode: null, getBoundingClientRect: () => ({ left: 0, top: 0, width: 1, height: 1 }) },
           setPixelRatio() {}, setSize() {}, render() {}, dispose() {} };
};
export const OrbitControls = function () { return { update() {}, dispose() {}, target: make() }; };
export const Color = make(), HemisphereLight = make(), DirectionalLight = make(), Raycaster = make(), Group = make(),
  CylinderGeometry = make(), InstancedMesh = make(), MeshStandardMaterial = make(), Matrix4 = make(), Vector3 = make(),
  Quaternion = make(), BoxGeometry = make(), Mesh = make(), DataTexture = make(), RGBAFormat = 1, NearestFilter = 2,
  PlaneGeometry = make(), MeshBasicMaterial = make(), Shape = make(), ShapeGeometry = make(), Vector2 = make(),
  DoubleSide = 3, CanvasTexture = make(), Sprite = make(), SpriteMaterial = make(), BufferGeometry = make(),
  Float32BufferAttribute = make(), LineSegments = make(), LineBasicMaterial = make();
