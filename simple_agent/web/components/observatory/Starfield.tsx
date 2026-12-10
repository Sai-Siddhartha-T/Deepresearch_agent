"use client";

import { useLayoutEffect, useMemo, useRef } from "react";
import { useFrame } from "@react-three/fiber";
import * as THREE from "three";
import { useCosmicFrame } from "./motion";

const COUNT = 440;

function random(index: number, offset: number) {
  const value = Math.sin(index * 127.1 + offset * 311.7) * 43758.5453;
  return value - Math.floor(value);
}

export function Starfield() {
  const frame = useCosmicFrame();
  const mesh = useRef<THREE.InstancedMesh>(null);
  const dummy = useMemo(() => new THREE.Object3D(), []);
  const stars = useMemo(
    () =>
      Array.from({ length: COUNT }, (_, index) => ({
        x: random(index, 1) * 2 - 1,
        y: random(index, 2) * 2 - 1,
        depth: random(index, 3),
        phase: random(index, 4) * Math.PI * 2,
        size: 0.006 + random(index, 5) * 0.014,
      })),
    [],
  );

  useLayoutEffect(() => {
    const instances = mesh.current;
    if (!instances) return;
    const color = new THREE.Color();
    stars.forEach((star, index) => {
      const tint = star.depth > 0.82 ? "#dff7ff" : "#b9c3d7";
      instances.setColorAt(
        index,
        color.set(tint).multiplyScalar(0.18 + star.depth * 0.42),
      );
    });
    if (instances.instanceColor) instances.instanceColor.needsUpdate = true;
  }, [stars]);

  useFrame(() => {
    const instances = mesh.current;
    if (!instances) return;
    stars.forEach((star, index) => {
      let x =
        star.x * frame.width * 0.56 +
        Math.sin(frame.time * 0.08 + star.phase) * 0.035 +
        frame.pointerX * (1 - star.depth) * 0.11;
      let y =
        star.y * frame.height * 0.56 +
        Math.cos(frame.time * 0.07 + star.phase) * 0.025 +
        frame.pointerY * (1 - star.depth) * 0.09;
      const distance = Math.hypot(x - frame.inputX, y - frame.inputY);
      const gather =
        frame.typing *
        Math.exp(-distance / Math.max(0.1, frame.width * 0.22)) *
        0.2;
      x = THREE.MathUtils.lerp(x, frame.inputX, gather);
      y = THREE.MathUtils.lerp(y, frame.inputY, gather);
      const sparkle = 0.82 + Math.sin(frame.time * 0.65 + star.phase) * 0.18;
      dummy.position.set(x, y, -2.8 - star.depth * 13);
      dummy.scale.setScalar(star.size * sparkle * (1 + frame.focus * 0.16));
      dummy.updateMatrix();
      instances.setMatrixAt(index, dummy.matrix);
    });
    instances.instanceMatrix.needsUpdate = true;
  });

  return (
    <instancedMesh
      ref={mesh}
      args={[undefined, undefined, COUNT]}
      frustumCulled={false}
    >
      <sphereGeometry args={[1, 5, 5]} />
      <meshBasicMaterial
        color="#dbe4f3"
        transparent
        opacity={0.62}
        toneMapped={false}
        depthWrite={false}
      />
    </instancedMesh>
  );
}
