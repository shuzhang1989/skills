/* Reusable Continuous Motion-Graphics Engine for /video-explainer-plus (v2)
 * Provides:
 *   - Deterministic GSAP timeline + HyperFrames hf-seek synchronization
 *   - O(1) scene lookup + pre-bucketed per-scene word cue indexing for 3-10 minute timelines
 *   - Cached DOM camera/parallax nodes & pre-baked backdrop glow sprites (zero per-frame allocations)
 *   - Scene culling (registerZone) + relative sub-timelines (forScene / atScene)
 *   - Persistent Chapter HUD (mountChapterHUD) + Chapter Opener Cards (chapterCard)
 *   - Dynamic backdrop mood tracks (setMoodTrack) + auto chapter palette/mood detection
 *   - High-craft deterministic comprehension primitives: animateFlow, calloutPin, drawChart,
 *     splitReveal, morphPath, highlightRegion
 *   - 100% backward compatibility with all v1 ExplainerStage APIs
 */
(function (global) {
  "use strict";
  if (global.ExplainerStage) return;

  const SVG_NS = "http://www.w3.org/2000/svg";

  const MOOD_PALETTES = Object.freeze({
    cosmic:  { top: "#050814", mid: "#090f24", bot: "#050711", accent: "#38bdf8" },
    warm:    { top: "#120c08", mid: "#1c130b", bot: "#0d0805", accent: "#f59e0b" },
    minimal: { top: "#090a0f", mid: "#11131b", bot: "#08090d", accent: "#94a3b8" },
    tension: { top: "#14070e", mid: "#1e0a15", bot: "#0e050a", accent: "#fb7185" },
    wonder:  { top: "#0a081e", mid: "#160f34", bot: "#070516", accent: "#a78bfa" },
    resolve: { top: "#061412", mid: "#0a221d", bot: "#040e0c", accent: "#34d399" },
    pulse:   { top: "#060d1f", mid: "#0c1b3a", bot: "#050a18", accent: "#60a5fa" },
    focus:   { top: "#08101e", mid: "#0c182c", bot: "#060d19", accent: "#38bdf8" },
  });

  function clamp(v, lo, hi) {
    return v < lo ? lo : v > hi ? hi : v;
  }

  function lerp(a, b, t) {
    return a + (b - a) * t;
  }

  function smooth(t) {
    const x = clamp(t, 0, 1);
    return x * x * (3 - 2 * x);
  }

  function env(t, t0, t1, fi, fo) {
    if (t <= t0 || t >= t1) return 0;
    const up = fi > 0 ? smooth((t - t0) / fi) : 1;
    const dn = fo > 0 ? smooth((t1 - t) / fo) : 1;
    return up * dn;
  }

  function mulberry32(seed) {
    let a = seed >>> 0;
    return function () {
      a |= 0;
      a = (a + 0x6d2b79f5) | 0;
      let t = Math.imul(a ^ (a >>> 15), 1 | a);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  function wrapCoord(v, span, margin) {
    return ((v % span) + span) % span - margin;
  }

  function normWord(w) {
    return String(w || "").toLowerCase().replace(/[^\w]+/g, "");
  }

  function pad2(n) {
    const k = Math.max(0, Math.floor(Number(n) || 0));
    return k < 10 ? "0" + k : String(k);
  }

  function parseHexRgb(col) {
    const s = String(col || "#38bdf8").trim();
    if (s.charCodeAt(0) === 35) {
      const hex = s.slice(1);
      if (hex.length === 3) {
        return [
          parseInt(hex[0] + hex[0], 16) || 0,
          parseInt(hex[1] + hex[1], 16) || 0,
          parseInt(hex[2] + hex[2], 16) || 0,
        ];
      }
      if (hex.length >= 6) {
        return [
          parseInt(hex.slice(0, 2), 16) || 0,
          parseInt(hex.slice(2, 4), 16) || 0,
          parseInt(hex.slice(4, 6), 16) || 0,
        ];
      }
    }
    const m = s.match(/[\d.]+/g);
    if (m && m.length >= 3) {
      return [
        clamp(Math.round(Number(m[0]) || 0), 0, 255),
        clamp(Math.round(Number(m[1]) || 0), 0, 255),
        clamp(Math.round(Number(m[2]) || 0), 0, 255),
      ];
    }
    return [56, 189, 248];
  }

  function lerpRgbStr(a, b, u, alpha) {
    const r = Math.round(lerp(a[0], b[0], u));
    const g = Math.round(lerp(a[1], b[1], u));
    const bl = Math.round(lerp(a[2], b[2], u));
    if (alpha !== undefined) return `rgba(${r}, ${g}, ${bl}, ${clamp(alpha, 0, 1).toFixed(3)})`;
    return `rgb(${r}, ${g}, ${bl})`;
  }

  function makeOffscreen(w, h) {
    const cw = Math.max(1, Math.ceil(Number(w) || 1));
    const ch = Math.max(1, Math.ceil(Number(h) || 1));
    if (typeof document !== "undefined" && document.createElement) {
      const c = document.createElement("canvas");
      c.width = cw;
      c.height = ch;
      return c;
    }
    if (typeof OffscreenCanvas !== "undefined") return new OffscreenCanvas(cw, ch);
    return null;
  }

  function bakeRadialSprite(radius, stops) {
    const r = Math.max(2, Math.ceil(radius));
    const size = r * 2;
    const c = makeOffscreen(size, size);
    if (!c) return null;
    const g = c.getContext("2d");
    if (!g) return null;
    const grad = g.createRadialGradient(r, r, 0, r, r, r);
    for (let i = 0; i < stops.length; i++) {
      grad.addColorStop(stops[i][0], stops[i][1]);
    }
    g.fillStyle = grad;
    g.fillRect(0, 0, size, size);
    return c;
  }

  function measureSvgLength(el) {
    if (!el) return 1200;
    if (typeof el.getTotalLength === "function") {
      try {
        const raw = el.getTotalLength();
        if (raw && isFinite(raw) && raw > 0) return Math.ceil(raw);
      } catch (_) {
        // Fallback when SVG element is detached or hidden
      }
    }
    const tag = String(el.tagName || "").toLowerCase();
    if (tag === "line") {
      const x1 = parseFloat(el.getAttribute("x1") || "0");
      const y1 = parseFloat(el.getAttribute("y1") || "0");
      const x2 = parseFloat(el.getAttribute("x2") || "0");
      const y2 = parseFloat(el.getAttribute("y2") || "0");
      const d = Math.hypot(x2 - x1, y2 - y1);
      if (d > 0) return Math.ceil(d);
    } else if (tag === "circle") {
      const r = parseFloat(el.getAttribute("r") || "0");
      if (r > 0) return Math.ceil(2 * Math.PI * r);
    }
    return 1200;
  }

  function resolveElements(sel) {
    if (!sel) return [];
    if (typeof sel === "string") {
      if (typeof document === "undefined") return [];
      return Array.prototype.slice.call(document.querySelectorAll(sel));
    }
    if (Array.isArray(sel)) return sel.filter(Boolean);
    if (typeof NodeList !== "undefined" && sel instanceof NodeList) return Array.prototype.slice.call(sel);
    return [sel];
  }

  function resolveOne(sel) {
    if (!sel) return null;
    if (typeof sel === "string") return typeof document !== "undefined" ? document.querySelector(sel) : null;
    return sel;
  }

  function detectStageTheme(el) {
    const st = (el && el.closest && el.closest(".st-stage")) || (typeof document !== "undefined" ? document.querySelector(".st-stage") : null);
    if (st && st.classList) {
      if (st.classList.contains("paper")) return "paper";
      if (st.classList.contains("blueprint")) return "blueprint";
    }
    return "dark";
  }

  function createFallbackTimeline() {
    let curTime = 0;
    let onUpdateFn = null;
    const api = {
      to: function () { return api; },
      fromTo: function () { return api; },
      set: function () { return api; },
      time: function (v) { if (typeof v === "number") curTime = v; return curTime; },
      seek: function (t) { curTime = Number(t) || 0; if (onUpdateFn) onUpdateFn(); return api; },
      eventCallback: function (name, fn) { if (name === "onUpdate") onUpdateFn = fn; return api; },
    };
    return api;
  }

  function createStage(compId, opts) {
    opts = opts || {};
    const data = global.__EXPLAINER_DATA__ || { width: 1920, height: 1080, fps: 30, duration: 60, scenes: [], words: [] };
    const duration = Number(opts.duration || data.duration || 60);
    const W = Number(opts.width || data.width || 1920);
    const H = Number(opts.height || data.height || 1080);

    const hasGsap = Boolean(global.gsap && typeof global.gsap.timeline === "function");
    const gsap = hasGsap ? global.gsap : {
      timeline: createFallbackTimeline,
      set: function () {},
      getProperty: function () { return 0; },
      utils: { toArray: resolveElements },
    };

    global.__timelines = global.__timelines || {};
    const tl = gsap.timeline({
      paused: true,
      defaults: { immediateRender: false },
    });

    const camSel = opts.cam || "#cam";
    const pivotSel = opts.pivot || "#cam-pivot";
    const shakeSel = opts.shake || "#cam-shake";

    // Pre-index scenes in O(1) Map and pre-bucket words per scene once at creation time
    const sceneMap = new Map();
    const rawScenes = Array.isArray(data.scenes) ? data.scenes : [];
    for (let i = 0; i < rawScenes.length; i++) {
      const s = rawScenes[i];
      if (s && s.id) sceneMap.set(s.id, s);
    }

    const rawWords = Array.isArray(data.words) ? data.words : [];
    const normWords = rawWords.map(function (w) {
      return {
        raw: w,
        start: Number(w.start || 0),
        end: Number(w.end || 0),
        tok: normWord(w.text),
      };
    });
    normWords.sort(function (a, b) { return a.start - b.start; });

    const wordsByScene = new Map();
    if (rawScenes.length && normWords.length) {
      const sortedScenes = rawScenes.slice().sort(function (a, b) {
        return Number(a.start || 0) - Number(b.start || 0);
      });
      let cursor = 0;
      for (let i = 0; i < sortedScenes.length; i++) {
        const sc = sortedScenes[i];
        const sStart = Number(sc.start || 0);
        const sEnd = Number(sc.end || duration);
        while (cursor < normWords.length && normWords[cursor].end <= sStart) cursor++;
        const bucketWords = [];
        const bucketToks = [];
        for (let j = cursor; j < normWords.length; j++) {
          const nw = normWords[j];
          if (nw.start >= sEnd) break;
          if (nw.end > sStart) {
            bucketWords.push(nw.raw);
            bucketToks.push(nw.tok);
          }
        }
        wordsByScene.set(sc.id, { words: bucketWords, toks: bucketToks });
      }
    }

    // Camera state tracked directly so parallax planes and canvas backdrops read exact camera pose on every seek
    const camPose = { x: 0, y: 0, scale: 1, rot: 0 };
    const viewPose = { x: 0, y: 0, scale: 1, rot: 0 };
    const driftCfg = {
      enabled: opts.drift !== false,
      swayX: 10,
      swayY: 7,
      scale: 0.018,
      rot: 0.22,
      speed: 1.0,
    };
    const tickCallbacks = [];
    const shakeEvents = [];
    const registeredZones = [];
    const hudEntries = [];
    const splitTracks = new Map();
    let moodTrack = null;

    // Cached DOM nodes populated lazily or at finalize() (zero querySelectorAll per frame)
    const domCache = {
      ready: false,
      camEl: null,
      pivotEl: null,
      shakeEl: null,
      parallax: [],
    };

    function refreshDomCache() {
      if (typeof document === "undefined") {
        domCache.ready = true;
        return stage;
      }
      domCache.camEl = document.querySelector(camSel);
      domCache.pivotEl = document.querySelector(pivotSel);
      domCache.shakeEl = document.querySelector(shakeSel);
      const nodes = document.querySelectorAll("[data-parallax]");
      domCache.parallax = [];
      for (let i = 0; i < nodes.length; i++) {
        const el = nodes[i];
        domCache.parallax.push({
          el: el,
          k: parseFloat(el.getAttribute("data-parallax") || "0.3"),
        });
      }
      for (let i = 0; i < registeredZones.length; i++) {
        registeredZones[i].els = resolveElements(registeredZones[i].sel);
        registeredZones[i].lastActive = null;
      }
      domCache.ready = true;
      return stage;
    }

    function setDrift(cfg) {
      if (cfg === false) {
        driftCfg.enabled = false;
        return stage;
      }
      if (cfg === true) {
        driftCfg.enabled = true;
        return stage;
      }
      if (cfg && typeof cfg === "object") {
        if (cfg.enabled !== undefined) driftCfg.enabled = Boolean(cfg.enabled);
        else driftCfg.enabled = true;
        if (cfg.swayX !== undefined) driftCfg.swayX = Number(cfg.swayX);
        else if (cfg.x !== undefined) driftCfg.swayX = Number(cfg.x);
        if (cfg.swayY !== undefined) driftCfg.swayY = Number(cfg.swayY);
        else if (cfg.y !== undefined) driftCfg.swayY = Number(cfg.y);
        if (cfg.scale !== undefined) driftCfg.scale = Number(cfg.scale);
        else if (cfg.breath !== undefined) driftCfg.scale = Number(cfg.breath);
        if (cfg.rot !== undefined) driftCfg.rot = Number(cfg.rot);
        else if (cfg.rotation !== undefined) driftCfg.rot = Number(cfg.rotation);
        if (cfg.speed !== undefined) driftCfg.speed = Number(cfg.speed);
      }
      return stage;
    }

    function scene(sid) {
      return sceneMap.get(sid) || { id: sid, start: 0, end: duration };
    }

    function cue(sid, phrase, fallbackOffset) {
      const sc = scene(sid);
      const fb = sc.start + (typeof fallbackOffset === "number" ? fallbackOffset : (sc.end - sc.start) * 0.3);
      if (!phrase) return sc.start + (fallbackOffset || 0);
      const targets = String(phrase).split(/\s+/).map(normWord).filter(Boolean);
      const bucket = wordsByScene.get(sc.id);
      if (!targets.length || !bucket || !bucket.words.length) return clamp(fb, sc.start, sc.end);
      const words = bucket.words;
      const toks = bucket.toks;
      const k = targets.length;
      for (let i = 0; i <= toks.length - k; i++) {
        let match = true;
        for (let j = 0; j < k; j++) {
          if (toks[i + j] !== targets[j]) { match = false; break; }
        }
        if (match) return words[i].start;
      }
      for (let i = 0; i < toks.length; i++) {
        if (toks[i].startsWith(targets[0]) || toks[i].includes(targets[0])) {
          return words[i].start;
        }
      }
      return clamp(fb, sc.start, sc.end);
    }

    function registerZone(sel, sidOrRange, pad) {
      const p = pad === undefined ? 0.6 : Math.max(0, Number(pad));
      let t0 = 0;
      let t1 = duration;
      if (typeof sidOrRange === "string") {
        const sc = scene(sidOrRange);
        t0 = Number(sc.start || 0);
        t1 = Number(sc.end || duration);
      } else if (Array.isArray(sidOrRange) && sidOrRange.length >= 2) {
        if (typeof sidOrRange[0] === "string") {
          let lo = Infinity;
          let hi = -Infinity;
          for (let i = 0; i < sidOrRange.length; i++) {
            const sc = scene(sidOrRange[i]);
            if (sc.start < lo) lo = Number(sc.start || 0);
            if (sc.end > hi) hi = Number(sc.end || duration);
          }
          t0 = isFinite(lo) ? lo : 0;
          t1 = isFinite(hi) ? hi : duration;
        } else {
          t0 = Number(sidOrRange[0] || 0);
          t1 = Number(sidOrRange[1] || duration);
        }
      } else if (sidOrRange && typeof sidOrRange === "object") {
        if (sidOrRange.from || sidOrRange.to) {
          const sA = scene(sidOrRange.from || sidOrRange.to);
          const sB = scene(sidOrRange.to || sidOrRange.from);
          t0 = Math.min(Number(sA.start || 0), Number(sB.start || 0));
          t1 = Math.max(Number(sA.end || duration), Number(sB.end || duration));
        } else {
          t0 = Number(sidOrRange.start || 0);
          t1 = Number(sidOrRange.end || duration);
        }
      }
      const entry = {
        sel: sel,
        els: resolveElements(sel),
        t0: t0,
        t1: t1,
        pad: p,
        lastActive: null,
      };
      registeredZones.push(entry);
      return stage;
    }

    function _makeSceneCtx(sid) {
      const sc = scene(sid);
      const start = Number(sc.start || 0);
      const end = Number(sc.end || duration);
      const dur = Math.max(0.001, end - start);
      return {
        id: sc.id,
        start: start,
        end: end,
        dur: dur,
        shot: sc.shot || "",
        note: sc.note || "",
        at: function (off) { return start + Number(off || 0); },
        pct: function (p) { return start + dur * Number(p || 0); },
        cue: function (phrase, fallbackOffset) { return cue(sid, phrase, fallbackOffset); },
        registerZone: function (sel, pad) { return registerZone(sel, [start, end], pad); },
      };
    }

    function forScene(sid, fn) {
      const sctx = _makeSceneCtx(sid);
      if (typeof fn === "function") fn(sctx, stage);
      return sctx;
    }

    function atScene(sid, offset) {
      const sctx = _makeSceneCtx(sid);
      if (typeof offset === "number") return sctx.at(offset);
      return sctx;
    }

    function camInit(pose) {
      Object.assign(camPose, { x: 0, y: 0, scale: 1, rot: 0 }, pose || {});
      gsap.set(camSel, { x: -camPose.x, y: -camPose.y });
      gsap.set(pivotSel, { scale: camPose.scale, rotation: camPose.rot });
      return stage;
    }

    function camTo(t, target) {
      target = target || {};
      const dur = target.dur !== undefined ? target.dur : 1.1;
      const ease = target.ease || "power3.inOut";
      const poseVars = { duration: dur, ease: ease };
      const camVars = { duration: dur, ease: ease };
      const pivVars = { duration: dur, ease: ease };
      let moveCam = false, movePiv = false;

      if (target.x !== undefined) { poseVars.x = target.x; camVars.x = -target.x; moveCam = true; }
      if (target.y !== undefined) { poseVars.y = target.y; camVars.y = -target.y; moveCam = true; }
      if (target.scale !== undefined) { poseVars.scale = target.scale; pivVars.scale = target.scale; movePiv = true; }
      if (target.rot !== undefined) { poseVars.rot = target.rot; pivVars.rotation = target.rot; movePiv = true; }

      tl.to(camPose, poseVars, t);
      if (moveCam) tl.to(camSel, camVars, t);
      if (movePiv) tl.to(pivotSel, pivVars, t);
      return stage;
    }

    function whipTo(t, target) {
      const cfg = Object.assign({ dur: 0.55, ease: "expo.inOut" }, target || {});
      return camTo(t, cfg);
    }

    function zoomThrough(t, target) {
      target = target || {};
      const peakScale = target.peakScale !== undefined ? target.peakScale : 4.5;
      const dur = target.dur !== undefined ? target.dur : 0.85;
      const hasPortal = target.toX !== undefined || target.toY !== undefined || target.toScale !== undefined;

      if (hasPortal) {
        const inDur = dur * 0.56;
        const outDur = Math.max(0.12, dur - inDur);
        const diveVars = { scale: peakScale, dur: inDur, ease: target.easeIn || "expo.in" };
        if (target.x !== undefined) diveVars.x = target.x;
        if (target.y !== undefined) diveVars.y = target.y;
        if (target.rot !== undefined) diveVars.rot = target.rot;
        camTo(t, diveVars);

        const emergeT = t + inDur;
        const nextScale = target.toScale !== undefined ? target.toScale : 1.0;
        const fromEmergeScale = target.emergeFromScale !== undefined ? target.emergeFromScale : 0.42;
        if (target.toX !== undefined) {
          tl.set(camPose, { x: target.toX }, emergeT);
          tl.set(camSel, { x: -target.toX }, emergeT);
        }
        if (target.toY !== undefined) {
          tl.set(camPose, { y: target.toY }, emergeT);
          tl.set(camSel, { y: -target.toY }, emergeT);
        }
        tl.set(camPose, { scale: fromEmergeScale }, emergeT);
        tl.set(pivotSel, { scale: fromEmergeScale }, emergeT);
        camTo(emergeT + 0.001, {
          scale: nextScale,
          rot: target.toRot !== undefined ? target.toRot : 0,
          dur: outDur,
          ease: target.easeOut || "expo.out",
        });
        return stage;
      }

      const diveOnly = {
        scale: peakScale,
        dur: dur,
        ease: target.ease || "expo.inOut",
      };
      if (target.x !== undefined) diveOnly.x = target.x;
      if (target.y !== undefined) diveOnly.y = target.y;
      if (target.rot !== undefined) diveOnly.rot = target.rot;
      return camTo(t, diveOnly);
    }

    function shake(t, dur, intensity) {
      shakeEvents.push({ t0: t, t1: t + (dur || 0.45), amp: intensity || 14 });
      return stage;
    }

    function popIn(sel, t, cfg) {
      cfg = cfg || {};
      const dur = cfg.dur || 0.48;
      const fromScale = cfg.fromScale !== undefined ? cfg.fromScale : 0.72;
      const targets = gsap.utils.toArray(sel);
      targets.forEach(function (el) {
        const baseX = Number(gsap.getProperty(el, "x")) || 0;
        const baseY = Number(gsap.getProperty(el, "y")) || 0;
        const dy = cfg.y || 0;
        gsap.set(el, { autoAlpha: 0, scale: fromScale, x: baseX, y: baseY + dy, transformOrigin: "50% 50%" });
        tl.to(el, {
          autoAlpha: 1,
          scale: 1,
          x: baseX,
          y: baseY,
          duration: dur,
          ease: cfg.ease || "back.out(1.55)",
        }, t);
      });
      return stage;
    }

    function fadeOut(sel, t, dur) {
      tl.to(sel, { autoAlpha: 0, duration: dur || 0.35, ease: "power2.inOut" }, t);
      return stage;
    }

    function implode(sel, t, cfg) {
      cfg = cfg || {};
      const swellDur = cfg.swellDur || 0.16;
      const snapDur = cfg.snapDur || 0.24;
      const swellScale = cfg.swellScale || 1.12;
      const endScale = cfg.endScale !== undefined ? cfg.endScale : 0.08;
      tl.to(sel, { scale: swellScale, duration: swellDur, ease: "power2.out" }, Math.max(0, t - swellDur));
      tl.to(sel, { scale: endScale, duration: snapDur, ease: "power4.in" }, t);
      if (cfg.shake !== false) {
        shake(t + snapDur * 0.65, cfg.shakeDur || 0.42, cfg.shakeAmp || 16);
      }
      return stage;
    }

    function drawStroke(sel, t, dur, ease) {
      let d = 0.75;
      let e = "power2.inOut";
      if (dur && typeof dur === "object") {
        d = dur.dur !== undefined ? dur.dur : 0.75;
        e = dur.ease || "power2.inOut";
      } else {
        if (typeof dur === "number") d = dur;
        if (typeof ease === "string") e = ease;
      }
      const targets = gsap.utils.toArray(sel);
      targets.forEach(function (el) {
        const len = measureSvgLength(el);
        gsap.set(el, {
          autoAlpha: 0,
          strokeDasharray: len,
          strokeDashoffset: len,
        });
        tl.to(el, { autoAlpha: 1, duration: Math.min(0.05, d * 0.2), ease: "none" }, t);
        tl.to(el, { strokeDashoffset: 0, duration: d, ease: e }, t);
      });
      return stage;
    }

    function highlightSweep(sel, t, dur) {
      let d = 0.48;
      let ease = "power2.out";
      if (dur && typeof dur === "object") {
        d = dur.dur !== undefined ? dur.dur : 0.48;
        ease = dur.ease || "power2.out";
      } else if (typeof dur === "number") {
        d = dur;
      }
      const targets = gsap.utils.toArray(sel);
      targets.forEach(function (el, idx) {
        if (!el) return;
        const host = el.classList && el.classList.contains("st-hl-bar") ? el.parentElement : el;
        if (!host) return;
        gsap.set(host, { backgroundSize: "0% 100%" });
        tl.to(host, { backgroundSize: "100% 100%", duration: d, ease: ease }, t + idx * 0.08);
      });
      return stage;
    }

    function stampSlam(sel, t, cfg) {
      cfg = cfg || {};
      const dur = cfg.dur !== undefined ? cfg.dur : 0.22;
      const rot = cfg.rot !== undefined ? cfg.rot : -6;
      const fromScale = cfg.fromScale !== undefined ? cfg.fromScale : 2.4;
      const targets = gsap.utils.toArray(sel);
      targets.forEach(function (el, idx) {
        const ti = t + idx * (cfg.stagger || 0);
        gsap.set(el, {
          autoAlpha: 0,
          scale: fromScale,
          rotation: rot - 6,
          transformOrigin: "50% 50%",
        });
        tl.to(el, {
          autoAlpha: 1,
          scale: 1,
          rotation: rot,
          duration: dur,
          ease: cfg.ease || "power4.in",
        }, ti);
      });
      if (cfg.shake !== false) {
        shake(t + 0.18, cfg.shakeDur || 0.32, cfg.shakeAmp || 12);
      }
      return stage;
    }

    function kineticPunch(sel, t, cfg) {
      cfg = cfg || {};
      const dur = cfg.dur !== undefined ? cfg.dur : 0.34;
      const stagger = cfg.stagger !== undefined ? cfg.stagger : 0.09;
      const fromScale = cfg.fromScale !== undefined ? cfg.fromScale : 1.5;
      const dy = cfg.y !== undefined ? cfg.y : (cfg.fromScale !== undefined ? 0 : 50);
      const ease = cfg.ease || "expo.out";
      const targets = gsap.utils.toArray(sel);
      targets.forEach(function (el, idx) {
        const ti = t + idx * stagger;
        const baseX = Number(gsap.getProperty(el, "x")) || 0;
        const baseY = Number(gsap.getProperty(el, "y")) || 0;
        gsap.set(el, {
          autoAlpha: 0,
          scale: fromScale,
          x: baseX,
          y: baseY + dy,
          transformOrigin: "50% 50%",
        });
        tl.to(el, {
          autoAlpha: 1,
          scale: 1,
          x: baseX,
          y: baseY,
          duration: dur,
          ease: ease,
        }, ti);
        if (cfg.hold !== undefined && cfg.hold > 0) {
          const exitT = ti + dur + Number(cfg.hold);
          tl.to(el, {
            autoAlpha: 0,
            scale: cfg.exitScale !== undefined ? cfg.exitScale : 0.88,
            y: baseY - 26,
            duration: cfg.exitDur || 0.26,
            ease: "power2.in",
          }, exitT);
        }
      });
      if (cfg.shake) {
        shake(t + dur * 0.45, cfg.shakeDur || 0.26, cfg.shakeAmp || 10);
      }
      return stage;
    }

    function kenBurns(sel, t0, t1, cfg) {
      cfg = cfg || {};
      const start = Number(t0) || 0;
      const dur = (typeof t1 === "number" && t1 > start)
        ? (t1 - start)
        : (typeof t1 === "number" && t1 > 0 ? t1 : (cfg.dur || 6));
      const fromScale = cfg.fromScale !== undefined ? cfg.fromScale : 1.0;
      const toScale = cfg.toScale !== undefined ? cfg.toScale : 1.14;
      const dx = cfg.dx !== undefined ? cfg.dx : -18;
      const dy = cfg.dy !== undefined ? cfg.dy : -10;
      const fromX = cfg.fromX || 0;
      const fromY = cfg.fromY || 0;
      const origin = cfg.origin || "50% 50%";

      const targets = gsap.utils.toArray(sel);
      targets.forEach(function (el) {
        if (!el) return;
        let mediaEl = el;
        const tag = String(el.tagName || "").toLowerCase();
        if (!cfg.self && tag !== "img" && tag !== "video" && el.querySelector) {
          const inner = el.querySelector("img, video");
          if (inner) {
            mediaEl = inner;
            const parent = inner.parentElement;
            if (parent && parent.classList && parent.classList.contains("st-clipping")) {
              parent.style.overflow = "hidden";
            }
          }
        }
        tl.fromTo(mediaEl, {
          scale: fromScale,
          x: fromX,
          y: fromY,
          transformOrigin: origin,
        }, {
          scale: toScale,
          x: fromX + dx,
          y: fromY + dy,
          duration: Math.max(0.1, dur),
          ease: cfg.ease || "none",
          immediateRender: false,
        }, start);
      });
      return stage;
    }

    function counter(sel, fromVal, toVal, t, dur, formatFn) {
      const el = resolveOne(sel);
      if (!el) return stage;
      const state = { v: fromVal };
      tl.fromTo(state, { v: fromVal }, {
        v: toVal,
        duration: dur || 0.6,
        ease: "power2.out",
        onUpdate: function () {
          el.textContent = formatFn ? formatFn(state.v) : state.v.toFixed(2);
        },
      }, t);
      return stage;
    }

    function scallopPath(cx, cy, r, lobes, amp, phase) {
      const n = Math.max(6, lobes || 16);
      const pts = [];
      const steps = n * 6;
      for (let i = 0; i < steps; i++) {
        const a = (i / steps) * Math.PI * 2;
        const wave = Math.sin(a * n + phase) * amp + Math.cos(a * (n * 0.5) - phase * 1.3) * (amp * 0.42);
        const rr = r + wave;
        pts.push((cx + Math.cos(a) * rr).toFixed(1) + "," + (cy + Math.sin(a) * rr).toFixed(1));
      }
      return "M" + pts.join("L") + "Z";
    }

    function coronaFlares(cx, cy, r, count, height, phase) {
      let d = "";
      const n = count || 8;
      for (let i = 0; i < n; i++) {
        const baseA = (i / n) * Math.PI * 2 + phase * 0.28;
        const pulse = 0.55 + 0.45 * Math.sin(phase * 2.1 + i * 1.7);
        const h = height * pulse;
        const spread = 0.14 + 0.04 * pulse;
        const x1 = cx + Math.cos(baseA - spread) * (r - 2);
        const y1 = cy + Math.sin(baseA - spread) * (r - 2);
        const x2 = cx + Math.cos(baseA + spread) * (r - 2);
        const y2 = cy + Math.sin(baseA + spread) * (r - 2);
        const bend = baseA + 0.12 * Math.sin(phase * 1.5 + i);
        const xm = cx + Math.cos(bend) * (r + h);
        const ym = cy + Math.sin(bend) * (r + h);
        d += `M${x1.toFixed(1)},${y1.toFixed(1)} Q${xm.toFixed(1)},${ym.toFixed(1)} ${x2.toFixed(1)},${y2.toFixed(1)} `;
      }
      return d;
    }

    // ---------- Backdrop mood track & pre-baked sprite renderers ----------

    function _normalizeMoodStop(raw, fallbackPreset) {
      const mName = String(raw.mood || "").toLowerCase();
      const base = MOOD_PALETTES[mName] || MOOD_PALETTES.cosmic;
      const bg = raw.bg || base.mid;
      const accent = raw.accent || base.accent;
      return {
        t: Number(raw.t || 0),
        preset: String(raw.preset || fallbackPreset || "cosmos").toLowerCase(),
        bgRgb: parseHexRgb(bg),
        accentRgb: parseHexRgb(accent),
        tintAlpha: raw.tintAlpha !== undefined ? clamp(Number(raw.tintAlpha), 0, 1) : 0.26,
      };
    }

    function setMoodTrack(stops) {
      if (!Array.isArray(stops) || !stops.length) {
        moodTrack = null;
        return stage;
      }
      moodTrack = stops
        .map(function (s) { return _normalizeMoodStop(s, s.preset); })
        .sort(function (a, b) { return a.t - b.t; });
      return stage;
    }

    function _sampleMood(t, defaultPreset) {
      if (!moodTrack || !moodTrack.length) return null;
      if (t <= moodTrack[0].t) {
        const s0 = moodTrack[0];
        return { presetA: s0.preset, presetB: s0.preset, mix: 0, bgRgb: s0.bgRgb, accentRgb: s0.accentRgb, tintAlpha: s0.tintAlpha };
      }
      const last = moodTrack[moodTrack.length - 1];
      if (t >= last.t) {
        return { presetA: last.preset, presetB: last.preset, mix: 0, bgRgb: last.bgRgb, accentRgb: last.accentRgb, tintAlpha: last.tintAlpha };
      }
      let idx = 0;
      while (idx < moodTrack.length - 2 && t >= moodTrack[idx + 1].t) idx++;
      const a = moodTrack[idx], b = moodTrack[idx + 1];
      const u = smooth((t - a.t) / Math.max(0.001, b.t - a.t));
      return {
        presetA: a.preset || defaultPreset,
        presetB: b.preset || defaultPreset,
        mix: u,
        bgRgb: [lerp(a.bgRgb[0], b.bgRgb[0], u), lerp(a.bgRgb[1], b.bgRgb[1], u), lerp(a.bgRgb[2], b.bgRgb[2], u)],
        accentRgb: [lerp(a.accentRgb[0], b.accentRgb[0], u), lerp(a.accentRgb[1], b.accentRgb[1], u), lerp(a.accentRgb[2], b.accentRgb[2], u)],
        tintAlpha: lerp(a.tintAlpha, b.tintAlpha, u),
      };
    }

    function _buildCosmosRenderer(ctx, rng, cfg) {
      const bgGrad = ctx.createLinearGradient(0, 0, 0, H);
      bgGrad.addColorStop(0, "#050814");
      bgGrad.addColorStop(0.55, "#090f24");
      bgGrad.addColorStop(1, "#050711");

      const nebulae = [
        { x: 380, y: 260, r: 520, c0: "rgba(56, 189, 248, 0.11)", c1: "rgba(99, 102, 241, 0.04)" },
        { x: 1480, y: 320, r: 580, c0: "rgba(168, 85, 247, 0.10)", c1: "rgba(236, 72, 153, 0.03)" },
        { x: 2450, y: 520, r: 620, c0: "rgba(14, 165, 233, 0.11)", c1: "rgba(59, 130, 246, 0.03)" },
        { x: 3450, y: 980, r: 640, c0: "rgba(245, 158, 11, 0.09)", c1: "rgba(139, 92, 246, 0.04)" },
      ].map(function (nb) {
        return Object.assign({}, nb, {
          sprite: bakeRadialSprite(Math.round(nb.r * 0.5), [[0, nb.c0], [0.55, nb.c1], [1, "rgba(0,0,0,0)"]]),
        });
      });

      const moteSprites = {
        cyan: bakeRadialSprite(32, [[0, "rgba(125, 211, 252, 1)"], [1, "rgba(125, 211, 252, 0)"]]),
        gold: bakeRadialSprite(32, [[0, "rgba(253, 224, 71, 1)"], [1, "rgba(253, 224, 71, 0)"]]),
      };

      const farStars = Array.from({ length: 210 }, () => ({
        x: rng() * 3400 - 500,
        y: rng() * 2200 - 400,
        r: 0.7 + rng() * 1.5,
        hue: rng() < 0.25 ? "#bae6fd" : rng() < 0.5 ? "#fde68a" : "#f8fafc",
        tw: rng() * Math.PI * 2,
        sp: 0.9 + rng() * 1.8,
      }));
      const midStars = Array.from({ length: 95 }, () => ({
        x: rng() * 4400 - 700,
        y: rng() * 2600 - 500,
        r: 1.3 + rng() * 2.1,
        hue: rng() < 0.35 ? "#7dd3fc" : rng() < 0.65 ? "#fef08a" : "#e2e8f0",
        tw: rng() * Math.PI * 2,
        sp: 1.2 + rng() * 2.1,
        spike: rng() > 0.78,
      }));
      const fgMotes = Array.from({ length: 42 }, () => ({
        x: rng() * 5600 - 900,
        y: rng() * 3200 - 700,
        r: 2.2 + rng() * 4.2,
        alpha: 0.08 + rng() * 0.16,
        key: rng() < 0.5 ? "cyan" : "gold",
        drift: rng() * Math.PI * 2,
      }));

      return function drawCosmos(t, alphaMul) {
        const a0 = alphaMul === undefined ? 1 : alphaMul;
        ctx.save();
        ctx.globalAlpha = a0;
        ctx.fillStyle = bgGrad;
        ctx.fillRect(0, 0, W, H);

        for (let i = 0; i < nebulae.length; i++) {
          const nb = nebulae[i];
          const nx = wrapCoord(nb.x - viewPose.x * 0.16, 2800, 440);
          const ny = wrapCoord(nb.y - viewPose.y * 0.16, 1800, 360);
          if (nb.sprite) {
            ctx.drawImage(nb.sprite, nx - nb.r, ny - nb.r, nb.r * 2, nb.r * 2);
          }
        }

        for (let i = 0; i < farStars.length; i++) {
          const s = farStars[i];
          const sx = wrapCoord(s.x - viewPose.x * 0.22, W + 320, 160);
          const sy = wrapCoord(s.y - viewPose.y * 0.22, H + 320, 160);
          ctx.globalAlpha = a0 * (0.35 + 0.55 * (0.5 + 0.5 * Math.sin(t * s.sp + s.tw)));
          ctx.fillStyle = s.hue;
          ctx.beginPath();
          ctx.arc(sx, sy, s.r, 0, Math.PI * 2);
          ctx.fill();
        }

        for (let i = 0; i < midStars.length; i++) {
          const s = midStars[i];
          const sx = wrapCoord(s.x - viewPose.x * 0.48, W + 400, 200);
          const sy = wrapCoord(s.y - viewPose.y * 0.48, H + 400, 200);
          ctx.globalAlpha = a0 * (0.45 + 0.55 * (0.5 + 0.5 * Math.sin(t * s.sp + s.tw)));
          ctx.fillStyle = s.hue;
          if (s.spike) {
            const arm = s.r * (3.2 + 0.9 * Math.sin(t * 2.2 + s.tw));
            ctx.beginPath();
            ctx.moveTo(sx, sy - arm);
            ctx.quadraticCurveTo(sx, sy, sx + arm, sy);
            ctx.quadraticCurveTo(sx, sy, sx, sy + arm);
            ctx.quadraticCurveTo(sx, sy, sx - arm, sy);
            ctx.quadraticCurveTo(sx, sy, sx, sy - arm);
            ctx.fill();
          } else {
            ctx.beginPath();
            ctx.arc(sx, sy, s.r, 0, Math.PI * 2);
            ctx.fill();
          }
        }

        ctx.globalAlpha = a0;
        if (cfg && cfg.onDraw) cfg.onDraw(ctx, t, camPose);

        for (let i = 0; i < fgMotes.length; i++) {
          const m = fgMotes[i];
          const sp = moteSprites[m.key];
          if (!sp) continue;
          const mx = wrapCoord(m.x - viewPose.x * 1.32 + Math.sin(t * 0.5 + m.drift) * 18, W + 500, 250);
          const my = wrapCoord(m.y - viewPose.y * 1.32 + Math.cos(t * 0.4 + m.drift) * 14, H + 500, 250);
          const rad = m.r * 3.2;
          ctx.globalAlpha = a0 * m.alpha;
          ctx.drawImage(sp, mx - rad, my - rad, rad * 2, rad * 2);
        }
        ctx.restore();
      };
    }

    function _buildPaperRenderer(ctx, rng, cfg) {
      const bgGrad = ctx.createLinearGradient(0, 0, 0, H);
      bgGrad.addColorStop(0, "#FBF9F5");
      bgGrad.addColorStop(0.55, "#FAF8F4");
      bgGrad.addColorStop(1, "#F3EFE6");

      const washes = [
        { x: 420, y: 280, r: 580, c: "rgba(217, 119, 6, 0.048)" },
        { x: 1520, y: 360, r: 620, c: "rgba(22, 163, 74, 0.042)" },
        { x: 2560, y: 680, r: 640, c: "rgba(37, 99, 235, 0.036)" },
      ].map(function (w) {
        return Object.assign({}, w, {
          sprite: bakeRadialSprite(Math.round(w.r * 0.45), [[0, w.c], [1, "rgba(250, 248, 244, 0)"]]),
        });
      });

      const moteSprites = {
        amber: bakeRadialSprite(24, [[0, "rgba(180, 83, 9, 1)"], [1, "rgba(180, 83, 9, 0)"]]),
        sage: bakeRadialSprite(24, [[0, "rgba(22, 101, 52, 1)"], [1, "rgba(22, 101, 52, 0)"]]),
        ink: bakeRadialSprite(24, [[0, "rgba(39, 39, 42, 1)"], [1, "rgba(39, 39, 42, 0)"]]),
      };

      const accents = Array.from({ length: 34 }, () => {
        const pick = rng();
        return {
          x: rng() * 3800 - 600,
          y: rng() * 2400 - 400,
          size: 7 + rng() * 16,
          kind: pick < 0.36 ? "ring" : pick < 0.72 ? "cross" : "diamond",
          color: rng() < 0.38 ? "rgba(217, 119, 6, 0.14)" : rng() < 0.72 ? "rgba(22, 163, 74, 0.13)" : "rgba(24, 24, 27, 0.085)",
          phase: rng() * Math.PI * 2,
          speed: 0.35 + rng() * 0.55,
        };
      });
      const motes = Array.from({ length: 34 }, () => ({
        x: rng() * 4800 - 800,
        y: rng() * 2800 - 500,
        r: 1.8 + rng() * 3.0,
        alpha: 0.06 + rng() * 0.08,
        key: rng() < 0.45 ? "amber" : rng() < 0.8 ? "sage" : "ink",
        drift: rng() * Math.PI * 2,
      }));

      return function drawPaper(t, alphaMul) {
        const a0 = alphaMul === undefined ? 1 : alphaMul;
        ctx.save();
        ctx.globalAlpha = a0;
        ctx.fillStyle = bgGrad;
        ctx.fillRect(0, 0, W, H);

        for (let i = 0; i < washes.length; i++) {
          const w = washes[i];
          if (!w.sprite) continue;
          const wx = wrapCoord(w.x - viewPose.x * 0.14, 2800, 460);
          const wy = wrapCoord(w.y - viewPose.y * 0.14, 1800, 360);
          ctx.drawImage(w.sprite, wx - w.r, wy - w.r, w.r * 2, w.r * 2);
        }

        const major = 240;
        const minor = 80;
        const ox = ((-viewPose.x * 0.22) % major + major) % major;
        const oy = ((-viewPose.y * 0.22) % major + major) % major;
        ctx.strokeStyle = "rgba(24, 24, 27, 0.048)";
        ctx.lineWidth = 1;
        ctx.beginPath();
        for (let x = ox - major; x <= W + major; x += major) {
          ctx.moveTo(Math.round(x) + 0.5, 0);
          ctx.lineTo(Math.round(x) + 0.5, H);
        }
        for (let y = oy - major; y <= H + major; y += major) {
          ctx.moveTo(0, Math.round(y) + 0.5);
          ctx.lineTo(W, Math.round(y) + 0.5);
        }
        ctx.stroke();

        const dx = ((-viewPose.x * 0.22) % minor + minor) % minor;
        const dy = ((-viewPose.y * 0.22) % minor + minor) % minor;
        ctx.fillStyle = "rgba(24, 24, 27, 0.085)";
        for (let x = dx - minor; x <= W + minor; x += minor) {
          for (let y = dy - minor; y <= H + minor; y += minor) {
            ctx.fillRect(x - 1, y - 1, 2, 2);
          }
        }

        ctx.lineWidth = 1.5;
        for (let i = 0; i < accents.length; i++) {
          const a = accents[i];
          const ax = wrapCoord(a.x - viewPose.x * 0.45, W + 360, 180);
          const ay = wrapCoord(a.y - viewPose.y * 0.45 + Math.sin(t * a.speed + a.phase) * 10, H + 360, 180);
          ctx.strokeStyle = a.color;
          if (a.kind === "ring") {
            ctx.beginPath();
            ctx.arc(ax, ay, a.size, 0, Math.PI * 2);
            ctx.stroke();
          } else if (a.kind === "cross") {
            const s = a.size * 0.65;
            ctx.beginPath();
            ctx.moveTo(ax - s, ay);
            ctx.lineTo(ax + s, ay);
            ctx.moveTo(ax, ay - s);
            ctx.lineTo(ax, ay + s);
            ctx.stroke();
          } else {
            const s = a.size * 0.72;
            ctx.save();
            ctx.translate(ax, ay);
            ctx.rotate(t * 0.2 + a.phase);
            ctx.strokeRect(-s * 0.5, -s * 0.5, s, s);
            ctx.restore();
          }
        }

        if (cfg && cfg.onDraw) cfg.onDraw(ctx, t, camPose);

        for (let i = 0; i < motes.length; i++) {
          const m = motes[i];
          const sp = moteSprites[m.key];
          if (!sp) continue;
          const mx = wrapCoord(m.x - viewPose.x * 1.25 + Math.sin(t * 0.45 + m.drift) * 14, W + 440, 220);
          const my = wrapCoord(m.y - viewPose.y * 1.25 + Math.cos(t * 0.35 + m.drift) * 11, H + 440, 220);
          const rad = m.r * 2.8;
          ctx.globalAlpha = a0 * m.alpha;
          ctx.drawImage(sp, mx - rad, my - rad, rad * 2, rad * 2);
        }
        ctx.restore();
      };
    }

    function _buildBlueprintRenderer(ctx, rng, cfg) {
      const bgGrad = ctx.createLinearGradient(0, 0, 0, H);
      bgGrad.addColorStop(0, "#08101E");
      bgGrad.addColorStop(0.55, "#0A1322");
      bgGrad.addColorStop(1, "#070E1A");

      const pools = [
        { x: 460, y: 300, r: 600, c: "rgba(56, 189, 248, 0.085)" },
        { x: 1580, y: 420, r: 640, c: "rgba(99, 102, 241, 0.06)" },
        { x: 2680, y: 660, r: 620, c: "rgba(52, 211, 153, 0.05)" },
      ].map(function (p) {
        return Object.assign({}, p, {
          sprite: bakeRadialSprite(Math.round(p.r * 0.45), [[0, p.c], [1, "rgba(10, 19, 34, 0)"]]),
        });
      });

      const dustSprites = {
        cyan: bakeRadialSprite(24, [[0, "rgba(56, 189, 248, 1)"], [1, "rgba(56, 189, 248, 0)"]]),
        emerald: bakeRadialSprite(24, [[0, "rgba(52, 211, 153, 1)"], [1, "rgba(52, 211, 153, 0)"]]),
      };

      const nodes = Array.from({ length: 40 }, () => ({
        x: Math.round((rng() * 4000 - 600) / 120) * 120,
        y: Math.round((rng() * 2400 - 400) / 120) * 120,
        arm: 8 + Math.floor(rng() * 3) * 4,
        traceX: (rng() < 0.5 ? 1 : -1) * (60 + Math.floor(rng() * 3) * 60),
        traceY: (rng() < 0.5 ? 1 : -1) * 60,
        hasTrace: rng() > 0.42,
        emerald: rng() > 0.74,
        phase: rng() * Math.PI * 2,
        speed: 0.9 + rng() * 1.3,
      }));
      const dust = Array.from({ length: 38 }, () => ({
        x: rng() * 5200 - 800,
        y: rng() * 3000 - 600,
        r: 1.8 + rng() * 3.4,
        alpha: 0.08 + rng() * 0.14,
        key: rng() < 0.7 ? "cyan" : "emerald",
        drift: rng() * Math.PI * 2,
      }));

      return function drawBlueprint(t, alphaMul) {
        const a0 = alphaMul === undefined ? 1 : alphaMul;
        ctx.save();
        ctx.globalAlpha = a0;
        ctx.fillStyle = bgGrad;
        ctx.fillRect(0, 0, W, H);

        for (let i = 0; i < pools.length; i++) {
          const p = pools[i];
          if (!p.sprite) continue;
          const px = wrapCoord(p.x - viewPose.x * 0.15, 2900, 480);
          const py = wrapCoord(p.y - viewPose.y * 0.15, 1800, 360);
          ctx.drawImage(p.sprite, px - p.r, py - p.r, p.r * 2, p.r * 2);
        }

        const minor = 60;
        const major = 240;
        const mx0 = ((-viewPose.x * 0.24) % minor + minor) % minor;
        const my0 = ((-viewPose.y * 0.24) % minor + minor) % minor;
        ctx.strokeStyle = "rgba(56, 189, 248, 0.045)";
        ctx.lineWidth = 1;
        ctx.beginPath();
        for (let x = mx0 - minor; x <= W + minor; x += minor) {
          ctx.moveTo(Math.round(x) + 0.5, 0);
          ctx.lineTo(Math.round(x) + 0.5, H);
        }
        for (let y = my0 - minor; y <= H + minor; y += minor) {
          ctx.moveTo(0, Math.round(y) + 0.5);
          ctx.lineTo(W, Math.round(y) + 0.5);
        }
        ctx.stroke();

        const jx0 = ((-viewPose.x * 0.24) % major + major) % major;
        const jy0 = ((-viewPose.y * 0.24) % major + major) % major;
        ctx.strokeStyle = "rgba(56, 189, 248, 0.115)";
        ctx.beginPath();
        for (let x = jx0 - major; x <= W + major; x += major) {
          ctx.moveTo(Math.round(x) + 0.5, 0);
          ctx.lineTo(Math.round(x) + 0.5, H);
        }
        for (let y = jy0 - major; y <= H + major; y += major) {
          ctx.moveTo(0, Math.round(y) + 0.5);
          ctx.lineTo(W, Math.round(y) + 0.5);
        }
        ctx.stroke();

        ctx.lineWidth = 1.4;
        for (let i = 0; i < nodes.length; i++) {
          const n = nodes[i];
          const nx = wrapCoord(n.x - viewPose.x * 0.48, W + 400, 200);
          const ny = wrapCoord(n.y - viewPose.y * 0.48, H + 400, 200);
          const pulse = 0.45 + 0.55 * (0.5 + 0.5 * Math.sin(t * n.speed + n.phase));
          const rgb = n.emerald ? "52, 211, 153" : "56, 189, 248";

          if (n.hasTrace) {
            ctx.strokeStyle = `rgba(${rgb}, ${(0.12 + 0.12 * pulse).toFixed(3)})`;
            ctx.beginPath();
            ctx.moveTo(nx, ny);
            ctx.lineTo(nx + n.traceX, ny);
            ctx.lineTo(nx + n.traceX, ny + n.traceY);
            ctx.stroke();
          }

          ctx.strokeStyle = `rgba(${rgb}, ${(0.20 + 0.22 * pulse).toFixed(3)})`;
          ctx.beginPath();
          ctx.moveTo(nx - n.arm, ny);
          ctx.lineTo(nx + n.arm, ny);
          ctx.moveTo(nx, ny - n.arm);
          ctx.lineTo(nx, ny + n.arm);
          ctx.stroke();

          ctx.fillStyle = `rgba(${rgb}, ${(0.28 + 0.30 * pulse).toFixed(3)})`;
          ctx.beginPath();
          ctx.arc(nx, ny, 2.4, 0, Math.PI * 2);
          ctx.fill();
        }

        if (cfg && cfg.onDraw) cfg.onDraw(ctx, t, camPose);

        for (let i = 0; i < dust.length; i++) {
          const d = dust[i];
          const sp = dustSprites[d.key];
          if (!sp) continue;
          const dx = wrapCoord(d.x - viewPose.x * 1.28 + Math.sin(t * 0.55 + d.drift) * 16, W + 480, 240);
          const dy = wrapCoord(d.y - viewPose.y * 1.28 + Math.cos(t * 0.42 + d.drift) * 12, H + 480, 240);
          const rad = d.r * 3.0;
          ctx.globalAlpha = a0 * d.alpha;
          ctx.drawImage(sp, dx - rad, dy - rad, rad * 2, rad * 2);
        }
        ctx.restore();
      };
    }

    function mountBackdrop(canvasOrSel, cfg) {
      cfg = cfg || {};
      const canvas = resolveOne(canvasOrSel);
      if (!canvas) return null;
      canvas.width = W;
      canvas.height = H;
      const ctx = canvas.getContext("2d");
      const baseSeed = cfg.seed || 202611;

      const ch = data.chapter || {};
      const chPalette = String(ch.palette || "").toLowerCase();
      const chMood = String(ch.mood || "").toLowerCase();

      let preset = String(cfg.preset || "").toLowerCase();
      if (!preset && (chPalette === "paper" || chPalette === "blueprint" || chPalette === "cosmos")) {
        preset = chPalette;
      }
      if (!preset && canvas.closest) {
        const st = canvas.closest(".st-stage");
        if (st && st.classList.contains("paper")) preset = "paper";
        else if (st && st.classList.contains("blueprint")) preset = "blueprint";
      }
      if (!preset) preset = "cosmos";

      const renderers = {};
      function getRenderer(name) {
        const key = name === "paper" || name === "blueprint" ? name : "cosmos";
        if (!renderers[key]) {
          const rng = mulberry32(baseSeed + (key === "paper" ? 17 : key === "blueprint" ? 31 : 0));
          if (key === "paper") renderers[key] = _buildPaperRenderer(ctx, rng, cfg);
          else if (key === "blueprint") renderers[key] = _buildBlueprintRenderer(ctx, rng, cfg);
          else renderers[key] = _buildCosmosRenderer(ctx, rng, cfg);
        }
        return renderers[key];
      }

      // Auto ambient mood wash sprite for chapter.mood (pre-baked once, zero per-frame gradient allocation)
      let chapterWashSprite = null;
      if (chMood && MOOD_PALETTES[chMood] && preset !== "paper") {
        const acc = parseHexRgb(MOOD_PALETTES[chMood].accent);
        chapterWashSprite = bakeRadialSprite(320, [
          [0, `rgba(${acc[0]}, ${acc[1]}, ${acc[2]}, 0.13)`],
          [0.55, `rgba(${acc[0]}, ${acc[1]}, ${acc[2]}, 0.04)`],
          [1, "rgba(0,0,0,0)"],
        ]);
      }

      const moodAccentSprite = bakeRadialSprite(240, [
        [0, "rgba(255,255,255,1)"],
        [0.55, "rgba(255,255,255,0.35)"],
        [1, "rgba(255,255,255,0)"],
      ]);

      // Pre-warm primary renderer once
      getRenderer(preset);

      onTick(function drawBackdropTick(t) {
        ctx.clearRect(0, 0, W, H);
        const m = _sampleMood(t, preset);
        if (m) {
          const rA = getRenderer(m.presetA);
          if (m.presetA !== m.presetB && m.mix > 0.001) {
            rA(t, 1);
            const rB = getRenderer(m.presetB);
            rB(t, m.mix);
          } else {
            rA(t, 1);
          }
          ctx.save();
          ctx.fillStyle = lerpRgbStr(m.bgRgb, m.bgRgb, 0, m.tintAlpha);
          ctx.fillRect(0, 0, W, H);
          if (moodAccentSprite) {
            ctx.globalCompositeOperation = m.presetB === "paper" ? "multiply" : "screen";
            const peakA = m.presetB === "paper" ? 0.07 : 0.16;
            const rx = W * 0.5 + Math.sin(t * 0.25) * 180;
            const ry = H * 0.36 + Math.cos(t * 0.2) * 90;
            const grad = ctx.createRadialGradient(rx, ry, 0, rx, ry, 580);
            grad.addColorStop(0, lerpRgbStr(m.accentRgb, m.accentRgb, 0, peakA));
            grad.addColorStop(0.55, lerpRgbStr(m.accentRgb, m.accentRgb, 0, peakA * 0.35));
            grad.addColorStop(1, lerpRgbStr(m.accentRgb, m.accentRgb, 0, 0));
            ctx.fillStyle = grad;
            ctx.fillRect(0, 0, W, H);
          }
          ctx.restore();
        } else {
          getRenderer(preset)(t, 1);
          if (chapterWashSprite) {
            const wx = W * 0.5 + Math.sin(t * 0.22) * 140;
            const wy = H * 0.35 + Math.cos(t * 0.18) * 80;
            ctx.drawImage(chapterWashSprite, wx - 640, wy - 640, 1280, 1280);
          }
        }
      });

      return ctx;
    }

    function mountCosmos(canvasOrSel, cfg) {
      return mountBackdrop(canvasOrSel, Object.assign({}, cfg || {}, { preset: "cosmos" }));
    }

    // ---------- Persistent Chapter HUD ----------

    function mountChapterHUD(hopts) {
      hopts = hopts || {};
      if (typeof document === "undefined") return null;
      const chapters = Array.isArray(data.chapters) ? data.chapters : [];
      const curCh = data.chapter || (chapters.length ? chapters[0] : null);
      const shouldShow = hopts.force === true
        ? true
        : (data.chapterHud === false ? false : (data.chapterHud === true || chapters.length >= 2));
      if (!shouldShow || !curCh) return null;

      const host = resolveOne(hopts.container) || document.querySelector(".st-stage") || document.body;
      if (!host) return null;

      // Remove prior HUD inside same host if called twice
      const existing = host.querySelector('[data-st-hud="chapter"]');
      if (existing && existing.parentNode) existing.parentNode.removeChild(existing);

      const list = chapters.length ? chapters : [curCh];
      const curIdx = typeof curCh.index === "number"
        ? curCh.index
        : Math.max(0, list.findIndex(function (c) { return c.id === curCh.id; }));
      const total = Math.max(list.length, Number(curCh.count || list.length || 1));

      const hudEl = document.createElement("div");
      hudEl.className = "st-ch-hud" + (W <= 1120 ? " compact" : "");
      hudEl.setAttribute("data-st-hud", "chapter");

      const brandText = hopts.brand !== undefined ? hopts.brand : (data.title || "");
      if (brandText) {
        const brandEl = document.createElement("div");
        brandEl.className = "st-ch-brand";
        brandEl.textContent = String(brandText);
        hudEl.appendChild(brandEl);
      }

      const pillsWrap = document.createElement("div");
      pillsWrap.className = "st-ch-pills";
      let fillEl = null;
      const pills = [];
      for (let i = 0; i < total; i++) {
        const pill = document.createElement("div");
        pill.className = "st-ch-pill" + (i < curIdx ? " done" : i === curIdx ? " active" : "");
        if (i === curIdx) {
          fillEl = document.createElement("div");
          fillEl.className = "st-ch-fill";
          fillEl.style.width = "0%";
          pill.appendChild(fillEl);
        }
        pillsWrap.appendChild(pill);
        pills.push(pill);
      }
      hudEl.appendChild(pillsWrap);

      const titleEl = document.createElement("div");
      titleEl.className = "st-ch-title";
      titleEl.textContent = String(hopts.title || curCh.title || curCh.id || "");
      hudEl.appendChild(titleEl);

      const counterEl = document.createElement("div");
      counterEl.className = "st-ch-counter";
      counterEl.textContent = "CH " + pad2(curIdx + 1) + " / " + pad2(total);
      hudEl.appendChild(counterEl);

      host.appendChild(hudEl);
      const entry = { el: hudEl, fillEl: fillEl, pills: pills, duration: duration };
      hudEntries.push(entry);
      return entry;
    }

    // ---------- Comprehension & Data-Viz Primitives ----------

    function chapterCard(selOrOpts, t, dur) {
      const t0 = Number(t || 0);
      const d = Math.max(0.3, Number(dur || 1.6));
      let cardEl = null;

      if (typeof selOrOpts === "string" || (selOrOpts && selOrOpts.nodeType === 1)) {
        cardEl = resolveOne(selOrOpts);
      } else if (selOrOpts && typeof selOrOpts === "object" && typeof document !== "undefined") {
        const ch = data.chapter || {};
        const count = Number(ch.count || (data.chapters ? data.chapters.length : 1) || 1);
        const idx = typeof ch.index === "number" ? ch.index : 0;
        const numText = selOrOpts.num !== undefined
          ? String(selOrOpts.num)
          : ("CHAPTER " + pad2(idx + 1) + (count > 1 ? " / " + pad2(count) : ""));
        const titleText = String(selOrOpts.title !== undefined ? selOrOpts.title : (ch.title || ""));
        const subText = String(selOrOpts.subtitle || "");

        const host = resolveOne(selOrOpts.container) || document.querySelector(".st-stage") || document.body;
        if (host) {
          cardEl = document.createElement("div");
          cardEl.className = "st-chapter-card" + (selOrOpts.className ? " " + selOrOpts.className : "");
          if (numText) {
            const nEl = document.createElement("div");
            nEl.className = "st-chapter-num";
            nEl.textContent = numText;
            if (selOrOpts.accent) nEl.style.color = selOrOpts.accent;
            cardEl.appendChild(nEl);
          }
          const hEl = document.createElement("h2");
          hEl.className = "st-chapter-heading";
          hEl.textContent = titleText;
          cardEl.appendChild(hEl);

          const ruleEl = document.createElement("div");
          ruleEl.className = "st-chapter-rule";
          if (selOrOpts.accent) ruleEl.style.background = selOrOpts.accent;
          cardEl.appendChild(ruleEl);

          if (subText) {
            const sEl = document.createElement("p");
            sEl.className = "st-chapter-sub";
            sEl.textContent = subText;
            cardEl.appendChild(sEl);
          }
          host.appendChild(cardEl);
        }
      }

      if (!cardEl) return stage;
      const ruleEl = cardEl.querySelector ? cardEl.querySelector(".st-chapter-rule") : null;
      cardEl.style.display = "none";
      cardEl.style.opacity = "0";

      onTick(function (curT) {
        const p = (curT - t0) / d;
        if (p < 0 || p > 1) {
          if (cardEl.style.display !== "none") {
            cardEl.style.display = "none";
            cardEl.style.opacity = "0";
          }
          return;
        }
        const enter = smooth(p / 0.24);
        const exit = 1 - smooth((p - 0.78) / 0.22);
        const alpha = enter * exit;
        const yOff = (1 - enter) * 26 - (1 - exit) * 22;
        const sc = 0.96 + 0.04 * enter;
        cardEl.style.display = "flex";
        cardEl.style.opacity = alpha.toFixed(4);
        cardEl.style.transform = `translate(-50%, calc(-50% + ${yOff.toFixed(2)}px)) scale(${sc.toFixed(4)})`;
        if (ruleEl) {
          const rp = smooth((p - 0.08) / 0.36);
          ruleEl.style.transform = `scaleX(${rp.toFixed(4)})`;
        }
      });
      return stage;
    }

    function animateFlow(pathSel, t, dur, fopts) {
      fopts = fopts || {};
      const pathEl = resolveOne(pathSel);
      if (!pathEl || typeof document === "undefined") return stage;
      const svg = pathEl.ownerSVGElement || (pathEl.closest && pathEl.closest("svg"));
      if (!svg) return stage;

      const t0 = Number(t || 0);
      const repeat = fopts.repeat !== false;
      const spanDur = Number(dur || (duration - t0));
      const t1 = fopts.endTime !== undefined ? Number(fopts.endTime) : (t0 + Math.max(0.05, spanDur));
      const count = Math.max(1, Math.floor(Number(fopts.count || 4)));
      const radius = Math.max(2, Number(fopts.radius || 7));
      const color = String(fopts.color || "#38bdf8");
      const glow = fopts.glow !== false;
      const speed = Number(fopts.speed || 1);
      const reverse = Boolean(fopts.reverse);
      const fadeIn = fopts.fadeIn !== undefined ? Number(fopts.fadeIn) : 0.22;
      const fadeOut = fopts.fadeOut !== undefined ? Number(fopts.fadeOut) : 0.22;
      const cycleDur = Number(fopts.cycleDur || (repeat ? 1.8 : Math.max(0.2, spanDur)));

      const group = document.createElementNS(SVG_NS, "g");
      group.setAttribute("class", "st-flow-packets");
      group.setAttribute("pointer-events", "none");

      const packetNodes = [];
      for (let i = 0; i < count; i++) {
        const pg = document.createElementNS(SVG_NS, "g");
        if (glow) {
          const halo = document.createElementNS(SVG_NS, "circle");
          halo.setAttribute("r", String((radius * 2.3).toFixed(1)));
          halo.setAttribute("fill", color);
          halo.setAttribute("opacity", "0.26");
          pg.appendChild(halo);
        }
        const core = document.createElementNS(SVG_NS, "circle");
        core.setAttribute("r", String(radius.toFixed(1)));
        core.setAttribute("fill", color);
        pg.appendChild(core);

        const hot = document.createElementNS(SVG_NS, "circle");
        hot.setAttribute("r", String((radius * 0.48).toFixed(1)));
        hot.setAttribute("fill", "#ffffff");
        hot.setAttribute("opacity", "0.82");
        pg.appendChild(hot);

        pg.setAttribute("opacity", "0");
        group.appendChild(pg);
        packetNodes.push(pg);
      }
      if (pathEl.parentNode) pathEl.parentNode.appendChild(group);
      else svg.appendChild(group);

      let cachedLen = 0;
      function getLen() {
        if (cachedLen > 0) return cachedLen;
        cachedLen = measureSvgLength(pathEl);
        return cachedLen;
      }

      onTick(function (curT) {
        if (curT < t0 || curT > t1) {
          if (group.style.display !== "none") group.style.display = "none";
          return;
        }
        if (group.style.display === "none") group.style.display = "";
        const masterAlpha = env(curT, t0, t1, fadeIn, fadeOut);
        const totalLen = getLen();
        const hasPointFn = typeof pathEl.getPointAtLength === "function";

        for (let i = 0; i < count; i++) {
          const pg = packetNodes[i];
          let u;
          let localAlpha = masterAlpha;
          if (repeat) {
            const raw = ((curT - t0) * speed) / Math.max(0.1, cycleDur) + i / count;
            u = ((raw % 1) + 1) % 1;
            const edgeFade = smooth(u / 0.09) * smooth((1 - u) / 0.09);
            localAlpha *= edgeFade;
          } else {
            const staggerSpan = Math.min(0.45, (count - 1) * 0.12);
            const startFrac = count > 1 ? (i / (count - 1)) * staggerSpan : 0;
            const segFrac = Math.max(0.25, 1 - staggerSpan);
            const raw = ((curT - t0) / Math.max(0.05, t1 - t0) - startFrac) / segFrac;
            if (raw < 0 || raw > 1) {
              pg.setAttribute("opacity", "0");
              continue;
            }
            u = smooth(raw);
            localAlpha *= smooth(raw / 0.12) * smooth((1 - raw) / 0.12);
          }
          const posU = reverse ? (1 - u) : u;
          let px = 0, py = 0;
          if (hasPointFn) {
            try {
              const pt = pathEl.getPointAtLength(clamp(posU, 0, 1) * totalLen);
              px = pt.x;
              py = pt.y;
            } catch (_) {
              // Detached SVG node fallback
            }
          }
          pg.setAttribute("transform", `translate(${px.toFixed(2)}, ${py.toFixed(2)})`);
          pg.setAttribute("opacity", clamp(localAlpha, 0, 1).toFixed(3));
        }
      });
      return stage;
    }

    function calloutPin(popts, t, dur) {
      popts = popts || {};
      if (typeof document === "undefined") return stage;
      const host = resolveOne(popts.container) || document.querySelector(".st-stage") || document.body;
      if (!host) return stage;

      const ax = Number(popts.ax || 0);
      const ay = Number(popts.ay || 0);
      const lx = Number(popts.lx !== undefined ? popts.lx : ax + 140);
      const ly = Number(popts.ly !== undefined ? popts.ly : ay - 90);
      const label = String(popts.label || "");
      const color = String(popts.color || "#38bdf8");
      const dotR = Number(popts.dotRadius || 7);
      const t0 = Number(t || 0);
      const d = Math.max(0.18, Number(dur || 0.55));
      const tEnd = popts.end !== undefined
        ? Number(popts.end)
        : (popts.hold !== undefined ? t0 + d + Number(popts.hold) : duration + 1);

      const svg = document.createElementNS(SVG_NS, "svg");
      svg.setAttribute("class", "st-callout-pin-layer");
      svg.setAttribute("viewBox", `0 0 ${W} ${H}`);

      const elbowX = popts.straight ? ax : lerp(ax, lx, 0.55);
      const pathD = popts.straight
        ? `M${ax.toFixed(1)},${ay.toFixed(1)} L${lx.toFixed(1)},${ly.toFixed(1)}`
        : `M${ax.toFixed(1)},${ay.toFixed(1)} L${elbowX.toFixed(1)},${ly.toFixed(1)} L${lx.toFixed(1)},${ly.toFixed(1)}`;
      const lineLen = popts.straight
        ? Math.hypot(lx - ax, ly - ay)
        : Math.hypot(elbowX - ax, ly - ay) + Math.abs(lx - elbowX);

      const line = document.createElementNS(SVG_NS, "path");
      line.setAttribute("d", pathD);
      line.setAttribute("fill", "none");
      line.setAttribute("stroke", color);
      line.setAttribute("stroke-width", String(popts.strokeWidth || 3));
      line.setAttribute("stroke-linecap", "round");
      line.setAttribute("stroke-linejoin", "round");
      line.setAttribute("stroke-dasharray", String(Math.ceil(lineLen + 2)));
      line.setAttribute("stroke-dashoffset", String(Math.ceil(lineLen + 2)));
      svg.appendChild(line);

      const pulseRing = document.createElementNS(SVG_NS, "circle");
      pulseRing.setAttribute("cx", String(ax));
      pulseRing.setAttribute("cy", String(ay));
      pulseRing.setAttribute("r", String(dotR * 1.6));
      pulseRing.setAttribute("fill", "none");
      pulseRing.setAttribute("stroke", color);
      pulseRing.setAttribute("stroke-width", "2.5");
      svg.appendChild(pulseRing);

      const dot = document.createElementNS(SVG_NS, "circle");
      dot.setAttribute("cx", String(ax));
      dot.setAttribute("cy", String(ay));
      dot.setAttribute("r", String(dotR));
      dot.setAttribute("fill", color);
      svg.appendChild(dot);

      host.appendChild(svg);

      const labelEl = document.createElement("div");
      labelEl.className = "st-callout-pin-label";
      labelEl.textContent = label;
      labelEl.style.left = lx + "px";
      labelEl.style.top = ly + "px";
      labelEl.style.borderColor = color;
      if (popts.align === "left") labelEl.style.transform = "translate(0%, -50%)";
      else if (popts.align === "right") labelEl.style.transform = "translate(-100%, -50%)";
      labelEl.style.opacity = "0";
      host.appendChild(labelEl);

      onTick(function (curT) {
        if (curT < t0 || curT > tEnd) {
          svg.style.display = "none";
          labelEl.style.display = "none";
          return;
        }
        const fadeOutMul = tEnd <= duration ? smooth((tEnd - curT) / 0.25) : 1;
        const p = clamp((curT - t0) / d, 0, 1);
        const dotP = smooth(p / 0.35);
        const lineP = smooth((p - 0.14) / 0.64);
        const lblP = smooth((p - 0.52) / 0.48);

        svg.style.display = "";
        svg.style.opacity = fadeOutMul.toFixed(3);
        dot.setAttribute("r", (dotR * dotP).toFixed(2));
        const pulseWave = 0.5 + 0.5 * Math.sin((curT - t0) * 4.4);
        pulseRing.setAttribute("r", (dotR * (1.45 + 0.95 * pulseWave) * dotP).toFixed(2));
        pulseRing.setAttribute("opacity", ((0.65 - 0.45 * pulseWave) * dotP).toFixed(3));
        line.setAttribute("stroke-dashoffset", ((1 - lineP) * (lineLen + 2)).toFixed(2));

        labelEl.style.display = lblP > 0.01 ? "" : "none";
        labelEl.style.opacity = (lblP * fadeOutMul).toFixed(3);
      });
      return stage;
    }

    function drawChart(canvasOrSel, spec, t, dur) {
      spec = spec || {};
      const canvas = resolveOne(canvasOrSel);
      if (!canvas) return stage;
      const cw = Number(spec.width || canvas.width || 860);
      const ch = Number(spec.height || canvas.height || 440);
      canvas.width = cw;
      canvas.height = ch;
      const ctx = canvas.getContext("2d");
      if (!ctx) return stage;

      const t0 = Number(t || 0);
      const d = Math.max(0.08, Number(dur || 1.2));
      const chartType = String(spec.type || "line").toLowerCase();
      const labels = Array.isArray(spec.labels) ? spec.labels : [];
      const defaultPalette = ["#38bdf8", "#fbbf24", "#34d399", "#fb7185", "#a78bfa"];
      const series = Array.isArray(spec.series) && spec.series.length
        ? spec.series.map(function (s, idx) {
            return {
              name: s.name || ("S" + (idx + 1)),
              values: Array.isArray(s.values) ? s.values.map(Number) : [],
              color: s.color || defaultPalette[idx % defaultPalette.length],
              highlightIndex: s.highlightIndex,
            };
          })
        : [{
            name: spec.name || "Value",
            values: Array.isArray(spec.values) ? spec.values.map(Number) : [],
            color: spec.color || defaultPalette[0],
            highlightIndex: spec.highlightIndex,
          }];

      let minVal = spec.yMin !== undefined ? Number(spec.yMin) : Infinity;
      let maxVal = spec.yMax !== undefined ? Number(spec.yMax) : -Infinity;
      let maxN = labels.length;
      for (let s = 0; s < series.length; s++) {
        const vals = series[s].values;
        if (vals.length > maxN) maxN = vals.length;
        for (let i = 0; i < vals.length; i++) {
          if (spec.yMin === undefined && vals[i] < minVal) minVal = vals[i];
          if (spec.yMax === undefined && vals[i] > maxVal) maxVal = vals[i];
        }
      }
      if (!isFinite(minVal)) minVal = 0;
      if (!isFinite(maxVal)) maxVal = 100;
      if (chartType === "bar" && spec.yMin === undefined && minVal > 0) minVal = 0;
      if (Math.abs(maxVal - minVal) < 1e-6) {
        maxVal = minVal + 1;
      } else if (spec.yMax === undefined) {
        maxVal = maxVal + (maxVal - minVal) * 0.12;
      }

      const fmtVal = typeof spec.yFormat === "function"
        ? spec.yFormat
        : function (v) {
            const pfx = spec.prefix || "";
            const sfx = spec.suffix || (spec.unit ? " " + spec.unit : "");
            const num = Math.abs(v) >= 100 ? Math.round(v).toLocaleString("en-US") : (Number.isInteger(v) ? String(v) : v.toFixed(1));
            return pfx + num + sfx;
          };

      const theme = spec.theme || detectStageTheme(canvas);
      const isPaper = theme === "paper";
      const fgColor = isPaper ? "#18181b" : "#f8fafc";
      const mutedColor = isPaper ? "#52525b" : "#94a3b8";
      const gridColor = isPaper ? "rgba(24, 24, 27, 0.10)" : "rgba(148, 163, 184, 0.16)";
      const axisColor = isPaper ? "rgba(24, 24, 27, 0.28)" : "rgba(148, 163, 184, 0.34)";

      const pad = Object.assign({ top: spec.title ? 66 : 30, right: 44, bottom: 52, left: 72 }, spec.padding || {});
      const plotX = pad.left;
      const plotY = pad.top;
      const plotW = Math.max(40, cw - pad.left - pad.right);
      const plotH = Math.max(40, ch - pad.top - pad.bottom);

      function mapY(v) {
        const u = (v - minVal) / (maxVal - minVal);
        return plotY + plotH - clamp(u, 0, 1.15) * plotH;
      }

      function mapX(idx, n) {
        if (n <= 1) return plotX + plotW * 0.5;
        return plotX + (idx / (n - 1)) * plotW;
      }

      onTick(function (curT) {
        ctx.clearRect(0, 0, cw, ch);
        const rawP = clamp((curT - t0) / d, 0, 1);
        const p = smooth(rawP);
        if (spec.hideBefore && curT < t0) return;

        ctx.save();
        if (spec.title) {
          ctx.fillStyle = fgColor;
          ctx.font = '800 24px "Ftitle", -apple-system, sans-serif';
          ctx.textAlign = "left";
          ctx.textBaseline = "top";
          ctx.fillText(String(spec.title), plotX, 8);
        }

        // Optional highlight band
        if (spec.highlightBand && maxN > 1) {
          const hb = spec.highlightBand;
          const bx0 = chartType === "bar"
            ? plotX + (Number(hb.fromIdx || 0) / maxN) * plotW
            : mapX(Number(hb.fromIdx || 0), maxN);
          const bx1 = chartType === "bar"
            ? plotX + ((Number(hb.toIdx || 0) + 1) / maxN) * plotW
            : mapX(Number(hb.toIdx || 0), maxN);
          ctx.fillStyle = hb.color || (isPaper ? "rgba(37, 99, 235, 0.09)" : "rgba(56, 189, 248, 0.12)");
          ctx.fillRect(Math.min(bx0, bx1), plotY, Math.abs(bx1 - bx0), plotH);
          if (hb.label) {
            ctx.fillStyle = mutedColor;
            ctx.font = '700 14px "Ftitle", sans-serif';
            ctx.textAlign = "center";
            ctx.textBaseline = "top";
            ctx.fillText(String(hb.label), (bx0 + bx1) * 0.5, plotY + 8);
          }
        }

        // Subtle horizontal ticks & baseline
        const tickCount = Math.max(2, Number(spec.yTicks || 4));
        ctx.font = '600 15px "Fnum", "Fbody", monospace';
        ctx.textAlign = "right";
        ctx.textBaseline = "middle";
        for (let i = 0; i <= tickCount; i++) {
          const frac = i / tickCount;
          const val = lerp(minVal, maxVal, frac);
          const y = Math.round(mapY(val)) + 0.5;
          ctx.strokeStyle = i === 0 ? axisColor : gridColor;
          ctx.lineWidth = i === 0 ? 1.5 : 1;
          ctx.setLineDash(i === 0 ? [] : [4, 6]);
          ctx.beginPath();
          ctx.moveTo(plotX, y);
          ctx.lineTo(plotX + plotW, y);
          ctx.stroke();
          ctx.setLineDash([]);
          ctx.fillStyle = mutedColor;
          ctx.fillText(fmtVal(val), plotX - 12, y);
        }

        if (chartType === "bar") {
          const vals = series[0].values;
          const n = vals.length;
          if (n > 0) {
            const slotW = plotW / n;
            const barW = Math.min(78, slotW * 0.62);
            for (let i = 0; i < n; i++) {
              const stagger = n > 1 ? (i / (n - 1)) * 0.35 : 0;
              const bp = smooth(clamp((rawP - stagger) / Math.max(0.25, 1 - stagger), 0, 1));
              const curVal = lerp(minVal, vals[i], bp);
              const topY = mapY(curVal);
              const baseY = mapY(minVal);
              const bh = Math.max(0, baseY - topY);
              const bx = plotX + slotW * i + (slotW - barW) * 0.5;
              const isHi = series[0].highlightIndex === i;
              const col = (Array.isArray(spec.colors) && spec.colors[i]) || (isHi ? "#fbbf24" : series[0].color);
              ctx.fillStyle = col;
              ctx.globalAlpha = isHi || series[0].highlightIndex === undefined ? 0.94 : 0.62;
              ctx.beginPath();
              if (ctx.roundRect) ctx.roundRect(bx, topY, barW, bh, [8, 8, 2, 2]);
              else ctx.rect(bx, topY, barW, bh);
              ctx.fill();
              ctx.globalAlpha = 1;

              if (spec.showValues !== false && bp > 0.04) {
                ctx.fillStyle = fgColor;
                ctx.font = '800 17px "Fnum", "Ftitle", sans-serif';
                ctx.textAlign = "center";
                ctx.textBaseline = "bottom";
                ctx.fillText(fmtVal(curVal), bx + barW * 0.5, topY - 8);
              }
              if (labels[i] !== undefined) {
                ctx.fillStyle = mutedColor;
                ctx.font = '700 16px "Fbody", sans-serif';
                ctx.textAlign = "center";
                ctx.textBaseline = "top";
                ctx.fillText(String(labels[i]), bx + barW * 0.5, plotY + plotH + 12);
              }
            }
          }
        } else if (chartType === "slope") {
          const xL = plotX + plotW * 0.16;
          const xR = plotX + plotW * 0.84;
          ctx.strokeStyle = axisColor;
          ctx.lineWidth = 1.5;
          ctx.beginPath();
          ctx.moveTo(xL, plotY); ctx.lineTo(xL, plotY + plotH);
          ctx.moveTo(xR, plotY); ctx.lineTo(xR, plotY + plotH);
          ctx.stroke();

          if (labels[0]) {
            ctx.fillStyle = mutedColor;
            ctx.font = '700 17px "Ftitle", sans-serif';
            ctx.textAlign = "center";
            ctx.textBaseline = "top";
            ctx.fillText(String(labels[0]), xL, plotY + plotH + 12);
          }
          if (labels[1]) {
            ctx.fillStyle = mutedColor;
            ctx.font = '700 17px "Ftitle", sans-serif';
            ctx.textAlign = "center";
            ctx.textBaseline = "top";
            ctx.fillText(String(labels[1]), xR, plotY + plotH + 12);
          }

          for (let s = 0; s < series.length; s++) {
            const sr = series[s];
            if (sr.values.length < 2) continue;
            const y0 = mapY(sr.values[0]);
            const y1 = mapY(sr.values[1]);
            const curX = lerp(xL, xR, p);
            const curY = lerp(y0, y1, p);
            ctx.strokeStyle = sr.color;
            ctx.lineWidth = 4;
            ctx.lineCap = "round";
            ctx.beginPath();
            ctx.moveTo(xL, y0);
            ctx.lineTo(curX, curY);
            ctx.stroke();

            ctx.fillStyle = sr.color;
            ctx.beginPath();
            ctx.arc(xL, y0, 6.5, 0, Math.PI * 2);
            ctx.fill();
            if (p > 0.02) {
              ctx.beginPath();
              ctx.arc(curX, curY, 7.5, 0, Math.PI * 2);
              ctx.fill();
            }

            ctx.font = '800 17px "Fnum", "Ftitle", sans-serif';
            ctx.fillStyle = fgColor;
            ctx.textBaseline = "middle";
            ctx.textAlign = "right";
            ctx.fillText(fmtVal(sr.values[0]), xL - 14, y0);
            if (p > 0.15) {
              const liveV = lerp(sr.values[0], sr.values[1], p);
              ctx.textAlign = "left";
              ctx.fillText(fmtVal(liveV) + (sr.name ? "  " + sr.name : ""), curX + 14, curY);
            }
          }
        } else {
          // "line" or "area"
          for (let s = 0; s < series.length; s++) {
            const sr = series[s];
            const vals = sr.values;
            const n = vals.length;
            if (n < 2) continue;
            const pts = [];
            for (let i = 0; i < n; i++) pts.push({ x: mapX(i, n), y: mapY(vals[i]), v: vals[i] });

            const clipX = plotX + plotW * p;
            ctx.save();
            ctx.beginPath();
            ctx.rect(plotX - 8, plotY - 20, Math.max(0, clipX - plotX + 12), plotH + 40);
            ctx.clip();

            // Smooth Catmull-Rom-style quadratic curve trace
            ctx.beginPath();
            ctx.moveTo(pts[0].x, pts[0].y);
            for (let i = 0; i < n - 1; i++) {
              const p0 = pts[Math.max(0, i - 1)];
              const p1 = pts[i];
              const p2 = pts[i + 1];
              const p3 = pts[Math.min(n - 1, i + 2)];
              const cp1x = p1.x + (p2.x - p0.x) / 6;
              const cp1y = p1.y + (p2.y - p0.y) / 6;
              const cp2x = p2.x - (p3.x - p1.x) / 6;
              const cp2y = p2.y - (p3.y - p1.y) / 6;
              ctx.bezierCurveTo(cp1x, cp1y, cp2x, cp2y, p2.x, p2.y);
            }
            ctx.strokeStyle = sr.color;
            ctx.lineWidth = Number(spec.lineWidth || 4);
            ctx.lineCap = "round";
            ctx.lineJoin = "round";
            ctx.stroke();

            if (chartType === "area") {
              const rgb = parseHexRgb(sr.color);
              const ag = ctx.createLinearGradient(0, plotY, 0, plotY + plotH);
              ag.addColorStop(0, `rgba(${rgb[0]}, ${rgb[1]}, ${rgb[2]}, 0.32)`);
              ag.addColorStop(1, `rgba(${rgb[0]}, ${rgb[1]}, ${rgb[2]}, 0.01)`);
              ctx.lineTo(pts[n - 1].x, plotY + plotH);
              ctx.lineTo(pts[0].x, plotY + plotH);
              ctx.closePath();
              ctx.fillStyle = ag;
              ctx.fill();
            }

            // Data markers along revealed range
            for (let i = 0; i < n; i++) {
              if (pts[i].x <= clipX + 1) {
                ctx.fillStyle = isPaper ? "#ffffff" : "#0b1124";
                ctx.strokeStyle = sr.color;
                ctx.lineWidth = 3;
                ctx.beginPath();
                ctx.arc(pts[i].x, pts[i].y, 5.5, 0, Math.PI * 2);
                ctx.fill();
                ctx.stroke();
              }
            }
            ctx.restore();

            // Live animated head dot & readout
            if (p > 0.01) {
              const fIdx = p * (n - 1);
              const lo = Math.min(n - 2, Math.floor(fIdx));
              const frac = fIdx - lo;
              const headX = lerp(pts[lo].x, pts[lo + 1].x, frac);
              const headY = lerp(pts[lo].y, pts[lo + 1].y, frac);
              const headV = lerp(pts[lo].v, pts[lo + 1].v, frac);

              ctx.fillStyle = sr.color;
              ctx.globalAlpha = 0.25;
              ctx.beginPath();
              ctx.arc(headX, headY, 14, 0, Math.PI * 2);
              ctx.fill();
              ctx.globalAlpha = 1;
              ctx.beginPath();
              ctx.arc(headX, headY, 6.5, 0, Math.PI * 2);
              ctx.fill();

              if (spec.showValues !== false) {
                ctx.fillStyle = fgColor;
                ctx.font = '800 18px "Fnum", "Ftitle", sans-serif';
                ctx.textAlign = headX > plotX + plotW * 0.78 ? "right" : "left";
                ctx.textBaseline = "bottom";
                ctx.fillText(fmtVal(headV), headX + (headX > plotX + plotW * 0.78 ? -12 : 12), headY - 10);
              }
            }
          }

          // X-axis labels
          if (labels.length) {
            ctx.fillStyle = mutedColor;
            ctx.font = '700 16px "Fbody", sans-serif';
            ctx.textAlign = "center";
            ctx.textBaseline = "top";
            for (let i = 0; i < labels.length; i++) {
              ctx.fillText(String(labels[i]), mapX(i, labels.length), plotY + plotH + 12);
            }
          }
        }

        ctx.restore();
      });
      return stage;
    }

    function splitReveal(leftSel, rightSel, dividerSel, t, dur, sopts) {
      sopts = sopts || {};
      const key = String(leftSel || "") + "|" + String(rightSel || "") + "|" + String(dividerSel || "");
      const t0 = Number(t || 0);
      const d = Math.max(0.01, Number(dur || 0.8));
      const fromPct = sopts.fromPct !== undefined ? Number(sopts.fromPct) : 0;
      const toPct = sopts.toPct !== undefined ? Number(sopts.toPct) : 50;
      const easeKind = sopts.ease || "smooth";

      let track = splitTracks.get(key);
      if (!track) {
        track = {
          leftEl: resolveOne(leftSel),
          rightEl: resolveOne(rightSel),
          divEl: resolveOne(dividerSel),
          segments: [],
        };
        splitTracks.set(key, track);
        onTick(function (curT) {
          const segs = track.segments;
          if (!segs.length) return;
          let pct = segs[0].fromPct;
          for (let i = 0; i < segs.length; i++) {
            const sg = segs[i];
            if (curT < sg.t0) break;
            if (curT >= sg.t1) {
              pct = sg.toPct;
            } else {
              const raw = (curT - sg.t0) / Math.max(0.001, sg.t1 - sg.t0);
              const u = sg.ease === "none" ? clamp(raw, 0, 1) : smooth(raw);
              pct = lerp(sg.fromPct, sg.toPct, u);
              break;
            }
          }
          pct = clamp(pct, 0, 100);
          if (track.leftEl) track.leftEl.style.clipPath = `inset(0 ${(100 - pct).toFixed(3)}% 0 0)`;
          if (track.rightEl) track.rightEl.style.clipPath = `inset(0 0 0 ${pct.toFixed(3)}%)`;
          if (track.divEl) track.divEl.style.left = pct.toFixed(3) + "%";
        });
      }
      track.segments.push({ t0: t0, t1: t0 + d, fromPct: fromPct, toPct: toPct, ease: easeKind });
      track.segments.sort(function (a, b) { return a.t0 - b.t0; });
      return stage;
    }

    function morphPath(pathSel, dFrom, dTo, t, dur) {
      const pathEl = resolveOne(pathSel);
      if (!pathEl) return stage;
      const t0 = Number(t || 0);
      const d = Math.max(0.05, Number(dur || 0.7));
      const strA = String(dFrom || pathEl.getAttribute("d") || "");
      const strB = String(dTo || strA);

      const numRe = /-?\d*\.?\d+(?:e[-+]?\d+)?/gi;
      const numsA = (strA.match(numRe) || []).map(Number);
      const numsB = (strB.match(numRe) || []).map(Number);
      const tmplA = strA.replace(numRe, "#");
      const tmplB = strB.replace(numRe, "#");
      const sameStructure = tmplA === tmplB && numsA.length === numsB.length && numsA.length > 0;
      const parts = sameStructure ? tmplA.split("#") : null;

      let sampledA = null;
      let sampledB = null;
      function samplePathString(dStr, count) {
        if (typeof document === "undefined") return null;
        const tmp = document.createElementNS(SVG_NS, "path");
        tmp.setAttribute("d", dStr);
        if (typeof tmp.getTotalLength !== "function") return null;
        try {
          const len = tmp.getTotalLength();
          const out = [];
          for (let i = 0; i <= count; i++) {
            const pt = tmp.getPointAtLength((i / count) * len);
            out.push([pt.x, pt.y]);
          }
          return out;
        } catch (_) {
          return null;
        }
      }

      const closed = /z\s*$/i.test(strA.trim()) && /z\s*$/i.test(strB.trim());

      onTick(function (curT) {
        if (curT < t0) return;
        const u = smooth(clamp((curT - t0) / d, 0, 1));
        if (u <= 0) {
          pathEl.setAttribute("d", strA);
          return;
        }
        if (u >= 1) {
          pathEl.setAttribute("d", strB);
          return;
        }
        if (sameStructure && parts) {
          let out = parts[0];
          for (let i = 0; i < numsA.length; i++) {
            out += lerp(numsA[i], numsB[i], u).toFixed(2) + parts[i + 1];
          }
          pathEl.setAttribute("d", out);
        } else {
          if (!sampledA) sampledA = samplePathString(strA, 48);
          if (!sampledB) sampledB = samplePathString(strB, 48);
          if (sampledA && sampledB) {
            let out = "M";
            for (let i = 0; i < sampledA.length; i++) {
              const x = lerp(sampledA[i][0], sampledB[i][0], u).toFixed(2);
              const y = lerp(sampledA[i][1], sampledB[i][1], u).toFixed(2);
              out += (i === 0 ? "" : "L") + x + "," + y;
            }
            pathEl.setAttribute("d", closed ? out + "Z" : out);
          } else {
            pathEl.setAttribute("d", u < 0.5 ? strA : strB);
          }
        }
      });
      return stage;
    }

    function highlightRegion(sel, t, dur, ropts) {
      ropts = ropts || {};
      const targets = resolveElements(sel);
      if (!targets.length) return stage;
      const t0 = Number(t || 0);
      const d = Math.max(0.2, Number(dur || 1.5));
      const t1 = t0 + d;
      const color = String(ropts.color || "#38bdf8");
      const dimTargets = ropts.dimSelector ? resolveElements(ropts.dimSelector) : [];
      const dimAlpha = ropts.dimAlpha !== undefined ? Number(ropts.dimAlpha) : 0.35;

      onTick(function (curT) {
        const w = env(curT, t0, t1, Math.min(0.25, d * 0.25), Math.min(0.25, d * 0.25));
        const pulse = 0.5 + 0.5 * Math.sin((curT - t0) * 5.2);
        for (let i = 0; i < targets.length; i++) {
          const el = targets[i];
          if (w > 0.005) {
            const spread = (4 + 4 * pulse) * w;
            const blur = (18 + 14 * pulse) * w;
            el.style.boxShadow = `0 0 0 ${spread.toFixed(1)}px ${color}, 0 0 ${blur.toFixed(1)}px ${color}`;
            el.style.filter = `brightness(${(1 + 0.12 * w).toFixed(3)})`;
          } else {
            el.style.boxShadow = "";
            el.style.filter = "";
          }
        }
        if (dimTargets.length) {
          for (let i = 0; i < dimTargets.length; i++) {
            const el = dimTargets[i];
            if (targets.indexOf(el) !== -1) continue;
            el.style.opacity = w > 0.005 ? lerp(1, dimAlpha, w).toFixed(3) : "";
          }
        }
      });
      return stage;
    }

    function onTick(fn) {
      if (typeof fn === "function") tickCallbacks.push(fn);
      return stage;
    }

    function dispatchTick(t) {
      if (!domCache.ready) refreshDomCache();
      const tc = Number(t || 0);

      // Scene culling: toggle data-active only when visibility flips
      for (let i = 0; i < registeredZones.length; i++) {
        const z = registeredZones[i];
        const active = tc >= z.t0 - z.pad && tc <= z.t1 + z.pad;
        if (active !== z.lastActive) {
          z.lastActive = active;
          const val = active ? "true" : "false";
          if (!z.els || !z.els.length) z.els = resolveElements(z.sel);
          for (let j = 0; j < z.els.length; j++) {
            z.els[j].setAttribute("data-active", val);
          }
        }
      }

      // Deterministic Persistent Chapter HUD progress bar update
      if (hudEntries.length) {
        const pct = (clamp(tc / Math.max(0.001, duration), 0, 1) * 100).toFixed(2) + "%";
        for (let i = 0; i < hudEntries.length; i++) {
          if (hudEntries[i].fillEl) hudEntries[i].fillEl.style.width = pct;
        }
      }

      // Deterministic continuous handheld/cinematic camera drift + shake envelope
      let driftX = 0, driftY = 0, driftScale = 1, driftRot = 0;
      if (driftCfg.enabled) {
        const sp = driftCfg.speed;
        driftX = (Math.sin(tc * 0.67 * sp) * 0.65 + Math.sin(tc * 1.31 * sp + 1.4) * 0.35) * driftCfg.swayX;
        driftY = (Math.cos(tc * 0.53 * sp + 0.8) * 0.65 + Math.sin(tc * 1.07 * sp + 2.3) * 0.35) * driftCfg.swayY;
        driftScale = 1 + (Math.sin(tc * 0.49 * sp + 0.3) * 0.65 + Math.cos(tc * 0.93 * sp + 1.7) * 0.35) * driftCfg.scale;
        driftRot = (Math.sin(tc * 0.41 * sp + 0.5) * 0.65 + Math.sin(tc * 0.87 * sp + 2.1) * 0.35) * driftCfg.rot;
      }

      viewPose.x = camPose.x - driftX;
      viewPose.y = camPose.y - driftY;
      viewPose.scale = camPose.scale * driftScale;
      viewPose.rot = camPose.rot + driftRot;

      // Update cached DOM [data-parallax] planes (zero querySelectorAll per frame)
      for (let i = 0; i < domCache.parallax.length; i++) {
        const item = domCache.parallax[i];
        const k = item.k;
        const px = -viewPose.x * k;
        const py = -viewPose.y * k;
        const ps = 1 + (viewPose.scale - 1) * k;
        item.el.style.transform = `translate3d(${px.toFixed(2)}px, ${py.toFixed(2)}px, 0) scale(${ps.toFixed(4)})`;
      }

      let sx = 0, sy = 0;
      for (let i = 0; i < shakeEvents.length; i++) {
        const ev = shakeEvents[i];
        if (tc >= ev.t0 && tc <= ev.t1) {
          const k = 1 - (tc - ev.t0) / Math.max(0.001, ev.t1 - ev.t0);
          sx += Math.sin(tc * 97.3 + i) * ev.amp * k * k;
          sy += Math.cos(tc * 113.7 + i * 2) * ev.amp * 0.8 * k * k;
        }
      }

      const tx = sx + driftX;
      const ty = sy + driftY;
      const shakeEl = domCache.shakeEl;
      if (shakeEl) {
        const hasMotion = tx || ty || driftScale !== 1 || driftRot !== 0;
        shakeEl.style.transform = hasMotion
          ? `translate3d(${tx.toFixed(2)}px, ${ty.toFixed(2)}px, 0) scale(${driftScale.toFixed(5)}) rotate(${driftRot.toFixed(3)}deg)`
          : "translate3d(0,0,0)";
      } else {
        const pivotEl = domCache.pivotEl;
        if (pivotEl && (tx || ty || driftScale !== 1 || driftRot !== 0)) {
          gsap.set(pivotEl, {
            x: tx,
            y: ty,
            scale: camPose.scale * driftScale,
            rotation: camPose.rot + driftRot,
          });
        }
      }

      for (let i = 0; i < tickCallbacks.length; i++) {
        tickCallbacks[i](tc, camPose);
      }
    }

    function seek(t) {
      tl.seek(t, false);
      dispatchTick(t);
      return stage;
    }

    function finalize() {
      refreshDomCache();
      tl.to({}, { duration: duration }, 0);
      tl.eventCallback("onUpdate", function () {
        dispatchTick(tl.time());
      });
      if (typeof global.addEventListener === "function") {
        global.addEventListener("hf-seek", function (ev) {
          const seekTime = ev && ev.detail && typeof ev.detail.time === "number" ? ev.detail.time : tl.time();
          dispatchTick(seekTime);
        });
      }
      global.__timelines[compId] = tl;
      dispatchTick(0);
      return tl;
    }

    const stage = {
      tl,
      W,
      H,
      duration,
      data,
      camPose,
      viewPose,
      clamp,
      lerp,
      smooth,
      env,
      mulberry32,
      setDrift,
      scene,
      cue,
      forScene,
      atScene,
      registerZone,
      refreshDomCache,
      setMoodTrack,
      mountChapterHUD,
      chapterCard,
      animateFlow,
      calloutPin,
      drawChart,
      splitReveal,
      morphPath,
      highlightRegion,
      camInit,
      camTo,
      whipTo,
      zoomThrough,
      shake,
      popIn,
      fadeOut,
      implode,
      drawStroke,
      highlightSweep,
      stampSlam,
      kineticPunch,
      kenBurns,
      counter,
      scallopPath,
      coronaFlares,
      mountBackdrop,
      mountCosmos,
      onTick,
      dispatchTick,
      seek,
      finalize,
    };

    if (opts.drift && typeof opts.drift === "object") setDrift(opts.drift);
    return stage;
  }

  global.ExplainerStage = {
    create: createStage,
    clamp,
    lerp,
    smooth,
    env,
    mulberry32,
  };
})(typeof window !== "undefined" ? window : globalThis);
