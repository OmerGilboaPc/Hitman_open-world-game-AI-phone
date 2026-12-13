import * as THREE from 'three';
import { GLTFLoader, type GLTF, type GLTFLoaderPlugin, type GLTFParser } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { HDRLoader } from 'three/examples/jsm/loaders/HDRLoader.js';
import { MeshoptDecoder } from 'three/examples/jsm/libs/meshopt_decoder.module.js';

/** Resolve a path under public/ against Vite's base URL (works under the GitHub Pages subpath). */
export function assetUrl(path: string): string {
  const base = import.meta.env.BASE_URL.endsWith('/') ? import.meta.env.BASE_URL : import.meta.env.BASE_URL + '/';
  return base + path.replace(/^\//, '');
}

export type ProgressFn = (loaded: number, total: number, label: string) => void;

/**
 * Central asset loading with byte-level progress aggregation and caching.
 */
export class Assets {
  readonly manager = new THREE.LoadingManager();
  private gltf = new GLTFLoader(this.manager);
  private hdr = new HDRLoader(this.manager);
  private tex = new THREE.TextureLoader(this.manager);
  private json = new THREE.FileLoader(this.manager);
  private gltfCache = new Map<string, Promise<GLTF>>();
  private progress = new Map<string, { loaded: number; total: number }>();
  onProgress: ProgressFn = () => undefined;
  label = '';

  /** textures referenced by URI, shared across glTF files (one download, one GPU upload) */
  private sharedTextures = new Map<string, Promise<THREE.Texture>>();

  constructor() {
    this.gltf.setMeshoptDecoder(MeshoptDecoder);
    this.gltf.register((parser) => new SharedTexturePlugin(parser, this.sharedTextures));
    this.json.setResponseType('json');
  }

  private track(url: string) {
    return (e: ProgressEvent) => {
      this.progress.set(url, { loaded: e.loaded, total: e.lengthComputable ? e.total : Math.max(e.loaded, 1) });
      let l = 0;
      let t = 0;
      for (const p of this.progress.values()) {
        l += p.loaded;
        t += p.total;
      }
      this.onProgress(l, t, this.label);
    };
  }

  loadGLTF(path: string): Promise<GLTF> {
    const url = assetUrl(path);
    let p = this.gltfCache.get(url);
    if (!p) {
      p = this.gltf.loadAsync(url, this.track(url));
      this.gltfCache.set(url, p);
    }
    return p;
  }

  loadHDR(path: string): Promise<THREE.DataTexture> {
    const url = assetUrl(path);
    return this.hdr.loadAsync(url, this.track(url));
  }

  async loadTexture(path: string, srgb = true): Promise<THREE.Texture> {
    const url = assetUrl(path);
    const t = await this.tex.loadAsync(url, this.track(url));
    t.colorSpace = srgb ? THREE.SRGBColorSpace : THREE.NoColorSpace;
    return t;
  }

  async loadJSON<T>(path: string): Promise<T> {
    const url = assetUrl(path);
    return (await this.json.loadAsync(url, this.track(url))) as T;
  }
}

/**
 * The hotel's zones are separate glTF files that reference the same texture files (marble, walnut,
 * fabrics...). GLTFLoader caches textures per file only; this plugin shares them across files by
 * resolved URI + sampler so each texture is downloaded, decoded and uploaded once.
 */
class SharedTexturePlugin implements GLTFLoaderPlugin {
  readonly name = 'AURELIAN_shared_textures';

  constructor(private parser: GLTFParser, private cache: Map<string, Promise<THREE.Texture>>) {}

  loadTexture(textureIndex: number): Promise<THREE.Texture> | null {
    const json = this.parser.json;
    const def = json.textures[textureIndex];
    const src = json.images?.[def.source];
    if (!src?.uri || src.uri.startsWith('data:')) return null;
    const url = THREE.LoaderUtils.resolveURL(src.uri, this.parser.options.path);
    const smp = def.sampler !== undefined ? json.samplers?.[def.sampler] ?? {} : {};
    const key = `${url}|${smp.wrapS ?? 10497}|${smp.wrapT ?? 10497}|${smp.magFilter ?? ''}|${smp.minFilter ?? ''}`;
    let p = this.cache.get(key);
    if (!p) {
      p = this.parser.loadTexture(textureIndex);
      this.cache.set(key, p);
    }
    return p;
  }
}
