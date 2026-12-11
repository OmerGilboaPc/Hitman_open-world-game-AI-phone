// Optimise raw Blender exports (build/) into web-ready assets (public/assets/).
//
//   node tools/optimize-assets.mjs [lobby] [characters]
//
// Level:      dedup/prune, texture resize (props <= 512, hero floor/wall materials <= 1024) + WebP,
//             meshopt compression with quantisation; lightmaps -> WebP; probe + backdrop copied.
// Characters: textures already WebP from the Blender step; skeleton-only animation tracks kept
//             (rotation for all bones, translation for Bip01/Bip01_Pelvis), resampled, meshopt.
import { NodeIO } from '@gltf-transform/core';
import { ALL_EXTENSIONS } from '@gltf-transform/extensions';
import { dedup, prune, resample, textureCompress, meshopt, weld, simplifyPrimitive } from '@gltf-transform/functions';
import { MeshoptEncoder, MeshoptDecoder, MeshoptSimplifier } from 'meshoptimizer';
import sharp from 'sharp';
import fs from 'node:fs';
import path from 'node:path';

const ROOT = path.resolve(path.dirname(new URL(import.meta.url).pathname), '..');
const BUILD = path.join(ROOT, 'build');
const OUT = path.join(ROOT, 'public', 'assets');
const which = new Set(process.argv.slice(2));
const all = which.size === 0;

await MeshoptEncoder.ready;
await MeshoptSimplifier.ready;
await MeshoptDecoder.ready;
const io = new NodeIO()
  .registerExtensions(ALL_EXTENSIONS)
  .registerDependencies({ 'meshopt.encoder': MeshoptEncoder, 'meshopt.decoder': MeshoptDecoder });

const kb = (n) => `${(n / 1024).toFixed(0)} KB`;
const size = (f) => fs.statSync(f).size;

async function optimiseLobby() {
  const src = path.join(BUILD, 'lobby');
  const dst = path.join(OUT, 'lobby');
  fs.mkdirSync(dst, { recursive: true });
  const doc = await io.read(path.join(src, 'lobby.glb'));
  await gradeTextures(doc);
  simplifyHeavyProps(doc);
  // Hero surfaces seen up close and across the whole room keep 2048 textures.
  const HERO = /(marble014|floor|wallstone|marble020|onyx|walnut)/i;
  await doc.transform(
    dedup(),
    prune(),
    weld({}),
    textureCompress({
      encoder: sharp,
      targetFormat: 'webp',
      quality: 86,
      // Props are seen at 1-10 m on a phone screen; 512 keeps GPU memory sane on iOS
      // (110 textures at 1024^2 would be ~600 MB once uploaded with mipmaps).
      resize: [512, 512],
      pattern: new RegExp(`^(?!.*${HERO.source.slice(1, -1)}).*$`, 'i'),
    }),
    textureCompress({ encoder: sharp, targetFormat: 'webp', quality: 86, resize: [1024, 1024] }),
    meshopt({ encoder: MeshoptEncoder, level: 'medium' }),
  );
  await io.write(path.join(dst, 'lobby.glb'), doc);
  console.log('lobby.glb', kb(size(path.join(src, 'lobby.glb'))), '->', kb(size(path.join(dst, 'lobby.glb'))));

  const manifest = JSON.parse(fs.readFileSync(path.join(src, 'manifest.json'), 'utf8'));
  for (const [atlas, meta] of Object.entries(manifest.lightmaps)) {
    const out = `lm_${atlas}.webp`;
    // near-lossless keeps smooth gradients free of banding/blocking
    await sharp(path.join(src, meta.file)).webp({ nearLossless: true, quality: 70, effort: 6 }).toFile(path.join(dst, out));
    console.log(meta.file, kb(size(path.join(src, meta.file))), '->', out, kb(size(path.join(dst, out))));
    meta.file = out;
  }
  fs.copyFileSync(path.join(src, manifest.probe.file), path.join(dst, manifest.probe.file));
  if (manifest.background) {
    const out = 'exterior.webp';
    await sharp(path.join(src, manifest.background.file)).webp({ quality: 82 }).toFile(path.join(dst, out));
    manifest.background.file = out;
  }
  fs.writeFileSync(path.join(dst, 'manifest.json'), JSON.stringify(manifest));
}

/**
 * Tone down the plaster albedo: at 512 px stretched over 7 m walls its blotches read as dirt.
 * Albedo-only change, so the baked lighting stays valid.
 */
async function gradeTextures(doc) {
  for (const tex of doc.getRoot().listTextures()) {
    if (tex.getName() === 'rug_col2') {
      // the dyed rug read almost black under the warm light; lift it toward a deep teal
      const out = await sharp(Buffer.from(tex.getImage())).removeAlpha().linear([1.7, 1.7, 1.7], [4, 6, 6]).png().toBuffer();
      tex.setImage(new Uint8Array(out)).setMimeType('image/png');
      console.log('graded', tex.getName());
      continue;
    }
    if (!/^(plaster_col2|ceiling_col2)$/.test(tex.getName())) continue;
    const img = sharp(Buffer.from(tex.getImage()));
    const { channels } = await img.stats();
    const a = 0.42; // keep 42% of the original contrast
    const lift = 1.05;
    const mul = channels.slice(0, 3).map(() => a * lift);
    const add = channels.slice(0, 3).map((c) => c.mean * (1 - a) * lift);
    const out = await img.removeAlpha().linear(mul, add).png().toBuffer();
    tex.setImage(new Uint8Array(out)).setMimeType('image/png');
    console.log('graded', tex.getName());
  }
}

/**
 * Unlit-by-lightmap props (foliage) are the triangle hogs: ten potted plants at ~24k triangles
 * each were ~45% of the level. Simplify meshes without lightmap UVs (no bake dependency).
 */
function simplifyHeavyProps(doc) {
  const TARGET = 6000;
  for (const mesh of doc.getRoot().listMeshes()) {
    for (const prim of mesh.listPrimitives()) {
      if (prim.getAttribute('TEXCOORD_1')) continue;
      const idx = prim.getIndices();
      const tris = (idx ? idx.getCount() : prim.getAttribute('POSITION').getCount()) / 3;
      if (tris < TARGET * 1.4) continue;
      simplifyPrimitive(prim, { simplifier: MeshoptSimplifier, ratio: TARGET / tris, error: 0.02 });
      const after = (prim.getIndices()?.getCount() ?? 0) / 3;
      console.log('simplified', mesh.getName(), tris, '->', after);
    }
  }
}

async function optimiseCharacters() {
  const src = path.join(BUILD, 'characters');
  const dst = path.join(OUT, 'characters');
  fs.mkdirSync(dst, { recursive: true });
  const files = fs.readdirSync(src).filter((f) => f.endsWith('.glb'));
  // union of skeleton joint names over all character models
  const joints = new Set();
  for (const f of files.filter((f) => !f.startsWith('anims_'))) {
    const doc = await io.read(path.join(src, f));
    for (const s of doc.getRoot().listSkins()) for (const j of s.listJoints()) joints.add(j.getName());
  }
  for (const f of files) {
    const doc = await io.read(path.join(src, f));
    if (f.startsWith('anims_')) {
      // drop channels the runtime would discard anyway
      for (const anim of doc.getRoot().listAnimations()) {
        for (const ch of anim.listChannels()) {
          const node = ch.getTargetNode()?.getName() ?? '';
          const p = ch.getTargetPath();
          const keep =
            (joints.size === 0 || joints.has(node)) &&
            (p === 'rotation' || (p === 'translation' && /^(Bip01|Bip01_Pelvis)$/.test(node)));
          if (!keep) {
            ch.getSampler()?.dispose();
            ch.dispose();
          }
        }
      }
      // the library's own reference mesh is not needed
      for (const m of doc.getRoot().listMeshes()) m.dispose();
      await doc.transform(prune({ keepLeaves: true }), resample({ tolerance: 2e-4 }), dedup());
    } else {
      await doc.transform(dedup(), prune());
    }
    await doc.transform(meshopt({ encoder: MeshoptEncoder, level: 'medium' }));
    await io.write(path.join(dst, f), doc);
    console.log(f, kb(size(path.join(src, f))), '->', kb(size(path.join(dst, f))));
  }
}

if (all || which.has('lobby')) await optimiseLobby();
if (all || which.has('characters')) await optimiseCharacters();
