import * as THREE from 'three';
import { buildLods } from './MeshLod';
import { clone as cloneSkinned } from 'three/examples/jsm/utils/SkeletonUtils.js';
import type { Assets } from '../core/Assets';
import { addDerivedClips } from './ProceduralClips';

/**
 * Loads Rocketbox-derived characters (one GLB per outfit) and the shared per-gender animation
 * libraries, and produces independent animated instances.
 */

export type Gender = 'male' | 'female';

export const CHARACTER_DEFS: Record<string, { file: string; gender: Gender; label: string }> = {
  agent: { file: 'agent.glb', gender: 'male', label: 'Contractor (suit)' },
  guest_male_a: { file: 'guest_male_a.glb', gender: 'male', label: 'Hotel guest' },
  guest_female_a: { file: 'guest_female_a.glb', gender: 'female', label: 'Hotel guest' },
  receptionist: { file: 'receptionist.glb', gender: 'female', label: 'Receptionist' },
  guard: { file: 'guard.glb', gender: 'male', label: 'Security guard' },
  guard_female: { file: 'guard_female.glb', gender: 'female', label: 'Security officer' },
  waiter: { file: 'waiter.glb', gender: 'male', label: 'Waiter' },
  maitre_d: { file: 'maitre_d.glb', gender: 'male', label: "Maître d'" },
  bartender: { file: 'bartender.glb', gender: 'male', label: 'Bartender' },
  chef: { file: 'chef.glb', gender: 'female', label: 'Chef' },
  housekeeper: { file: 'housekeeper.glb', gender: 'female', label: 'Housekeeper' },
  guest_female_b: { file: 'guest_female_b.glb', gender: 'female', label: 'Hotel guest' },
  guest_male_b: { file: 'guest_male_b.glb', gender: 'male', label: 'Hotel guest' },
  manager: { file: 'manager.glb', gender: 'female', label: 'Duty manager' },
  porter: { file: 'porter.glb', gender: 'male', label: 'Porter' },
  guest_male_c: { file: 'guest_male_c.glb', gender: 'male', label: 'Hotel guest' },
  guest_female_c: { file: 'guest_female_c.glb', gender: 'female', label: 'Hotel guest' },
};

const DIR = 'assets/characters/';

/** Bones whose translation tracks are kept: hips carry the vertical bob / crouch height. */
const KEEP_POSITION = /^(Bip01|Bip01_Pelvis)$/;

export interface AnimLibrary {
  clips: Map<string, THREE.AnimationClip>;
}

export class CharacterFactory {
  private libs = new Map<Gender, Promise<AnimLibrary>>();
  private models = new Map<string, Promise<THREE.Object3D>>();

  constructor(private assets: Assets) {}

  library(g: Gender): Promise<AnimLibrary> {
    let p = this.libs.get(g);
    if (!p) {
      p = this.assets.loadGLTF(`${DIR}anims_${g}.glb`).then((gltf) => {
        const clips = new Map<string, THREE.AnimationClip>();
        for (const c of gltf.animations) clips.set(c.name, cleanClip(c));
        // crouch transitions, grounded crouch walk and jump poses (see ProceduralClips)
        addDerivedClips(gltf.scene, clips);
        return { clips };
      });
      this.libs.set(g, p);
    }
    return p;
  }

  private template(id: string): Promise<THREE.Object3D> {
    let p = this.models.get(id);
    if (!p) {
      const def = CHARACTER_DEFS[id];
      p = this.assets.loadGLTF(DIR + def.file).then(async (gltf) => {
        const root = gltf.scene;
        root.traverse((o) => {
          const m = o as THREE.SkinnedMesh;
          if (!m.isMesh) return;
          m.frustumCulled = false; // skinned bounds are unreliable; we cull per character instead
          const mats = Array.isArray(m.material) ? m.material : [m.material];
          for (const mat of mats as THREE.MeshStandardMaterial[]) {
            if (mat.map && (mat.transparent || mat.alphaTest > 0 || /opacity/i.test(mat.name))) {
              mat.transparent = false;
              mat.alphaTest = 0.45;
              mat.side = THREE.DoubleSide;
              mat.alphaToCoverage = true;
            }
          }
        });
        // simplified LOD1 triangle lists for distant instances (M3)
        await buildLods(root);
        return root;
      });
      this.models.set(id, p);
    }
    return p;
  }

  async create(id: string): Promise<{ object: THREE.Object3D; clips: Map<string, THREE.AnimationClip> }> {
    const def = CHARACTER_DEFS[id];
    if (!def) throw new Error(`Unknown character ${id}`);
    const [tpl, lib] = await Promise.all([this.template(id), this.library(def.gender)]);
    const object = cloneSkinned(tpl);
    // per-instance materials so lighting can be modulated per character
    object.traverse((o) => {
      const m = o as THREE.Mesh;
      if (!m.isMesh) return;
      m.material = Array.isArray(m.material) ? m.material.map((x) => x.clone()) : m.material.clone();
      m.castShadow = true;
    });
    object.name = id;
    return { object, clips: lib.clips };
  }
}

/** Strip scale tracks and non-root translation tracks so one library fits every body. */
export function cleanClip(c: THREE.AnimationClip): THREE.AnimationClip {
  const tracks = c.tracks.filter((t) => {
    const dot = t.name.lastIndexOf('.');
    const node = t.name.slice(0, dot);
    const prop = t.name.slice(dot + 1);
    if (prop === 'scale') return false;
    if (prop === 'position') return KEEP_POSITION.test(node);
    return true;
  });
  const clip = new THREE.AnimationClip(c.name, c.duration, tracks);
  clip.optimize();
  return clip;
}
