"use client";

import { useEffect, useRef, useState } from "react";
import * as THREE from "three";

const columns = 172;
const rows = 82;
const peaks = [
  // Horizontal position, depth, height and footprint of each summit (biased right).
  [0.79, 0.44, 0.65, 0.22, 0.39],
  [0.99, 0.31, 0.47, 0.25, 0.48],
  [0.58, 0.37, 0.35, 0.23, 0.41],
  [0.71, 0.68, 0.26, 0.22, 0.37],
  [1.13, 0.76, 0.36, 0.25, 0.45],
  [0.38, 0.56, 0.16, 0.23, 0.5],
];

function elevation(x: number, z: number) {
  const offsetX =
    x + 0.022 * Math.sin(z * 10 + x * 14) + 0.009 * Math.cos(x * 37 - z * 13);
  const offsetZ = z + 0.034 * Math.sin(x * 17 + z * 5);
  let height = 0;
  for (const [cx, cz, amplitude, sx, sz] of peaks) {
    const distance = Math.hypot((offsetX - cx) / sx, (offsetZ - cz) / sz);
    const summit = amplitude * Math.exp(-Math.pow(distance, 1.38) * 1.72);
    height = Math.max(height, summit) + Math.min(height, summit) * 0.14;
  }
  return (
    height *
    (1 + 0.055 * Math.cos(x * 47 + z * 17) + 0.027 * Math.sin(z * 31 - x * 91))
  );
}

function makeField() {
  return Array.from({ length: rows }, (_, r) => {
    const z = r / (rows - 1);
    return Array.from({ length: columns }, (_, c) => {
      const x = -0.13 + (c / (columns - 1)) * 1.36;
      return { x, z, height: elevation(x, z) };
    });
  });
}

function paint2D(
  ctx: CanvasRenderingContext2D,
  field: ReturnType<typeof makeField>,
  w: number,
  h: number,
  viewX: number,
  viewY: number,
) {
  ctx.clearRect(0, 0, w, h);
  const haze = ctx.createRadialGradient(
    w * 0.8,
    h * 0.55,
    0,
    w * 0.8,
    h * 0.55,
    Math.max(w * 0.42, h * 0.65),
  );
  haze.addColorStop(0, "rgba(108,68,195,.30)");
  haze.addColorStop(0.57, "rgba(76,49,137,.13)");
  haze.addColorStop(1, "rgba(76,49,137,0)");
  ctx.fillStyle = haze;
  ctx.fillRect(0, 0, w, h);

  for (let i = 1; i <= 66; i++) {
    const x = (i * 0.754877666) % 1;
    const y = (i * 0.569840291) % 1;
    ctx.fillStyle = `rgba(212,204,255,${0.16 + ((i * 0.31) % 0.5)})`;
    ctx.beginPath();
    ctx.arc(
      x * w + viewX * 2,
      y * h * 0.84 + viewY,
      i % 9 === 0 ? 1 : 0.6,
      0,
      Math.PI * 2,
    );
    ctx.fill();
  }

  // The far-to-near order hides contours on the far side of each ridge.
  const project = (point: (typeof field)[number][number]) => ({
    x: w * point.x + viewX * (point.z - 0.45) * 19,
    y:
      h * (0.55 + point.z * 0.55 - point.height) +
      viewY * (point.z - 0.45) * 10,
  });
  const skyline = new Float32Array(columns).fill(h * 2);
  const skylineX = new Float32Array(columns);
  const silhouette = new Path2D();
  for (let r = 0; r < rows; r++) {
    const line = field[r];
    const z = line[0].z;
    ctx.beginPath();
    for (let c = 0; c < columns; c++) {
      const p = project(line[c]);
      if (p.y < skyline[c]) {
        skyline[c] = p.y;
        skylineX[c] = p.x;
      }
      if (c === 0) ctx.moveTo(p.x, p.y);
      else ctx.lineTo(p.x, p.y);
    }
    ctx.lineTo(w + 64, h + 12);
    ctx.lineTo(-64, h + 12);
    ctx.closePath();
    const depth = Math.round(13 * (1 - z));
    ctx.fillStyle = `rgb(${21 + depth},${18 + depth},${35 + depth * 2})`;
    ctx.fill();

    // Altitude and slope tint the topographic lines, bringing out the peaks.
    const light = ctx.createLinearGradient(w * 0.22, 0, w * 1.12, 0);
    const brightness = 0.37 + 0.34 * Math.sin(z * Math.PI);
    light.addColorStop(0, "rgba(125,104,186,.12)");
    light.addColorStop(0.32, `rgba(158,133,220,${brightness * 0.69})`);
    light.addColorStop(0.59, `rgba(207,177,255,${brightness})`);
    light.addColorStop(0.77, `rgba(156,123,226,${brightness * 0.9})`);
    light.addColorStop(1, "rgba(128,107,197,.39)");
    ctx.strokeStyle = light;
    ctx.lineWidth = r % 8 === 0 ? 1.13 : 0.76;
    ctx.stroke();

    if (r === 0) continue;
    ctx.strokeStyle = "rgba(173,143,229,.16)";
    ctx.lineWidth = 0.65;
    ctx.beginPath();
    for (let c = 0; c < columns; c += 3) {
      const back = project(field[r - 1][c]);
      const front = project(line[c]);
      if (front.y < back.y) continue;
      ctx.moveTo(back.x, back.y);
      ctx.lineTo(front.x, front.y);
    }
    ctx.stroke();
  }
  silhouette.moveTo(skylineX[0], skyline[0]);
  for (let c = 1; c < columns; c++) {
    silhouette.lineTo(skylineX[c], skyline[c]);
  }
  ctx.save();
  ctx.strokeStyle = "rgba(192,155,255,.58)";
  ctx.lineWidth = 1;
  ctx.shadowColor = "#a36aff";
  ctx.shadowBlur = 9;
  ctx.stroke(silhouette);
  ctx.restore();
  const fade = ctx.createLinearGradient(0, 0, w * 0.72, 0);
  fade.addColorStop(0, "#101018");
  fade.addColorStop(0.33, "rgba(16,16,24,.94)");
  fade.addColorStop(0.72, "rgba(16,16,24,.47)");
  fade.addColorStop(1, "rgba(16,16,24,0)");
  ctx.fillStyle = fade;
  ctx.fillRect(0, 0, w, h);
}

const TERRAIN_VERT = /* glsl */ `
  varying float vElev;
  varying float vDepth;
  varying float vRight;
  varying vec3 vNormalDir;
  varying vec3 vWorldPos;

  void main() {
    vec4 world = modelMatrix * vec4(position, 1.0);
    vWorldPos = world.xyz;
    vElev = position.y;
    vRight = clamp((position.x + 8.0) / 16.0, 0.0, 1.0);
    vDepth = clamp((position.z + 4.75) / 9.5, 0.0, 1.0);
    vNormalDir = normalize(mat3(modelMatrix) * normal);
    gl_Position = projectionMatrix * viewMatrix * world;
  }
`;

const TERRAIN_FRAG = /* glsl */ `
  varying float vElev;
  varying float vDepth;
  varying float vRight;
  varying vec3 vNormalDir;
  varying vec3 vWorldPos;

  float contourLine(float value, float scale, float width) {
    float scaled = value * scale;
    float fw = max(fwidth(scaled), 0.0001);
    float dist = abs(fract(scaled - 0.5) - 0.5) / fw;
    return 1.0 - smoothstep(0.0, width, dist);
  }

  void main() {
    vec3 surface = vec3(0.0627, 0.0627, 0.0941); // #101018
    vec3 valley = vec3(0.082, 0.071, 0.137);    // #151223
    vec3 midSlope = vec3(0.133, 0.114, 0.227);  // #221d3a
    vec3 ridge = vec3(0.192, 0.153, 0.341);     // #312757

    float hNorm = clamp(vElev / 2.35, 0.0, 1.0);
    vec3 base = mix(valley, midSlope, smoothstep(0.04, 0.48, hNorm));
    base = mix(base, ridge, smoothstep(0.45, 0.96, hNorm));

    // Directional key light from upper-right to sculpt ridge faces.
    vec3 lightDir = normalize(vec3(0.62, 0.72, 0.32));
    float diff = max(dot(vNormalDir, lightDir), 0.0);
    base += vec3(0.09, 0.065, 0.16) * diff * (0.35 + 0.65 * hNorm);

    // Fine minor and major lavender topographic contours (USGS-inspired spacing).
    float minorC = contourLine(vElev, 8.5, 1.15);
    float majorC = contourLine(vElev, 1.7, 1.45);
    float ridgeGlow = smoothstep(0.28, 0.95, hNorm) * smoothstep(0.18, 0.78, vRight);

    vec3 minorColor = vec3(0.619, 0.522, 0.863); // #9e85dc
    vec3 majorColor = vec3(0.812, 0.694, 1.0);   // #cfb1ff

    vec3 color = mix(base, minorColor, minorC * (0.18 + 0.34 * ridgeGlow));
    color = mix(color, majorColor, majorC * (0.32 + 0.56 * ridgeGlow));

    // Subtle longitudinal grid lines across ridges for layered depth.
    float crossLine = contourLine(vWorldPos.x, 1.1, 0.95);
    color = mix(color, minorColor, crossLine * 0.07 * (0.2 + 0.8 * hNorm));

    // Restrained exponential fog + quiet left-side fade behind composer/copy.
    float dist = length(cameraPosition - vWorldPos);
    float fog = 1.0 - exp(-pow(max(0.0, dist - 7.5) * 0.095, 2.0));
    float farFade = smoothstep(0.0, 0.16, vDepth) * (1.0 - smoothstep(0.88, 1.0, vDepth) * 0.65);
    float quietLeft = smoothstep(0.08, 0.48, vRight);

    vec3 finalColor = mix(surface, color, farFade * quietLeft);
    finalColor = mix(finalColor, surface, clamp(fog, 0.0, 0.92));

    gl_FragColor = vec4(finalColor, 1.0);
  }
`;

export default function Terrain({ motionEnabled }: { motionEnabled: boolean }) {
  const [fallback2D, setFallback2D] = useState(false);
  const hostRef = useRef<HTMLDivElement>(null);
  const canvas2DRef = useRef<HTMLCanvasElement>(null);

  // Three.js WebGL path (with automatic fallback to 2D canvas if WebGL is unavailable).
  useEffect(() => {
    if (fallback2D) return;
    const host = hostRef.current;
    if (!host) return;

    const canvas = document.createElement("canvas");
    const context = canvas.getContext("webgl2", {
      alpha: true,
      antialias: true,
      powerPreference: "low-power",
    });
    if (!context) {
      setFallback2D(true);
      return;
    }

    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({
        canvas,
        context,
        alpha: true,
        antialias: true,
        powerPreference: "low-power",
      });
    } catch {
      setFallback2D(true);
      return;
    }

    const gl = renderer.getContext();
    if (!gl) {
      renderer.dispose();
      setFallback2D(true);
      return;
    }

    canvas.setAttribute("aria-hidden", "true");
    canvas.style.position = "absolute";
    canvas.style.inset = "0";
    canvas.style.width = "100%";
    canvas.style.height = "100%";
    canvas.style.pointerEvents = "none";
    host.appendChild(canvas);

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(35, 1, 0.1, 60);
    const basePos = new THREE.Vector3(-1.3, 3.45, 8.7);
    const baseLook = new THREE.Vector3(1.55, 0.65, -0.35);
    camera.position.copy(basePos);
    camera.lookAt(baseLook);

    const isMobile = host.getBoundingClientRect().width <= 720;
    const segX = isMobile ? 96 : 160;
    const segZ = isMobile ? 56 : 88;
    const planeW = 16;
    const planeD = 9.5;
    const geometry = new THREE.PlaneGeometry(planeW, planeD, segX, segZ);
    geometry.rotateX(-Math.PI / 2);

    const pos = geometry.attributes.position;
    for (let i = 0; i < pos.count; i++) {
      const vx = pos.getX(i);
      const vz = pos.getZ(i);
      const u = -0.13 + ((vx + planeW * 0.5) / planeW) * 1.36;
      const v = (vz + planeD * 0.5) / planeD;
      const h = elevation(u, v) * 3.4;
      pos.setY(i, h);
    }
    geometry.computeVertexNormals();

    const material = new THREE.ShaderMaterial({
      vertexShader: TERRAIN_VERT,
      fragmentShader: TERRAIN_FRAG,
      transparent: false,
    });
    const mesh = new THREE.Mesh(geometry, material);
    scene.add(mesh);

    // Subtle deterministic starfield in the upper-right sky.
    const starCount = 66;
    const starPositions = new Float32Array(starCount * 3);
    for (let i = 1; i <= starCount; i++) {
      const sx = ((i * 0.754877666) % 1) * 15 - 5.5;
      const sy = 1.6 + ((i * 0.569840291) % 1) * 2.8;
      const sz = -4.8 - ((i * 0.31) % 1) * 2.5;
      starPositions[(i - 1) * 3] = sx;
      starPositions[(i - 1) * 3 + 1] = sy;
      starPositions[(i - 1) * 3 + 2] = sz;
    }
    const starGeom = new THREE.BufferGeometry();
    starGeom.setAttribute("position", new THREE.BufferAttribute(starPositions, 3));
    const starMat = new THREE.PointsMaterial({
      color: 0xd4ccff,
      size: 0.06,
      transparent: true,
      opacity: 0.45,
      sizeAttenuation: true,
    });
    const stars = new THREE.Points(starGeom, starMat);
    scene.add(stars);

    const preference = window.matchMedia("(prefers-reduced-motion: reduce)");
    let width = 0;
    let height = 0;
    let frame = 0;
    let x = 0;
    let y = 0;
    let targetX = 0;
    let targetY = 0;
    let inView = false;

    function render() {
      frame = 0;
      x += (targetX - x) * 0.16;
      y += (targetY - y) * 0.16;
      if (width && height) {
        camera.position.set(
          basePos.x + x * 0.48,
          basePos.y - y * 0.24,
          basePos.z + x * 0.12,
        );
        camera.lookAt(baseLook.x + x * 0.18, baseLook.y - y * 0.08, baseLook.z);
        renderer.render(scene, camera);
      }
      if (Math.abs(x - targetX) + Math.abs(y - targetY) > 0.004) {
        schedule();
      }
    }

    function schedule() {
      if (!frame && inView && !document.hidden) {
        frame = window.requestAnimationFrame(render);
      }
    }

    function resize() {
      const rect = host!.getBoundingClientRect();
      width = rect.width;
      height = rect.height;
      if (!width || !height) return;
      const dpr = Math.min(
        window.devicePixelRatio || 1,
        width <= 720 ? 1.25 : 2,
      );
      renderer.setPixelRatio(dpr);
      renderer.setSize(width, height, false);
      camera.aspect = width / height;
      camera.updateProjectionMatrix();
      schedule();
    }

    function move(event: PointerEvent) {
      if (!inView || document.hidden || !motionEnabled || preference.matches) {
        return;
      }
      if (event.pointerType === "touch") return;
      const rect = host!.getBoundingClientRect();
      if (
        event.clientY < rect.top ||
        event.clientY > rect.bottom ||
        event.clientX < rect.left ||
        event.clientX > rect.right
      ) {
        if (targetX || targetY) reset();
        return;
      }
      targetX = (2 * (event.clientX - rect.left)) / Math.max(1, rect.width) - 1;
      targetY = (2 * (event.clientY - rect.top)) / Math.max(1, rect.height) - 1;
      schedule();
    }

    function reset() {
      targetX = 0;
      targetY = 0;
      if (preference.matches || !motionEnabled) {
        x = 0;
        y = 0;
      }
      schedule();
    }

    function visibilityChanged() {
      if (inView && !document.hidden) {
        schedule();
        return;
      }
      window.cancelAnimationFrame(frame);
      frame = 0;
      x = y = targetX = targetY = 0;
    }

    function onContextLost(event: Event) {
      event.preventDefault();
      setFallback2D(true);
    }

    canvas.addEventListener("webglcontextlost", onContextLost);
    const intersection = new IntersectionObserver(([entry]) => {
      inView = entry.isIntersecting;
      visibilityChanged();
    });
    intersection.observe(host);
    const observer = new ResizeObserver(resize);
    observer.observe(host);
    resize();
    window.addEventListener("pointermove", move, { passive: true });
    window.addEventListener("blur", reset);
    document.addEventListener("visibilitychange", visibilityChanged);
    preference.addEventListener("change", reset);

    return () => {
      observer.disconnect();
      intersection.disconnect();
      window.cancelAnimationFrame(frame);
      window.removeEventListener("pointermove", move);
      window.removeEventListener("blur", reset);
      document.removeEventListener("visibilitychange", visibilityChanged);
      preference.removeEventListener("change", reset);
      canvas.removeEventListener("webglcontextlost", onContextLost);
      geometry.dispose();
      material.dispose();
      starGeom.dispose();
      starMat.dispose();
      renderer.dispose();
      if (canvas.parentNode === host) {
        host.removeChild(canvas);
      }
    };
  }, [fallback2D, motionEnabled]);

  // 2D Canvas fallback path when WebGL is unavailable or context is lost.
  useEffect(() => {
    if (!fallback2D) return;
    const canvas = canvas2DRef.current;
    const ctx = canvas?.getContext("2d");
    if (!canvas || !ctx) return;
    const field = makeField();
    const preference = window.matchMedia("(prefers-reduced-motion: reduce)");
    let width = 0;
    let height = 0;
    let frame = 0;
    let x = 0;
    let y = 0;
    let targetX = 0;
    let targetY = 0;
    let inView = false;

    function render() {
      frame = 0;
      x += (targetX - x) * 0.18;
      y += (targetY - y) * 0.18;
      if (width && height) paint2D(ctx!, field, width, height, x, y);
      if (Math.abs(x - targetX) + Math.abs(y - targetY) > 0.012) schedule();
    }
    function schedule() {
      if (!frame && inView && !document.hidden)
        frame = window.requestAnimationFrame(render);
    }
    function resize() {
      const rect = canvas!.getBoundingClientRect();
      width = rect.width;
      height = rect.height;
      const scale = Math.min(
        window.devicePixelRatio || 1,
        width <= 720 ? 1.25 : 2,
      );
      canvas!.width = Math.round(width * scale);
      canvas!.height = Math.round(height * scale);
      ctx!.setTransform(scale, 0, 0, scale, 0, 0);
      schedule();
    }
    function move(event: PointerEvent) {
      if (!inView || document.hidden || !motionEnabled || preference.matches)
        return;
      if (event.pointerType === "touch") return;
      const rect = canvas!.getBoundingClientRect();
      if (
        event.clientY < rect.top ||
        event.clientY > rect.bottom ||
        event.clientX < rect.left ||
        event.clientX > rect.right
      ) {
        if (targetX || targetY) reset();
        return;
      }
      targetX = (2 * (event.clientX - rect.left)) / Math.max(1, rect.width) - 1;
      targetY = (2 * (event.clientY - rect.top)) / Math.max(1, rect.height) - 1;
      schedule();
    }
    function reset() {
      targetX = 0;
      targetY = 0;
      if (preference.matches || !motionEnabled) {
        x = 0;
        y = 0;
      }
      schedule();
    }
    function visibilityChanged() {
      if (inView && !document.hidden) {
        schedule();
        return;
      }
      window.cancelAnimationFrame(frame);
      frame = 0;
      x = y = targetX = targetY = 0;
    }
    const intersection = new IntersectionObserver(([entry]) => {
      inView = entry.isIntersecting;
      visibilityChanged();
    });
    intersection.observe(canvas);
    const observer = new ResizeObserver(resize);
    observer.observe(canvas);
    resize();
    window.addEventListener("pointermove", move, { passive: true });
    window.addEventListener("blur", reset);
    document.addEventListener("visibilitychange", visibilityChanged);
    preference.addEventListener("change", reset);
    return () => {
      observer.disconnect();
      intersection.disconnect();
      window.cancelAnimationFrame(frame);
      window.removeEventListener("pointermove", move);
      window.removeEventListener("blur", reset);
      document.removeEventListener("visibilitychange", visibilityChanged);
      preference.removeEventListener("change", reset);
    };
  }, [fallback2D, motionEnabled]);

  return (
    <div
      ref={hostRef}
      aria-hidden="true"
      data-terrain-mode={fallback2D ? "2d-fallback" : "webgl-3d"}
      style={{
        position: "absolute",
        inset: 0,
        width: "100%",
        height: "100%",
        pointerEvents: "none",
        zIndex: -2,
        background: "radial-gradient(ellipse at 82% 55%, #272039, #101018 68%)",
      }}
    >
      {fallback2D && (
        <canvas
          ref={canvas2DRef}
          aria-hidden="true"
          style={{
            position: "absolute",
            inset: 0,
            width: "100%",
            height: "100%",
            pointerEvents: "none",
          }}
        />
      )}
    </div>
  );
}
