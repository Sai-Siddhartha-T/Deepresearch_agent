# Spatial Deep Research UI

This Next.js app is the 3D research workspace for the Python agent. It keeps
the current Python research pipeline and talks to it through a streaming
FastAPI endpoint.

## Run locally

From simple_agent, install the Python dependencies in .venv and configure GOOGLE_API_KEY as described in the project README. Install frontend dependencies once with npm --prefix web install. Then run npm run dev from simple_agent or web. Open http://localhost:3000. Both services start together and stop on Ctrl+C. The Python API uses an available loopback port. To use a separately managed API, set RESEARCH_API_URL in the terminal environment before launching.

Development uses `.next`; production build/start uses `.next-production` so
building while the development server is running cannot overwrite its cache.

## Component map

```text
app/
  api/research/route.ts    stream-preserving proxy to the Python API
  api/workspace/[...path]/route.ts
                            project API proxy
  globals.css              glass, typography, and application theme
  layout.tsx               document metadata and shared stylesheet
  page.tsx                 app entry point
components/
  ResearchApp.tsx          SSE client and research state machine
  AgentHUD.tsx             report reader, coverage stats, evidence filters and export
  Workspace.tsx            projects, document library, run review and history
  observatory/
    CosmicCanvas.tsx        full-viewport WebGL scene and motion choreography
    AccretionCore.tsx       shader-driven quasar disk and event horizon
    Starfield.tsx           instanced depth particles with pointer parallax
    FloatingWidgets.tsx     cursor-reactive zero-gravity hero widgets
    NebulaBackdrop.ts       screen-space GLSL aurora
    LightRibbons.tsx        input-to-core energy streams
types/
  research.ts              UI state and API event types
```

The browser sends a query and depth selection to `/api/research`. Next.js
forwards the request, selected primary/fallback model, and depth preference to
FastAPI and keeps the response stream open. Quick scan uses a smaller source
budget; deep synthesis uses the configured defaults. Each server event updates
the HUD; the final event contains the report Markdown and source metadata.
Clicking a citation opens its source in the evidence inspector. The Graph tab visualizes the source registry. The library includes three example reports from the reports directory and the last 24 completed browser runs. Profile settings persist the display name, model, depth and motion preference on this device.

## Checks

```powershell
npm run typecheck
npm run build
```

The WebGL cosmic scene responds to pointer movement and research status, honors
the operating system's reduced-motion preference, and has a CSS gradient
fallback when WebGL is unavailable.




## Projects and research runs

Open Projects in the sidebar to manage persistent project folders, attach documents, import earlier browser reports, and run file or hybrid research. Files only uses local retrieval and defaults to local extractive generation. The cloud-document setting applies to the individual run. Deep research opens an editable plan before retrieval. Reload its run URL to return to review or inspect progress.

Workspace.tsx uses the same-origin /api/workspace proxy. The backend owns durable state. AgentHUD.tsx resolves document citations to live, scoped passage previews. The hero cards are layered over a fixed viewport-wide 3D scene, respect reduced motion, and require no remote artwork. The graph tab remains interactive.

[Desktop studio](../docs/screenshots/studio-desktop.png) · [Mobile studio](../docs/screenshots/studio-mobile.png) · [Project review](../docs/screenshots/project-review.png)

The scene uses instanced particles and lightweight bloom from
[React Three Fiber](https://r3f.docs.pmnd.rs/), and follows
[reduced-motion preferences](https://developer.mozilla.org/en-US/docs/Web/CSS/Reference/At-rules/@media/prefers-reduced-motion).

### Accretion Singularity

From the web directory, install the locked application dependencies and launch Fieldnote:

```powershell
npm ci
npm run dev
```

For an existing compatible React 19 app, the scene's direct dependencies are:

```powershell
npm install three@^0.179.1 @react-three/fiber@^9.3.0 @react-three/postprocessing@^3.0.4 postprocessing@^6.37.8 framer-motion@^12.23.12
npm install -D @types/three@^0.179.0
```

`CosmicCanvas.tsx` mounts the viewport-fixed, pointer-transparent scene and adjusts camera framing from the R3F viewport. `AccretionCore.tsx` combines a black event horizon, a pulsing Fresnel photon ring, two shader-driven differential-flow disk layers, and faint polar jets. `Starfield.tsx` renders 440 instanced stars; `LightRibbons.tsx` accelerates input-to-core light packets during synthesis; and `FloatingWidgets.tsx` animates the three spatial telemetry cards. `ResearchApp.tsx` connects `idle`, `typing`, and `researching` state. A CSS-rendered quasar remains visible while WebGL initializes or if it is unavailable, and reduced-motion preferences pause animation.
