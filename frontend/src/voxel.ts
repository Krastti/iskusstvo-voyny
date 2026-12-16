import * as T from "three";

/**
 * Small-instance fallback for software WebGL. SwiftShader can spend far more time
 * dispatching thousands of tiny boxes than shading their pixels. The camera has a
 * fixed (+x,+y,+z) direction, so a box contributes exactly three visible quads.
 * Batch those faces into one draw, with the same warm NW key and cool ambient fill.
 */
export class VoxelBatch extends T.Mesh<T.BufferGeometry, T.MeshBasicMaterial> {
  private xyz: T.BufferAttribute;
  private rgb: T.BufferAttribute;
  private memo: Float64Array;
  private lit: boolean;
  private from = Infinity;
  private through = -1;

  constructor(capacity: number, lit: boolean) {
    const geometry = new T.BufferGeometry();
    super(geometry, new T.MeshBasicMaterial({ vertexColors: true, side: T.DoubleSide }));
    this.frustumCulled = false;
    this.lit = lit;
    this.memo = new Float64Array(capacity * 10);
    this.xyz = new T.BufferAttribute(new Float32Array(capacity * 36), 3).setUsage(T.DynamicDrawUsage);
    this.rgb = new T.BufferAttribute(new Float32Array(capacity * 36), 3).setUsage(T.DynamicDrawUsage);
    const indices = capacity * 12 <= 65536 ? new Uint16Array(capacity * 18) : new Uint32Array(capacity * 18);
    for (let i = 0, v = 0; i < indices.length; i += 6, v += 4) {
      indices[i] = v; indices[i + 1] = v + 1; indices[i + 2] = v + 2;
      indices[i + 3] = v; indices[i + 4] = v + 2; indices[i + 5] = v + 3;
    }
    for (const attr of [this.xyz, this.rgb])
      attr.onUpload(() => attr.clearUpdateRanges());
    geometry.setAttribute("position", this.xyz);
    geometry.setAttribute("color", this.rgb);
    geometry.setIndex(new T.BufferAttribute(indices, 1));
    geometry.setDrawRange(0, 0);
  }

  upload(n: number) {
    this.geometry.setDrawRange(0, 18 * n);
    if (this.through < this.from) return;
    for (const attr of [this.xyz, this.rgb]) {
      // More than one server update may arrive before the next render. Keep
      // any range the renderer hasn't consumed yet, even if the batch shrank.
      const queued = attr.updateRanges[0];
      const start = Math.min(this.from * 36, queued?.start ?? Infinity);
      const end = Math.max((this.through + 1) * 36, queued ? queued.start + queued.count : 0);
      if (queued) {
        queued.start = start;
        queued.count = end - start;
      } else {
        attr.addUpdateRange(start, end - start);
      }
      attr.needsUpdate = true;
    }
    this.from = Infinity;
    this.through = -1;
  }

  private face(i: number, color: T.Color, illumination: number) {
    const k = this.lit ? illumination : 1;
    const r = color.r * k, g = color.g * k, b = color.b * k;
    for (let j = 0; j < 4; j++) this.rgb.setXYZ(i + j, r, g, b);
  }

  box(index: number, x: number, y: number, z: number, width: number, height: number,
      depth: number, color: T.Color, yaw: number) {
    const m = this.memo, i = index * 10;
    if (m[i] === x && m[i + 1] === y && m[i + 2] === z &&
        m[i + 3] === width && m[i + 4] === height && m[i + 5] === depth &&
        m[i + 6] === color.r && m[i + 7] === color.g && m[i + 8] === color.b && m[i + 9] === yaw) return;
    m[i] = x; m[i + 1] = y; m[i + 2] = z;
    m[i + 3] = width; m[i + 4] = height; m[i + 5] = depth;
    m[i + 6] = color.r; m[i + 7] = color.g; m[i + 8] = color.b; m[i + 9] = yaw;
    if (index < this.from) this.from = index;
    if (index > this.through) this.through = index;
    const c = Math.cos(yaw), s = Math.sin(yaw);
    const nx = c >= s ? 1 : -1, nz = c + s >= 0 ? 1 : -1;
    // A is the closest top corner. B and D are its two top-edge neighbours.
    const u = nx * width / 2, v = nz * depth / 2;
    const ax = x + u * c + v * s, az = z - u * s + v * c;
    const bx = x + u * c - v * s, bz = z - u * s - v * c;
    const dx = 2 * x - bx, dz = 2 * z - bz;
    const top = y + height / 2, bottom = y - height / 2;
    const base = 12 * index, pos = this.xyz;
    pos.setXYZ(base, ax, top, az);
    pos.setXYZ(base + 1, bx, top, bz);
    pos.setXYZ(base + 2, 2 * x - ax, top, 2 * z - az);
    pos.setXYZ(base + 3, dx, top, dz);
    this.face(base, color, 1.10);
    pos.setXYZ(base + 4, ax, top, az);
    pos.setXYZ(base + 5, bx, top, bz);
    pos.setXYZ(base + 6, bx, bottom, bz);
    pos.setXYZ(base + 7, ax, bottom, az);
    this.face(base + 4, color, .42 + Math.max(0, nx * (-.45 * c - .34 * s)));
    pos.setXYZ(base + 8, ax, top, az);
    pos.setXYZ(base + 9, dx, top, dz);
    pos.setXYZ(base + 10, dx, bottom, dz);
    pos.setXYZ(base + 11, ax, bottom, az);
    this.face(base + 8, color, .42 + Math.max(0, nz * (.34 * c - .45 * s)));
  }
}
