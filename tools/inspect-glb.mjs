import { NodeIO } from '@gltf-transform/core';
import { ALL_EXTENSIONS } from '@gltf-transform/extensions';
import { MeshoptDecoder } from 'meshoptimizer';
await MeshoptDecoder.ready;
const io = new NodeIO().registerExtensions(ALL_EXTENSIONS).registerDependencies({ 'meshopt.decoder': MeshoptDecoder });
const doc = await io.read(process.argv[2]);
const root = doc.getRoot();
let tris = 0; const uvs = {};
const perMesh = [];
for (const m of root.listMeshes()) for (const p of m.listPrimitives()) {
  const ic = p.getIndices(); perMesh.push([m.getName(), (ic ? ic.getCount() : p.getAttribute('POSITION').getCount()) / 3]);
  const idx = p.getIndices(); tris += (idx ? idx.getCount() : p.getAttribute('POSITION').getCount()) / 3;
  const k = p.listSemantics().join(','); uvs[k] = (uvs[k] || 0) + 1;
}
console.log('meshes', root.listMeshes().length, 'nodes', root.listNodes().length, 'materials', root.listMaterials().length, 'tris', tris);
console.log('attribute sets', uvs);
const tex = root.listTextures().map(t => [t.getName() || t.getURI(), t.getMimeType(), (t.getImage()?.byteLength/1024|0)+'KB', t.getSize()?.join('x')]);
tex.sort((a,b)=>parseInt(b[2])-parseInt(a[2]));
console.log('textures', tex.length); for (const t of tex.slice(0, 60)) console.log(' ', t.join('  '));
perMesh.sort((a, b) => b[1] - a[1]);
console.log('heaviest meshes'); for (const [n, t] of perMesh.slice(0, 15)) console.log(' ', n, t);
