import * as THREE from 'three';

/**
 * Skinned-mesh LOD (Milestone 3): a simplified index buffer per character mesh, built once per
 * model at load with meshoptimizer's simplifier (seam-aware, so UV and normal seams hold) and
 * shared by every instance. The LOD geometry shares the vertex attributes (positions, normals,
 * UVs, skin weights) with the full mesh; only the triangle list differs, so swapping costs
 * nothing and skinning is unchanged. Meshes with several material groups keep full detail.
 */
const lodOf = new WeakMap<THREE.BufferGeometry, THREE.BufferGeometry>();

/** triangles over all models built so far: full detail vs LOD1 (diagnostics) */
export const lodTotals = { models: 0, full: 0, lod: 0 };

export const LOD1_RATIO = 0.35;
export const LOD1_ERROR = 0.015;

type Simplifier = typeof import('meshoptimizer/simplifier').MeshoptSimplifier;
let simplifier: Promise<Simplifier | null> | null = null;
function load(): Promise<Simplifier | null> {
  simplifier ??= import('meshoptimizer/simplifier')
    .then(async (m) => {
      await m.MeshoptSimplifier.ready;
      return m.MeshoptSimplifier.supported ? m.MeshoptSimplifier : null;
    })
    .catch(() => null);
  return simplifier;
}

/** Build LOD1 geometry for every eligible mesh of a model template (once per model). */
export async function buildLods(root: THREE.Object3D): Promise<{ full: number; lod: number }> {
  const S = await load();
  const stats = { full: 0, lod: 0 };
  if (!S) return stats;
  root.traverse((o) => {
    const m = o as THREE.Mesh;
    const g = m.geometry as THREE.BufferGeometry | undefined;
    if (!m.isMesh || !g || !g.index || lodOf.has(g) || g.groups.length > 1) return;
    const pos = g.getAttribute('position');
    const p = new Float32Array(pos.count * 3);
    for (let i = 0; i < pos.count; i++) {
      p[i * 3] = pos.getX(i);
      p[i * 3 + 1] = pos.getY(i);
      p[i * 3 + 2] = pos.getZ(i);
    }
    const idx = Uint32Array.from(g.index.array as ArrayLike<number>);
    const target = Math.floor((idx.length * LOD1_RATIO) / 3) * 3;
    const [out] = S.simplify(idx, p, 3, target, LOD1_ERROR);
    stats.full += idx.length / 3;
    if (out.length >= idx.length * 0.85 || out.length < 3) {
      stats.lod += idx.length / 3;
      return;
    }
    const lod = new THREE.BufferGeometry();
    for (const [k, a] of Object.entries(g.attributes)) lod.setAttribute(k, a);
    Object.assign(lod.morphAttributes, g.morphAttributes);
    lod.morphTargetsRelative = g.morphTargetsRelative;
    lod.setIndex(new THREE.BufferAttribute(pos.count > 65535 ? out : Uint16Array.from(out), 1));
    lod.boundingBox = g.boundingBox;
    lod.boundingSphere = g.boundingSphere;
    lodOf.set(g, lod);
    stats.lod += out.length / 3;
  });
  lodTotals.models++;
  lodTotals.full += stats.full;
  lodTotals.lod += stats.lod;
  return stats;
}

/** Per-instance switcher between full and LOD1 geometry. */
export class LodSwitch {
  private meshes: { mesh: THREE.Mesh; full: THREE.BufferGeometry; lod: THREE.BufferGeometry }[] = [];
  level = 0;
  constructor(root: THREE.Object3D) {
    root.traverse((o) => {
      const m = o as THREE.Mesh;
      if (!m.isMesh) return;
      const lod = lodOf.get(m.geometry);
      if (lod) this.meshes.push({ mesh: m, full: m.geometry, lod });
    });
  }
  get available(): boolean {
    return this.meshes.length > 0;
  }
  set(level: 0 | 1): void {
    if (level === this.level) return;
    this.level = level;
    for (const e of this.meshes) e.mesh.geometry = level ? e.lod : e.full;
  }
}
