/* Reusable Single-Take Three.js Cinema Rig for /video-explainer-plus (v2, Mode: 3d)
 * Requires window.THREE (three@0.149.0, auto-injected by build.py when Mode: 3d or Studio3D is used).
 * Provides:
 *   - Deterministic hf-seek rendering via ExplainerStage (preserveDrawingBuffer: true, zero async loaders)
 *   - Procedural studio softbox PMREM HDRI reflections + safe anti-whiteout ACES Filmic bloom composer
 *   - Synchronous base64 IEEE-754 Float32 / Uint16 / Uint32 BufferGeometry loader (window.STUDIO_ASSETS)
 *   - Pure deterministic faceCamera (never mutates incrementally from previous frame)
 *   - Centripetal Catmull-Rom cameraSpline(keyframes, t) with continuous non-zero velocity & linear hold option
 *   - Per-studio Act Lifecycle (studio.registerAct + static Studio3D.registerAct) with lazy mount & GPU disposal
 *   - Declarative Atmosphere Track (setAtmosphereTrack) with pure t-keyed lighting/fog/bloom interpolation
 *   - 3D Comprehension Primitives: makeFlowTube, makeDiagramCard, makeBarChart3D, makeExplodedAssembly, mountChapterHUD
 */
(function (global) {
  "use strict";
  if (global.Studio3D) return;

  function clamp(v, lo, hi) { return v < lo ? lo : v > hi ? hi : v; }
  function lerp(a, b, k) { return a + (b - a) * k; }
  function smoothstep(a, b, x) {
    if (a === b) return x < a ? 0 : 1;
    const u = clamp((x - a) / (b - a), 0, 1);
    return u * u * (3 - 2 * u);
  }
  function smootherstep(a, b, x) {
    if (a === b) return x < a ? 0 : 1;
    const u = clamp((x - a) / (b - a), 0, 1);
    return u * u * u * (u * (u * 6 - 15) + 10);
  }
  function env(t, t0, t1, fi, fo) {
    if (t <= t0 || t >= t1) return 0;
    const up = fi > 0 ? smoothstep(t0, t0 + fi, t) : 1;
    const dn = fo > 0 ? 1 - smoothstep(t1 - fo, t1, t) : 1;
    return up * dn;
  }
  function seededRng(seed) {
    let a = (seed >>> 0) || 1;
    return function () {
      a |= 0;
      a = (a + 0x6d2b79f5) | 0;
      let t = Math.imul(a ^ (a >>> 15), 1 | a);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }
  function shakeVec(t, tTrigger, amp, dur) {
    const dt = t - tTrigger;
    if (dt < 0 || dt > dur) return { x: 0, y: 0, z: 0, roll: 0 };
    const a = amp * Math.pow(1 - dt / dur, 2.2);
    return {
      x: (Math.sin(dt * 59.3) * 0.65 + Math.cos(dt * 97.1) * 0.35) * a,
      y: (Math.cos(dt * 67.7) * 0.65 + Math.sin(dt * 113.5) * 0.35) * a * 0.85,
      z: Math.sin(dt * 43.9) * a * 0.4,
      roll: Math.sin(dt * 51.2) * a * 0.08,
    };
  }

  function decodeBytes(b64) {
    const bin = typeof global.atob === "function" ? global.atob(b64) : Buffer.from(b64, "base64").toString("binary");
    const bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    return bytes.buffer;
  }

  function toF32(arr) {
    if (!arr) return null;
    if (arr instanceof Float32Array) return arr;
    return typeof arr === "string" ? new Float32Array(decodeBytes(arr)) : new Float32Array(arr);
  }

  function buildGeo(spec) {
    const THREE = global.THREE;
    if (!THREE) throw new Error("Studio3D requires window.THREE loaded first");
    if (!spec) throw new Error("Studio3D.buildGeo: missing mesh spec");
    if (spec.isBufferGeometry) return spec;
    const geo = new THREE.BufferGeometry();
    const pos = toF32(spec.positions || spec.pos || spec.v);
    if (!pos) throw new Error("Studio3D.buildGeo: missing positions");
    geo.setAttribute("position", new THREE.BufferAttribute(pos, 3));
    const vCount = pos.length / 3;
    const nrm = toF32(spec.normals || spec.nrm || spec.n);
    if (nrm && nrm.length === pos.length) geo.setAttribute("normal", new THREE.BufferAttribute(nrm, 3));
    const uvs = toF32(spec.uvs || spec.uv);
    if (uvs && uvs.length === vCount * 2) geo.setAttribute("uv", new THREE.BufferAttribute(uvs, 2));
    const idxRaw = spec.indices || spec.idx || spec.f;
    if (idxRaw) {
      let idx;
      if (idxRaw instanceof Uint32Array || idxRaw instanceof Uint16Array) idx = idxRaw;
      else if (typeof idxRaw === "string") {
        idx = (spec.indexType === "u32" || (spec.indexType !== "u16" && vCount > 65535))
          ? new Uint32Array(decodeBytes(idxRaw))
          : new Uint16Array(decodeBytes(idxRaw));
      } else {
        idx = vCount > 65535 ? new Uint32Array(idxRaw) : new Uint16Array(idxRaw);
      }
      geo.setIndex(new THREE.BufferAttribute(idx, 1));
    }
    if (!geo.attributes.normal) geo.computeVertexNormals();
    geo.computeBoundingSphere();
    return geo;
  }

  function loadAsset(name, bag) {
    const store = bag || global.STUDIO_ASSETS || {};
    if (!store[name]) throw new Error("Studio3D.loadAsset: missing asset '" + name + "'");
    return buildGeo(store[name]);
  }

  // ---------- Smooth Centripetal Catmull-Rom / Cubic Hermite Camera Spline ----------

  function dist3(a, b) {
    return Math.hypot(b[0] - a[0], b[1] - a[1], b[2] - a[2]);
  }

  function evalHermite(p0, m0, p1, m1, dt, u) {
    const u2 = u * u;
    const u3 = u2 * u;
    const h00 = 2 * u3 - 3 * u2 + 1;
    const h10 = u3 - 2 * u2 + u;
    const h01 = -2 * u3 + 3 * u2;
    const h11 = u3 - u2;
    return h00 * p0 + h10 * (m0 * dt) + h01 * p1 + h11 * (m1 * dt);
  }

  function computeVecTangents(kfs, key) {
    const n = kfs.length;
    const tangents = new Array(n);
    if (n <= 1) {
      if (n === 1) tangents[0] = [0, 0, 0];
      return tangents;
    }
    for (let k = 0; k < n; k++) tangents[k] = [0, 0, 0];

    // Interior tangents via centripetal time-weighted Catmull-Rom
    for (let k = 1; k < n - 1; k++) {
      if (kfs[k].linear) continue;
      const pPrev = kfs[k - 1][key], pCur = kfs[k][key], pNext = kfs[k + 1][key];
      if (dist3(pPrev, pCur) < 1e-6 || dist3(pCur, pNext) < 1e-6) continue;
      const dtPrev = Math.max(1e-6, kfs[k].t - kfs[k - 1].t);
      const dtNext = Math.max(1e-6, kfs[k + 1].t - kfs[k].t);
      const w1 = Math.sqrt(dtPrev);
      const w2 = Math.sqrt(dtNext);
      const denom = w1 + w2;
      tangents[k] = [
        (w2 * ((pCur[0] - pPrev[0]) / dtPrev) + w1 * ((pNext[0] - pCur[0]) / dtNext)) / denom,
        (w2 * ((pCur[1] - pPrev[1]) / dtPrev) + w1 * ((pNext[1] - pCur[1]) / dtNext)) / denom,
        (w2 * ((pCur[2] - pPrev[2]) / dtPrev) + w1 * ((pNext[2] - pCur[2]) / dtNext)) / denom,
      ];
    }

    // Natural C2 endpoint tangents: m0 = 0.5 * (3 * v01 - m1), mLast = 0.5 * (3 * vLast - mPrev)
    if (!kfs[0].linear && !kfs[1].linear && dist3(kfs[0][key], kfs[1][key]) >= 1e-6) {
      const dt0 = Math.max(1e-6, kfs[1].t - kfs[0].t);
      const a = kfs[0][key], b = kfs[1][key], m1 = tangents[1];
      tangents[0] = [
        0.5 * (3 * ((b[0] - a[0]) / dt0) - m1[0]),
        0.5 * (3 * ((b[1] - a[1]) / dt0) - m1[1]),
        0.5 * (3 * ((b[2] - a[2]) / dt0) - m1[2]),
      ];
    }
    if (!kfs[n - 1].linear && !kfs[n - 2].linear && dist3(kfs[n - 2][key], kfs[n - 1][key]) >= 1e-6) {
      const dtN = Math.max(1e-6, kfs[n - 1].t - kfs[n - 2].t);
      const a = kfs[n - 2][key], b = kfs[n - 1][key], mPrev = tangents[n - 2];
      tangents[n - 1] = [
        0.5 * (3 * ((b[0] - a[0]) / dtN) - mPrev[0]),
        0.5 * (3 * ((b[1] - a[1]) / dtN) - mPrev[1]),
        0.5 * (3 * ((b[2] - a[2]) / dtN) - mPrev[2]),
      ];
    }
    return tangents;
  }

  function computeScalarTangents(kfs, key, defVal) {
    const n = kfs.length;
    const vals = kfs.map(function (kf) { return kf[key] === undefined ? defVal : Number(kf[key]); });
    const tangents = new Array(n).fill(0);
    if (n <= 1) return { vals: vals, tangents: tangents };
    for (let k = 1; k < n - 1; k++) {
      if (kfs[k].linear) continue;
      if (Math.abs(vals[k] - vals[k - 1]) < 1e-6 || Math.abs(vals[k + 1] - vals[k]) < 1e-6) continue;
      const dtPrev = Math.max(1e-6, kfs[k].t - kfs[k - 1].t);
      const dtNext = Math.max(1e-6, kfs[k + 1].t - kfs[k].t);
      const w1 = Math.sqrt(dtPrev);
      const w2 = Math.sqrt(dtNext);
      tangents[k] = (w2 * ((vals[k] - vals[k - 1]) / dtPrev) + w1 * ((vals[k + 1] - vals[k]) / dtNext)) / (w1 + w2);
    }
    if (!kfs[0].linear && !kfs[1].linear) {
      const dt0 = Math.max(1e-6, kfs[1].t - kfs[0].t);
      tangents[0] = 0.5 * (3 * ((vals[1] - vals[0]) / dt0) - tangents[1]);
    }
    if (!kfs[n - 1].linear && !kfs[n - 2].linear) {
      const dtN = Math.max(1e-6, kfs[n - 1].t - kfs[n - 2].t);
      tangents[n - 1] = 0.5 * (3 * ((vals[n - 1] - vals[n - 2]) / dtN) - tangents[n - 2]);
    }
    return { vals: vals, tangents: tangents };
  }

  function clonePose(kf) {
    return {
      pos: [kf.pos[0], kf.pos[1], kf.pos[2]],
      target: [kf.target[0], kf.target[1], kf.target[2]],
      fov: kf.fov === undefined ? 42 : Number(kf.fov),
      roll: kf.roll === undefined ? 0 : Number(kf.roll),
    };
  }

  function cameraSpline(keyframes, directT) {
    const kfs = (keyframes || []).slice().sort(function (a, b) { return a.t - b.t; });
    const posTan = computeVecTangents(kfs, "pos");
    const tgtTan = computeVecTangents(kfs, "target");
    const fovInfo = computeScalarTangents(kfs, "fov", 42);
    const rollInfo = computeScalarTangents(kfs, "roll", 0);

    function samplePose(t) {
      const n = kfs.length;
      if (!n) return { pos: [0, 1.2, 7.5], target: [0, 0, 0], fov: 42, roll: 0 };
      const tc = Number(t || 0);
      if (n === 1 || tc <= kfs[0].t) return clonePose(kfs[0]);
      if (tc >= kfs[n - 1].t) return clonePose(kfs[n - 1]);

      // Binary search for segment [i, i + 1]
      let lo = 0, hi = n - 2, i = 0;
      while (lo <= hi) {
        const mid = (lo + hi) >> 1;
        if (tc >= kfs[mid].t) {
          i = mid;
          lo = mid + 1;
        } else {
          hi = mid - 1;
        }
      }

      const a = kfs[i], b = kfs[i + 1];
      const dt = Math.max(1e-6, b.t - a.t);
      const u = clamp((tc - a.t) / dt, 0, 1);

      if (n === 2 || a.linear || b.linear) {
        const k = (a.linear === "hard" || b.linear === "hard") ? u : smootherstep(0, 1, u);
        return {
          pos: [lerp(a.pos[0], b.pos[0], k), lerp(a.pos[1], b.pos[1], k), lerp(a.pos[2], b.pos[2], k)],
          target: [lerp(a.target[0], b.target[0], k), lerp(a.target[1], b.target[1], k), lerp(a.target[2], b.target[2], k)],
          fov: lerp(fovInfo.vals[i], fovInfo.vals[i + 1], k),
          roll: lerp(rollInfo.vals[i], rollInfo.vals[i + 1], k),
        };
      }

      const posHold = dist3(a.pos, b.pos) < 1e-6;
      const tgtHold = dist3(a.target, b.target) < 1e-6;
      const mp0 = posTan[i], mp1 = posTan[i + 1];
      const mt0 = tgtTan[i], mt1 = tgtTan[i + 1];

      return {
        pos: posHold
          ? [a.pos[0], a.pos[1], a.pos[2]]
          : [
              evalHermite(a.pos[0], mp0[0], b.pos[0], mp1[0], dt, u),
              evalHermite(a.pos[1], mp0[1], b.pos[1], mp1[1], dt, u),
              evalHermite(a.pos[2], mp0[2], b.pos[2], mp1[2], dt, u),
            ],
        target: tgtHold
          ? [a.target[0], a.target[1], a.target[2]]
          : [
              evalHermite(a.target[0], mt0[0], b.target[0], mt1[0], dt, u),
              evalHermite(a.target[1], mt0[1], b.target[1], mt1[1], dt, u),
              evalHermite(a.target[2], mt0[2], b.target[2], mt1[2], dt, u),
            ],
        fov: evalHermite(fovInfo.vals[i], fovInfo.tangents[i], fovInfo.vals[i + 1], fovInfo.tangents[i + 1], dt, u),
        roll: evalHermite(rollInfo.vals[i], rollInfo.tangents[i], rollInfo.vals[i + 1], rollInfo.tangents[i + 1], dt, u),
      };
    }

    if (typeof directT === "number") return samplePose(directT);
    return samplePose;
  }

  function blendPoses(pA, pB, k) {
    const u = smootherstep(0, 1, k);
    return {
      pos: [lerp(pA.pos[0], pB.pos[0], u), lerp(pA.pos[1], pB.pos[1], u), lerp(pA.pos[2], pB.pos[2], u)],
      target: [lerp(pA.target[0], pB.target[0], u), lerp(pA.target[1], pB.target[1], u), lerp(pA.target[2], pB.target[2], u)],
      fov: lerp(pA.fov || 42, pB.fov || 42, u),
      roll: lerp(pA.roll || 0, pB.roll || 0, u),
    };
  }

  function buildStudioEnvMap(THREE, renderer) {
    const pmrem = new THREE.PMREMGenerator(renderer);
    pmrem.compileEquirectangularShader();
    const envScene = new THREE.Scene();
    envScene.background = new THREE.Color(0x060d1d);
    const tempGeos = [];
    const tempMats = [];
    function softbox(hex, intensity, w, h, pos, look) {
      const geo = new THREE.PlaneGeometry(w, h);
      const mat = new THREE.MeshBasicMaterial({ color: new THREE.Color(hex).multiplyScalar(intensity), side: THREE.DoubleSide, toneMapped: false });
      tempGeos.push(geo);
      tempMats.push(mat);
      const m = new THREE.Mesh(geo, mat);
      m.position.set(pos[0], pos[1], pos[2]);
      m.lookAt(look[0], look[1], look[2]);
      envScene.add(m);
    }
    softbox(0xdbeafe, 2.8, 26, 18, [0, 18, 2], [0, 0, 0]);
    softbox(0x38bdf8, 2.4, 8, 24, [-16, 5, 10], [0, 0, 0]);
    softbox(0xfde68a, 2.0, 8, 24, [16, 6, 8], [0, 0, 0]);
    softbox(0x60a5fa, 2.2, 22, 10, [0, 8, -18], [0, 0, 0]);
    const rt = pmrem.fromScene(envScene, 0.035);
    for (let i = 0; i < tempGeos.length; i++) tempGeos[i].dispose();
    for (let i = 0; i < tempMats.length; i++) tempMats[i].dispose();
    pmrem.dispose();
    return rt.texture;
  }

  function createMaterials(THREE, envMap) {
    return {
      titaniumBrushed: function (o) { return new THREE.MeshStandardMaterial(Object.assign({ color: 0x9aa5b4, metalness: 0.9, roughness: 0.26, envMap: envMap, envMapIntensity: 1.4 }, o)); },
      titaniumDark: function (o) { return new THREE.MeshStandardMaterial(Object.assign({ color: 0x263040, metalness: 0.86, roughness: 0.32, envMap: envMap, envMapIntensity: 1.25 }, o)); },
      chromeMirror: function (o) { return new THREE.MeshStandardMaterial(Object.assign({ color: 0xeaf2fb, metalness: 0.96, roughness: 0.12, envMap: envMap, envMapIntensity: 1.65 }, o)); },
      mattePlaque: function (o) { return new THREE.MeshStandardMaterial(Object.assign({ color: 0xffffff, metalness: 0.04, roughness: 0.92, envMapIntensity: 0.25 }, o)); },
      sapphireGlass: function (o) { return new THREE.MeshPhysicalMaterial(Object.assign({ color: 0x60a5fa, emissive: 0x0b2948, emissiveIntensity: 0.45, metalness: 0.1, roughness: 0.09, transparent: true, opacity: 0.72, clearcoat: 1.0, envMap: envMap, envMapIntensity: 1.5 }, o)); },
      vaultGold: function (o) { return new THREE.MeshStandardMaterial(Object.assign({ color: 0xfbbf24, emissive: 0x451a03, emissiveIntensity: 0.3, metalness: 0.9, roughness: 0.22, envMap: envMap, envMapIntensity: 1.5 }, o)); },
      emeraldCore: function (o) { return new THREE.MeshStandardMaterial(Object.assign({ color: 0x10b981, emissive: 0x10b981, emissiveIntensity: 1.2, metalness: 0.5, roughness: 0.24, envMap: envMap, envMapIntensity: 1.2 }, o)); },
      emissiveGlow: function (hex, intensity, o) { return new THREE.MeshBasicMaterial(Object.assign({ color: new THREE.Color(hex).multiplyScalar(intensity === undefined ? 1.5 : intensity), toneMapped: false }, o)); },
    };
  }

  function createBloomComposer(THREE, renderer, W, H, opts) {
    opts = opts || {};
    const isWebGL2 = renderer.capabilities.isWebGL2;
    const canFloat = (isWebGL2 && renderer.extensions.has("EXT_color_buffer_float")) || renderer.extensions.has("EXT_color_buffer_half_float");
    const rtType = canFloat ? THREE.HalfFloatType : THREE.UnsignedByteType;
    function makeRT(w, h, depth, samples) {
      const rt = new THREE.WebGLRenderTarget(w, h, { type: rtType, minFilter: THREE.LinearFilter, magFilter: THREE.LinearFilter, depthBuffer: Boolean(depth), stencilBuffer: false });
      if (isWebGL2 && samples > 0 && canFloat) rt.samples = samples;
      return rt;
    }
    const rtScene = makeRT(W, H, true, 4);
    const w1 = Math.max(1, Math.floor(W / 2)), h1 = Math.max(1, Math.floor(H / 2));
    const rtBright = makeRT(w1, h1, false, 0), rtBlurH = makeRT(w1, h1, false, 0), rtBlurV = makeRT(w1, h1, false, 0);
    const ortho = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);
    const quadVert = "varying vec2 vUv; void main(){ vUv=uv; gl_Position=vec4(position.xy,0.0,1.0); }";

    const matBright = new THREE.ShaderMaterial({
      vertexShader: quadVert,
      fragmentShader: "uniform sampler2D tDiffuse; uniform float uThreshold; varying vec2 vUv; void main(){ vec3 c=texture2D(tDiffuse,vUv).rgb; float br=max(c.r,max(c.g,c.b)); float w=max(0.0,br-uThreshold)/max(br,1e-4); gl_FragColor=vec4(c*w,1.0); }",
      uniforms: { tDiffuse: { value: rtScene.texture }, uThreshold: { value: opts.threshold === undefined ? 1.05 : opts.threshold } },
      depthTest: false, depthWrite: false,
    });
    const matBlur = new THREE.ShaderMaterial({
      vertexShader: quadVert,
      fragmentShader: "uniform sampler2D tDiffuse; uniform vec2 uStep; varying vec2 vUv; void main(){ vec3 s=texture2D(tDiffuse,vUv).rgb*0.227027; s+=texture2D(tDiffuse,vUv+uStep*1.384615).rgb*0.316216; s+=texture2D(tDiffuse,vUv-uStep*1.384615).rgb*0.316216; s+=texture2D(tDiffuse,vUv+uStep*3.230769).rgb*0.070270; s+=texture2D(tDiffuse,vUv-uStep*3.230769).rgb*0.070270; gl_FragColor=vec4(s,1.0); }",
      uniforms: { tDiffuse: { value: null }, uStep: { value: new THREE.Vector2(1 / w1, 0) } },
      depthTest: false, depthWrite: false,
    });
    const matComp = new THREE.ShaderMaterial({
      vertexShader: quadVert,
      fragmentShader: [
        "uniform sampler2D tScene; uniform sampler2D tBloom; uniform float uStrength; uniform float uExposure; uniform float uVignette; varying vec2 vUv;",
        "vec3 aces(vec3 x){ return clamp((x*(2.51*x+0.03))/(x*(2.43*x+0.59)+0.14),0.0,1.0); }",
        "vec3 toSRGB(vec3 c){ return mix(c*12.92, 1.055*pow(max(c,vec3(0.0)),vec3(1.0/2.4))-0.055, step(vec3(0.0031308),c)); }",
        "void main(){ vec3 hdr=texture2D(tScene,vUv).rgb + uStrength*texture2D(tBloom,vUv).rgb;",
        "vec2 d=vUv-0.5; hdr*=clamp(1.0-uVignette*dot(d,d)*1.7, 0.64, 1.0);",
        "gl_FragColor=vec4(toSRGB(aces(hdr*uExposure)),1.0); }"
      ].join("\n"),
      uniforms: {
        tScene: { value: rtScene.texture },
        tBloom: { value: rtBlurV.texture },
        uStrength: { value: opts.bloomStrength === undefined ? 0.42 : opts.bloomStrength },
        uExposure: { value: opts.exposure === undefined ? 1.0 : opts.exposure },
        uVignette: { value: opts.vignette === undefined ? 0.22 : opts.vignette },
      },
      depthTest: false, depthWrite: false,
    });
    const quad = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), matBright);
    const postScene = new THREE.Scene();
    postScene.add(quad);

    return {
      params: {
        threshold: matBright.uniforms.uThreshold.value,
        bloomStrength: matComp.uniforms.uStrength.value,
        exposure: matComp.uniforms.uExposure.value,
        vignette: matComp.uniforms.uVignette.value,
      },
      render: function (scene, camera) {
        renderer.setRenderTarget(rtScene);
        renderer.clear();
        renderer.render(scene, camera);
        matBright.uniforms.uThreshold.value = this.params.threshold;
        quad.material = matBright;
        renderer.setRenderTarget(rtBright);
        renderer.render(postScene, ortho);
        quad.material = matBlur;
        matBlur.uniforms.tDiffuse.value = rtBright.texture;
        matBlur.uniforms.uStep.value.set(1 / w1, 0);
        renderer.setRenderTarget(rtBlurH);
        renderer.render(postScene, ortho);
        matBlur.uniforms.tDiffuse.value = rtBlurH.texture;
        matBlur.uniforms.uStep.value.set(0, 1 / h1);
        renderer.setRenderTarget(rtBlurV);
        renderer.render(postScene, ortho);
        matComp.uniforms.uStrength.value = this.params.bloomStrength;
        matComp.uniforms.uExposure.value = this.params.exposure;
        matComp.uniforms.uVignette.value = this.params.vignette;
        quad.material = matComp;
        renderer.setRenderTarget(null);
        renderer.render(postScene, ortho);
      },
    };
  }

  const TEXTURE_KEYS = ["map", "normalMap", "roughnessMap", "metalnessMap", "emissiveMap", "alphaMap", "aoMap", "bumpMap", "clearcoatMap", "lightMap", "specularMap"];

  function disposeObject3D(root, protectedEnvMap) {
    if (!root || typeof root.traverse !== "function") return;
    const disposedGeos = new Set();
    const disposedMats = new Set();
    const disposedTex = new Set();

    function disposeMat(m) {
      if (!m || disposedMats.has(m)) return;
      disposedMats.add(m);
      for (let i = 0; i < TEXTURE_KEYS.length; i++) {
        const tex = m[TEXTURE_KEYS[i]];
        if (tex && tex !== protectedEnvMap && !disposedTex.has(tex) && typeof tex.dispose === "function") {
          disposedTex.add(tex);
          tex.dispose();
        }
      }
      if (m.envMap && m.envMap !== protectedEnvMap && !disposedTex.has(m.envMap) && typeof m.envMap.dispose === "function") {
        disposedTex.add(m.envMap);
        m.envMap.dispose();
      }
      if (typeof m.dispose === "function") m.dispose();
    }

    root.traverse(function (obj) {
      if (obj.geometry && !obj.geometry.userData?._shared && !disposedGeos.has(obj.geometry) && typeof obj.geometry.dispose === "function") {
        disposedGeos.add(obj.geometry);
        obj.geometry.dispose();
      }
      if (obj.material) {
        if (Array.isArray(obj.material)) {
          for (let i = 0; i < obj.material.length; i++) disposeMat(obj.material[i]);
        } else {
          disposeMat(obj.material);
        }
      }
      if (obj.userData && obj.userData.canvasTex && obj.userData.canvasTex.texture) {
        const ct = obj.userData.canvasTex.texture;
        if (ct !== protectedEnvMap && !disposedTex.has(ct) && typeof ct.dispose === "function") {
          disposedTex.add(ct);
          ct.dispose();
        }
      }
    });
  }

  function wrapCanvasLines(g, text, maxW) {
    const raw = String(text || "").trim();
    if (!raw) return [];
    const words = raw.split(/\s+/);
    if (words.length === 1 && g.measureText(words[0]).width > maxW) {
      const out = [];
      let cur = "";
      for (let i = 0; i < raw.length; i++) {
        const next = cur + raw[i];
        if (cur && g.measureText(next).width > maxW) { out.push(cur); cur = raw[i]; }
        else cur = next;
      }
      if (cur) out.push(cur);
      return out;
    }
    const out = [];
    let cur = words[0];
    for (let i = 1; i < words.length; i++) {
      const next = cur + " " + words[i];
      if (g.measureText(next).width > maxW) { out.push(cur); cur = words[i]; }
      else cur = next;
    }
    if (cur) out.push(cur);
    return out;
  }

  // Backward-compatible global act registry
  const registeredActs = [];
  function registerAct(name, span, factoryFn) {
    if (typeof span === "function") {
      factoryFn = span;
      span = null;
    }
    registeredActs.push({ name: name, span: span, factory: factoryFn });
  }

  function createStudio(compId, canvasOrSel, opts) {
    const THREE = global.THREE;
    if (!THREE) throw new Error("Studio3D requires window.THREE (three@0.149.0) loaded first");
    if (typeof compId === "object" && compId !== null) {
      opts = canvasOrSel || {};
      canvasOrSel = compId;
      compId = opts.compId || "world-comp";
    }
    opts = opts || {};
    const data = global.__EXPLAINER_DATA__ || { width: 1920, height: 1080, fps: 30, duration: 60, scenes: [], words: [] };
    const W = Number(opts.width || data.width || 1920);
    const H = Number(opts.height || data.height || 1080);
    const duration = Number(opts.duration || data.duration || 60);

    const canvas = typeof canvasOrSel === "string"
      ? (typeof document !== "undefined" ? document.querySelector(canvasOrSel) : null)
      : canvasOrSel;
    if (canvas && canvas.setAttribute) canvas.setAttribute("data-layout-allow-occlusion", "");
    const renderer = new THREE.WebGLRenderer({
      canvas: canvas,
      antialias: true,
      alpha: false,
      powerPreference: "high-performance",
      preserveDrawingBuffer: true,
    });
    renderer.setPixelRatio(1);
    renderer.setSize(W, H, false);
    renderer.outputEncoding = THREE.LinearEncoding;
    renderer.toneMapping = THREE.NoToneMapping;

    const bgHex = opts.background === undefined ? 0x060d1d : opts.background;
    const bgLinear = new THREE.Color(bgHex).convertSRGBToLinear();
    renderer.setClearColor(bgLinear, 1.0);

    const scene = new THREE.Scene();
    scene.background = bgLinear.clone();
    if (opts.fog !== false) scene.fog = new THREE.FogExp2(bgLinear.clone(), opts.fogDensity || 0.011);

    const envMap = buildStudioEnvMap(THREE, renderer);
    scene.environment = envMap;

    const camera = new THREE.PerspectiveCamera(opts.fov || 42, W / H, 0.15, 280);
    camera.position.set(0, 1.2, 7.4);

    const hemiLight = new THREE.HemisphereLight(0xbae6fd, 0x091326, 0.72);
    scene.add(hemiLight);
    const keyLight = new THREE.DirectionalLight(0xf0f9ff, 1.35);
    keyLight.position.set(-6.5, 11.0, 9.5);
    scene.add(keyLight);
    const rimLight = new THREE.DirectionalLight(0x38bdf8, 0.95);
    rimLight.position.set(8.0, 6.0, -7.5);
    scene.add(rimLight);
    const camFill = new THREE.PointLight(0xe0f2fe, 0.48, 42, 1.5);
    camera.add(camFill);
    scene.add(camera);

    const bloom = createBloomComposer(THREE, renderer, W, H, opts.bloom);
    const materials = createMaterials(THREE, envMap);
    const expStage = global.ExplainerStage.create(compId || "world-comp", { width: W, height: H, duration: duration, drift: false });
    expStage.setDrift(false);

    function createCanvasTexture(tw, th, drawFn) {
      const c = document.createElement("canvas");
      c.width = tw;
      c.height = th;
      const g = c.getContext("2d");
      const tex = new THREE.CanvasTexture(c);
      tex.encoding = THREE.sRGBEncoding;
      tex.anisotropy = 8;
      if (typeof drawFn === "function") {
        drawFn(g, tw, th);
        tex.needsUpdate = true;
      }
      return {
        canvas: c,
        ctx: g,
        texture: tex,
        update: function (fn) { fn(g, tw, th); tex.needsUpdate = true; },
      };
    }

    // Matte anti-whiteout 3D HUD/callout plaque facing camera cleanly
    function makePlaque(label, popts) {
      const o = popts || {};
      const tw = o.texWidth || 768, th = o.texHeight || 192;
      const worldW = o.width || 2.8, worldH = o.height || (worldW * (th / tw));
      const bg = o.bg || "#0B1326", fg = o.fg || "#F8FAFC", border = o.border || "#38BDF8";
      const drawText = function (g, cw, ch, txt) {
        g.clearRect(0, 0, cw, ch);
        g.fillStyle = bg;
        g.strokeStyle = border;
        g.lineWidth = 8;
        g.beginPath();
        if (g.roundRect) g.roundRect(10, 10, cw - 20, ch - 20, 34);
        else g.rect(10, 10, cw - 20, ch - 20);
        g.fill();
        g.stroke();
        g.fillStyle = fg;
        g.font = "800 " + (o.fontSize || 62) + 'px "Ftitle", -apple-system, sans-serif';
        g.textAlign = "center";
        g.textBaseline = "middle";
        g.fillText(String(txt || ""), cw * 0.5, ch * 0.52);
      };
      const ct = createCanvasTexture(tw, th, function (g, cw, ch) { drawText(g, cw, ch, label); });
      const mat = new THREE.MeshBasicMaterial({ map: ct.texture, transparent: true, toneMapped: false });
      const mesh = new THREE.Mesh(new THREE.PlaneGeometry(worldW, worldH), mat);
      mesh.userData.canvasTex = ct;
      mesh.userData._lastPlaqueText = String(label || "");
      mesh.userData.setLabel = function (nextLabel) {
        const s = String(nextLabel || "");
        if (s === mesh.userData._lastPlaqueText) return;
        mesh.userData._lastPlaqueText = s;
        ct.update(function (g, cw, ch) { drawText(g, cw, ch, s); });
      };
      return mesh;
    }

    // Pure deterministic faceCamera: slerps from stored _baseQuat to pure camera-aligned quaternion
    const _tmpPos = new THREE.Vector3();
    const _tmpCamPos = new THREE.Vector3();
    const _camQuat = new THREE.Quaternion();
    const _parentQuat = new THREE.Quaternion();
    const _targetLocalQuat = new THREE.Quaternion();
    const _lookMat = new THREE.Matrix4();

    function faceCamera(mesh, fopts) {
      if (!mesh) return;
      if (!mesh.userData._baseQuat) {
        mesh.userData._baseQuat = mesh.quaternion.clone();
      }
      const isObj = fopts !== null && typeof fopts === "object";
      const baseQuat = (isObj && fopts.baseQuat) ? fopts.baseQuat : mesh.userData._baseQuat;
      const mode = isObj && fopts.mode ? fopts.mode : "camera";
      let k = 0.92;
      if (typeof fopts === "number") {
        k = clamp(1 - fopts, 0.75, 1);
      } else if (isObj) {
        if (fopts.blend !== undefined) k = clamp(Number(fopts.blend), 0, 1);
        else if (fopts.maxTiltRad !== undefined) k = clamp(1 - Number(fopts.maxTiltRad), 0.75, 1);
      }

      if (mode === "lookAt") {
        mesh.getWorldPosition(_tmpPos);
        camera.getWorldPosition(_tmpCamPos);
        _lookMat.lookAt(_tmpCamPos, _tmpPos, camera.up);
        _camQuat.setFromRotationMatrix(_lookMat);
      } else {
        camera.getWorldQuaternion(_camQuat);
      }

      if (mesh.parent) {
        mesh.parent.getWorldQuaternion(_parentQuat);
        _targetLocalQuat.copy(_parentQuat).invert().multiply(_camQuat);
      } else {
        _targetLocalQuat.copy(_camQuat);
      }

      mesh.quaternion.copy(baseQuat).slerp(_targetLocalQuat, k);
    }

    function clampAboveCaptions(mesh, maxScreenYRatio) {
      if (!mesh) return;
      const limitNdcY = 1 - 2 * (maxScreenYRatio || (H > W ? 0.70 : 0.76));
      mesh.getWorldPosition(_tmpPos);
      _tmpPos.project(camera);
      if (_tmpPos.y < limitNdcY) {
        _tmpPos.y = limitNdcY;
        _tmpPos.unproject(camera);
        if (mesh.parent) mesh.parent.worldToLocal(_tmpPos);
        mesh.position.copy(_tmpPos);
      }
    }

    // ---------- 3D Comprehension Primitives ----------

    function toVec3(p) {
      if (p && p.isVector3) return p.clone();
      if (Array.isArray(p)) return new THREE.Vector3(Number(p[0] || 0), Number(p[1] || 0), Number(p[2] || 0));
      if (p && typeof p === "object") return new THREE.Vector3(Number(p.x || 0), Number(p.y || 0), Number(p.z || 0));
      return new THREE.Vector3();
    }

    function makeFlowTube(points, fopts) {
      const o = fopts || {};
      const pts = (points || []).map(toVec3);
      if (pts.length < 2) {
        pts.push(new THREE.Vector3(-2, 0, 0), new THREE.Vector3(2, 0, 0));
      }
      const curve = new THREE.CatmullRomCurve3(pts, Boolean(o.closed), o.curveType || "centripetal");
      const group = new THREE.Group();
      const tubeColor = o.color !== undefined ? o.color : 0x38bdf8;
      const packetColor = o.packetColor !== undefined ? o.packetColor : tubeColor;
      const radius = Number(o.radius || 0.065);
      const segments = Math.max(12, Math.floor(Number(o.segments || 64)));

      const tubeGeo = new THREE.TubeGeometry(curve, segments, radius, 12, Boolean(o.closed));
      const tubeMat = new THREE.MeshStandardMaterial({
        color: tubeColor,
        emissive: tubeColor,
        emissiveIntensity: o.emissiveIntensity === undefined ? 0.55 : Number(o.emissiveIntensity),
        metalness: 0.2,
        roughness: 0.25,
        transparent: true,
        opacity: o.opacity === undefined ? 0.34 : Number(o.opacity),
      });
      const tubeMesh = new THREE.Mesh(tubeGeo, tubeMat);
      group.add(tubeMesh);

      const count = Math.max(1, Math.floor(Number(o.count || 5)));
      const packetRadius = Number(o.packetRadius || radius * 1.65);
      const packetGeo = new THREE.SphereGeometry(packetRadius, 14, 14);
      const packetMat = materials.emissiveGlow(packetColor, o.packetGlow === undefined ? 1.75 : Number(o.packetGlow));
      const packets = [];
      for (let i = 0; i < count; i++) {
        const pm = new THREE.Mesh(packetGeo, packetMat);
        group.add(pm);
        packets.push(pm);
      }

      const speed = Number(o.speed || 0.45);
      const t0 = Number(o.start || 0);
      const reverse = Boolean(o.reverse);
      const tmpPt = new THREE.Vector3();

      function update(t) {
        const tc = Number(t || 0);
        for (let i = 0; i < packets.length; i++) {
          const raw = (tc - t0) * speed + i / packets.length;
          let u = ((raw % 1) + 1) % 1;
          if (reverse) u = 1 - u;
          curve.getPointAt(u, tmpPt);
          packets[i].position.copy(tmpPt);
          const edge = o.closed ? 1 : (smoothstep(0, 0.08, u) * smoothstep(0, 0.08, 1 - u));
          const s = Math.max(0.01, edge);
          packets[i].scale.setScalar(s);
          packets[i].visible = edge > 0.02;
        }
      }
      update(0);
      return { group: group, curve: curve, tubeMesh: tubeMesh, packets: packets, update: update };
    }

    function makeDiagramCard(title, lines, dopts) {
      const o = dopts || {};
      const tw = Number(o.texWidth || 1024);
      const th = Number(o.texHeight || 576);
      const worldW = Number(o.width || 4.2);
      const worldH = Number(o.height || worldW * (th / tw));
      const bg = o.bg || "#0B1326";
      const fg = o.fg || "#F8FAFC";
      const muted = o.muted || "#CBD5E1";
      const accent = o.accent || "#38BDF8";
      const border = o.border || "rgba(56, 189, 248, 0.55)";
      const badge = o.badge ? String(o.badge) : "";

      const lineArray = Array.isArray(lines) ? lines : (lines ? [String(lines)] : []);

      function renderCard(g, cw, ch, curTitle, curLines) {
        g.clearRect(0, 0, cw, ch);
        g.fillStyle = bg;
        g.strokeStyle = border;
        g.lineWidth = 6;
        g.beginPath();
        if (g.roundRect) g.roundRect(12, 12, cw - 24, ch - 24, 28);
        else g.rect(12, 12, cw - 24, ch - 24);
        g.fill();
        g.stroke();

        // Top accent bar
        g.fillStyle = accent;
        g.beginPath();
        if (g.roundRect) g.roundRect(12, 12, cw - 24, 14, [28, 28, 0, 0]);
        else g.rect(12, 12, cw - 24, 14);
        g.fill();

        let cursorY = 58;
        if (badge) {
          g.fillStyle = accent;
          g.font = '800 24px "Fnum", "Ftitle", monospace';
          g.textAlign = "left";
          g.textBaseline = "top";
          g.fillText(badge.toUpperCase(), 52, cursorY);
          cursorY += 38;
        }

        if (curTitle) {
          g.fillStyle = fg;
          g.font = "800 " + Number(o.titleSize || 48) + 'px "Ftitle", -apple-system, sans-serif';
          g.textAlign = "left";
          g.textBaseline = "top";
          const titleLines = wrapCanvasLines(g, curTitle, cw - 104);
          for (let i = 0; i < titleLines.length; i++) {
            g.fillText(titleLines[i], 52, cursorY);
            cursorY += Math.round(Number(o.titleSize || 48) * 1.18);
          }
          cursorY += 14;
        }

        g.fillStyle = "rgba(148, 163, 184, 0.24)";
        g.fillRect(52, cursorY, cw - 104, 2);
        cursorY += 24;

        const bodySize = Number(o.fontSize || 32);
        const lineH = Math.round(bodySize * 1.38);
        g.fillStyle = muted;
        g.font = "600 " + bodySize + 'px "Fbody", -apple-system, sans-serif';
        g.textAlign = "left";
        g.textBaseline = "top";
        for (let i = 0; i < curLines.length; i++) {
          const wrapped = wrapCanvasLines(g, curLines[i], cw - 104);
          for (let j = 0; j < wrapped.length; j++) {
            if (cursorY + lineH > ch - 32) break;
            g.fillText(wrapped[j], 52, cursorY);
            cursorY += lineH;
          }
          cursorY += 8;
        }
      }

      const ct = createCanvasTexture(tw, th, function (g, cw, ch) { renderCard(g, cw, ch, title, lineArray); });
      const mat = new THREE.MeshBasicMaterial({ map: ct.texture, transparent: true, toneMapped: false });
      const mesh = new THREE.Mesh(new THREE.PlaneGeometry(worldW, worldH), mat);
      mesh.userData.canvasTex = ct;
      mesh.userData.updateCard = function (nextTitle, nextLines) {
        const arr = Array.isArray(nextLines) ? nextLines : (nextLines ? [String(nextLines)] : []);
        ct.update(function (g, cw, ch) { renderCard(g, cw, ch, nextTitle, arr); });
      };
      return mesh;
    }

    function makeBarChart3D(bars, bopts) {
      const o = bopts || {};
      const list = Array.isArray(bars) ? bars : [];
      const group = new THREE.Group();
      const maxH = Number(o.maxHeight || 3.4);
      const barW = Number(o.barWidth || 0.62);
      const barD = Number(o.barDepth || 0.62);
      const gap = Number(o.gap || 0.48);
      const maxVal = o.maxValue !== undefined
        ? Number(o.maxValue)
        : Math.max(1e-4, list.reduce(function (acc, b) { return Math.max(acc, Number(b.value || 0)); }, 0));

      const totalW = list.length * barW + Math.max(0, list.length - 1) * gap;
      const basePlate = new THREE.Mesh(
        new THREE.BoxGeometry(totalW + 0.9, 0.10, barD + 0.9),
        materials.titaniumDark()
      );
      basePlate.position.set(0, -0.05, 0);
      group.add(basePlate);

      const defaultColors = [0x38bdf8, 0xfbbf24, 0x34d399, 0xfb7185, 0xa78bfa];
      const fmtVal = typeof o.formatValue === "function"
        ? o.formatValue
        : function (v, spec) {
            if (spec && spec.displayValue !== undefined) return String(spec.displayValue);
            const pfx = o.prefix || "";
            const sfx = o.suffix || "";
            return pfx + (Math.abs(v) >= 100 ? Math.round(v) : (Number.isInteger(v) ? v : v.toFixed(1))) + sfx;
          };

      const barItems = [];
      for (let i = 0; i < list.length; i++) {
        const spec = list[i];
        const colHex = spec.color !== undefined ? spec.color : defaultColors[i % defaultColors.length];
        const targetH = Math.max(0.06, (Number(spec.value || 0) / maxVal) * maxH);
        const x = -totalW * 0.5 + barW * 0.5 + i * (barW + gap);

        const barGeo = new THREE.BoxGeometry(barW, 1, barD);
        const barMat = new THREE.MeshStandardMaterial({
          color: colHex,
          emissive: colHex,
          emissiveIntensity: o.emissiveIntensity === undefined ? 0.35 : Number(o.emissiveIntensity),
          metalness: 0.68,
          roughness: 0.24,
          envMap: envMap,
          envMapIntensity: 1.35,
        });
        const barMesh = new THREE.Mesh(barGeo, barMat);
        barMesh.position.set(x, 0.005, 0);
        barMesh.scale.set(1, 0.01, 1);
        group.add(barMesh);

        const valPlaque = makePlaque(fmtVal(0, spec), {
          width: Math.max(1.05, barW * 1.75),
          texWidth: 384,
          texHeight: 112,
          fontSize: 48,
          border: "#" + new THREE.Color(colHex).getHexString(),
        });
        valPlaque.position.set(x, 0.35, 0);
        group.add(valPlaque);

        let lblPlaque = null;
        if (spec.label) {
          lblPlaque = makePlaque(spec.label, {
            width: Math.max(1.15, barW * 1.85),
            texWidth: 420,
            texHeight: 112,
            fontSize: 42,
            bg: "#081020",
            border: "rgba(148,163,184,0.45)",
          });
          lblPlaque.position.set(x, -0.42, barD * 0.65);
          group.add(lblPlaque);
        }

        barItems.push({
          spec: spec,
          mesh: barMesh,
          valPlaque: valPlaque,
          lblPlaque: lblPlaque,
          x: x,
          targetH: targetH,
        });
      }

      function update(progress, uopts) {
        const p = clamp(Number(progress || 0), 0, 1);
        const n = barItems.length;
        const doFace = !uopts || uopts.faceCamera !== false;
        for (let i = 0; i < n; i++) {
          const item = barItems[i];
          const stag = n > 1 ? (i / (n - 1)) * 0.30 : 0;
          const bp = smootherstep(stag, Math.min(1, stag + 0.70), p);
          const h = Math.max(0.01, item.targetH * bp);
          item.mesh.scale.set(1, h, 1);
          item.mesh.position.y = h * 0.5;
          const liveV = lerp(0, Number(item.spec.value || 0), bp);
          if (item.valPlaque) {
            item.valPlaque.position.y = h + 0.42;
            item.valPlaque.visible = bp > 0.04;
            item.valPlaque.userData.setLabel(bp >= 0.995 ? fmtVal(Number(item.spec.value || 0), item.spec) : fmtVal(liveV, { value: liveV }));
            if (doFace) faceCamera(item.valPlaque, 0.04);
          }
          if (item.lblPlaque && doFace) {
            faceCamera(item.lblPlaque, 0.06);
          }
        }
      }
      update(0, { faceCamera: false });
      return { group: group, bars: barItems, update: update };
    }

    function makeExplodedAssembly(parts, eopts) {
      const o = eopts || {};
      const group = new THREE.Group();
      const entries = [];
      const guideMat = o.guides
        ? new THREE.LineBasicMaterial({ color: o.guideColor || 0x38bdf8, transparent: true, opacity: 0.42 })
        : null;

      for (let i = 0; i < (parts || []).length; i++) {
        const spec = parts[i];
        const obj = spec.mesh || spec.object || spec;
        if (!obj || !obj.position) continue;
        const basePos = spec.basePos ? toVec3(spec.basePos) : obj.position.clone();
        const baseRot = spec.baseRot
          ? toVec3(spec.baseRot)
          : new THREE.Vector3(obj.rotation.x, obj.rotation.y, obj.rotation.z);
        const dir = spec.explodeDir ? toVec3(spec.explodeDir) : new THREE.Vector3(0, i * 0.8, 0);
        const dist = spec.explodeDist !== undefined ? Number(spec.explodeDist) : 1.0;
        const rotOff = spec.rotOffset ? toVec3(spec.rotOffset) : null;

        obj.position.copy(basePos);
        group.add(obj);

        let guideLine = null;
        if (guideMat) {
          const endPos = basePos.clone().addScaledVector(dir, dist);
          const lGeo = new THREE.BufferGeometry().setFromPoints([basePos, endPos]);
          guideLine = new THREE.Line(lGeo, guideMat);
          guideLine.visible = false;
          group.add(guideLine);
        }

        entries.push({ obj: obj, basePos: basePos, baseRot: baseRot, dir: dir, dist: dist, rotOff: rotOff, guideLine: guideLine });
      }

      function update(expandFactor) {
        const f = smoothstep(0, 1, clamp(Number(expandFactor || 0), 0, 1));
        for (let i = 0; i < entries.length; i++) {
          const e = entries[i];
          e.obj.position.copy(e.basePos).addScaledVector(e.dir, e.dist * f);
          if (e.rotOff) {
            e.obj.rotation.set(
              e.baseRot.x + e.rotOff.x * f,
              e.baseRot.y + e.rotOff.y * f,
              e.baseRot.z + e.rotOff.z * f
            );
          }
          if (e.guideLine) e.guideLine.visible = f > 0.05;
        }
      }
      update(0);
      return { group: group, parts: entries, update: update };
    }

    function mountChapterHUD(hopts) {
      hopts = hopts || {};
      if (typeof document === "undefined") return null;
      let container = hopts.container || document.querySelector(".st-stage") || (canvas && canvas.parentElement) || document.body;
      if (container && container.style && typeof global.getComputedStyle === "function") {
        const pos = global.getComputedStyle(container).position;
        if (!pos || pos === "static") container.style.position = "relative";
      }
      return expStage.mountChapterHUD(Object.assign({}, hopts, { container: container }));
    }

    // ---------- Declarative Atmosphere Track ----------

    let atmosphereTrack = null;
    const _colA = new THREE.Color();
    const _colB = new THREE.Color();
    const _colMix = new THREE.Color();

    function lerpLinearColor(hexA, hexB, u, out) {
      _colA.set(hexA).convertSRGBToLinear();
      _colB.set(hexB).convertSRGBToLinear();
      return out.copy(_colA).lerp(_colB, u);
    }

    function setAtmosphereTrack(stops) {
      if (!Array.isArray(stops) || !stops.length) {
        atmosphereTrack = null;
        return api;
      }
      atmosphereTrack = stops.slice().sort(function (a, b) { return Number(a.t || 0) - Number(b.t || 0); });
      return api;
    }

    function applyAtmosphere(t) {
      if (!atmosphereTrack || !atmosphereTrack.length) return;
      let a = atmosphereTrack[0];
      let b = atmosphereTrack[0];
      let u = 0;
      if (t <= atmosphereTrack[0].t) {
        a = b = atmosphereTrack[0];
        u = 0;
      } else if (t >= atmosphereTrack[atmosphereTrack.length - 1].t) {
        a = b = atmosphereTrack[atmosphereTrack.length - 1];
        u = 0;
      } else {
        let idx = 0;
        while (idx < atmosphereTrack.length - 2 && t >= atmosphereTrack[idx + 1].t) idx++;
        a = atmosphereTrack[idx];
        b = atmosphereTrack[idx + 1];
        u = smoothstep(a.t, b.t, t);
      }

      if (a.bg !== undefined || b.bg !== undefined) {
        const bgA = a.bg !== undefined ? a.bg : bgHex;
        const bgB = b.bg !== undefined ? b.bg : bgA;
        lerpLinearColor(bgA, bgB, u, _colMix);
        scene.background.copy(_colMix);
        renderer.setClearColor(_colMix, 1.0);
      }
      if (a.fog !== undefined || b.fog !== undefined || a.fogDensity !== undefined || b.fogDensity !== undefined) {
        const fogA = a.fog !== undefined ? a.fog : (a.bg !== undefined ? a.bg : bgHex);
        const fogB = b.fog !== undefined ? b.fog : (b.bg !== undefined ? b.bg : fogA);
        const densA = a.fogDensity !== undefined ? Number(a.fogDensity) : (scene.fog ? scene.fog.density : 0.011);
        const densB = b.fogDensity !== undefined ? Number(b.fogDensity) : densA;
        lerpLinearColor(fogA, fogB, u, _colMix);
        if (!scene.fog) scene.fog = new THREE.FogExp2(_colMix.clone(), lerp(densA, densB, u));
        else {
          scene.fog.color.copy(_colMix);
          scene.fog.density = lerp(densA, densB, u);
        }
      }
      if (a.keyColor !== undefined || b.keyColor !== undefined) {
        const kA = a.keyColor !== undefined ? a.keyColor : 0xf0f9ff;
        const kB = b.keyColor !== undefined ? b.keyColor : kA;
        lerpLinearColor(kA, kB, u, keyLight.color);
      }
      if (a.keyIntensity !== undefined || b.keyIntensity !== undefined) {
        const kiA = a.keyIntensity !== undefined ? Number(a.keyIntensity) : 1.35;
        const kiB = b.keyIntensity !== undefined ? Number(b.keyIntensity) : kiA;
        keyLight.intensity = lerp(kiA, kiB, u);
      }
      if (a.rimColor !== undefined || b.rimColor !== undefined) {
        const rA = a.rimColor !== undefined ? a.rimColor : 0x38bdf8;
        const rB = b.rimColor !== undefined ? b.rimColor : rA;
        lerpLinearColor(rA, rB, u, rimLight.color);
      }
      if (a.rimIntensity !== undefined || b.rimIntensity !== undefined) {
        const riA = a.rimIntensity !== undefined ? Number(a.rimIntensity) : 0.95;
        const riB = b.rimIntensity !== undefined ? Number(b.rimIntensity) : riA;
        rimLight.intensity = lerp(riA, riB, u);
      }
      if (a.hemiSky !== undefined || b.hemiSky !== undefined) {
        const hsA = a.hemiSky !== undefined ? a.hemiSky : 0xbae6fd;
        const hsB = b.hemiSky !== undefined ? b.hemiSky : hsA;
        lerpLinearColor(hsA, hsB, u, hemiLight.color);
      }
      if (a.hemiGround !== undefined || b.hemiGround !== undefined) {
        const hgA = a.hemiGround !== undefined ? a.hemiGround : 0x091326;
        const hgB = b.hemiGround !== undefined ? b.hemiGround : hgA;
        lerpLinearColor(hgA, hgB, u, hemiLight.groundColor);
      }
      if (a.exposure !== undefined || b.exposure !== undefined) {
        const eA = a.exposure !== undefined ? Number(a.exposure) : 1.0;
        const eB = b.exposure !== undefined ? Number(b.exposure) : eA;
        bloom.params.exposure = lerp(eA, eB, u);
      }
      if (a.bloomStrength !== undefined || b.bloomStrength !== undefined) {
        const bsA = a.bloomStrength !== undefined ? Number(a.bloomStrength) : 0.42;
        const bsB = b.bloomStrength !== undefined ? Number(b.bloomStrength) : bsA;
        bloom.params.bloomStrength = lerp(bsA, bsB, u);
      }
      if (a.threshold !== undefined || b.threshold !== undefined) {
        const thA = a.threshold !== undefined ? Number(a.threshold) : 1.05;
        const thB = b.threshold !== undefined ? Number(b.threshold) : thA;
        bloom.params.threshold = lerp(thA, thB, u);
      }
      if (a.vignette !== undefined || b.vignette !== undefined) {
        const vA = a.vignette !== undefined ? Number(a.vignette) : 0.22;
        const vB = b.vignette !== undefined ? Number(b.vignette) : vA;
        bloom.params.vignette = lerp(vA, vB, u);
      }
    }

    // ---------- Per-Studio Act Lifecycle with Lazy Mount & GPU Disposal ----------

    let customCameraFn = null;
    const tickFns = [];
    const instanceActs = [];
    let importedStaticActs = false;

    function registerInstanceAct(name, span, factoryFn) {
      if (typeof span === "function") {
        factoryFn = span;
        span = null;
      }
      instanceActs.push({
        name: name,
        span: Array.isArray(span) ? [Number(span[0]), Number(span[1])] : null,
        factory: factoryFn,
        inst: null,
        mounted: false,
      });
      return api;
    }

    function syncStaticActsOnce() {
      if (importedStaticActs) return;
      importedStaticActs = true;
      for (let i = 0; i < registeredActs.length; i++) {
        const entry = registeredActs[i];
        instanceActs.push({
          name: entry.name,
          span: Array.isArray(entry.span) ? [Number(entry.span[0]), Number(entry.span[1])] : null,
          factory: entry.factory,
          inst: null,
          mounted: false,
        });
      }
    }

    function mountAct(entry) {
      if (entry.mounted && entry.inst) return entry.inst;
      let inst = typeof entry.factory === "function" ? entry.factory(api) : entry.factory;
      if (inst && typeof inst.mount === "function") {
        const mounted = inst.mount(api);
        if (mounted && mounted.isObject3D && !inst.group) inst.group = mounted;
      }
      if (!entry.span) {
        entry.span = (inst && Array.isArray(inst.span)) ? [Number(inst.span[0]), Number(inst.span[1])] : [0, duration];
      }
      if (inst && inst.group && inst.group.parent !== scene) {
        scene.add(inst.group);
      }
      entry.inst = inst;
      entry.mounted = true;
      return inst;
    }

    function unmountAct(entry) {
      if (!entry.mounted || !entry.inst) return;
      const inst = entry.inst;
      if (inst.group && inst.group.parent) {
        inst.group.parent.remove(inst.group);
      }
      if (typeof inst.dispose === "function") {
        inst.dispose();
      }
      if (inst.group) {
        disposeObject3D(inst.group, envMap);
      }
      entry.inst = null;
      entry.mounted = false;
    }

    function applyPose(pose, t) {
      if (!pose) return;
      const drift = opts.drift === false ? 0 : 1;
      const dx = Math.sin(t * 0.65) * 0.06 * drift;
      const dy = Math.cos(t * 0.52) * 0.045 * drift;
      camera.position.set(pose.pos[0] + dx, pose.pos[1] + dy, pose.pos[2]);
      camera.fov = pose.fov || 42;
      camera.up.set(Math.sin(pose.roll || 0), Math.cos(pose.roll || 0), 0);
      camera.lookAt(pose.target[0], pose.target[1], pose.target[2]);
      camera.updateProjectionMatrix();
      camera.updateMatrixWorld();
    }

    const api = {
      THREE: THREE,
      W: W,
      H: H,
      duration: duration,
      renderer: renderer,
      scene: scene,
      camera: camera,
      lights: { hemi: hemiLight, key: keyLight, rim: rimLight, camFill: camFill },
      bloom: bloom,
      materials: materials,
      stage: expStage,
      sceneInfo: expStage.scene,
      cue: expStage.cue,
      clamp: clamp,
      lerp: lerp,
      smoothstep: smoothstep,
      smootherstep: smootherstep,
      env: env,
      seededRng: seededRng,
      shakeVec: shakeVec,
      buildGeo: buildGeo,
      loadAsset: loadAsset,
      cameraSpline: cameraSpline,
      createCanvasTexture: createCanvasTexture,
      makePlaque: makePlaque,
      makeFlowTube: makeFlowTube,
      makeDiagramCard: makeDiagramCard,
      makeBarChart3D: makeBarChart3D,
      makeExplodedAssembly: makeExplodedAssembly,
      mountChapterHUD: mountChapterHUD,
      faceCamera: faceCamera,
      clampAboveCaptions: clampAboveCaptions,
      registerAct: registerInstanceAct,
      setAtmosphereTrack: setAtmosphereTrack,
      disposeObject: function (obj) { disposeObject3D(obj, envMap); },
      setCameraPath: function (keyframesOrFn) {
        customCameraFn = typeof keyframesOrFn === "function" ? keyframesOrFn : cameraSpline(keyframesOrFn);
        return api;
      },
      onTick: function (fn) { if (typeof fn === "function") tickFns.push(fn); return api; },
      finalize: function () { expStage.finalize(); return api; },
    };

    expStage.onTick(function (t) {
      syncStaticActsOnce();
      const tc = clamp(Number(t || 0), 0, duration);
      applyAtmosphere(tc);
      let pose = customCameraFn ? customCameraFn(tc) : null;

      if (instanceActs.length) {
        const win = opts.handoffWindow === undefined ? 1.1 : Number(opts.handoffWindow);
        const keepWin = opts.keepWindow === undefined ? Math.max(win + 1.0, 2.2) : Math.max(win, Number(opts.keepWindow));
        const disposeOutside = opts.disposeOutside !== false;

        // Ensure acts without explicit spans are probed once to discover inst.span
        for (let i = 0; i < instanceActs.length; i++) {
          const a = instanceActs[i];
          if (!a.span) mountAct(a);
          const t0 = a.span[0], t1 = a.span[1];
          const inKeep = tc >= t0 - keepWin && tc <= t1 + keepWin;
          const vis = tc >= t0 - win && tc <= t1 + win;
          if (inKeep) {
            if (!a.mounted) mountAct(a);
            if (a.inst && a.inst.group) a.inst.group.visible = vis;
            if (vis && a.inst && typeof a.inst.update === "function") a.inst.update(tc);
          } else if (a.mounted) {
            if (disposeOutside) unmountAct(a);
            else if (a.inst && a.inst.group) a.inst.group.visible = false;
          }
        }

        if (!pose) {
          let activeIdx = -1;
          for (let i = 0; i < instanceActs.length; i++) {
            const sp = instanceActs[i].span;
            if (sp && tc >= sp[0] - win && tc <= sp[1] + win) {
              if (activeIdx === -1 || tc >= sp[0]) activeIdx = i;
            }
          }
          if (activeIdx >= 0) {
            const cur = instanceActs[activeIdx];
            if (!cur.mounted) mountAct(cur);
            pose = cur.inst && cur.inst.getCameraPose ? cur.inst.getCameraPose(tc) : null;
            if (activeIdx > 0 && win > 0) {
              const prev = instanceActs[activeIdx - 1];
              const boundary = cur.span[0];
              if (Math.abs(tc - boundary) < win * 0.5 && pose) {
                if (!prev.mounted) mountAct(prev);
                if (prev.inst && prev.inst.getCameraPose) {
                  const k = (tc - (boundary - win * 0.5)) / win;
                  pose = blendPoses(prev.inst.getCameraPose(tc), pose, k);
                }
              }
            }
          }
        }
      }

      if (pose) applyPose(pose, tc);
      for (let i = 0; i < tickFns.length; i++) tickFns[i](tc, api);
      bloom.render(scene, camera);
    });

    return api;
  }

  global.Studio3D = {
    clamp: clamp,
    lerp: lerp,
    smoothstep: smoothstep,
    smootherstep: smootherstep,
    env: env,
    seededRng: seededRng,
    shakeVec: shakeVec,
    buildGeo: buildGeo,
    loadAsset: loadAsset,
    cameraSpline: cameraSpline,
    registerAct: registerAct,
    create: createStudio,
  };
})(typeof window !== "undefined" ? window : globalThis);
