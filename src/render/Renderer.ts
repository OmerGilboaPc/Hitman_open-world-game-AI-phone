import * as THREE from 'three';
import {
  BlendFunction,
  BloomEffect,
  Effect,
  EffectComposer,
  EffectPass,
  FXAAEffect,
  RenderPass,
  SMAAEffect,
  ToneMappingEffect,
  ToneMappingMode,
  VignetteEffect,
} from 'postprocessing';
import type { QualityProfile } from '../core/Settings';

/**
 * WebGL2 renderer + post-processing chain configured per quality profile.
 *
 * Colour pipeline: linear HDR scene -> half-float composer -> bloom -> ACES filmic tone mapping
 * -> sRGB output. Exposure is controlled through the tone mapping effect.
 */
/**
 * Linear exposure + camera white balance, applied before tone mapping (postprocessing ignores
 * gl.toneMappingExposure). The lobby is lit with warm 3000 K fixtures; like a real camera we
 * balance partly toward them so whites read as warm-white instead of orange.
 */
class ExposureEffect extends Effect {
  constructor() {
    super(
      'ExposureEffect',
      `uniform float exposure;
      uniform vec3 whiteBalance;
      void mainImage(const in vec4 inputColor, const in vec2 uv, out vec4 outputColor) {
        outputColor = vec4(inputColor.rgb * exposure * whiteBalance, inputColor.a);
      }`,
      {
        blendFunction: BlendFunction.SET,
        uniforms: new Map<string, THREE.Uniform>([
          ['exposure', new THREE.Uniform(1)],
          ['whiteBalance', new THREE.Uniform(new THREE.Vector3(0.9, 0.97, 1.16))],
        ]),
      },
    );
  }
  set exposure(v: number) {
    this.uniforms.get('exposure')!.value = v;
  }
}

export class Renderer {
  readonly gl: THREE.WebGLRenderer;
  composer!: EffectComposer;
  private bloom?: BloomEffect;
  private toneMapping!: ToneMappingEffect;
  private exposure = new ExposureEffect();
  pixelRatio = 1;
  profile!: QualityProfile;
  private scene!: THREE.Scene;
  private camera!: THREE.Camera;
  private width = 1;
  private height = 1;

  constructor(canvas: HTMLCanvasElement) {
    const gl = new THREE.WebGLRenderer({
      canvas,
      antialias: false,
      powerPreference: 'high-performance',
      stencil: false,
      depth: true,
      alpha: false,
      preserveDrawingBuffer: new URLSearchParams(location.search).has('capture'),
    });
    gl.outputColorSpace = THREE.SRGBColorSpace;
    gl.toneMapping = THREE.NoToneMapping; // tone mapping happens in the effect chain
    gl.shadowMap.type = THREE.PCFSoftShadowMap;
    gl.info.autoReset = false;
    this.gl = gl;
  }

  configure(profile: QualityProfile, scene: THREE.Scene, camera: THREE.Camera, exposure: number): void {
    this.profile = profile;
    this.scene = scene;
    this.camera = camera;
    this.gl.shadowMap.enabled = profile.shadows;
    this.composer?.dispose();
    const composer = new EffectComposer(this.gl, {
      frameBufferType: THREE.HalfFloatType,
      multisampling: profile.msaa,
    });
    composer.addPass(new RenderPass(scene, camera));
    const effects: Effect[] = [this.exposure];
    if (profile.bloom) {
      this.bloom = new BloomEffect({
        mipmapBlur: true,
        luminanceThreshold: 1.6,
        luminanceSmoothing: 0.35,
        intensity: 0.55,
        radius: 0.72,
        levels: profile.id === 'high' ? 7 : 5,
      });
      effects.push(this.bloom);
    }
    this.toneMapping = new ToneMappingEffect({ mode: ToneMappingMode.ACES_FILMIC });
    effects.push(this.toneMapping);
    effects.push(new VignetteEffect({ offset: 0.32, darkness: 0.42 }));
    composer.addPass(new EffectPass(camera, ...effects));
    if (profile.fxaa) composer.addPass(new EffectPass(camera, new FXAAEffect()));
    else if (profile.msaa === 0) composer.addPass(new EffectPass(camera, new SMAAEffect()));
    this.composer = composer;
    this.setExposure(exposure);
    this.setPixelRatio(Math.min(profile.startPixelRatio, devicePixelRatio || 1));
  }

  setExposure(e: number): void {
    this.exposure.exposure = e;
  }

  setPixelRatio(pr: number): void {
    this.pixelRatio = pr;
    this.gl.setPixelRatio(pr);
    this.resize(this.width, this.height);
  }

  resize(w: number, h: number): void {
    this.width = Math.max(1, w);
    this.height = Math.max(1, h);
    this.gl.setSize(this.width, this.height, false);
    this.composer?.setSize(this.width, this.height, false);
    if (this.camera instanceof THREE.PerspectiveCamera) {
      this.camera.aspect = this.width / this.height;
      this.camera.updateProjectionMatrix();
    }
  }

  render(dt: number): void {
    this.gl.info.reset();
    this.composer.render(dt);
  }

  dispose(): void {
    this.composer?.dispose();
    this.gl.dispose();
  }

  get size() {
    return { width: this.width, height: this.height, scene: this.scene };
  }
}
