// Optimise raw Blender exports (build/) into web-ready assets (public/assets/).
//
//   node tools/optimize-assets.mjs [hotel] [lobby] [characters]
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
import crypto from 'node:crypto';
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

/**
 * Root/pelvis translation channels to keep. glTF node names keep Blender's spaces ("Bip01 Pelvis");
 * three.js only sanitises them to "Bip01_Pelvis" at load time, so accept both spellings. (Until
 * phase 3 this matched only the underscore form, which silently dropped every pelvis track: hips
 * stayed at standing height, so crouch and sit poses floated above the floor.)
 */
const ROOT_MOTION_NODES = /^Bip01([ _]Pelvis)?$/;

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
            (p === 'rotation' || (p === 'translation' && ROOT_MOTION_NODES.test(node)));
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

/**
 * Hotel (Milestone 2): one glTF per zone sharing a texture folder. Every texture is encoded once
 * to WebP under tex/ (content-hashed name) and referenced by URI from all zones, so the runtime's
 * SharedTexturePlugin uploads each image to the GPU once however many zones use it.
 * Sizes are conservative for iOS memory: hero floor/wall surfaces 1024, everything else 512.
 */
async function optimiseHotel() {
  const src = path.join(BUILD, 'hotel');
  const gsrc = path.join(src, 'gltf');
  const dst = path.join(OUT, 'hotel');
  fs.rmSync(dst, { recursive: true, force: true });
  fs.mkdirSync(path.join(dst, 'tex'), { recursive: true });
  const manifest = JSON.parse(fs.readFileSync(path.join(src, 'manifest.json'), 'utf8'));
  const HERO = /(marble014|marble021|marble006|checker|floor|parquet|wood_floor|wallstone|marble020|onyx|walnut)/i;
  const encoded = new Map(); // source uri -> output uri
  const bufs = new Map(); // output uri -> bytes
  // Poly Haven props (…_diff_1k etc.): albedo 512, packed ARM / normal / roughness 256; small
  // table-top items 256 throughout. Architectural materials: hero albedo 1024 (detail maps 512),
  // others 512 (detail maps 256).
  const SMALL = /(goblet|vase|binder|stationery|laptop|clock|tea_set|cleaner|suitcase|statue|bust|crate|brass_pan|pot_enamel|cash|desk_lamp|wicker|mantel)/i;
  const texSize = (key) => {
    const prop = /_(1k|2k)\b/i.test(key);
    if (prop) {
      if (SMALL.test(key)) return 256;
      return /_diff_|_col|artwork_diff|canvas_diff|opacity/i.test(key) ? 512 : 256;
    }
    // architecture: detail maps (normal / roughness) carry less than albedo at phone resolution
    const detail = /(_nrm|_rgh|_n\.|_nor)/i.test(key);
    if (detail) return HERO.test(key) ? 512 : 256;
    return HERO.test(key) ? 1024 : 512;
  };
  let texBytes = 0;
  let gpuBytes = 0;
  for (const [zone, zd] of Object.entries(manifest.zones)) {
    const doc = await io.read(path.join(gsrc, zd.file));
    await gradeTextures(doc);
    simplifyHeavyProps(doc);
    await doc.transform(dedup(), prune(), weld({}));
    for (const tex of doc.getRoot().listTextures()) {
      const key = tex.getURI() || tex.getName();
      let uri = encoded.get(key);
      if (!uri) {
        const max = texSize(key);
        const img = sharp(Buffer.from(tex.getImage()));
        const meta = await img.metadata();
        const hasAlpha = !!meta.hasAlpha && /alpha|opacity|leaf|leaves|plant/i.test(key + tex.getName());
        let pipe = img.resize(max, max, { fit: 'inside', withoutEnlargement: true });
        if (!hasAlpha) pipe = pipe.removeAlpha();
        const buf = await pipe.webp({ quality: 86, alphaQuality: 90, effort: 5 }).toBuffer();
        const hash = crypto.createHash('sha1').update(buf).digest('hex').slice(0, 10);
        const base = path.basename(key).replace(/\.[a-z0-9]+$/i, '').replace(/[^a-z0-9_-]/gi, '_');
        uri = `tex/${base}-${hash}.webp`;
        fs.writeFileSync(path.join(dst, uri), buf);
        const m2 = await sharp(buf).metadata();
        texBytes += buf.length;
        gpuBytes += m2.width * m2.height * 4 * 1.33;
        encoded.set(key, uri);
        bufs.set(uri, new Uint8Array(buf));
      }
      // identical bytes for every texture sharing a URI (glTF-Transform refuses one URI for two images)
      tex.setURI(uri).setMimeType('image/webp').setImage(bufs.get(uri));
    }
    await doc.transform(meshopt({ encoder: MeshoptEncoder, level: 'medium' }));
    const bin = zd.file.replace(/\.gltf$/, '.bin');
    for (const b of doc.getRoot().listBuffers()) if (!b.getExtension?.('EXT_meshopt_compression')) b.setURI(bin);
    const { json, resources } = await io.writeJSON(doc);
    // images are written once above; only geometry buffers are per zone
    json.images?.forEach((im) => delete im.bufferView);
    fs.writeFileSync(path.join(dst, zd.file), JSON.stringify(json));
    let zb = 0;
    for (const [name, data] of Object.entries(resources)) {
      if (name.endsWith('.webp') || name.startsWith('tex/')) continue;
      fs.writeFileSync(path.join(dst, name), data);
      zb += data.length;
    }
    console.log(`zone ${zone}: ${zd.file} + ${kb(zb)} geometry`);
  }
  console.log(`textures: ${encoded.size} unique, ${kb(texBytes)} on disk, ~${(gpuBytes / 1048576).toFixed(0)} MB GPU (RGBA8 + mips)`);
  let lmBytes = 0;
  for (const [atlas, meta] of Object.entries(manifest.lightmaps)) {
    const out = `lm_${atlas}.webp`;
    const from = path.join(gsrc, meta.file);
    if (!fs.existsSync(from)) {
      console.warn('missing lightmap', meta.file);
      continue;
    }
    await sharp(from).webp({ nearLossless: true, quality: 70, effort: 6 }).toFile(path.join(dst, out));
    meta.file = out;
    lmBytes += size(path.join(dst, out));
    gpuBytes += meta.res * meta.res * 4;
  }
  console.log(`lightmaps: ${Object.keys(manifest.lightmaps).length}, ${kb(lmBytes)}`);
  for (const zd of Object.values(manifest.zones)) {
    const f = path.join(src, zd.probe.file);
    if (fs.existsSync(f)) fs.copyFileSync(f, path.join(dst, zd.probe.file));
    else console.warn('missing probe', zd.probe.file);
  }
  if (manifest.background) {
    const out = 'exterior.webp';
    await sharp(path.join(gsrc, manifest.background.file)).webp({ quality: 82 }).toFile(path.join(dst, out));
    manifest.background.file = out;
  }
  fs.writeFileSync(path.join(dst, 'manifest.json'), JSON.stringify(manifest));
  console.log(`hotel total GPU texture estimate ~${(gpuBytes / 1048576).toFixed(0)} MB`);
}

if (all || which.has('hotel')) await optimiseHotel();
if (which.has('lobby')) await optimiseLobby();
if (all || which.has('characters')) await optimiseCharacters();
