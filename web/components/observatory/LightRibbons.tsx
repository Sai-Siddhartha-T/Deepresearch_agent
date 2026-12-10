"use client";

import { useMemo, useRef } from "react";
import { useFrame } from "@react-three/fiber";
import * as THREE from "three";
import { useCosmicFrame } from "./motion";

const colors = ["#e2e8f0", "#8b5cf6", "#38bdf8"];
const inputOffsets = [
  [0, 0],
  [-0.08, 0.1],
  [0.08, -0.1],
];
const coreOffsets = [
  [-0.12, -0.08],
  [0.06, 0.1],
  [0.18, 0.02],
];
const basePaths: [number, number, number][][] = [
  [
    [-0.5, -0.05, 0],
    [-0.26, 0.05, 0],
    [0, 0.11, 0],
    [0.26, 0.05, 0],
    [0.5, 0.02, 0],
  ],
  [
    [-0.5, 0.04, 0],
    [-0.26, 0.13, 0],
    [0, 0.02, 0],
    [0.25, -0.11, 0],
    [0.5, -0.03, 0],
  ],
  [
    [-0.5, -0.1, 0],
    [-0.25, -0.02, 0],
    [0, -0.12, 0],
    [0.25, -0.03, 0],
    [0.5, 0.06, 0],
  ],
];

function LightRibbon({ index }: { index: number }) {
  const frame = useCosmicFrame();
  const track = useRef<THREE.Group>(null);
  const packet = useRef<THREE.Mesh>(null);
  const material = useRef<THREE.MeshBasicMaterial>(null);
  const curve = useMemo(
    () =>
      new THREE.CatmullRomCurve3(
        basePaths[index].map((point) => new THREE.Vector3(...point)),
        false,
        "centripetal",
      ),
    [index],
  );
  const geometry = useMemo(
    () => new THREE.TubeGeometry(curve, 120, 0.0045, 5, false),
    [curve],
  );
  const direction = useMemo(() => new THREE.Vector3(), []);
  const start = useMemo(() => new THREE.Vector3(), []);
  const end = useMemo(() => new THREE.Vector3(), []);
  const positionX = useMemo(() => new THREE.Vector3(1, 0, 0), []);

  useFrame(() => {
    if (!track.current) return;
    const [inputOffsetX, inputOffsetY] = inputOffsets[index];
    const [coreOffsetX, coreOffsetY] = coreOffsets[index];
    start.set(
      frame.inputX + inputOffsetX,
      frame.inputY + inputOffsetY,
      -2.4 + index * 0.45,
    );
    end.set(
      frame.coreX + coreOffsetX,
      frame.coreY + coreOffsetY,
      -0.65 + index * 0.22,
    );
    direction.subVectors(end, start);
    const distance = Math.max(0.01, direction.length());
    track.current.position.copy(start).add(end).multiplyScalar(0.5);
    track.current.quaternion.setFromUnitVectors(
      positionX,
      direction.normalize(),
    );
    track.current.scale.set(distance, 1, 1);

    if (material.current)
      material.current.opacity =
        [0.11, 0.085, 0.07][index] +
        frame.typing * 0.08 +
        frame.focus * 0.2;
    if (packet.current) {
      const speed = 0.045 + frame.focus * 0.42 + frame.typing * 0.18;
      const t = (frame.time * speed + index * 0.31) % 1;
      curve.getPointAt(t, packet.current.position);
      packet.current.scale.setScalar(
        0.7 + frame.focus * 0.5 + frame.typing * 0.2,
      );
    }
  });

  return (
    <group ref={track}>
      <mesh geometry={geometry} frustumCulled={false}>
        <meshBasicMaterial
          ref={material}
          color={colors[index]}
          transparent
          opacity={[0.11, 0.085, 0.07][index]}
          blending={THREE.AdditiveBlending}
          toneMapped={false}
          depthWrite={false}
        />
      </mesh>
      <mesh ref={packet}>
        <sphereGeometry args={[0.018, 8, 8]} />
        <meshBasicMaterial
          color={colors[index]}
          toneMapped={false}
          transparent
          opacity={0.9}
        />
      </mesh>
    </group>
  );
}

export function LightRibbons() {
  return (
    <group>
      {[0, 1, 2].map((index) => (
        <LightRibbon key={index} index={index} />
      ))}
    </group>
  );
}
