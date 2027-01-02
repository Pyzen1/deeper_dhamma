/**
 * Woodland GLSL shader patcher for floor splatting, animated water, swaying foliage,
 * bark, and rock surfaces with dappled canopy sunlight.
 */
import { FIELD_SIZE, FIELD_HALF } from "../world_bounds.js";

const SUNLIGHT_GLSL = `
  varying vec3 vWorldPos;
  varying vec3 vWorldNormal;
  uniform float tForest;
  uniform float uDappleContrast;
  uniform sampler2D noiseForest;
  vec3 woodlandSunlight(vec3 p) {
    vec2 uv = (p.xz - p.y * vec2(0.696, 0.478)) * 0.015;
    vec2 sway = 0.0022 * vec2(sin(tForest * 0.42 + 6.0 * uv.y), cos(tForest * 0.30 - 4.0 * uv.x));
    vec4 n = texture2D(noiseForest, uv + sway);
    float beam = smoothstep(0.32, 0.66, dot(n, vec4(0.47, 0.27, 0.15, 0.11)));
    float fleck = smoothstep(0.54, 0.76, dot(texture2D(noiseForest, uv * 2.5 - sway), vec4(0.26, 0.26, 0.27, 0.21)));
    vec3 shadeTint = mix(vec3(1.0), vec3(0.44, 0.54, 0.62), uDappleContrast);
    vec3 sunTint = mix(vec3(1.0), vec3(1.24, 1.15, 0.98), uDappleContrast);
    return mix(shadeTint, sunTint, beam) + fleck * (0.30 * uDappleContrast) * vec3(1.0, 0.80, 0.44);
  }
`;

const COTANGENT_FRAME_GLSL = `
  mat3 buildTbn(vec3 N, vec3 p, vec2 uv) {
    vec3 dp1 = dFdx(p);
    vec3 dp2 = dFdy(p);
    vec2 duv1 = dFdx(uv);
    vec2 duv2 = dFdy(uv);
    vec3 dp2perp = cross(dp2, N);
    vec3 dp1perp = cross(N, dp1);
    vec3 T = dp2perp * duv1.x + dp1perp * duv2.x;
    vec3 B = dp2perp * duv1.y + dp1perp * duv2.y;
    float invmax = inversesqrt(max(dot(T, T), dot(B, B)) + 1e-8);
    return mat3(T * invmax, B * invmax, N);
  }
`;

const OCCLUSION_DITHER_GLSL = `
  uniform vec3 uAvatarPos;
  float bayer4(vec2 p) {
    vec2 c = mod(floor(p), 4.0);
    int idx = int(c.x) + int(c.y) * 4;
    float m = 0.0;
    if (idx == 0) m = 0.0; else if (idx == 1) m = 8.0; else if (idx == 2) m = 2.0; else if (idx == 3) m = 10.0;
    else if (idx == 4) m = 12.0; else if (idx == 5) m = 4.0; else if (idx == 6) m = 14.0; else if (idx == 7) m = 6.0;
    else if (idx == 8) m = 3.0; else if (idx == 9) m = 11.0; else if (idx == 10) m = 1.0; else if (idx == 11) m = 9.0;
    else if (idx == 12) m = 15.0; else if (idx == 13) m = 7.0; else if (idx == 14) m = 13.0; else m = 5.0;
    return (m + 0.5) / 16.0;
  }
`;

export function createWoodlandShaderApplier(sharedUniforms, { secondaryPair, cliffPair, trailTexRef }) {
  return function applyWoodlandShader(mat, kind) {
    mat.customProgramCacheKey = () => `patipada-v4-${kind}`;
    mat.onBeforeCompile = (shader) => {
      Object.assign(shader.uniforms, sharedUniforms);
      if (kind === "floor") {
        shader.uniforms.trailMap = trailTexRef;
        shader.uniforms.duffMap = { value: secondaryPair.map };
        shader.uniforms.duffNormal = { value: secondaryPair.normal };
        shader.uniforms.cliffMap = { value: cliffPair.map };
        shader.uniforms.cliffNormal = { value: cliffPair.normal };
      }

      let vPre = `varying vec3 vWorldPos;\nvarying vec3 vWorldNormal;\nuniform float tForest;\n`;
      if (kind === "flora" || kind === "foliage_card") vPre += `attribute float bend;\nvarying vec2 vVeinUv;\n`;
      if (kind === "water") vPre += `varying vec2 vPondUv;\n`;

      shader.vertexShader = vPre + shader.vertexShader.replace(
        "#include <begin_vertex>",
        `
        #include <begin_vertex>
        ${
          kind === "flora" || kind === "foliage_card"
            ? `
            #ifdef USE_INSTANCING
              vec3 wpBase = (modelMatrix * instanceMatrix * vec4(transformed, 1.0)).xyz;
            #else
              vec3 wpBase = (modelMatrix * vec4(transformed, 1.0)).xyz;
            #endif
            float wPhase = tForest * 1.55 + wpBase.x * 0.42 + wpBase.z * 0.28;
            transformed.x += bend * (0.052 * sin(wPhase) + 0.024 * cos(wPhase * 1.83));
            transformed.z += bend * 0.030 * sin(wPhase * 0.67);
          `
            : ""
        }
        #ifdef USE_INSTANCING
          vWorldPos = (modelMatrix * instanceMatrix * vec4(transformed, 1.0)).xyz;
          vWorldNormal = normalize(mat3(modelMatrix) * mat3(instanceMatrix) * objectNormal);
        #else
          vWorldPos = (modelMatrix * vec4(transformed, 1.0)).xyz;
          vWorldNormal = normalize(mat3(modelMatrix) * objectNormal);
        #endif
        `
      );
      if (kind === "flora" || kind === "foliage_card") {
        shader.vertexShader = shader.vertexShader.replace("#include <uv_vertex>", "#include <uv_vertex>\nvVeinUv = uv;");
      }
      if (kind === "water") {
        shader.vertexShader = shader.vertexShader.replace("#include <uv_vertex>", "#include <uv_vertex>\nvPondUv = uv;");
      }

      let fPre =
        SUNLIGHT_GLSL +
        `\nuniform vec3 uSoilTintA, uSoilTintB, uCliffTint, uShoreTint, uBedTint;\n` +
        `uniform float uSlopeRockStart, uAridity, uWaterLevel, uConfluenceSplit, uNorthSnow;\n`;
      if (kind === "floor") {
        fPre += COTANGENT_FRAME_GLSL + `\nuniform sampler2D trailMap, duffMap, duffNormal, cliffMap, cliffNormal;\n`;
      } else if (kind === "water") {
        fPre += `\nvarying vec2 vPondUv;\nuniform vec3 deepCol, secondaryDeepCol, shoalCol;\n`;
      } else if (kind === "flora" || kind === "foliage_card") {
        fPre += `\nvarying vec2 vVeinUv;\n`;
      }
      if (kind === "foliage_card" || kind === "bark") {
        fPre += OCCLUSION_DITHER_GLSL;
      }
      shader.fragmentShader = fPre + shader.fragmentShader;

      if (kind === "floor") {
        shader.fragmentShader = shader.fragmentShader.replace(
          "#include <map_fragment>",
          `
          vec2 gXZ = vWorldPos.xz;
          vec4 nBroad = texture2D(noiseForest, gXZ * 0.024);
          vec4 nFine = texture2D(noiseForest, gXZ * 0.145);
          vec2 trailUV = (gXZ + vec2(${FIELD_HALF.toFixed(1)}) + (nBroad.gb - 0.5) * 1.15 + (nFine.rg - 0.5) * 0.35) / ${FIELD_SIZE.toFixed(1)};
          float inField = step(0.005, trailUV.x) * step(trailUV.x, 0.995) * step(0.005, trailUV.y) * step(trailUV.y, 0.995);
          vec3 fieldVal = texture2D(trailMap, clamp(trailUV, 0.0, 1.0)).rgb * inField;
          float pathMask = fieldVal.r;
          float aoDab = fieldVal.g;
          float forestMask = fieldVal.b;

          vec2 earthUV = vec2(gXZ.x, -gXZ.y) * 0.068 + (nBroad.rb - 0.5) * 0.028;
          vec2 mossUV = vec2(gXZ.x, -gXZ.y) * 0.078 + (nBroad.gb - 0.5) * 0.020;
          vec2 cliffUV = vec2(gXZ.x * 0.065 + gXZ.y * 0.035, vWorldPos.y * 0.11);

          vec3 dirtSample = texture2D(map, earthUV).rgb;
          vec3 duffSample = texture2D(duffMap, mossUV).rgb;
          vec3 cliffSample = texture2D(cliffMap, cliffUV).rgb;
          float duffLuma = dot(duffSample, vec3(0.29, 0.57, 0.14));

          vec3 coverCol = mix(duffSample, vec3(duffLuma), 0.62) * uSoilTintB * (0.78 + 0.64 * nBroad.g + 0.24 * nFine.r);
          vec3 earthCol = dirtSample * uSoilTintA * 1.45 * (0.78 + 0.42 * nBroad.r + 0.22 * pathMask + 0.14 * nFine.g);

          float spread = dot(nBroad, vec4(0.44, 0.30, 0.15, 0.11)) + 0.13 * (nFine.r - 0.5);
          float erosion = pathMask * 0.86 + 0.48 * (0.46 - spread) + uAridity * 0.34 - forestMask * 0.26;
          float coverMask = 1.0 - smoothstep(0.0, 0.46, erosion);
          coverMask *= smoothstep(0.10, 0.40, spread + 0.38 * aoDab);

          vec3 soil = mix(earthCol, coverCol, coverMask);

          float slope = 1.0 - clamp(vWorldNormal.y, 0.0, 1.0);
          float rockMask = smoothstep(uSlopeRockStart * 0.55, uSlopeRockStart * 1.35, slope);
          soil = mix(soil, cliffSample * uCliffTint * 1.38, rockMask);

          float snowMask = uNorthSnow * smoothstep(26.0, 48.0, vWorldPos.y) * smoothstep(-155.0, -245.0, gXZ.y);
          soil = mix(soil, vec3(0.92, 0.94, 0.96), snowMask * 0.82);

          float shoreBand = 1.0 - smoothstep(-0.35, 0.60, vWorldPos.y - uWaterLevel);
          soil = mix(soil, uShoreTint * (0.88 + 0.22 * nFine.r), shoreBand * (1.0 - rockMask * 0.7) * 0.72);
          float deepBed = 1.0 - smoothstep(-1.35, -0.05, vWorldPos.y - uWaterLevel);
          soil = mix(soil, uBedTint, deepBed * 0.88);

          soil *= (1.0 - 0.62 * aoDab);
          diffuseColor.rgb = soil;
          `
        );
        shader.fragmentShader = shader.fragmentShader.replace(
          "#include <normal_fragment_maps>",
          `
          vec3 nEarth = texture2D(normalMap, earthUV).xyz * 2.0 - 1.0;
          vec3 nMoss = texture2D(duffNormal, mossUV).xyz * 2.0 - 1.0;
          vec3 nCliff = texture2D(cliffNormal, cliffUV).xyz * 2.0 - 1.0;
          vec3 mapN = mix(mix(nEarth, nMoss, coverMask), nCliff, rockMask);
          mapN.xy *= 0.95;
          mat3 splatTbn = buildTbn(normalize(normal), -vViewPosition, earthUV);
          normal = normalize(splatTbn * mapN);
          `
        );
      }

      if (kind === "water") {
        shader.fragmentShader = shader.fragmentShader.replace(
          "#include <map_fragment>",
          `
          vec2 wUV = vWorldPos.xz;
          float nA = texture2D(noiseForest, wUV * 0.065 + vec2(tForest * 0.025, -tForest * 0.04)).r;
          float nB = texture2D(noiseForest, wUV * 0.14 + vec2(-tForest * 0.018, tForest * 0.032)).g;
          float shimmer = smoothstep(0.55, 0.80, nA * 0.55 + nB * 0.45);
          float edgeDist = min(vPondUv.x, 1.0 - vPondUv.x);
          float depthT = smoothstep(0.05, 0.40, edgeDist + (nA - 0.5) * 0.12);
          float splitT = uConfluenceSplit * smoothstep(-6.0, 14.0, wUV.x - 16.0 + wUV.y * 0.25);
          vec3 targetDeep = mix(deepCol, secondaryDeepCol, splitT);
          vec3 waterCol = mix(shoalCol, targetDeep, depthT);
          waterCol += shimmer * vec3(0.26, 0.32, 0.28);
          float edgeFade = smoothstep(0.0, 0.14, edgeDist + (nB - 0.5) * 0.04);
          float foam = (1.0 - smoothstep(0.02, 0.12, edgeDist + (nB - 0.5) * 0.05)) * 0.24;
          waterCol = mix(waterCol, vec3(0.88, 0.90, 0.84), foam);
          diffuseColor.rgb = waterCol;
          diffuseColor.a = edgeFade * mix(0.62, 0.94, depthT);
          `
        );
      }

      if (kind === "flora") {
        shader.fragmentShader = shader.fragmentShader.replace(
          "#include <color_fragment>",
          `
          #include <color_fragment>
          vec2 rUV = vWorldPos.xz + vWorldPos.y * vec2(0.31, 0.52);
          vec4 flk = texture2D(noiseForest, rUV * 0.72);
          vec4 dst = texture2D(noiseForest, rUV * 1.65);
          diffuseColor.rgb *= 0.80 + 0.14 * flk.g + 0.16 * flk.a + 0.14 * dst.a;
          if (vVeinUv.y > 0.0) {
            float ribs = sin(vVeinUv.y * 42.0 - abs(vVeinUv.x) * 6.0);
            float margin = 1.0 - smoothstep(0.0, 0.12, abs(vVeinUv.x));
            diffuseColor.rgb *= 0.91 + 0.36 * margin + 0.16 * pow(0.5 + 0.5 * ribs, 6.0);
            diffuseColor.rgb += vec3(0.036, 0.030, 0.010) * margin;
          }
          `
        );
      }

      if (kind === "foliage_card") {
        shader.fragmentShader = shader.fragmentShader.replace(
          "#include <alphatest_fragment>",
          `
          #include <alphatest_fragment>
          vec3 camToAv = uAvatarPos - cameraPosition;
          float avDist = length(camToAv);
          if (avDist < 38.0) {
            vec3 camDir = camToAv / max(avDist, 1e-4);
            vec3 toFrag = vWorldPos - cameraPosition;
            float camDist = length(toFrag);
            float proj = dot(toFrag, camDir);
            float perp = length(toFrag - camDir * proj);
            float inCorridor = smoothstep(0.15, 1.1, proj)
              * (1.0 - smoothstep(avDist - 2.2, avDist - 0.7, proj))
              * (1.0 - smoothstep(0.55, 1.45, perp));
            float nearLens = 1.0 - smoothstep(1.1, 2.4, camDist);
            float occFade = clamp(max(inCorridor * 0.92, nearLens), 0.0, 0.96);
            if (occFade > 0.02 && bayer4(gl_FragCoord.xy) < occFade) discard;
          }
          `
        );
      }

      if (kind === "bark") {
        shader.fragmentShader = shader.fragmentShader.replace(
          "#include <lights_fragment_end>",
          `
          vec3 camToAvB = uAvatarPos - cameraPosition;
          float avDistB = length(camToAvB);
          if (avDistB < 36.0) {
            vec3 camDirB = camToAvB / max(avDistB, 1e-4);
            vec3 toFragB = vWorldPos - cameraPosition;
            float camDistB = length(toFragB);
            float projB = dot(toFragB, camDirB);
            float perpB = length(toFragB - camDirB * projB);
            float inCorridorB = smoothstep(0.1, 0.85, projB)
              * (1.0 - smoothstep(avDistB - 2.0, avDistB - 1.2, projB))
              * (1.0 - smoothstep(0.35, 0.85, perpB))
              * (1.0 - smoothstep(4.2, 5.8, camDistB));
            float nearLensB = 1.0 - smoothstep(0.85, 1.85, camDistB);
            float occFadeB = clamp(max(inCorridorB * 0.90, nearLensB), 0.0, 0.95);
            if (occFadeB > 0.02 && bayer4(gl_FragCoord.xy) < occFadeB) discard;
          }
          #include <lights_fragment_end>
          `
        );
      }

      if (kind === "floor" || kind === "water" || kind === "flora" || kind === "foliage_card" || kind === "rock" || kind === "bark" || kind === "arch") {
        const dMul = kind === "rock" ? "1.45" : kind === "arch" ? "1.38" : kind === "foliage_card" ? "1.32" : "1.22";
        const iMul = kind === "bark" || kind === "rock" ? "1.28" : kind === "arch" ? "1.56" : kind === "foliage_card" ? "1.24" : "0.78";
        const sunMix = kind === "arch"
          ? "mix(vec3(1.0), woodlandSunlight(vWorldPos), 0.30)"
          : kind === "foliage_card"
            ? "mix(vec3(1.0), woodlandSunlight(vWorldPos), 0.55)"
            : "woodlandSunlight(vWorldPos)";
        shader.fragmentShader = shader.fragmentShader.replace(
          "#include <lights_fragment_end>",
          `
          #include <lights_fragment_end>
          reflectedLight.directDiffuse *= ${dMul};
          reflectedLight.indirectDiffuse *= ${iMul};
          `
        );
        shader.fragmentShader = shader.fragmentShader.replace(
          "#include <opaque_fragment>",
          `
          outgoingLight *= ${sunMix};
          #include <opaque_fragment>
          `
        );
      }
    };
  };
}
