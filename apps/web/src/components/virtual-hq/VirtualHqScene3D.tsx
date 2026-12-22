"use client";

import { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";

import { VISUAL_STATE_META } from "@/components/virtual-hq/visualStateConfig";
import type { VirtualAgentRepresentation, VirtualSpaceConfig } from "@/lib/types";

interface VirtualHqScene3DProps {
  spaces: VirtualSpaceConfig[];
  agents: VirtualAgentRepresentation[];
  selectedFloor: number | "all";
  selectedSpaceId: string | null;
  selectedAgentId: string | null;
  resetCounter: number;
  onSelectSpace: (spaceId: string) => void;
  onSelectAgent: (agentId: string) => void;
  onWebGLUnavailable: () => void;
}

export function isWebGLAvailable(): boolean {
  if (typeof window === "undefined") return false;
  try {
    const canvas = document.createElement("canvas");
    return Boolean(
      window.WebGLRenderingContext &&
        (canvas.getContext("webgl2") || canvas.getContext("webgl")),
    );
  } catch {
    return false;
  }
}

interface LabelSpriteHandle {
  sprite: THREE.Sprite;
  texture: THREE.CanvasTexture;
  material: THREE.SpriteMaterial;
  lastText: string;
  lastAccent: string;
  lastHighlighted: boolean;
}

interface RoomEntry {
  group: THREE.Group;
  boxMesh: THREE.Mesh;
  boxMat: THREE.MeshStandardMaterial;
  edgesMat: THREE.LineBasicMaterial;
  label: LabelSpriteHandle;
  furnitureGroup: THREE.Group;
  disposables: Array<{ dispose: () => void }>;
  space: VirtualSpaceConfig;
}

interface AgentEntry {
  group: THREE.Group;
  body: THREE.Mesh;
  bodyMat: THREE.MeshStandardMaterial;
  head: THREE.Mesh;
  headMat: THREE.MeshStandardMaterial;
  ring: THREE.Mesh;
  ringMat: THREE.MeshBasicMaterial;
  label: LabelSpriteHandle;
  baseY: number;
  visualState: VirtualAgentRepresentation["visual_state"];
  phaseOffset: number;
  disposables: Array<{ dispose: () => void }>;
  agent: VirtualAgentRepresentation;
}

interface HoverTooltipState {
  x: number;
  y: number;
  title: string;
  subtitle: string;
  accent: string;
}

function drawLabelCanvas(
  canvas: HTMLCanvasElement,
  text: string,
  accent: string,
  highlighted: boolean,
  compact: boolean,
): void {
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  const fontSize = compact ? 22 : 24;
  ctx.font = `${highlighted ? "700" : "600"} ${fontSize}px ui-monospace, SFMono-Regular, Menlo, monospace`;
  const textWidth = Math.ceil(ctx.measureText(text).width);
  const padX = compact ? 18 : 22;
  const width = Math.min(512, Math.max(96, textWidth + padX * 2));
  const height = compact ? 40 : 44;
  if (canvas.width !== width || canvas.height !== height) {
    canvas.width = width;
    canvas.height = height;
  }
  ctx.clearRect(0, 0, width, height);

  const r = height / 2;
  ctx.beginPath();
  ctx.moveTo(r, 2);
  ctx.lineTo(width - r, 2);
  ctx.quadraticCurveTo(width - 2, 2, width - 2, r);
  ctx.lineTo(width - 2, height - r);
  ctx.quadraticCurveTo(width - 2, height - 2, width - r, height - 2);
  ctx.lineTo(r, height - 2);
  ctx.quadraticCurveTo(2, height - 2, 2, height - r);
  ctx.lineTo(2, r);
  ctx.quadraticCurveTo(2, 2, r, 2);
  ctx.closePath();

  ctx.fillStyle = highlighted ? "rgba(15, 23, 42, 0.96)" : "rgba(7, 11, 20, 0.88)";
  ctx.fill();
  ctx.lineWidth = highlighted ? 3 : 2;
  ctx.strokeStyle = highlighted ? "#ffffff" : accent;
  ctx.stroke();

  ctx.font = `${highlighted ? "700" : "600"} ${fontSize}px ui-monospace, SFMono-Regular, Menlo, monospace`;
  ctx.fillStyle = highlighted ? "#ffffff" : "#e2e8f0";
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.fillText(text, width / 2, height / 2 + 1, width - padX);
}

function createLabelSprite(
  text: string,
  accent: string,
  highlighted: boolean,
  compact: boolean,
): LabelSpriteHandle {
  const canvas = document.createElement("canvas");
  canvas.width = 256;
  canvas.height = compact ? 40 : 44;
  drawLabelCanvas(canvas, text, accent, highlighted, compact);

  const texture = new THREE.CanvasTexture(canvas);
  texture.minFilter = THREE.LinearFilter;
  texture.magFilter = THREE.LinearFilter;
  texture.needsUpdate = true;

  const material = new THREE.SpriteMaterial({
    map: texture,
    transparent: true,
    depthTest: false,
    depthWrite: false,
  });
  const sprite = new THREE.Sprite(material);
  const aspect = canvas.width / Math.max(1, canvas.height);
  const scaleH = compact ? 0.56 : 0.72;
  sprite.scale.set(scaleH * aspect, scaleH, 1);
  sprite.renderOrder = 10;

  return {
    sprite,
    texture,
    material,
    lastText: text,
    lastAccent: accent,
    lastHighlighted: highlighted,
  };
}

function updateLabelSprite(
  handle: LabelSpriteHandle,
  text: string,
  accent: string,
  highlighted: boolean,
  compact: boolean,
): void {
  if (
    handle.lastText === text &&
    handle.lastAccent === accent &&
    handle.lastHighlighted === highlighted
  ) {
    return;
  }
  const canvas = handle.texture.image as HTMLCanvasElement | undefined;
  if (canvas) {
    drawLabelCanvas(canvas, text, accent, highlighted, compact);
    const aspect = canvas.width / Math.max(1, canvas.height);
    const scaleH = compact ? 0.56 : 0.72;
    handle.sprite.scale.set(scaleH * aspect, scaleH, 1);
    handle.texture.needsUpdate = true;
  }
  handle.lastText = text;
  handle.lastAccent = accent;
  handle.lastHighlighted = highlighted;
}

function buildRoomFurniture(
  space: VirtualSpaceConfig,
  disposables: Array<{ dispose: () => void }>,
): THREE.Group {
  const group = new THREE.Group();
  const deskMat = new THREE.MeshStandardMaterial({
    color: "#1e293b",
    roughness: 0.65,
    metalness: 0.25,
  });
  const accentTopMat = new THREE.MeshStandardMaterial({
    color: space.accent_color,
    roughness: 0.5,
    metalness: 0.35,
    transparent: true,
    opacity: 0.45,
  });
  disposables.push(deskMat, accentTopMat);

  const w = space.size.w;
  const d = space.size.d;

  if (space.room_type === "meeting_room" || space.room_type === "collaboration_hub") {
    const tableGeo = new THREE.BoxGeometry(Math.min(w * 0.56, 3.2), 0.12, Math.min(d * 0.42, 1.8));
    const table = new THREE.Mesh(tableGeo, deskMat);
    table.position.set(0, 0.46, 0);
    group.add(table);

    const trimGeo = new THREE.BoxGeometry(Math.min(w * 0.5, 2.8), 0.03, Math.min(d * 0.34, 1.4));
    const trim = new THREE.Mesh(trimGeo, accentTopMat);
    trim.position.set(0, 0.535, 0);
    group.add(trim);

    const baseGeo = new THREE.CylinderGeometry(0.18, 0.24, 0.44, 10);
    const legLeft = new THREE.Mesh(baseGeo, deskMat);
    legLeft.position.set(-Math.min(w * 0.18, 0.9), 0.22, 0);
    const legRight = new THREE.Mesh(baseGeo, deskMat);
    legRight.position.set(Math.min(w * 0.18, 0.9), 0.22, 0);
    group.add(legLeft, legRight);
    disposables.push(tableGeo, trimGeo, baseGeo);
  } else if (space.room_type === "ceo_office" || space.room_type === "awa_office") {
    const deskGeo = new THREE.BoxGeometry(Math.min(w * 0.5, 2.4), 0.1, 0.85);
    const desk = new THREE.Mesh(deskGeo, deskMat);
    desk.position.set(0, 0.5, -d * 0.2);
    group.add(desk);

    const padGeo = new THREE.BoxGeometry(Math.min(w * 0.36, 1.8), 0.025, 0.48);
    const pad = new THREE.Mesh(padGeo, accentTopMat);
    pad.position.set(0, 0.56, -d * 0.2);
    group.add(pad);

    const legGeo = new THREE.BoxGeometry(0.12, 0.5, 0.7);
    const l1 = new THREE.Mesh(legGeo, deskMat);
    l1.position.set(-Math.min(w * 0.2, 0.9), 0.25, -d * 0.2);
    const l2 = new THREE.Mesh(legGeo, deskMat);
    l2.position.set(Math.min(w * 0.2, 0.9), 0.25, -d * 0.2);
    group.add(l1, l2);
    disposables.push(deskGeo, padGeo, legGeo);
  } else {
    // Workstations along edges for departments, operations center, and R&D lab
    const deskGeo = new THREE.BoxGeometry(1.1, 0.08, 0.55);
    const legGeo = new THREE.BoxGeometry(0.08, 0.44, 0.45);
    const monitorGeo = new THREE.BoxGeometry(0.45, 0.28, 0.04);
    disposables.push(deskGeo, legGeo, monitorGeo);

    const count = Math.min(3, Math.max(2, Math.floor(w / 2.2)));
    for (let i = 0; i < count; i++) {
      const offsetX = (i - (count - 1) / 2) * Math.min(1.65, (w - 1.2) / Math.max(1, count));
      const posZ = -d * 0.28;
      const desk = new THREE.Mesh(deskGeo, deskMat);
      desk.position.set(offsetX, 0.46, posZ);
      const leg = new THREE.Mesh(legGeo, deskMat);
      leg.position.set(offsetX, 0.22, posZ);
      const monitor = new THREE.Mesh(monitorGeo, accentTopMat);
      monitor.position.set(offsetX, 0.64, posZ - 0.14);
      group.add(desk, leg, monitor);
    }
  }

  return group;
}

function disposeHandle(handle: LabelSpriteHandle): void {
  handle.texture.dispose();
  handle.material.dispose();
}

export function VirtualHqScene3D({
  spaces,
  agents,
  selectedFloor,
  selectedSpaceId,
  selectedAgentId,
  resetCounter,
  onSelectSpace,
  onSelectAgent,
  onWebGLUnavailable,
}: VirtualHqScene3DProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const [tooltip, setTooltip] = useState<HoverTooltipState | null>(null);

  const cameraTargetRef = useRef<{ pos: THREE.Vector3; lookAt: THREE.Vector3 } | null>(null);
  const reducedMotionRef = useRef(false);

  const spacesRef = useRef(spaces);
  spacesRef.current = spaces;
  const agentsRef = useRef(agents);
  agentsRef.current = agents;
  const onSelectSpaceRef = useRef(onSelectSpace);
  onSelectSpaceRef.current = onSelectSpace;
  const onSelectAgentRef = useRef(onSelectAgent);
  onSelectAgentRef.current = onSelectAgent;
  const onWebGLUnavailableRef = useRef(onWebGLUnavailable);
  onWebGLUnavailableRef.current = onWebGLUnavailable;

  const sceneRefs = useRef<{
    scene: THREE.Scene;
    floorsGroup: THREE.Group;
    roomsGroup: THREE.Group;
    agentsGroup: THREE.Group;
    roomEntries: Map<string, RoomEntry>;
    agentEntries: Map<string, AgentEntry>;
    floorEntries: Map<number, { group: THREE.Group; label: LabelSpriteHandle; disposables: Array<{ dispose: () => void }> }>;
    pickables: THREE.Object3D[];
    camera: THREE.PerspectiveCamera;
    controls: OrbitControls;
  } | null>(null);

  // Sync camera target strictly on floor / space selection or explicit reset (NOT on SSE data updates)
  const hasMountedCameraRef = useRef(false);
  useEffect(() => {
    if (!hasMountedCameraRef.current) {
      hasMountedCameraRef.current = true;
      return;
    }

    const currentSpaces = spacesRef.current;
    if (selectedSpaceId) {
      const sp = currentSpaces.find((s) => s.id === selectedSpaceId);
      if (sp) {
        cameraTargetRef.current = {
          pos: new THREE.Vector3(sp.position.x + 8, sp.position.y + 8, sp.position.z + 11),
          lookAt: new THREE.Vector3(sp.position.x, sp.position.y + 1, sp.position.z),
        };
        return;
      }
    }
    if (selectedFloor === 0) {
      cameraTargetRef.current = {
        pos: new THREE.Vector3(0, 11, 20),
        lookAt: new THREE.Vector3(0, 0.5, 0),
      };
    } else if (selectedFloor === 1) {
      cameraTargetRef.current = {
        pos: new THREE.Vector3(0, 15, 22),
        lookAt: new THREE.Vector3(1, 4.5, 0),
      };
    } else if (selectedFloor === 2) {
      cameraTargetRef.current = {
        pos: new THREE.Vector3(0, 19, 20),
        lookAt: new THREE.Vector3(0, 8.5, 0),
      };
    } else {
      cameraTargetRef.current = {
        pos: new THREE.Vector3(18, 17, 24),
        lookAt: new THREE.Vector3(0, 4, 0),
      };
    }
  }, [selectedFloor, selectedSpaceId, resetCounter]);

  // 1) Mount-only WebGL lifecycle: NEVER destroyed/recreated on clicks or SSE refreshes
  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;

    if (!isWebGLAvailable()) {
      onWebGLUnavailableRef.current();
      return;
    }

    const motionQuery =
      typeof window !== "undefined" && typeof window.matchMedia === "function"
        ? window.matchMedia("(prefers-reduced-motion: reduce)")
        : null;
    reducedMotionRef.current = motionQuery?.matches ?? false;
    const handleMotionChange = (e: MediaQueryListEvent) => {
      reducedMotionRef.current = e.matches;
    };
    motionQuery?.addEventListener?.("change", handleMotionChange);

    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    } catch {
      onWebGLUnavailableRef.current();
      motionQuery?.removeEventListener?.("change", handleMotionChange);
      return;
    }

    const width = container.clientWidth || 800;
    const height = container.clientHeight || 480;
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setSize(width, height);
    container.innerHTML = "";
    container.appendChild(renderer.domElement);

    const onContextLost = (e: Event) => {
      e.preventDefault();
      onWebGLUnavailableRef.current();
    };
    renderer.domElement.addEventListener("webglcontextlost", onContextLost);

    const scene = new THREE.Scene();
    scene.background = new THREE.Color("#070b14");
    scene.fog = new THREE.FogExp2("#070b14", 0.011);

    const camera = new THREE.PerspectiveCamera(45, width / height, 0.1, 150);
    camera.position.set(18, 17, 24);

    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;
    controls.dampingFactor = 0.08;
    controls.maxPolarAngle = Math.PI / 2 - 0.04;
    controls.minDistance = 7;
    controls.maxDistance = 58;
    controls.target.set(0, 4, 0);

    // Cancel camera lerp immediately when the user interacts with OrbitControls
    const handleControlsStart = () => {
      cameraTargetRef.current = null;
    };
    controls.addEventListener("start", handleControlsStart);

    // Lighting
    const ambient = new THREE.AmbientLight("#b8c7e0", 0.9);
    scene.add(ambient);
    const dirLight = new THREE.DirectionalLight("#ffffff", 1.15);
    dirLight.position.set(16, 28, 18);
    scene.add(dirLight);
    const cyanPoint = new THREE.PointLight("#22d3ee", 0.85, 50);
    cyanPoint.position.set(-8, 10, -6);
    scene.add(cyanPoint);
    const violetPoint = new THREE.PointLight("#8b7cf6", 0.5, 45);
    violetPoint.position.set(10, 6, 8);
    scene.add(violetPoint);

    const floorsGroup = new THREE.Group();
    const roomsGroup = new THREE.Group();
    const agentsGroup = new THREE.Group();
    scene.add(floorsGroup, roomsGroup, agentsGroup);

    const roomEntries = new Map<string, RoomEntry>();
    const agentEntries = new Map<string, AgentEntry>();
    const floorEntries = new Map<
      number,
      { group: THREE.Group; label: LabelSpriteHandle; disposables: Array<{ dispose: () => void }> }
    >();
    const pickables: THREE.Object3D[] = [];

    sceneRefs.current = {
      scene,
      floorsGroup,
      roomsGroup,
      agentsGroup,
      roomEntries,
      agentEntries,
      floorEntries,
      pickables,
      camera,
      controls,
    };

    // Raycasting for click and hover tooltip
    const raycaster = new THREE.Raycaster();
    const pointer = new THREE.Vector2();
    let pointerDownPos = { x: 0, y: 0 };

    const updatePointerFromEvent = (e: PointerEvent) => {
      const rect = renderer.domElement.getBoundingClientRect();
      pointer.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
      pointer.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;
      return rect;
    };

    const onPointerDown = (e: PointerEvent) => {
      pointerDownPos = { x: e.clientX, y: e.clientY };
    };

    const onPointerMove = (e: PointerEvent) => {
      const rect = updatePointerFromEvent(e);
      raycaster.setFromCamera(pointer, camera);
      const hits = raycaster.intersectObjects(pickables, false);
      const agentHit = hits.find((h) => h.object.userData?.kind === "agent");
      const spaceHit = hits.find((h) => h.object.userData?.kind === "space");

      if (agentHit) {
        const id = String(agentHit.object.userData.agentId);
        const ag = agentsRef.current.find((a) => a.id === id);
        if (ag) {
          const meta = VISUAL_STATE_META[ag.visual_state];
          renderer.domElement.style.cursor = "pointer";
          setTooltip({
            x: Math.min(rect.width - 210, Math.max(12, e.clientX - rect.left + 14)),
            y: Math.min(rect.height - 64, Math.max(12, e.clientY - rect.top - 12)),
            title: ag.display_name,
            subtitle: `${meta.label} · ${ag.role_title}`,
            accent: meta.hex,
          });
          return;
        }
      }
      if (spaceHit) {
        const id = String(spaceHit.object.userData.spaceId);
        const sp = spacesRef.current.find((s) => s.id === id);
        if (sp) {
          renderer.domElement.style.cursor = "pointer";
          setTooltip({
            x: Math.min(rect.width - 210, Math.max(12, e.clientX - rect.left + 14)),
            y: Math.min(rect.height - 64, Math.max(12, e.clientY - rect.top - 12)),
            title: sp.name,
            subtitle: `Étage ${sp.floor} · Cliquer pour inspecter`,
            accent: sp.accent_color,
          });
          return;
        }
      }
      renderer.domElement.style.cursor = "grab";
      setTooltip(null);
    };

    const onPointerLeave = () => {
      renderer.domElement.style.cursor = "grab";
      setTooltip(null);
    };

    const onPointerUp = (e: PointerEvent) => {
      const dist = Math.hypot(e.clientX - pointerDownPos.x, e.clientY - pointerDownPos.y);
      if (dist > 6) return;
      updatePointerFromEvent(e);
      raycaster.setFromCamera(pointer, camera);
      const hits = raycaster.intersectObjects(pickables, false);
      if (hits.length === 0) return;
      const agentHit = hits.find((h) => h.object.userData?.kind === "agent");
      if (agentHit) {
        onSelectAgentRef.current(String(agentHit.object.userData.agentId));
        return;
      }
      const spaceHit = hits.find((h) => h.object.userData?.kind === "space");
      if (spaceHit) {
        onSelectSpaceRef.current(String(spaceHit.object.userData.spaceId));
      }
    };

    renderer.domElement.addEventListener("pointerdown", onPointerDown);
    renderer.domElement.addEventListener("pointermove", onPointerMove);
    renderer.domElement.addEventListener("pointerleave", onPointerLeave);
    renderer.domElement.addEventListener("pointerup", onPointerUp);

    const resize = () => {
      const w = container.clientWidth || 800;
      const h = container.clientHeight || 480;
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
      renderer.setSize(w, h);
    };

    const resizeObserver =
      typeof ResizeObserver !== "undefined" ? new ResizeObserver(resize) : null;
    resizeObserver?.observe(container);
    window.addEventListener("resize", resize);

    let rafId = 0;
    const clock = new THREE.Clock();
    const animate = () => {
      rafId = requestAnimationFrame(animate);
      const t = clock.getElapsedTime();
      const reduced = reducedMotionRef.current;

      if (cameraTargetRef.current) {
        if (reduced) {
          camera.position.copy(cameraTargetRef.current.pos);
          controls.target.copy(cameraTargetRef.current.lookAt);
          cameraTargetRef.current = null;
        } else {
          camera.position.lerp(cameraTargetRef.current.pos, 0.09);
          controls.target.lerp(cameraTargetRef.current.lookAt, 0.09);
          if (camera.position.distanceTo(cameraTargetRef.current.pos) < 0.08) {
            cameraTargetRef.current = null;
          }
        }
      }

      const pulseFactor = reduced ? 0.25 : 1;
      for (const entry of agentEntries.values()) {
        if (!entry.group.visible) continue;
        if (
          entry.visualState === "WORKING" ||
          entry.visualState === "PLANNING" ||
          entry.visualState === "COLLABORATING"
        ) {
          entry.group.position.y =
            entry.baseY + Math.sin(t * 2.2 * pulseFactor + entry.phaseOffset) * 0.055 * pulseFactor;
          entry.ring.rotation.z = t * 1.3 * pulseFactor;
        } else if (entry.visualState === "AVAILABLE") {
          entry.group.position.y =
            entry.baseY + Math.sin(t * 1.1 * pulseFactor + entry.phaseOffset) * 0.02 * pulseFactor;
          entry.ring.scale.set(1, 1, 1);
        } else if (entry.visualState === "WAITING") {
          const s = 1 + Math.sin(t * 1.8 * pulseFactor + entry.phaseOffset) * 0.07 * pulseFactor;
          entry.ring.scale.set(s, s, 1);
        } else {
          entry.group.position.y = entry.baseY;
          entry.ring.scale.set(1, 1, 1);
        }
      }

      controls.update();
      renderer.render(scene, camera);
    };
    animate();

    return () => {
      cancelAnimationFrame(rafId);
      resizeObserver?.disconnect();
      window.removeEventListener("resize", resize);
      motionQuery?.removeEventListener?.("change", handleMotionChange);
      controls.removeEventListener("start", handleControlsStart);
      renderer.domElement.removeEventListener("webglcontextlost", onContextLost);
      renderer.domElement.removeEventListener("pointerdown", onPointerDown);
      renderer.domElement.removeEventListener("pointermove", onPointerMove);
      renderer.domElement.removeEventListener("pointerleave", onPointerLeave);
      renderer.domElement.removeEventListener("pointerup", onPointerUp);
      controls.dispose();

      for (const r of roomEntries.values()) {
        disposeHandle(r.label);
        r.disposables.forEach((d) => d.dispose());
      }
      roomEntries.clear();
      for (const a of agentEntries.values()) {
        disposeHandle(a.label);
        a.disposables.forEach((d) => d.dispose());
      }
      agentEntries.clear();
      for (const f of floorEntries.values()) {
        disposeHandle(f.label);
        f.disposables.forEach((d) => d.dispose());
      }
      floorEntries.clear();

      renderer.dispose();
      sceneRefs.current = null;
      if (renderer.domElement.parentNode === container) {
        container.removeChild(renderer.domElement);
      }
    };
  }, []);

  // 2) Incremental in-place scene sync: updates floor visibility, room highlights, desks, labels & agent states without recreating WebGL
  useEffect(() => {
    const ctx = sceneRefs.current;
    if (!ctx) return;

    const { floorsGroup, roomsGroup, agentsGroup, roomEntries, agentEntries, floorEntries, pickables } = ctx;

    // Floors
    const visibleFloors = new Set(selectedFloor === "all" ? [0, 1, 2] : [selectedFloor]);
    for (const fl of [0, 1, 2]) {
      let fEntry = floorEntries.get(fl);
      if (!fEntry) {
        const group = new THREE.Group();
        const y = fl * 4;
        const plateGeo = new THREE.BoxGeometry(24, 0.18, 18);
        const plateMat = new THREE.MeshStandardMaterial({
          color: "#0e1726",
          transparent: true,
          opacity: 0.8,
          roughness: 0.72,
          metalness: 0.22,
        });
        const plate = new THREE.Mesh(plateGeo, plateMat);
        plate.position.set(0.5, y - 0.1, 0);
        group.add(plate);

        const grid = new THREE.GridHelper(24, 24, "#1e293b", "#131c2e");
        grid.position.set(0.5, y + 0.01, 0);
        group.add(grid);

        const label = createLabelSprite(`ÉTAGE ${fl}`, "#334155", false, false);
        label.sprite.position.set(-10.8, y + 0.9, 8.2);
        group.add(label.sprite);

        floorsGroup.add(group);
        fEntry = { group, label, disposables: [plateGeo, plateMat, grid] };
        floorEntries.set(fl, fEntry);
      }
      fEntry.group.visible = visibleFloors.has(fl);
    }

    // Remove stale rooms
    const spaceIds = new Set(spaces.map((s) => s.id));
    for (const [id, entry] of roomEntries.entries()) {
      if (!spaceIds.has(id)) {
        roomsGroup.remove(entry.group);
        disposeHandle(entry.label);
        entry.disposables.forEach((d) => d.dispose());
        roomEntries.delete(id);
      }
    }

    // Upsert rooms
    for (const sp of spaces) {
      const isSelected = selectedSpaceId === sp.id;
      const isVisible = visibleFloors.has(sp.floor);
      let entry = roomEntries.get(sp.id);

      if (!entry) {
        const group = new THREE.Group();
        const disposables: Array<{ dispose: () => void }> = [];

        const boxGeo = new THREE.BoxGeometry(sp.size.w, sp.size.h, sp.size.d);
        const boxMat = new THREE.MeshStandardMaterial({
          color: sp.accent_color,
          transparent: true,
          opacity: isSelected ? 0.25 : 0.1,
          roughness: 0.3,
          metalness: 0.38,
        });
        const boxMesh = new THREE.Mesh(boxGeo, boxMat);
        boxMesh.position.set(0, sp.size.h / 2, 0);
        boxMesh.userData = { kind: "space", spaceId: sp.id };
        group.add(boxMesh);
        disposables.push(boxGeo, boxMat);

        const edgesGeo = new THREE.EdgesGeometry(boxGeo);
        const edgesMat = new THREE.LineBasicMaterial({
          color: isSelected ? "#ffffff" : sp.accent_color,
          transparent: true,
          opacity: isSelected ? 0.95 : 0.58,
        });
        const wireframe = new THREE.LineSegments(edgesGeo, edgesMat);
        boxMesh.add(wireframe);
        disposables.push(edgesGeo, edgesMat);

        const furnitureGroup = buildRoomFurniture(sp, disposables);
        group.add(furnitureGroup);

        const label = createLabelSprite(sp.name, sp.accent_color, isSelected, false);
        label.sprite.position.set(0, sp.size.h + 0.65, 0);
        group.add(label.sprite);

        group.position.set(sp.position.x, sp.position.y, sp.position.z);
        roomsGroup.add(group);

        entry = {
          group,
          boxMesh,
          boxMat,
          edgesMat,
          label,
          furnitureGroup,
          disposables,
          space: sp,
        };
        roomEntries.set(sp.id, entry);
      } else {
        entry.group.position.set(sp.position.x, sp.position.y, sp.position.z);
        entry.boxMat.color.set(sp.accent_color);
        entry.boxMat.opacity = isSelected ? 0.26 : 0.1;
        entry.edgesMat.color.set(isSelected ? "#ffffff" : sp.accent_color);
        entry.edgesMat.opacity = isSelected ? 0.95 : 0.58;
        updateLabelSprite(entry.label, sp.name, sp.accent_color, isSelected, false);
        entry.space = sp;
      }

      entry.group.visible = isVisible;
    }

    // Group agents by room for spatial layout inside rooms
    const agentsByRoom = new Map<string, VirtualAgentRepresentation[]>();
    for (const ag of agents) {
      const list = agentsByRoom.get(ag.assigned_room_id) ?? [];
      list.push(ag);
      agentsByRoom.set(ag.assigned_room_id, list);
    }

    // Remove stale agents
    const agentIds = new Set(agents.map((a) => a.id));
    for (const [id, entry] of agentEntries.entries()) {
      if (!agentIds.has(id)) {
        agentsGroup.remove(entry.group);
        disposeHandle(entry.label);
        entry.disposables.forEach((d) => d.dispose());
        agentEntries.delete(id);
      }
    }

    // Upsert agents
    for (const [roomId, roomAgents] of agentsByRoom.entries()) {
      const sp = spaces.find((s) => s.id === roomId);
      const isVisible = Boolean(sp && visibleFloors.has(sp.floor));

      roomAgents.forEach((ag, idx) => {
        const cols = Math.max(1, Math.ceil(Math.sqrt(roomAgents.length)));
        const row = Math.floor(idx / cols);
        const col = idx % cols;
        const offsetX = (col - (cols - 1) / 2) * 1.15;
        const offsetZ = (row - (Math.ceil(roomAgents.length / cols) - 1) / 2) * 1.15 + (sp ? Math.min(0.45, sp.size.d * 0.12) : 0);

        const baseX = (sp?.position.x ?? 0) + offsetX;
        const baseY = (sp?.position.y ?? 0) + 0.05;
        const baseZ = (sp?.position.z ?? 0) + offsetZ;

        const stateColor = VISUAL_STATE_META[ag.visual_state].hex;
        const isDisabled = !ag.is_enabled || ag.visual_state === "OFFLINE";
        const isSelected = selectedAgentId === ag.id;

        let entry = agentEntries.get(ag.id);
        if (!entry) {
          const group = new THREE.Group();
          const disposables: Array<{ dispose: () => void }> = [];

          const bodyGeo = new THREE.CylinderGeometry(0.24, 0.3, 0.9, 16);
          const bodyMat = new THREE.MeshStandardMaterial({
            color: stateColor,
            emissive: stateColor,
            emissiveIntensity: isDisabled ? 0.05 : ag.is_lead ? 0.45 : 0.25,
            transparent: isDisabled,
            opacity: isDisabled ? 0.42 : 0.95,
            roughness: 0.4,
          });
          const body = new THREE.Mesh(bodyGeo, bodyMat);
          body.position.y = 0.45;
          body.userData = { kind: "agent", agentId: ag.id };
          group.add(body);
          disposables.push(bodyGeo, bodyMat);

          const headGeo = new THREE.SphereGeometry(ag.is_lead ? 0.24 : 0.19, 16, 16);
          const headMat = new THREE.MeshStandardMaterial({
            color: isSelected ? "#ffffff" : "#e2e8f0",
            emissive: stateColor,
            emissiveIntensity: isDisabled ? 0.05 : 0.22,
            transparent: isDisabled,
            opacity: isDisabled ? 0.45 : 1,
          });
          const head = new THREE.Mesh(headGeo, headMat);
          head.position.y = 1.12;
          head.userData = { kind: "agent", agentId: ag.id };
          group.add(head);
          disposables.push(headGeo, headMat);

          const ringGeo = new THREE.RingGeometry(0.36, isSelected ? 0.5 : 0.45, 24);
          const ringMat = new THREE.MeshBasicMaterial({
            color: isSelected ? "#ffffff" : stateColor,
            side: THREE.DoubleSide,
            transparent: true,
            opacity: isDisabled ? 0.22 : isSelected ? 0.95 : 0.78,
          });
          const ring = new THREE.Mesh(ringGeo, ringMat);
          ring.rotation.x = -Math.PI / 2;
          ring.position.y = 0.03;
          group.add(ring);
          disposables.push(ringGeo, ringMat);

          const shortLabel = ag.display_name.length > 14 ? `${ag.display_name.slice(0, 12)}…` : ag.display_name;
          const label = createLabelSprite(shortLabel, stateColor, isSelected, true);
          label.sprite.position.set(0, ag.is_lead ? 1.8 : 1.65, 0);
          group.add(label.sprite);

          group.position.set(baseX, baseY, baseZ);
          agentsGroup.add(group);

          entry = {
            group,
            body,
            bodyMat,
            head,
            headMat,
            ring,
            ringMat,
            label,
            baseY,
            visualState: ag.visual_state,
            phaseOffset: idx * 0.7,
            disposables,
            agent: ag,
          };
          agentEntries.set(ag.id, entry);
        } else {
          entry.group.position.x = baseX;
          entry.group.position.z = baseZ;
          entry.baseY = baseY;
          entry.visualState = ag.visual_state;
          entry.bodyMat.color.set(stateColor);
          entry.bodyMat.emissive.set(stateColor);
          entry.bodyMat.emissiveIntensity = isDisabled ? 0.05 : ag.is_lead ? 0.45 : 0.25;
          entry.bodyMat.transparent = isDisabled;
          entry.bodyMat.opacity = isDisabled ? 0.42 : 0.95;
          entry.headMat.color.set(isSelected ? "#ffffff" : "#e2e8f0");
          entry.headMat.emissive.set(stateColor);
          entry.headMat.emissiveIntensity = isDisabled ? 0.05 : 0.22;
          entry.headMat.transparent = isDisabled;
          entry.headMat.opacity = isDisabled ? 0.45 : 1;
          entry.ringMat.color.set(isSelected ? "#ffffff" : stateColor);
          entry.ringMat.opacity = isDisabled ? 0.22 : isSelected ? 0.95 : 0.78;
          const shortLabel = ag.display_name.length > 14 ? `${ag.display_name.slice(0, 12)}…` : ag.display_name;
          updateLabelSprite(entry.label, shortLabel, stateColor, isSelected, true);
          entry.agent = ag;
        }

        entry.group.visible = isVisible;
      });
    }

    // Rebuild pickables list cleanly with only visible objects
    pickables.length = 0;
    for (const r of roomEntries.values()) {
      if (r.group.visible) pickables.push(r.boxMesh);
    }
    for (const a of agentEntries.values()) {
      if (a.group.visible) pickables.push(a.body, a.head);
    }
  }, [spaces, agents, selectedFloor, selectedSpaceId, selectedAgentId]);

  return (
    <div className="relative overflow-hidden rounded-2xl border border-nexora-border bg-[#070b14]">
      <div
        ref={containerRef}
        data-testid="virtual-hq-3d-canvas"
        className="h-[480px] w-full cursor-grab active:cursor-grabbing"
        aria-label="Scène 3D interactive du siège virtuel NEXORA"
      />
      {tooltip ? (
        <div
          className="pointer-events-none absolute z-10 max-w-[210px] rounded-xl border bg-[#0b1220]/95 px-3 py-1.5 shadow-lg backdrop-blur-sm"
          style={{
            left: tooltip.x,
            top: tooltip.y,
            borderColor: `${tooltip.accent}99`,
          }}
        >
          <p className="truncate text-xs font-semibold text-white">{tooltip.title}</p>
          <p className="truncate font-mono text-[10px] text-nexora-muted">{tooltip.subtitle}</p>
        </div>
      ) : null}
      <div className="pointer-events-none absolute bottom-3 left-3 rounded-lg border border-nexora-border/80 bg-[#070b14]/80 px-2.5 py-1 font-mono text-[10px] text-nexora-muted backdrop-blur-sm">
        Glisser pour pivoter · Molette pour zoomer · Cliquer sur une salle ou un agent
      </div>
    </div>
  );
}
