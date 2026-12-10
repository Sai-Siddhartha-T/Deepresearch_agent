"use client";

import {
  Component,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { Bloom, EffectComposer } from "@react-three/postprocessing";
import type { BloomEffect } from "postprocessing";
import * as THREE from "three";
import { vertexShader, fragmentShader } from "./NebulaBackdrop";
import { AccretionCore } from "./AccretionCore";
import { LightRibbons } from "./LightRibbons";
import { Starfield } from "./Starfield";
import {
  CosmicMotionContext,
  sceneFov,
  type CosmicFrame,
  type ObservatoryStatus,
} from "./motion";

interface CosmicCanvasProps {
  status: ObservatoryStatus;
  motion: boolean;
  stroke: number;
}

interface CosmicSceneProps extends CosmicCanvasProps {
  onReady: () => void;
}

class SceneBoundary extends Component<
  { children: ReactNode },
  { failed: boolean }
> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  render() {
    return this.state.failed ? null : this.props.children;
  }
}

function CosmicScene({ status, motion, stroke, onReady }: CosmicSceneProps) {
  const bloom = useRef<BloomEffect>(null);
  const pointer = useRef({ x: 0, y: 0 });
  const input = useRef({ x: -0.15, y: -0.04 });
  const scrollTarget = useRef(0);
  const previousStroke = useRef(stroke);
  const readyFrames = useRef(0);
  const uniforms = useMemo(() => ({ time: { value: 0 } }), []);
  const frame = useMemo<CosmicFrame>(
    () => ({
      time: 0,
      focus: 0,
      typing: 0,
      pulse: 0,
      scroll: 0,
      width: 10,
      height: 6,
      inputX: -1.5,
      inputY: -0.24,
      pointerX: 0,
      pointerY: 0,
      coreX: 1.7,
      coreY: 0,
      objectScale: 1,
    }),
    [],
  );
  const { camera, size, viewport, invalidate } = useThree();

  useEffect(() => {
    const composer = document.querySelector(".composer");
    const measure = () => {
      const rect = composer?.getBoundingClientRect();
      input.current = rect
        ? {
            x: (rect.left + rect.width / 2) / Math.max(1, size.width) - 0.5,
            y: 0.5 - (rect.top + rect.height / 2) / Math.max(1, size.height),
          }
        : { x: -0.15, y: -0.04 };
      invalidate();
    };
    const onScroll = () => {
      scrollTarget.current = Math.min(
        1,
        window.scrollY / Math.max(1, window.innerHeight),
      );
      measure();
    };
    const onPointerMove = (event: PointerEvent) => {
      pointer.current = {
        x: event.clientX / Math.max(1, size.width) - 0.5,
        y: 0.5 - event.clientY / Math.max(1, size.height),
      };
    };
    measure();
    onScroll();
    const observer = new ResizeObserver(measure);
    if (composer) observer.observe(composer);
    window.addEventListener("resize", measure, { passive: true });
    window.addEventListener("scroll", onScroll, { passive: true });
    if (motion)
      window.addEventListener("pointermove", onPointerMove, { passive: true });
    return () => {
      observer.disconnect();
      window.removeEventListener("resize", measure);
      window.removeEventListener("scroll", onScroll);
      window.removeEventListener("pointermove", onPointerMove);
    };
  }, [invalidate, motion, size.height, size.width]);

  useFrame((_, delta) => {
    const dt = Math.min(delta, 1 / 30);
    const perspective =
      camera instanceof THREE.PerspectiveCamera ? camera : null;
    if (perspective) {
      const fov = sceneFov(size.width);
      if (perspective.fov !== fov) {
        perspective.fov = fov;
        perspective.updateProjectionMatrix();
      }
    }

    const aspect = viewport.width / Math.max(0.001, viewport.height);
    const portraitPullback = Math.max(0, 1.25 - aspect) * 1.1;
    const restingDistance = 8.5 + portraitPullback;

    if (motion) {
      frame.time += dt;
      frame.focus = THREE.MathUtils.damp(
        frame.focus,
        status === "researching" ? 1 : 0,
        2.8,
        dt,
      );
      frame.typing = THREE.MathUtils.damp(
        frame.typing,
        status === "typing" ? 1 : 0,
        5,
        dt,
      );
      frame.pulse =
        previousStroke.current !== stroke
          ? 1
          : frame.pulse * Math.exp(-dt * 2.8);
      frame.scroll = THREE.MathUtils.damp(
        frame.scroll,
        scrollTarget.current,
        2.2,
        dt,
      );
      frame.pointerX = THREE.MathUtils.damp(
        frame.pointerX,
        pointer.current.x,
        2.2,
        dt,
      );
      frame.pointerY = THREE.MathUtils.damp(
        frame.pointerY,
        pointer.current.y,
        2.2,
        dt,
      );
      camera.position.x = THREE.MathUtils.damp(
        camera.position.x,
        frame.pointerX * 0.22,
        2.4,
        dt,
      );
      camera.position.y = THREE.MathUtils.damp(
        camera.position.y,
        frame.pointerY * 0.16 - frame.scroll * 0.16,
        2.4,
        dt,
      );
      camera.position.z = THREE.MathUtils.damp(
        camera.position.z,
        restingDistance - frame.focus * 0.48 + frame.scroll * 0.35,
        2,
        dt,
      );
    }
    previousStroke.current = stroke;
    camera.lookAt(0, 0, 0);

    const currentViewport = viewport.getCurrentViewport(
      camera,
      new THREE.Vector3(0, 0, 0),
    );
    frame.width = currentViewport.width;
    frame.height = currentViewport.height;
    frame.inputX = input.current.x * frame.width;
    frame.inputY = input.current.y * frame.height;
    frame.coreX = frame.width * (aspect > 1 ? 0.17 : 0.035);
    frame.coreY = -frame.height * frame.scroll * 0.1;
    frame.objectScale = THREE.MathUtils.clamp(
      Math.min(frame.width * 0.19, frame.height * 0.18),
      0.62,
      1.22,
    );
    uniforms.time.value = frame.time;
    if (bloom.current)
      bloom.current.intensity =
        0.1 + frame.focus * 0.62 + frame.typing * 0.12;
    if (readyFrames.current < 1) {
      readyFrames.current += 1;
      if (readyFrames.current === 1) onReady();
    }
  });

  return (
    <CosmicMotionContext.Provider value={frame}>
      <mesh frustumCulled={false} renderOrder={-100}>
        <planeGeometry args={[2, 2]} />
        <shaderMaterial
          uniforms={uniforms}
          vertexShader={vertexShader}
          fragmentShader={fragmentShader}
          depthWrite={false}
          depthTest={false}
        />
      </mesh>
      <Starfield />
      <LightRibbons />
      <AccretionCore />
      <EffectComposer multisampling={0}>
        <Bloom
          ref={bloom}
          luminanceThreshold={1.12}
          intensity={0.1}
          mipmapBlur
          resolutionScale={0.42}
        />
      </EffectComposer>
    </CosmicMotionContext.Provider>
  );
}

export function CosmicCanvas({
  status,
  motion,
  stroke,
}: CosmicCanvasProps) {
  const [webglAvailable, setWebglAvailable] = useState(false);
  const [visible, setVisible] = useState(true);
  const [sceneReady, setSceneReady] = useState(false);
  const markSceneReady = useCallback(() => setSceneReady(true), []);

  useEffect(() => {
    const probe = document.createElement("canvas");
    try {
      const context = probe.getContext("webgl2", {
        alpha: true,
        antialias: false,
        powerPreference: "low-power",
      });
      setWebglAvailable(Boolean(context));
      context?.getExtension("WEBGL_lose_context")?.loseContext();
    } catch {
      setWebglAvailable(false);
    }
    const updateVisibility = () => setVisible(!document.hidden);
    updateVisibility();
    document.addEventListener("visibilitychange", updateVisibility);
    return () =>
      document.removeEventListener("visibilitychange", updateVisibility);
  }, []);

  return (
    <div className="cosmic-scene-layer" aria-hidden="true">
      <div
        className={`cosmic-fallback${sceneReady ? " is-ready" : ""}`}
        data-motion={motion}
        aria-hidden="true"
      >
        <div className="cosmic-fallback-disk" />
        <div className="cosmic-fallback-halo" />
        <div className="cosmic-fallback-photon" />
        <div className="cosmic-fallback-horizon" />
      </div>
      {webglAvailable && (
        <SceneBoundary>
          <Canvas
            className="cosmic-canvas"
            dpr={[1, 2]}
            frameloop={!visible ? "never" : motion ? "always" : "demand"}
            camera={{
              position: [0, 0, 8.5],
              fov: 48,
              near: 0.1,
              far: 80,
            }}
            gl={{
              alpha: true,
              antialias: false,
              powerPreference: "low-power",
            }}
            onCreated={({ gl }) =>
              gl.domElement.addEventListener(
                "webglcontextlost",
                () => {
                  setWebglAvailable(false);
                  setSceneReady(false);
                },
                { once: true },
              )
            }
          >
            <CosmicScene
              status={status}
              motion={motion}
              stroke={stroke}
              onReady={markSceneReady}
            />
          </Canvas>
        </SceneBoundary>
      )}
      <div className="cosmic-vignette" />
    </div>
  );
}
