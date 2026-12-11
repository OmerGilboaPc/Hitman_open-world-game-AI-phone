import * as THREE from 'three';

/**
 * Shader patching for static, baked environment geometry.
 *
 * - Lightmapped materials take their diffuse lighting only from the Cycles-baked lightmap
 *   (the environment-map diffuse term is removed so light is not counted twice).
 * - Specular reflections are occluded by the lightmap brightness: corners, the underside of
 *   furniture and shadowed areas stop reflecting the bright probe.
 * - Reflections use a box-projected (parallax-corrected) environment probe, so the glossy marble
 *   floor reflects the walls, columns and chandeliers at the right place.
 * - Static materials ignore real-time lights: dynamic lights exist only for characters, and the
 *   environment is already fully lit by the bake.
 */

export interface ProbeBox {
  min: THREE.Vector3;
  max: THREE.Vector3;
  position: THREE.Vector3;
}

export interface StaticPatchOptions {
  lightmapped: boolean;
  boxProjection: ProbeBox | null;
  /** Lightmap irradiance (after intensity) at which reflections are fully unoccluded. */
  specRef?: number;
  /** Ignore real-time lights (default true). */
  unlit?: boolean;
}

/**
 * lights_fragment_begin with every real-time light loop compiled out, so static (baked) materials
 * skip punctual/hemisphere lights entirely. Done on the chunk text because three.js substitutes the
 * NUM_*_LIGHTS tokens with literals before compilation (macros cannot override them).
 */
const UNLIT_LIGHTS_BEGIN = THREE.ShaderChunk.lights_fragment_begin.replace(
  /NUM_(SUN|DIR|POINT|SPOT|RECT_AREA|HEMI)_LIGHTS > 0/g,
  '0 > 0',
);

let warned = false;

export function patchStaticMaterial(mat: THREE.MeshStandardMaterial, opts: StaticPatchOptions): void {
  const box = opts.boxProjection;
  const specRef = opts.specRef ?? 0.6;
  const unlit = opts.unlit ?? true;
  const key = `static:${opts.lightmapped ? 1 : 0}:${box ? 1 : 0}:${unlit ? 1 : 0}`;

  mat.customProgramCacheKey = () => key;
  mat.onBeforeCompile = (shader) => {
    shader.uniforms.uProbeMin = { value: box ? box.min : new THREE.Vector3() };
    shader.uniforms.uProbeMax = { value: box ? box.max : new THREE.Vector3() };
    shader.uniforms.uProbePos = { value: box ? box.position : new THREE.Vector3() };
    shader.uniforms.uSpecRef = { value: specRef };

    // world position varying for the box projection
    shader.vertexShader = shader.vertexShader
      .replace('#include <common>', '#include <common>\nvarying vec3 vStaticWorldPos;')
      .replace(
        '#include <project_vertex>',
        '#include <project_vertex>\nvStaticWorldPos = ( modelMatrix * vec4( transformed, 1.0 ) ).xyz;',
      );

    let fs = shader.fragmentShader.replace(
      '#include <common>',
      `#include <common>
varying vec3 vStaticWorldPos;
uniform vec3 uProbeMin;
uniform vec3 uProbeMax;
uniform vec3 uProbePos;
uniform float uSpecRef;
vec3 boxProjectDir( vec3 dirWorld ) {
  vec3 d = normalize( dirWorld );
  vec3 tMax = ( uProbeMax - vStaticWorldPos ) / d;
  vec3 tMin = ( uProbeMin - vStaticWorldPos ) / d;
  vec3 t = max( tMax, tMin );
  float dist = min( min( t.x, t.y ), t.z );
  return normalize( vStaticWorldPos + d * dist - uProbePos );
}`,
    );

    if (box) {
      fs = fs.replace(
        '#include <envmap_physical_pars_fragment>',
        THREE.ShaderChunk.envmap_physical_pars_fragment.replace(
          'reflectVec = transformDirectionByInverseViewMatrix( reflectVec, viewMatrix );',
          'reflectVec = transformDirectionByInverseViewMatrix( reflectVec, viewMatrix );\n\t\t\treflectVec = boxProjectDir( reflectVec );',
        ),
      );
      if (!fs.includes('boxProjectDir( reflectVec )') && !warned) {
        warned = true;
        console.warn('[StaticMaterial] box projection patch did not apply (three.js chunk changed)');
      }
    }

    if (unlit) fs = fs.replace('#include <lights_fragment_begin>', UNLIT_LIGHTS_BEGIN);

    if (opts.lightmapped) {
      let maps = THREE.ShaderChunk.lights_fragment_maps;
      maps = maps.replace('iblIrradiance += getIBLIrradiance( geometryNormal );', '');
      maps = maps.replace(
        'radiance += iblRadiance;',
        `float lmLum = dot( lightMapIrradiance, vec3( 0.2126, 0.7152, 0.0722 ) );
	radiance += iblRadiance * clamp( lmLum / uSpecRef, 0.08, 1.0 );`,
      );
      // lightMapIrradiance is declared inside the USE_LIGHTMAP block: hoist it.
      maps = maps.replace('vec3 lightMapIrradiance = lightMapTexel.rgb * lightMapIntensity;', 'lightMapIrradiance = lightMapTexel.rgb * lightMapIntensity;');
      fs = fs.replace('#include <lights_fragment_maps>', 'vec3 lightMapIrradiance = vec3( 1.0 );\n' + maps);
    }
    shader.fragmentShader = fs;
  };
  mat.needsUpdate = true;
}
