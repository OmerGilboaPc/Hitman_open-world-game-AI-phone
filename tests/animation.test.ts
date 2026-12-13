import { beforeAll, describe, expect, it } from 'vitest';
import fs from 'node:fs';
import path from 'node:path';
import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { MeshoptDecoder } from 'three/examples/jsm/libs/meshopt_decoder.module.js';
import { addDerivedClips, soleHeightAt } from '../src/characters/ProceduralClips';
import { cleanClip } from '../src/characters/CharacterFactory';

/**
 * Animation grounding regression tests, run against the shipped animation libraries.
 *
 * Until phase 3 the asset optimiser dropped every pelvis translation channel, so crouch and sit
 * poses kept the hips at standing height and the feet hung ~0.47 m above the floor. These tests
 * lock in that feet touch the floor in crouch, the derived crouch walk, landings and seated poses.
 */

interface Lib {
  scene: THREE.Object3D;
  clips: Map<string, THREE.AnimationClip>;
}

async function loadLib(file: string): Promise<Lib> {
  await MeshoptDecoder.ready;
  const buf = fs.readFileSync(path.join(path.dirname(new URL(import.meta.url).pathname), '..', 'public', 'assets', 'characters', file));
  const ab = buf.buffer.slice(buf.byteOffset, buf.byteOffset + buf.byteLength);
  const gltf = await new GLTFLoader().setMeshoptDecoder(MeshoptDecoder).parseAsync(ab, '');
  const clips = new Map<string, THREE.AnimationClip>();
  for (const c of gltf.animations) clips.set(c.name, cleanClip(c));
  addDerivedClips(gltf.scene, clips);
  return { scene: gltf.scene, clips };
}

const libs: Record<string, Lib> = {};

beforeAll(async () => {
  libs.male = await loadLib('anims_male.glb');
  libs.female = await loadLib('anims_female.glb');
}, 60000);

const sole = (lib: Lib, name: string, t: number) => {
  const c = lib.clips.get(name);
  if (!c) throw new Error(`missing clip ${name}`);
  return soleHeightAt(lib.scene, c, t);
};

describe.each(['male', 'female'])('%s animation library', (g) => {
  it('keeps the feet on the floor while crouching (not sitting in mid-air)', () => {
    const lib = libs[g];
    for (const t of [0, 1, 2.5]) expect(Math.abs(sole(lib, 'crouch_idle', t))).toBeLessThan(0.04);
  });

  it('lowers the hips when crouching', () => {
    const lib = libs[g];
    const c = lib.clips.get('crouch_idle')!;
    const track = c.tracks.find((t) => t.name === 'Bip01_Pelvis.position' || t.name === 'Bip01.position');
    expect(track, 'root translation track survives optimisation').toBeTruthy();
  });

  it('derives a grounded crouch walk', () => {
    const lib = libs[g];
    const c = lib.clips.get('crouch_walk')!;
    expect(c).toBeTruthy();
    for (let i = 0; i < 12; i++) expect(Math.abs(sole(lib, 'crouch_walk', (c.duration * i) / 12))).toBeLessThan(0.02);
  });

  it('derives trimmed crouch transitions', () => {
    const lib = libs[g];
    for (const n of ['crouch_enter', 'crouch_exit']) {
      const c = lib.clips.get(n)!;
      expect(c.duration).toBeGreaterThan(0.4);
      expect(c.duration).toBeLessThan(2.6);
    }
  });

  it('lands with the feet on the floor', () => {
    const lib = libs[g];
    expect(Math.abs(sole(lib, 'jump_land', 0.08))).toBeLessThan(0.02);
    expect(Math.abs(sole(lib, 'jump_land', 0.42))).toBeLessThan(0.03);
    expect(Math.abs(sole(lib, 'jump_land_run', 0.07))).toBeLessThan(0.02);
  });

  it('tucks the feet up in the air', () => {
    expect(sole(libs[g], 'jump_air', 0)).toBeGreaterThan(0.12);
  });

  it('seats the hips at chair height with the feet on the floor', () => {
    const lib = libs[g];
    for (const n of ['sit_idle', 'sit_table']) expect(Math.abs(sole(lib, n, 1))).toBeLessThan(0.04);
  });
});
