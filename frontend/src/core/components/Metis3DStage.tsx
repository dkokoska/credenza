import React, { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { VRMLoaderPlugin, VRMUtils, type VRM } from "@pixiv/three-vrm";
import { RotateCcw, Upload } from "lucide-react";
import { metisApi } from "../metis/api";
import type { MetisAmbientMood } from "../metis/types";
import { MetisPortraitStage, type MetisAudioEnergy, type MetisMood } from "./MetisPresence";

interface Props {
  mood: MetisMood;
  ambientMood?: MetisAmbientMood;
  statusLabel?: string;
  compact?: boolean;
  backdropMode?: boolean;
  getAudioEnergy?: () => MetisAudioEnergy;
  activeTtsEngine?: "orpheus" | "kokoro" | null;
  vrmVersion?: number;
  onSwitchTo2D?: () => void;
  onVrmChanged?: () => void;
  heightClass?: string;
  className?: string;
}

const ZERO_ENERGY: MetisAudioEnergy = { voice: 0, mic: 0, bass: 0, mid: 0, high: 0 };

function moodHex(
  mood: MetisMood,
  ambientMood: MetisAmbientMood = "calm"
): { primary: number; secondary: number; rim: number } {
  switch (mood) {
    case "speaking":
      return { primary: 0xd4a853, secondary: 0xfde68a, rim: 0xffc864 };
    case "listening":
      return { primary: 0x38bdf8, secondary: 0x7dd3fc, rim: 0x38bdf8 };
    case "thinking":
      return { primary: 0xd4a853, secondary: 0x38bdf8, rim: 0x60a5fa };
    case "sleeping":
      return { primary: 0x475569, secondary: 0x64748b, rim: 0x334155 };
    default:
      switch (ambientMood) {
        case "lively":
          return { primary: 0x38bdf8, secondary: 0xd4a853, rim: 0x7dd3fc };
        case "war_room":
          return { primary: 0xf43f5e, secondary: 0xf59e0b, rim: 0xfb7185 };
        case "socratic":
          return { primary: 0xa855f7, secondary: 0xd4a853, rim: 0xc084fc };
        case "radio_dj":
          return { primary: 0x10b981, secondary: 0xd4a853, rim: 0x34d399 };
        case "silent":
          return { primary: 0x64748b, secondary: 0x38bdf8, rim: 0x475569 };
        default:
          return { primary: 0xd4a853, secondary: 0xf59e0b, rim: 0x9b8459 };
      }
  }
}

const VEIL_VERT = /* glsl */ `
  uniform sampler2D uDepthMap;
  uniform float uDepthStrength;
  uniform vec2 uParallax;
  uniform float uTime;
  uniform float uBreath;
  uniform float uVoice;
  varying vec2 vUv;

  void main() {
    vUv = uv;
    vec3 pos = position;
    vec2 centered = uv - vec2(0.5, 0.5);
    float dist = length(centered);

    float depth = texture2D(uDepthMap, uv).r * uDepthStrength;
    // Subtle 3D vertex relief so bust rotates authentically with perspective
    pos.z += (depth - 0.35 * uDepthStrength) * 0.22;

    // Subtle organic breathing swell on chest + outer wisp drift (face/armor stay rock-solid)
    float edgeFactor = smoothstep(0.18, 0.52, dist);
    float driftMask = mix(edgeFactor, edgeFactor * (1.0 - smoothstep(0.12, 0.28, depth)), uDepthStrength);
    float chestMask = smoothstep(0.42, 0.0, length(centered - vec2(0.0, -0.22)));
    pos.z += chestMask * uBreath * 0.045;
    pos.z += driftMask * sin(uTime * 0.72 + uv.y * 7.5 + uv.x * 4.2) * (0.024 + uVoice * 0.036);
    pos.x += driftMask * sin(uTime * 0.55 + uv.y * 6.0) * (0.011 + uVoice * 0.016);
    pos.y += uBreath * 0.014 + driftMask * cos(uTime * 0.62 + uv.x * 5.0) * 0.007;

    gl_Position = projectionMatrix * modelViewMatrix * vec4(pos, 1.0);
  }
`;

const VEIL_FRAG = /* glsl */ `
  uniform sampler2D uMapIdle;
  uniform sampler2D uMapBlink;
  uniform sampler2D uMapSpeak;
  uniform sampler2D uDepthMap;
  uniform float uDepthStrength;
  uniform vec2 uParallax;
  uniform float uEyeGlow;
  uniform float uBlinkMix;
  uniform float uSpeakMix;
  uniform float uTime;
  uniform float uBreath;
  uniform float uVoice;
  uniform vec3 uMoodColor;
  varying vec2 vUv;

  float hash(vec2 p) {
    return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453123);
  }

  float vnoise(vec2 p) {
    vec2 i = floor(p);
    vec2 f = fract(p);
    f = f * f * (3.0 - 2.0 * f);
    float a = hash(i);
    float b = hash(i + vec2(1.0, 0.0));
    float c = hash(i + vec2(0.0, 1.0));
    float d = hash(i + vec2(1.0, 1.0));
    return mix(mix(a, b, f.x), mix(c, d, f.x), f.y);
  }

  float fbm(vec2 p) {
    float v = 0.0;
    float a = 0.5;
    for (int i = 0; i < 3; i++) {
      v += a * vnoise(p);
      p = p * 2.04 + vec2(1.7, 9.2);
      a *= 0.5;
    }
    return v;
  }

  void main() {
    vec2 centered = vUv - vec2(0.5, 0.5);
    float dist = length(centered);
    float edgeMask = smoothstep(0.24, 0.5, dist);

    // 2-step refined depth UV parallax for smooth 3D face turn
    vec2 pShift = uParallax * uDepthStrength;
    float d0 = texture2D(uDepthMap, vUv).r;
    vec2 off0 = (d0 - 0.46) * pShift;
    float d1 = texture2D(uDepthMap, clamp(vUv - off0 * 0.5, 0.002, 0.998)).r;
    float depth = mix(d0, d1, 0.55);
    vec2 parallaxUv = vUv - (depth - 0.46) * pShift;

    // Rising wisp distortion ONLY on deep/outer background pixels (keeps face & armor crisp)
    float n = fbm(vec2(vUv.x * 4.5, vUv.y * 4.5 - uTime * 0.24));
    float n2 = fbm(vec2(vUv.x * 7.2 + 3.1, vUv.y * 6.5 - uTime * 0.36));
    float wispZone = edgeMask * mix(1.0, 1.0 - smoothstep(0.15, 0.38, depth), uDepthStrength);
    vec2 sampleUv = parallaxUv + wispZone * (vec2(n - 0.5, n2 - 0.5) * (0.018 + uVoice * 0.022));
    vec2 uvClamped = clamp(sampleUv, 0.002, 0.998);

    // Pixel-locked delta blending: zero 1-frame texture rebind snap, simultaneous blink + lip-sync
    vec3 idleRgb = texture2D(uMapIdle, uvClamped).rgb;
    vec3 rgb = idleRgb;
    if (uBlinkMix > 0.002) {
      rgb += (texture2D(uMapBlink, uvClamped).rgb - idleRgb) * uBlinkMix;
    }
    if (uSpeakMix > 0.002) {
      rgb += (texture2D(uMapSpeak, uvClamped).rgb - idleRgb) * uSpeakMix;
    }
    rgb = clamp(rgb, 0.0, 1.0);

    // Subtle voice/activity luminescence on native cyan eyes & cybernetic circuits (keeps portrait colors true)
    float cyanMask = smoothstep(0.16, 0.42, rgb.b - rgb.r)
      * smoothstep(0.32, 0.72, rgb.b)
      * smoothstep(0.35, 0.65, depth)
      * uDepthStrength;
    rgb += rgb * cyanMask * uEyeGlow * 0.36 + vec3(0.05, 0.14, 0.22) * cyanMask * uEyeGlow * 0.24;

    // Subtle depth-gradient rim catchlight tinted by active ambient mood as she turns
    float dR = texture2D(uDepthMap, clamp(vUv + vec2(0.014, 0.0), 0.002, 0.998)).r;
    float dU = texture2D(uDepthMap, clamp(vUv + vec2(0.0, 0.014), 0.002, 0.998)).r;
    vec2 dGrad = vec2(dR - d0, dU - d0);
    vec2 viewDir = normalize(uParallax + vec2(0.0001, -0.0001));
    float slopeRim = clamp(dot(dGrad * 18.0, -viewDir), 0.0, 1.0)
      * smoothstep(0.18, 0.55, depth)
      * uDepthStrength;
    rgb += uMoodColor * slopeRim * (0.075 + uVoice * 0.08);

    // Organic wispy radial fade — dissolves cleanly into the void
    float warp = (n * 0.65 + n2 * 0.35 - 0.45) * 0.16;
    float radial = length((centered) * vec2(1.08, 1.02));
    float alpha = 1.0 - smoothstep(0.30 + uBreath * 0.025, 0.52 + warp, radial);

    // Gently fade dark background pixels near edges so comic ink floats without a hard edge
    float luma = dot(rgb, vec3(0.299, 0.587, 0.114));
    float bgSuppress = smoothstep(0.03, 0.14, luma);
    float finalAlpha = alpha * mix(0.18, 1.0, max(bgSuppress, 1.0 - edgeMask * 1.15));

    // Breathing spectral rim glow
    float rim = smoothstep(0.22, 0.46, dist) * (1.0 - smoothstep(0.46, 0.54, dist));
    float glowAmt = rim * (0.14 + (uBreath * 0.5 + 0.5) * 0.14 + uVoice * 0.35) * (0.45 + n);
    vec3 color = rgb * (1.0 + uVoice * 0.10) + uMoodColor * glowAmt;

    gl_FragColor = vec4(color, clamp(finalAlpha, 0.0, 1.0));
  }
`;

const WISP_VERT = /* glsl */ `
  varying vec2 vUv;
  void main() {
    vUv = uv;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
  }
`;

const WISP_FRAG = /* glsl */ `
  uniform float uWispScroll;
  uniform float uBreath;
  uniform float uVoice;
  uniform vec3 uMoodColor;
  varying vec2 vUv;

  float hash(vec2 p) {
    return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453123);
  }

  float vnoise(vec2 p) {
    vec2 i = floor(p);
    vec2 f = fract(p);
    f = f * f * (3.0 - 2.0 * f);
    float a = hash(i);
    float b = hash(i + vec2(1.0, 0.0));
    float c = hash(i + vec2(0.0, 1.0));
    float d = hash(i + vec2(1.0, 1.0));
    return mix(mix(a, b, f.x), mix(c, d, f.x), f.y);
  }

  float fbm(vec2 p) {
    float v = 0.0;
    float a = 0.5;
    for (int i = 0; i < 3; i++) {
      v += a * vnoise(p);
      p = p * 2.02 + vec2(2.3, 4.7);
      a *= 0.5;
    }
    return v;
  }

  void main() {
    vec2 p = (vUv - vec2(0.5, 0.5)) * 2.0;
    float dist = length(p);

    // Rising swirling ink-smoke tendrils with continuous CPU-accumulated scroll (zero jump on voice changes)
    vec2 q = vec2(
      p.x * (1.8 - uBreath * 0.14) + sin(p.y * 2.4 + uWispScroll * 1.9) * 0.25,
      p.y * 1.45 - uWispScroll
    );
    float n = fbm(q);
    float n2 = fbm(q * 1.65 + vec2(n * 1.2, -uWispScroll * 0.65));

    float halo = smoothstep(0.95 + uBreath * 0.08, 0.12, dist);
    float wisps = smoothstep(0.32, 0.85, n * 0.55 + n2 * 0.45) * halo;

    float intensity = wisps * (0.28 + (uBreath * 0.5 + 0.5) * 0.22 + uVoice * 0.48);
    vec3 col = mix(vec3(0.07, 0.13, 0.24), uMoodColor, clamp(n2 * 0.85 + uVoice * 0.35, 0.0, 1.0));

    gl_FragColor = vec4(col * intensity, intensity);
  }
`;

const HALO_VERT = /* glsl */ `
  varying vec2 vUv;
  void main() {
    vUv = uv;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
  }
`;

const HALO_FRAG = /* glsl */ `
  uniform float uTime;
  uniform float uActive;
  uniform float uBass;
  uniform float uMid;
  uniform float uHigh;
  uniform vec3 uPrimary;
  uniform vec3 uSecondary;
  varying vec2 vUv;

  void main() {
    if (uActive < 0.004) discard;
    vec2 p = (vUv - vec2(0.5, 0.5)) * 2.0;
    float r = length(p);
    float ang = atan(p.y, p.x);

    float energy = clamp(uBass * 0.5 + uMid * 0.35 + uHigh * 0.15, 0.0, 1.0);
    float wave0 =
      sin(ang * 3.0 + uTime * 1.8) * uBass * 0.030 +
      sin(ang * 7.0 - uTime * 2.7) * uMid * 0.022 +
      sin(ang * 16.0 + uTime * 4.2) * uHigh * 0.012;
    float wave1 =
      -sin(ang * 5.0 - uTime * 1.4) * uBass * 0.022 +
      sin(ang * 11.0 + uTime * 3.1) * uMid * 0.018 +
      sin(ang * 20.0 - uTime * 4.8) * uHigh * 0.010;

    float r0 = 0.48 + energy * 0.030 + wave0;
    float r1 = 0.56 + energy * 0.042 + wave1;

    float d0 = abs(r - r0);
    float d1 = abs(r - r1);

    float core0 = exp(-d0 * 92.0) * (0.55 + energy * 0.55);
    float aura0 = exp(-d0 * 18.0) * (0.14 + energy * 0.20);
    float core1 = exp(-d1 * 105.0) * (0.38 + energy * 0.45);
    float aura1 = exp(-d1 * 22.0) * (0.08 + energy * 0.14);

    // Delicate radial equalizer ticks pulsing outward from outer ring
    float tickWave = pow(max(0.0, sin(ang * 36.0)), 6.0);
    float tickLen = 0.018 + (uBass * 0.35 + uMid * 0.45 + uHigh * 0.35) * 0.085 * (0.55 + 0.45 * sin(ang * 9.0 + uTime * 3.2));
    float tickBand = smoothstep(r1 - 0.004, r1 + 0.006, r) * (1.0 - smoothstep(r1 + tickLen * 0.55, r1 + tickLen + 0.008, r));
    float ticks = tickWave * tickBand * (0.28 + energy * 0.62);

    float blend = 0.5 + 0.5 * sin(ang * 2.0 + uTime * 0.9);
    vec3 col = mix(uPrimary, uSecondary, blend);
    float alpha = clamp((core0 + aura0 + core1 + aura1 + ticks) * uActive, 0.0, 1.0);
    gl_FragColor = vec4(col * alpha, alpha);
  }
`;

function createSoftMoteTexture(): THREE.CanvasTexture {
  const c = document.createElement("canvas");
  c.width = 64;
  c.height = 64;
  const ctx = c.getContext("2d");
  if (ctx) {
    const grad = ctx.createRadialGradient(32, 32, 0, 32, 32, 32);
    grad.addColorStop(0, "rgba(255, 248, 220, 0.95)");
    grad.addColorStop(0.35, "rgba(212, 168, 83, 0.42)");
    grad.addColorStop(1, "rgba(212, 168, 83, 0.0)");
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, 64, 64);
  }
  const tex = new THREE.CanvasTexture(c);
  tex.needsUpdate = true;
  return tex;
}

/**
 * GPU-accelerated Three.js + @pixiv/three-vrm 3D Metis Observatory stage.
 * Default avatar: Ancient Greek dark-comic oracle floating in a breathing wispy GLSL aura
 * with rising golden embers and slender celestial rings (zero rigid bezel).
 * Also supports uploading any custom .vrm/.glb humanoid avatar.
 */
const Metis3DStageInner: React.FC<Props> = ({
  mood,
  ambientMood = "calm",
  statusLabel,
  compact = false,
  backdropMode = false,
  getAudioEnergy,
  activeTtsEngine = null,
  vrmVersion = 0,
  onSwitchTo2D,
  onVrmChanged,
  heightClass,
  className = "",
}) => {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const moodRef = useRef<MetisMood>(mood);
  const ambientMoodRef = useRef<MetisAmbientMood>(ambientMood);
  const energyFnRef = useRef(getAudioEnergy);
  moodRef.current = mood;
  ambientMoodRef.current = ambientMood;
  energyFnRef.current = getAudioEnergy;

  const [webglFailed, setWebglFailed] = useState(false);
  const [hasCustomVrm, setHasCustomVrm] = useState(false);
  const [localVrmVersion, setLocalVrmVersion] = useState(0);
  const [vrmBusy, setVrmBusy] = useState(false);
  const [vrmError, setVrmError] = useState<string | null>(null);

  const effectiveVrmVer = vrmVersion + localVrmVersion;

  useEffect(() => {
    if (webglFailed) return;
    const container = containerRef.current;
    if (!container) return;

    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({
        antialias: true,
        alpha: true,
        powerPreference: "high-performance",
      });
    } catch {
      setWebglFailed(true);
      return;
    }

    const width = Math.max(120, container.clientWidth || 360);
    const height = Math.max(140, container.clientHeight || (compact ? 210 : 280));
    renderer.setPixelRatio(
      backdropMode ? Math.min(window.devicePixelRatio || 1, 1.5) : Math.min(window.devicePixelRatio || 1, 2)
    );
    renderer.setSize(width, height, false);
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.1;
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    renderer.domElement.style.width = "100%";
    renderer.domElement.style.height = "100%";
    renderer.domElement.style.display = "block";
    renderer.domElement.style.transform = "translateZ(0)";
    container.innerHTML = "";
    container.appendChild(renderer.domElement);

    const scene = new THREE.Scene();
    if (!backdropMode) {
      scene.fog = new THREE.FogExp2(0x060a14, 0.075);
    }

    const computeStageZ = (aspect: number) => {
      if (backdropMode) {
        const base = 2.92;
        const minVisibleWidth = 1.68;
        const zForWidth =
          minVisibleWidth / (2 * Math.tan((32 * Math.PI) / 360) * Math.max(0.38, aspect));
        return Math.max(base, zForWidth);
      }
      return compact ? 3.15 : 2.95;
    };

    const camera = new THREE.PerspectiveCamera(32, width / height, 0.1, 40);
    camera.position.set(0, 0.04, computeStageZ(width / height));

    // Subtle lighting rig for VRM & celestial rings
    const ambient = new THREE.AmbientLight(0xdbeafe, 0.72);
    scene.add(ambient);

    const keyLight = new THREE.DirectionalLight(0xfff1d6, 1.45);
    keyLight.position.set(2.2, 2.8, 3.0);
    scene.add(keyLight);

    const rimLight = new THREE.PointLight(0xd4a853, 3.2, 10, 1.4);
    rimLight.position.set(-1.9, 1.1, -1.6);
    scene.add(rimLight);

    const fillLight = new THREE.DirectionalLight(0x38bdf8, 0.5);
    fillLight.position.set(-2.5, -0.5, 2.2);
    scene.add(fillLight);

    const stageGroup = new THREE.Group();
    scene.add(stageGroup);

    // Head-centered reactive hairline celestial rings (whisper-quiet at idle, blooms on activity)
    const RING_OUTER_RADIUS = 0.80;
    const ORACLE_HEAD_Y = 0.15;
    const ringGroup = new THREE.Group();
    ringGroup.position.set(0, ORACLE_HEAD_Y, -0.34);
    stageGroup.add(ringGroup);

    const ringMats: THREE.MeshStandardMaterial[] = [];
    const beadMats: THREE.MeshBasicMaterial[] = [];
    const ringGeos: THREE.BufferGeometry[] = [];
    const rings: THREE.Mesh[] = [];
    const ringSpecs = [
      { r: 0.68, tube: 0.0022, beadR: 0.0085, rx: 0.26, ry: 0.14, color: 0xd4a853, opacity: 0.16 },
      { r: RING_OUTER_RADIUS, tube: 0.0018, beadR: 0.0070, rx: -0.30, ry: -0.18, color: 0x7dd3fc, opacity: 0.10 },
    ];
    for (const spec of ringSpecs) {
      const geo = new THREE.TorusGeometry(spec.r, spec.tube, 10, 128);
      const mat = new THREE.MeshStandardMaterial({
        color: spec.color,
        metalness: 0.86,
        roughness: 0.24,
        emissive: spec.color,
        emissiveIntensity: 0.12,
        transparent: true,
        opacity: spec.opacity,
      });
      const mesh = new THREE.Mesh(geo, mat);
      mesh.rotation.set(spec.rx, spec.ry, 0);
      ringGeos.push(geo);
      ringMats.push(mat);
      rings.push(mesh);
      ringGroup.add(mesh);

      const beadGeo = new THREE.OctahedronGeometry(spec.beadR, 0);
      const beadMat = new THREE.MeshBasicMaterial({
        color: 0xfef3c7,
        transparent: true,
        opacity: 0.22,
      });
      const bead = new THREE.Mesh(beadGeo, beadMat);
      bead.position.set(spec.r, 0, 0);
      mesh.add(bead);
      ringGeos.push(beadGeo);
      beadMats.push(beadMat);
    }

    // Layered 3D breathing ink-smoke / wisp aura plane behind Metis
    const wispGeo = new THREE.PlaneGeometry(
      backdropMode ? 3.8 : 2.85,
      backdropMode ? 3.2 : 2.85,
      1,
      1
    );
    const wispUniforms = {
      uWispScroll: { value: 0 },
      uBreath: { value: 0 },
      uVoice: { value: 0 },
      uMoodColor: { value: new THREE.Color(0xd4a853) },
    };
    const wispMat = new THREE.ShaderMaterial({
      vertexShader: WISP_VERT,
      fragmentShader: WISP_FRAG,
      uniforms: wispUniforms,
      transparent: true,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
    });
    const wispMesh = new THREE.Mesh(wispGeo, wispMat);
    wispMesh.position.z = -0.22;
    stageGroup.add(wispMesh);

    // Dual concentric live audio waveform halo framing Metis's head & crown
    const haloGeo = new THREE.PlaneGeometry(3.2, 3.2, 1, 1);
    const haloUniforms = {
      uTime: { value: 0 },
      uActive: { value: 0 },
      uBass: { value: 0 },
      uMid: { value: 0 },
      uHigh: { value: 0 },
      uPrimary: { value: new THREE.Color(0x38bdf8) },
      uSecondary: { value: new THREE.Color(0x7dd3fc) },
    };
    const haloMat = new THREE.ShaderMaterial({
      vertexShader: HALO_VERT,
      fragmentShader: HALO_FRAG,
      uniforms: haloUniforms,
      transparent: true,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
    });
    const haloMesh = new THREE.Mesh(haloGeo, haloMat);
    haloMesh.position.set(0, ORACLE_HEAD_Y, -0.14);
    stageGroup.add(haloMesh);

    let ringBaseScale = 1.0;
    const updateRingFit = () => {
      const distToRings = Math.max(0.5, camera.position.z - ringGroup.position.z);
      const visH = 2 * Math.tan((camera.fov * Math.PI) / 360) * distToRings;
      const visW = visH * Math.max(0.32, camera.aspect);
      const maxDiam = Math.min(visW * 0.88, visH * 0.84);
      ringBaseScale = Math.min(1.04, maxDiam / (RING_OUTER_RADIUS * 2));
      ringGroup.scale.setScalar(ringBaseScale * 0.94);
      haloMesh.scale.setScalar(ringBaseScale * 0.86);
    };
    updateRingFit();

    // 90 rising wispy ember & spectral smoke motes
    const MOTE_COUNT = 90;
    const motePos = new Float32Array(MOTE_COUNT * 3);
    const moteAngles = new Float32Array(MOTE_COUNT);
    const moteRadii = new Float32Array(MOTE_COUNT);
    const moteSpeeds = new Float32Array(MOTE_COUNT);
    for (let i = 0; i < MOTE_COUNT; i++) {
      const a = Math.random() * Math.PI * 2;
      const r = backdropMode ? 0.42 + Math.random() * 1.43 : 0.38 + Math.random() * 1.15;
      moteAngles[i] = a;
      moteRadii[i] = r;
      moteSpeeds[i] = 0.14 + Math.random() * 0.28;
      motePos[i * 3] = Math.cos(a) * r;
      motePos[i * 3 + 1] = -1.2 + Math.random() * 2.4;
      motePos[i * 3 + 2] = -0.6 + Math.random() * 0.95;
    }
    const moteGeo = new THREE.BufferGeometry();
    moteGeo.setAttribute("position", new THREE.BufferAttribute(motePos, 3));
    const moteTex = createSoftMoteTexture();
    const moteMat = new THREE.PointsMaterial({
      map: moteTex,
      color: 0xfde68a,
      size: 0.085,
      transparent: true,
      opacity: 0.62,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
    });
    const motes = new THREE.Points(moteGeo, moteMat);
    stageGroup.add(motes);

    // Default Built-In Oracle Group: Feathered Wispy Breathing Dark-Comic Portrait Veil
    let disposed = false;
    const oracleGroup = new THREE.Group();
    const texLoader = new THREE.TextureLoader();
    const initTex = (t: THREE.Texture) => {
      t.colorSpace = THREE.SRGBColorSpace;
      t.anisotropy = Math.min(4, renderer.capabilities.getMaxAnisotropy());
      if (!disposed) {
        try {
          renderer.initTexture(t);
        } catch {
          // ignore if context lost
        }
      }
    };
    const texIdle = texLoader.load("/metis/metis-idle.png?v=3", initTex);
    const texBlink = texLoader.load("/metis/metis-blink.png?v=3", initTex);
    const texSpeak = texLoader.load("/metis/metis-speak.png?v=3", initTex);
    let depthLoaded = false;
    const texDepth = texLoader.load("/metis/metis-depth.png?v=1", (t) => {
      t.colorSpace = THREE.NoColorSpace;
      t.anisotropy = Math.min(4, renderer.capabilities.getMaxAnisotropy());
      depthLoaded = true;
      if (!disposed) {
        try {
          renderer.initTexture(t);
        } catch {
          // ignore if context lost
        }
      }
    });
    texDepth.colorSpace = THREE.NoColorSpace;
    [texIdle, texBlink, texSpeak].forEach((t) => {
      t.colorSpace = THREE.SRGBColorSpace;
      t.anisotropy = Math.min(4, renderer.capabilities.getMaxAnisotropy());
    });

    const veilGeo = new THREE.PlaneGeometry(1.92, 1.92, 64, 64);
    const veilUniforms = {
      uMapIdle: { value: texIdle },
      uMapBlink: { value: texBlink },
      uMapSpeak: { value: texSpeak },
      uDepthMap: { value: texDepth },
      uDepthStrength: { value: 0 },
      uParallax: { value: new THREE.Vector2(0, 0) },
      uEyeGlow: { value: 0 },
      uBlinkMix: { value: 0 },
      uSpeakMix: { value: 0 },
      uTime: { value: 0 },
      uBreath: { value: 0 },
      uVoice: { value: 0 },
      uMoodColor: { value: new THREE.Color(0xd4a853) },
    };
    const veilMat = new THREE.ShaderMaterial({
      vertexShader: VEIL_VERT,
      fragmentShader: VEIL_FRAG,
      uniforms: veilUniforms,
      transparent: true,
      depthWrite: false,
    });
    const veilMesh = new THREE.Mesh(veilGeo, veilMat);
    oracleGroup.add(veilMesh);
    stageGroup.add(oracleGroup);

    // Optional custom VRM avatar loader
    let activeVrm: VRM | null = null;
    let vrmBaseY = 0;

    const clearVrm = () => {
      if (!activeVrm) return;
      stageGroup.remove(activeVrm.scene);
      VRMUtils.deepDispose(activeVrm.scene);
      activeVrm = null;
    };

    const loadVrmIfPresent = async () => {
      try {
        const st = await metisApi.getVrmStatus();
        if (disposed) return;
        setHasCustomVrm(Boolean(st.has_custom_vrm));
        if (!st.has_custom_vrm || !st.url) {
          clearVrm();
          oracleGroup.visible = true;
          wispMesh.visible = true;
          wispMesh.position.set(0, 0, -0.22);
          haloMesh.position.set(0, ORACLE_HEAD_Y, -0.14);
          ringGroup.position.set(0, ORACLE_HEAD_Y, -0.34);
          camera.position.set(0, 0.04, computeStageZ(camera.aspect));
          camera.lookAt(0, 0, 0);
          updateRingFit();
          return;
        }
        const loader = new GLTFLoader();
        loader.register((parser) => new VRMLoaderPlugin(parser));
        const gltf = await loader.loadAsync(`${st.url}?v=${effectiveVrmVer}`);
        if (disposed) {
          if (gltf.userData.vrm) VRMUtils.deepDispose(gltf.userData.vrm.scene);
          return;
        }
        const vrm = gltf.userData.vrm as VRM | undefined;
        if (!vrm) {
          throw new Error("Uploaded file does not contain a valid VRM humanoid rig.");
        }
        VRMUtils.removeUnnecessaryVertices(gltf.scene);
        VRMUtils.combineSkeletons(gltf.scene);
        if (typeof VRMUtils.rotateVRM0 === "function") {
          VRMUtils.rotateVRM0(vrm);
        }
        vrm.scene.traverse((obj) => {
          obj.frustumCulled = false;
        });

        clearVrm();
        activeVrm = vrm;
        oracleGroup.visible = false;
        stageGroup.add(vrm.scene);

        vrm.scene.updateMatrixWorld(true);
        const headNode = vrm.humanoid?.getNormalizedBoneNode("head");
        const headPos = new THREE.Vector3(0, 1.4, 0);
        if (headNode) headNode.getWorldPosition(headPos);
        vrmBaseY = headPos.y - 0.14;
        camera.position.set(0, vrmBaseY + 0.08, compact ? 1.55 : 1.38);
        camera.lookAt(0, vrmBaseY, 0);
        wispMesh.position.set(0, vrmBaseY, -0.68);
        haloMesh.position.set(0, vrmBaseY, -0.58);
        haloMesh.scale.setScalar(1.0);
        ringGroup.position.set(0, vrmBaseY + 0.08, -0.72);
        ringGroup.scale.setScalar(1.0);
      } catch (err) {
        if (!disposed) {
          setVrmError(err instanceof Error ? err.message : "Failed to load custom VRM.");
          clearVrm();
          oracleGroup.visible = true;
        }
      }
    };
    void loadVrmIfPresent();

    // Pointer parallax & gentle drag-to-orbit with spring-back
    let targetYaw = 0;
    let targetPitch = 0;
    let curYaw = 0;
    let curPitch = 0;
    let pointerNormX = 0;
    let pointerNormY = 0;
    let dragging = false;
    let dragStartX = 0;
    let dragStartY = 0;
    let dragYaw = 0;
    let dragPitch = 0;

    const onPointerMove = (e: PointerEvent) => {
      if (backdropMode) {
        pointerNormX = (e.clientX / Math.max(1, window.innerWidth) - 0.5) * 2;
        pointerNormY = (e.clientY / Math.max(1, window.innerHeight) - 0.5) * 2;
        targetYaw = pointerNormX * 0.1;
        targetPitch = pointerNormY * 0.06;
        return;
      }
      const rect = container.getBoundingClientRect();
      pointerNormX = ((e.clientX - rect.left) / Math.max(1, rect.width) - 0.5) * 2;
      pointerNormY = ((e.clientY - rect.top) / Math.max(1, rect.height) - 0.5) * 2;
      if (dragging) {
        dragYaw = Math.max(-0.85, Math.min(0.85, (e.clientX - dragStartX) * 0.008));
        dragPitch = Math.max(-0.35, Math.min(0.35, (e.clientY - dragStartY) * 0.006));
      } else {
        targetYaw = pointerNormX * 0.2;
        targetPitch = pointerNormY * 0.12;
      }
    };
    const onPointerDown = (e: PointerEvent) => {
      if ((e.target as HTMLElement)?.closest("button,label,input")) return;
      dragging = true;
      dragStartX = e.clientX;
      dragStartY = e.clientY;
    };
    const onPointerUp = () => {
      dragging = false;
      dragYaw = 0;
      dragPitch = 0;
    };
    const onPointerLeave = () => {
      dragging = false;
      dragYaw = 0;
      dragPitch = 0;
      targetYaw = 0;
      targetPitch = 0;
      pointerNormX = 0;
      pointerNormY = 0;
    };

    if (backdropMode) {
      window.addEventListener("pointermove", onPointerMove);
    } else {
      container.addEventListener("pointermove", onPointerMove);
      container.addEventListener("pointerdown", onPointerDown);
      window.addEventListener("pointerup", onPointerUp);
      container.addEventListener("pointerleave", onPointerLeave);
    }

    const resizeObserver = new ResizeObserver((entries) => {
      if (disposed) return;
      const rect = entries[0]?.contentRect;
      if (!rect || rect.width < 10 || rect.height < 10) return;
      camera.aspect = rect.width / rect.height;
      if (!activeVrm && backdropMode) {
        camera.position.z = computeStageZ(camera.aspect);
      }
      camera.updateProjectionMatrix();
      if (!activeVrm) {
        updateRingFit();
      }
      renderer.setSize(rect.width, rect.height, false);
    });
    resizeObserver.observe(container);

    // Animation loop — continuous phase accumulators, frame-rate-independent smoothing, zero per-frame allocations
    let raf = 0;
    let lastTime = performance.now();
    let elapsed = 0;
    let wispScroll = 0;
    let breathPhase = 0;
    let curBreathFreq = 1.25;
    let curRingSpeed = 0.16;
    let ringActivity = 0;
    let eyeGlow = 0;
    let depthStrength = 0;
    let voiceWavePhase = 0;

    // Smooth eyelid blink envelope (close 65ms -> hold 25ms -> open 95ms)
    let nextBlinkAt = lastTime + 2900 + Math.random() * 2600;
    let blinkStartAt = -1;
    let blinkMix = 0;
    let speakMix = 0;
    let haloActive = 0;

    let smoothVoice = 0;
    let smoothMic = 0;
    let smoothBass = 0;
    let smoothMid = 0;
    let smoothHigh = 0;

    const targetMoodColor = new THREE.Color();
    const targetRimColor = new THREE.Color();
    const targetHaloPrimary = new THREE.Color();
    const targetHaloSecondary = new THREE.Color();

    const animate = (now: number) => {
      if (disposed) return;
      const dt = Math.min(0.05, Math.max(0.001, (now - lastTime) / 1000));
      lastTime = now;
      elapsed = (elapsed + dt) % 6283.185;

      const expLerp = (rate: number) => 1 - Math.exp(-rate * dt);

      const m = moodRef.current;
      const e = energyFnRef.current ? energyFnRef.current() : ZERO_ENERGY;
      const vRaw = m === "speaking" ? Math.max(0.12, e.voice) : e.voice;
      const micRaw = m === "listening" ? e.mic : 0;

      smoothVoice += (vRaw - smoothVoice) * expLerp(14);
      smoothMic += (micRaw - smoothMic) * expLerp(14);
      smoothBass += (e.bass - smoothBass) * expLerp(12);
      smoothMid += (e.mid - smoothMid) * expLerp(12);
      smoothHigh += (e.high - smoothHigh) * expLerp(14);

      // Continuous breathing phase — zero jump when mood changes
      const am = ambientMoodRef.current;
      const idleBreath =
        am === "war_room"
          ? 0.9
          : am === "radio_dj"
          ? 0.86
          : am === "lively"
          ? 0.84
          : am === "socratic"
          ? 0.68
          : am === "silent"
          ? 0.6
          : 0.58;
      const targetBreathFreq =
        m === "sleeping" ? 0.58 : m === "thinking" ? 0.92 : m === "speaking" ? 0.84 : idleBreath;
      curBreathFreq += (targetBreathFreq - curBreathFreq) * expLerp(3);
      breathPhase = (breathPhase + dt * curBreathFreq) % (Math.PI * 200);
      const breath = Math.sin(breathPhase);

      // Organic blink curve (Quiet Hours rests with gentler slower blinks instead of freezing eyes shut)
      if (blinkStartAt < 0 && now >= nextBlinkAt) {
        blinkStartAt = now;
        nextBlinkAt =
          m === "sleeping"
            ? now + 5500 + Math.random() * 3000
            : now + 3100 + Math.random() * 2800;
      }
      if (blinkStartAt >= 0) {
        const bt = now - blinkStartAt;
        if (bt < 65) {
          const t = bt / 65;
          blinkMix = t * t;
        } else if (bt < 90) {
          blinkMix = 1.0;
        } else if (bt < 185) {
          const t = (bt - 90) / 95;
          blinkMix = 1.0 - t * t;
        } else {
          blinkMix = 0;
          blinkStartAt = -1;
        }
      } else {
        blinkMix = 0;
      }

      // Smooth organic syllable lip-sync envelope
      voiceWavePhase = (voiceWavePhase + dt * (11.5 + smoothVoice * 9.0)) % (Math.PI * 200);
      const syllableMod = 0.55 + 0.45 * (Math.sin(voiceWavePhase) * 0.7 + Math.sin(voiceWavePhase * 1.93) * 0.3);
      const targetSpeakMix =
        m === "speaking"
          ? Math.min(1, Math.max(0, (smoothVoice - 0.03) * 2.1 * syllableMod))
          : 0;
      speakMix += (targetSpeakMix - speakMix) * expLerp(18);

      // Mood color transitions (pre-allocated Color objects, zero GC)
      const hex = moodHex(m, ambientMoodRef.current);
      targetMoodColor.setHex(hex.primary);
      targetRimColor.setHex(hex.rim);
      rimLight.color.lerp(targetRimColor, expLerp(5));
      rimLight.intensity = 2.4 + (breath * 0.5 + 0.5) * 0.8 + smoothVoice * 2.2;

      // Accumulated wisp scroll prevents sudden visual jump when voice energy shifts
      wispScroll = (wispScroll + dt * (0.12 + smoothVoice * 0.22 + smoothMic * 0.16)) % 1000.0;

      veilUniforms.uTime.value = elapsed;
      veilUniforms.uBreath.value = breath;
      veilUniforms.uVoice.value = smoothVoice;
      veilUniforms.uBlinkMix.value = blinkMix;
      veilUniforms.uSpeakMix.value = speakMix;
      veilUniforms.uMoodColor.value.lerp(targetMoodColor, expLerp(5));

      wispUniforms.uWispScroll.value = wispScroll;
      wispUniforms.uBreath.value = breath;
      wispUniforms.uVoice.value = smoothVoice + (m === "thinking" ? 0.25 : 0) + smoothMic * 0.5;
      wispUniforms.uMoodColor.value.lerp(targetMoodColor, expLerp(5));

      // Smoothly ramp depth map strength from 0 -> 1 once texture finishes loading (zero pop)
      depthStrength += ((depthLoaded ? 1.0 : 0.0) - depthStrength) * expLerp(5.5);
      veilUniforms.uDepthStrength.value = depthStrength;

      // Subtle eye & circuit luminescence pulse (native cyan stays true to portrait)
      const eyeGoal =
        m === "speaking"
          ? 0.45 + smoothVoice * 0.85
          : m === "listening"
          ? 0.42 + smoothMic * 0.55
          : m === "thinking"
          ? 0.35 + 0.18 * Math.sin(elapsed * 3.2)
          : 0.0;
      eyeGlow += (eyeGoal - eyeGlow) * expLerp(eyeGoal > eyeGlow ? 7.5 : 3.2);
      veilUniforms.uEyeGlow.value = eyeGlow;

      // Live Audio Waveform Halo (active on Talk, On Duty listening, TTS speaking, or live energy)
      const haloDesired =
        m === "speaking" || m === "listening" || smoothVoice > 0.025 || smoothMic > 0.025 ? 1.0 : 0.0;
      haloActive += (haloDesired - haloActive) * expLerp(haloDesired > haloActive ? 7 : 3.5);
      const isListenHalo = m === "listening" || (m !== "speaking" && smoothMic > smoothVoice);
      const listenFloor = m === "listening" ? 0.16 + 0.06 * Math.sin(breathPhase * 2.0) : 0;
      const haloEnergyFloor = isListenHalo ? Math.max(smoothMic, listenFloor) : smoothVoice;
      haloUniforms.uTime.value = elapsed;
      haloUniforms.uActive.value = haloActive;
      haloUniforms.uBass.value = Math.max(smoothBass, haloEnergyFloor * 0.72);
      haloUniforms.uMid.value = Math.max(smoothMid, haloEnergyFloor * 0.62);
      haloUniforms.uHigh.value = Math.max(smoothHigh, haloEnergyFloor * 0.42);
      targetHaloPrimary.setHex(isListenHalo ? 0x38bdf8 : 0xd4a853);
      targetHaloSecondary.setHex(isListenHalo ? 0x7dd3fc : 0xfde68a);
      haloUniforms.uPrimary.value.lerp(targetHaloPrimary, expLerp(6));
      haloUniforms.uSecondary.value.lerp(targetHaloSecondary, expLerp(6));

      // Reactive hairline-at-idle -> luminous concentric bloom celestial rings
      const ringGoal =
        m === "speaking"
          ? 1.0
          : m === "thinking"
          ? 0.88
          : m === "listening"
          ? 0.78
          : smoothVoice > 0.03 || smoothMic > 0.03
          ? 0.72
          : 0.0;
      ringActivity += (ringGoal - ringActivity) * expLerp(ringGoal > ringActivity ? 4.8 : 2.2);

      const targetRingSpeed =
        m === "thinking"
          ? 1.8
          : m === "speaking"
          ? 1.1 + smoothVoice * 0.9
          : m === "listening"
          ? 0.75 + smoothMic * 0.5
          : m === "sleeping"
          ? 0.08
          : 0.14;
      curRingSpeed += (targetRingSpeed - curRingSpeed) * expLerp(3.5);
      rings[0].rotation.z += dt * 0.28 * curRingSpeed;
      rings[1].rotation.z -= dt * 0.21 * curRingSpeed;
      rings[1].rotation.x += dt * 0.06 * curRingSpeed;

      const baseScale = activeVrm ? 1.0 : ringBaseScale;
      ringGroup.scale.setScalar(baseScale * (0.94 + ringActivity * 0.08 + smoothVoice * 0.025));

      const colorLerp = expLerp(5);
      ringMats[0].color.lerp(targetMoodColor, colorLerp * (0.35 + ringActivity * 0.65));
      ringMats[0].emissive.lerp(targetMoodColor, colorLerp);
      ringMats[0].opacity = 0.14 + ringActivity * 0.44 + smoothVoice * 0.12;
      ringMats[0].emissiveIntensity = 0.10 + ringActivity * 0.48 + smoothVoice * 0.22;

      ringMats[1].color.lerp(targetRimColor, colorLerp * (0.35 + ringActivity * 0.65));
      ringMats[1].emissive.lerp(targetRimColor, colorLerp);
      ringMats[1].opacity = 0.09 + ringActivity * 0.34 + smoothMic * 0.10;
      ringMats[1].emissiveIntensity = 0.08 + ringActivity * 0.38 + smoothMic * 0.18;

      for (let i = 0; i < beadMats.length; i++) {
        beadMats[i].opacity = 0.22 + ringActivity * 0.72;
      }

      // Rising wispy embers & spectral motes
      const posAttr = moteGeo.getAttribute("position") as THREE.BufferAttribute;
      const arr = posAttr.array as Float32Array;
      const speedBoost = 1.0 + smoothVoice * 2.2 + (m === "thinking" ? 0.9 : 0);
      for (let i = 0; i < MOTE_COUNT; i++) {
        moteAngles[i] += dt * moteSpeeds[i] * 0.55 * speedBoost;
        const rPulse = moteRadii[i] * (1.0 + breath * 0.06 + smoothVoice * 0.1);
        arr[i * 3] = Math.cos(moteAngles[i]) * rPulse;
        arr[i * 3 + 1] += dt * moteSpeeds[i] * 0.72 * speedBoost;
        if (arr[i * 3 + 1] > 1.35) {
          arr[i * 3 + 1] = -1.25;
        }
      }
      posAttr.needsUpdate = true;
      moteMat.color.lerp(targetMoodColor, expLerp(4));
      moteMat.size = 0.07 + (breath * 0.5 + 0.5) * 0.025 + smoothVoice * 0.05;
      moteMat.opacity = m === "sleeping" ? 0.34 : 0.48 + (breath * 0.5 + 0.5) * 0.18 + smoothVoice * 0.25;

      // Living portrait gaze: slow autonomous sway + soft speaking micro-nods + gentle cursor follow
      const swayAmp = m === "sleeping" ? 0.35 : 1.0;
      const idleYaw = (Math.sin(elapsed * 0.34) * 0.14 + Math.sin(elapsed * 0.19 + 1.1) * 0.07) * swayAmp;
      const idlePitch = (Math.sin(elapsed * 0.27 + 0.6) * 0.07 + breath * 0.025) * swayAmp;
      const speakNod = m === "speaking" ? Math.sin(elapsed * 4.1) * 0.065 * Math.min(1, 0.35 + smoothVoice * 1.2) : 0;
      const speakTilt = m === "speaking" ? Math.sin(elapsed * 1.6) * 0.018 * Math.min(1, 0.3 + smoothVoice) : Math.sin(elapsed * 0.22) * 0.008 * swayAmp;

      const cursorYaw = pointerNormX * 0.18;
      const cursorPitch = pointerNormY * 0.11;
      const goalYaw = dragging ? dragYaw : idleYaw + cursorYaw;
      const goalPitch = dragging ? dragPitch : idlePitch + cursorPitch + speakNod;
      const parallaxAlpha = expLerp(5.5);
      curYaw += (goalYaw - curYaw) * parallaxAlpha;
      curPitch += (goalPitch - curPitch) * parallaxAlpha;

      ringGroup.rotation.y = curYaw * 0.18;
      ringGroup.rotation.x = curPitch * 0.12;

      if (activeVrm) {
        activeVrm.scene.rotation.y = curYaw * 0.55;
        const head = activeVrm.humanoid?.getNormalizedBoneNode("head");
        const neck = activeVrm.humanoid?.getNormalizedBoneNode("neck");
        const spine = activeVrm.humanoid?.getNormalizedBoneNode("spine");
        const headAlpha = expLerp(8);
        if (head) {
          head.rotation.y = THREE.MathUtils.lerp(head.rotation.y, pointerNormX * 0.28, headAlpha);
          head.rotation.x = THREE.MathUtils.lerp(head.rotation.x, -pointerNormY * 0.16 + breath * 0.025, headAlpha);
        }
        if (neck) {
          neck.rotation.y = THREE.MathUtils.lerp(neck.rotation.y, pointerNormX * 0.12, headAlpha);
        }
        if (spine) {
          spine.rotation.x = breath * 0.015;
        }
        const expr = activeVrm.expressionManager;
        if (expr) {
          expr.setValue("blink", blinkMix);
          if (m === "speaking") {
            expr.setValue("aa", Math.min(1, speakMix * 0.9 + smoothVoice * 0.25));
            expr.setValue("ih", Math.min(0.6, speakMix * smoothHigh * 0.8));
            expr.setValue("ou", Math.min(0.55, speakMix * smoothBass * 0.6));
          } else {
            expr.setValue("aa", 0);
            expr.setValue("ih", 0);
            expr.setValue("ou", 0);
          }
          expr.setValue("happy", m === "speaking" || m === "listening" ? 0.22 : 0.0);
          expr.setValue("relaxed", m === "idle" || m === "sleeping" ? 0.25 : 0.0);
        }
        activeVrm.update(dt);
      } else {
        oracleGroup.rotation.y = curYaw * 0.38;
        oracleGroup.rotation.x = curPitch * 0.26;
        oracleGroup.rotation.z = speakTilt;
        veilUniforms.uParallax.value.set(
          THREE.MathUtils.clamp(curYaw * 0.068, -0.032, 0.032),
          THREE.MathUtils.clamp(-curPitch * 0.052, -0.024, 0.024)
        );
        const scalePulse = 1.0 + breath * 0.018 + smoothVoice * 0.026;
        oracleGroup.scale.setScalar(scalePulse);
      }

      renderer.render(scene, camera);
      raf = window.requestAnimationFrame(animate);
    };

    const onVisibilityChange = () => {
      if (disposed) return;
      if (document.hidden) {
        if (raf) {
          window.cancelAnimationFrame(raf);
          raf = 0;
        }
      } else {
        lastTime = performance.now();
        if (!raf) raf = window.requestAnimationFrame(animate);
      }
    };
    document.addEventListener("visibilitychange", onVisibilityChange);

    if (!document.hidden) {
      raf = window.requestAnimationFrame(animate);
    }

    return () => {
      disposed = true;
      document.removeEventListener("visibilitychange", onVisibilityChange);
      if (raf) window.cancelAnimationFrame(raf);
      resizeObserver.disconnect();
      if (backdropMode) {
        window.removeEventListener("pointermove", onPointerMove);
      } else {
        container.removeEventListener("pointermove", onPointerMove);
        container.removeEventListener("pointerdown", onPointerDown);
        window.removeEventListener("pointerup", onPointerUp);
        container.removeEventListener("pointerleave", onPointerLeave);
      }
      clearVrm();
      ringGeos.forEach((g) => g.dispose());
      ringMats.forEach((m) => m.dispose());
      beadMats.forEach((m) => m.dispose());
      wispGeo.dispose();
      wispMat.dispose();
      haloGeo.dispose();
      haloMat.dispose();
      moteGeo.dispose();
      moteMat.dispose();
      moteTex.dispose();
      veilGeo.dispose();
      veilMat.dispose();
      texIdle.dispose();
      texBlink.dispose();
      texSpeak.dispose();
      texDepth.dispose();
      renderer.dispose();
    };
  }, [compact, backdropMode, effectiveVrmVer, webglFailed]);

  const handleUploadFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setVrmBusy(true);
    setVrmError(null);
    try {
      await metisApi.uploadVrm(file);
      setLocalVrmVersion((v) => v + 1);
      onVrmChanged?.();
    } catch (err) {
      setVrmError(err instanceof Error ? err.message : "VRM upload failed.");
    } finally {
      setVrmBusy(false);
    }
  };

  const handleResetVrm = async () => {
    setVrmBusy(true);
    setVrmError(null);
    try {
      await metisApi.deleteVrm();
      setLocalVrmVersion((v) => v + 1);
      onVrmChanged?.();
    } catch (err) {
      setVrmError(err instanceof Error ? err.message : "Failed to remove VRM.");
    } finally {
      setVrmBusy(false);
    }
  };

  if (webglFailed) {
    return (
      <MetisPortraitStage
        mood={mood}
        statusLabel={statusLabel}
        compact={compact}
        backdropMode={backdropMode}
        getAudioEnergy={getAudioEnergy}
        className={className}
      />
    );
  }

  if (backdropMode) {
    return (
      <div className={`relative h-full w-full overflow-hidden ${className}`}>
        <div ref={containerRef} className="h-full w-full" />
      </div>
    );
  }

  const badgeText =
    statusLabel ||
    (mood === "speaking"
      ? "Speaking"
      : mood === "listening"
      ? "Listening"
      : mood === "thinking"
      ? "Thinking…"
      : mood === "sleeping"
      ? "Quiet Hours"
      : "Standby");

  return (
    <div
      className={`relative overflow-hidden rounded-xl border border-slate-800/80 bg-[#060a14] ${
        heightClass || (compact ? "h-[215px]" : "h-[295px]")
      } ${className}`}
    >
      <div
        ref={containerRef}
        className="h-full w-full cursor-grab active:cursor-grabbing"
      />

      {/* Top-left badge */}
      <div className="pointer-events-none absolute left-2.5 top-2 flex flex-wrap items-center gap-1.5">
        <span className="inline-flex items-center gap-1.5 rounded-full border border-slate-700/75 bg-slate-950/70 px-2 py-0.5 text-[10px] font-semibold tracking-wide text-slate-200 backdrop-blur">
          <span
            className={`h-1.5 w-1.5 rounded-full ${
              mood === "speaking"
                ? "bg-[#d4a853] animate-pulse"
                : mood === "listening"
                ? "bg-[#38bdf8] animate-pulse"
                : mood === "thinking"
                ? "bg-amber-300 animate-ping"
                : mood === "sleeping"
                ? "bg-slate-600"
                : "bg-emerald-400/85"
            }`}
          />
          {hasCustomVrm ? "3D VRM" : "Oracle"} · {badgeText}
        </span>
        {activeTtsEngine && (
          <span
            className={`rounded-full border px-2 py-0.5 text-[9.5px] font-semibold backdrop-blur ${
              activeTtsEngine === "orpheus"
                ? "border-emerald-500/45 bg-emerald-950/75 text-emerald-300"
                : "border-amber-500/35 bg-amber-950/70 text-amber-200"
            }`}
          >
            {activeTtsEngine === "orpheus" ? "Orpheus 5090" : "Kokoro CPU"}
          </span>
        )}
      </div>

      {/* Top-right controls */}
      <div className="absolute right-2 top-2 flex items-center gap-1">
        <input
          ref={fileInputRef}
          type="file"
          accept=".vrm,.glb"
          className="hidden"
          onChange={(e) => void handleUploadFile(e)}
        />
        <button
          type="button"
          disabled={vrmBusy}
          onClick={() => fileInputRef.current?.click()}
          title="Upload a custom 3D .vrm or .glb avatar"
          className="inline-flex items-center gap-1 rounded-md border border-slate-700/75 bg-slate-950/70 px-1.5 py-0.5 text-[10px] font-medium text-slate-300 backdrop-blur transition hover:border-amber-400/50 hover:text-amber-200 disabled:opacity-50"
        >
          <Upload className="h-3 w-3" />
          .vrm
        </button>
        {hasCustomVrm && (
          <button
            type="button"
            disabled={vrmBusy}
            onClick={() => void handleResetVrm()}
            title="Remove custom VRM and restore Oracle avatar"
            className="inline-flex items-center gap-1 rounded-md border border-slate-700/75 bg-slate-950/70 px-1.5 py-0.5 text-[10px] font-medium text-slate-300 backdrop-blur transition hover:border-rose-400/50 hover:text-rose-200 disabled:opacity-50"
          >
            <RotateCcw className="h-3 w-3" />
          </button>
        )}
        {onSwitchTo2D && (
          <button
            type="button"
            onClick={onSwitchTo2D}
            title="Switch to 2D Portrait mode"
            className="rounded-md border border-slate-700/75 bg-slate-950/70 px-1.5 py-0.5 text-[10px] font-semibold text-slate-300 backdrop-blur transition hover:border-cyan-400/50 hover:text-cyan-200"
          >
            2D
          </button>
        )}
      </div>

      {vrmError && (
        <div className="absolute inset-x-2 bottom-2 rounded-md border border-rose-500/40 bg-rose-950/85 px-2 py-1 text-[10px] text-rose-200 backdrop-blur">
          {vrmError}
        </div>
      )}
    </div>
  );
};

export const Metis3DStage = React.memo(Metis3DStageInner);
