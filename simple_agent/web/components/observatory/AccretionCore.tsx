"use client";

import { useMemo, useRef } from "react";
import { useFrame } from "@react-three/fiber";
import * as THREE from "three";
import { useCosmicFrame } from "./motion";

const diskVertexShader = /* glsl */ `
varying vec2 vPosition;
void main() {
  vPosition = position.xy;
  gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
}
`;

const diskFragmentShader = /* glsl */ `
uniform float uTime;
uniform float uEnergy;
uniform float uTyping;
uniform float uLayer;
varying vec2 vPosition;

float hash(vec2 p) {
  return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453);
}

float noise(vec2 p) {
  vec2 i = floor(p);
  vec2 f = fract(p);
  f = f * f * (3.0 - 2.0 * f);
  return mix(
    mix(hash(i), hash(i + vec2(1.0, 0.0)), f.x),
    mix(hash(i + vec2(0.0, 1.0)), hash(i + vec2(1.0, 1.0)), f.x),
    f.y
  );
}

void main() {
  float radius = length(vPosition);
  float outerRadius = mix(1.62, 1.92, uLayer);
  float innerFade = smoothstep(0.46, 0.66, radius);
  float outerFade = 1.0 - smoothstep(outerRadius - 0.22, outerRadius, radius);
  float angle = atan(vPosition.y, vPosition.x);
  float orbitSpeed = mix(3.6, 0.32, smoothstep(0.5, outerRadius, radius));
  float turbulence = noise(vec2(angle * 2.8 - uTime * 0.12, radius * 8.0));
  float spiral = sin(
    angle * 9.0 - uTime * orbitSpeed + turbulence * 4.8 + radius * 15.0
  );
  float filaments = smoothstep(-0.2, 0.92, spiral) * (0.32 + turbulence * 0.68);
  float radial = smoothstep(0.54, 0.72, radius);
  vec3 innerColor = vec3(0.68, 0.88, 1.0);
  vec3 violet = vec3(0.53, 0.22, 0.92);
  vec3 indigo = vec3(0.055, 0.075, 0.22);
  vec3 color = mix(innerColor, violet, smoothstep(0.62, 1.0, radius));
  color = mix(color, indigo, smoothstep(1.08, outerRadius, radius));
  color *= 0.38 + filaments * 1.15 + (1.0 - radial) * 0.5;
  color *= 1.0 + uEnergy * 0.72 + uTyping * 0.18;
  float opacity = innerFade * outerFade * (0.08 + filaments * 0.43);
  opacity *= mix(1.0, 0.42, uLayer);
  gl_FragColor = vec4(color, opacity);
}
`;

const photonVertexShader = /* glsl */ `
uniform float uTime;
varying vec3 vNormal;
varying vec3 vViewDirection;
varying vec3 vPosition;
void main() {
  vec4 viewPosition = modelViewMatrix * vec4(position, 1.0);
  vNormal = normalize(normalMatrix * normal);
  vViewDirection = normalize(-viewPosition.xyz);
  vPosition = position;
  gl_Position = projectionMatrix * viewPosition;
}
`;

const photonFragmentShader = /* glsl */ `
uniform float uTime;
uniform float uEnergy;
uniform float uTyping;
varying vec3 vNormal;
varying vec3 vViewDirection;
varying vec3 vPosition;
void main() {
  float fresnel = pow(
    1.0 - abs(dot(normalize(vNormal), normalize(vViewDirection))),
    1.65
  );
  float pulse = 0.78 + 0.22 * sin(uTime * 1.25);
  float shimmer = 0.5 + 0.5 * sin(vPosition.y * 18.0 + uTime * 1.8);
  vec3 violet = vec3(0.66, 0.25, 1.0);
  vec3 cyan = vec3(0.22, 0.78, 1.0);
  vec3 color = mix(violet, cyan, shimmer * 0.64);
  float intensity = (0.36 + fresnel * 2.2 + uEnergy * 0.9 + uTyping * 0.32) * pulse;
  gl_FragColor = vec4(color * intensity, clamp(0.26 + fresnel * 0.68, 0.0, 0.94));
}
`;

function makeJet(direction: 1 | -1) {
  const curve = new THREE.CatmullRomCurve3([
    new THREE.Vector3(0, 0, direction * 0.42),
    new THREE.Vector3(0.025, 0.01, direction * 0.78),
    new THREE.Vector3(-0.04, 0.035, direction * 1.18),
    new THREE.Vector3(0.035, 0.06, direction * 1.62),
  ]);
  return new THREE.TubeGeometry(curve, 36, 0.012, 5, false);
}

export function AccretionCore() {
  const frame = useCosmicFrame();
  const root = useRef<THREE.Group>(null);
  const diskUniforms = useMemo(
    () => ({
      uTime: { value: 0 },
      uEnergy: { value: 0 },
      uTyping: { value: 0 },
      uLayer: { value: 0 },
    }),
    [],
  );
  const outerDiskUniforms = useMemo(
    () => ({
      uTime: { value: 0 },
      uEnergy: { value: 0 },
      uTyping: { value: 0 },
      uLayer: { value: 1 },
    }),
    [],
  );
  const photonUniforms = useMemo(
    () => ({
      uTime: { value: 0 },
      uEnergy: { value: 0 },
      uTyping: { value: 0 },
    }),
    [],
  );
  const upperJet = useMemo(() => makeJet(1), []);
  const lowerJet = useMemo(() => makeJet(-1), []);

  useFrame(() => {
    diskUniforms.uTime.value = frame.time;
    diskUniforms.uEnergy.value = frame.focus;
    diskUniforms.uTyping.value = frame.typing;
    outerDiskUniforms.uTime.value = frame.time;
    outerDiskUniforms.uEnergy.value = frame.focus;
    outerDiskUniforms.uTyping.value = frame.typing;
    photonUniforms.uTime.value = frame.time;
    photonUniforms.uEnergy.value = frame.focus;
    photonUniforms.uTyping.value = frame.typing;

    if (!root.current) return;
    root.current.position.set(frame.coreX, frame.coreY, 0);
    root.current.scale.setScalar(frame.objectScale);
    root.current.rotation.set(
      0.38 + Math.sin(frame.time * 0.12) * 0.015,
      Math.sin(frame.time * 0.09) * 0.025,
      frame.time * (0.025 + frame.focus * 0.09),
    );
  });

  return (
    <group ref={root}>
      <mesh position={[0, 0, -0.035]}>
        <planeGeometry args={[4.2, 4.2]} />
        <shaderMaterial
          uniforms={outerDiskUniforms}
          vertexShader={diskVertexShader}
          fragmentShader={diskFragmentShader}
          transparent
          depthWrite={false}
          side={THREE.DoubleSide}
          blending={THREE.AdditiveBlending}
          toneMapped={false}
        />
      </mesh>
      <mesh>
        <planeGeometry args={[3.6, 3.6]} />
        <shaderMaterial
          uniforms={diskUniforms}
          vertexShader={diskVertexShader}
          fragmentShader={diskFragmentShader}
          transparent
          depthWrite={false}
          side={THREE.DoubleSide}
          blending={THREE.AdditiveBlending}
          toneMapped={false}
        />
      </mesh>
      <mesh geometry={upperJet}>
        <meshBasicMaterial
          color="#8b5cf6"
          transparent
          opacity={0.14}
          blending={THREE.AdditiveBlending}
          depthWrite={false}
          toneMapped={false}
        />
      </mesh>
      <mesh geometry={lowerJet}>
        <meshBasicMaterial
          color="#38bdf8"
          transparent
          opacity={0.1}
          blending={THREE.AdditiveBlending}
          depthWrite={false}
          toneMapped={false}
        />
      </mesh>
      <mesh>
        <sphereGeometry args={[0.49, 48, 48]} />
        <meshBasicMaterial color="#020205" toneMapped={false} />
      </mesh>
      <mesh>
        <torusGeometry args={[0.515, 0.018, 12, 144]} />
        <shaderMaterial
          uniforms={photonUniforms}
          vertexShader={photonVertexShader}
          fragmentShader={photonFragmentShader}
          transparent
          depthWrite={false}
          side={THREE.DoubleSide}
          blending={THREE.AdditiveBlending}
          toneMapped={false}
        />
      </mesh>
      <mesh rotation={[0.3, 0, 0.18]} position={[0, 0, -0.1]}>
        <torusGeometry args={[1.12, 0.006, 5, 144]} />
        <meshBasicMaterial
          color="#7352b8"
          transparent
          opacity={0.16}
          blending={THREE.AdditiveBlending}
          depthWrite={false}
          toneMapped={false}
        />
      </mesh>
    </group>
  );
}
