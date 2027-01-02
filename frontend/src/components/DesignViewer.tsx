import { useEffect, useRef, useState } from 'react';
import {
  AmbientLight, Box3, DirectionalLight, EdgesGeometry, LineBasicMaterial, LineSegments, Mesh, MeshStandardMaterial,
  PerspectiveCamera, Raycaster, Scene, Vector2, Vector3, WebGLRenderer,
} from 'three';
import type { Object3D } from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { LoaderCircle } from 'lucide-react';
import { t, tf } from '../i18n';
import { buildModel, isFront } from '../sculta';
import type { DesignPart, DesignPreview } from '../types';

interface Props {
  parts: DesignPart[];
  rails: DesignPreview['rails'];
  props?: DesignPreview['props'];
  /** Where to look from, as x, up, towards you. */
  view?: [number, number, number];
  showFronts: boolean;
  selected: number | null;
  onSelect: (index: number | null) => void;
}

interface Stage {
  renderer: WebGLRenderer;
  scene: Scene;
  camera: PerspectiveCamera;
  controls: OrbitControls;
  model: Object3D | null;
  boards: Map<number, Mesh>;
  /** Overall size last framed, so the view only jumps when the unit changes size. */
  framed: string;
  draw: () => void;
}

function disposeModel(stage: Stage) {
  if (!stage.model) return;
  stage.scene.remove(stage.model);
  stage.model.traverse(node => {
    if (node instanceof Mesh || node instanceof LineSegments) {
      node.geometry.dispose();
      for (const material of Array.isArray(node.material) ? node.material : [node.material]) material.dispose();
    }
  });
  stage.model = null;
  stage.boards.clear();
}

/** How near the camera can stand with every corner still in the picture. A kitchen is wide and
 * mostly empty in the middle, so keeping a ball around it in view would leave it tiny. */
function closest(box: Box3, middle: Vector3, towards: Vector3, half: number, across: number): number {
  const right = new Vector3(0, 1, 0).cross(towards).normalize();
  const up = towards.clone().cross(right);
  let least = 0;
  for (const x of [box.min.x, box.max.x]) for (const y of [box.min.y, box.max.y]) for (const z of [box.min.z, box.max.z]) {
    const corner = new Vector3(x, y, z).sub(middle);
    least = Math.max(least, corner.dot(towards) + Math.max(Math.abs(corner.dot(right)) / Math.tan(across), Math.abs(corner.dot(up)) / Math.tan(half)));
  }
  return least;
}

const USUAL_VIEW: [number, number, number] = [0.62, 0.38, 1];

function frame(stage: Stage, view: [number, number, number]) {
  if (!stage.model) return;
  const box = new Box3().setFromObject(stage.model);
  const size = box.getSize(new Vector3());
  const key = [size.x, size.y, size.z, ...view].map(v => v.toFixed(3)).join();
  if (key === stage.framed) return;
  stage.framed = key;
  const middle = box.getCenter(new Vector3());
  const radius = size.length() / 2;
  const half = (stage.camera.fov * Math.PI) / 360;
  const across = Math.atan(Math.tan(half) * stage.camera.aspect);
  const towards = new Vector3(...view).normalize();
  const around = (radius / Math.sin(Math.min(half, across))) * 1.02;
  const distance = view === USUAL_VIEW ? around : Math.min(around, closest(box, middle, towards, half, across) * 1.06);
  stage.camera.position.copy(middle).addScaledVector(towards, distance);
  stage.camera.near = distance / 50;
  stage.camera.far = distance * 10;
  stage.camera.updateProjectionMatrix();
  stage.controls.target.copy(middle);
  stage.controls.minDistance = radius * 0.4;
  stage.controls.maxDistance = distance * 3;
  stage.controls.update();
}

function paint(stage: Stage, parts: DesignPart[], showFronts: boolean, selected: number | null) {
  for (const [index, mesh] of stage.boards) {
    mesh.visible = showFronts || !isFront(parts[index]?.name ?? '');
    if (mesh.material instanceof MeshStandardMaterial) mesh.material.emissive.set(index === selected ? 0x1d4ed8 : 0x000000);
  }
  stage.draw();
}

/** The unit in 3D: drag to turn it, pinch or scroll to zoom, tap a board to see which it is. */
export default function DesignViewer({ parts, rails, props, view = USUAL_VIEW, showFronts, selected, onSelect }: Props) {
  const holder = useRef<HTMLDivElement>(null);
  const stageRef = useRef<Stage | null>(null);
  const select = useRef(onSelect);
  const [state, setState] = useState<'loading' | 'ready' | 'failed'>('loading');
  const [clashes, setClashes] = useState<[string, string][]>([]);
  const [built, setBuilt] = useState(0);

  const looking = useRef(view);

  useEffect(() => { select.current = onSelect; looking.current = view; }, [onSelect, view]);

  useEffect(() => {
    const el = holder.current;
    if (!el) return;
    let renderer: WebGLRenderer;
    try {
      renderer = new WebGLRenderer({ antialias: true, alpha: true });
    } catch {
      return; // no WebGL here: the build step below reports it
    }
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    el.appendChild(renderer.domElement);
    const scene = new Scene();
    const camera = new PerspectiveCamera(32, 1, 0.01, 100);
    scene.add(new AmbientLight(0xffffff, 1.7));
    const key = new DirectionalLight(0xffffff, 1.9);
    key.position.set(3, 5, 6);
    const fill = new DirectionalLight(0xffffff, 0.6);
    fill.position.set(-5, 2, -3);
    scene.add(key, fill);
    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enablePan = false;
    // Scrolling the page past the picture must not zoom it: zoom with a pinch, or Ctrl and the wheel.
    const letPageScroll = (e: WheelEvent) => { if (!e.ctrlKey) e.stopPropagation(); };
    el.addEventListener('wheel', letPageScroll, { capture: true });
    renderer.domElement.style.touchAction = 'pan-y'; // swipe sideways to turn, up and down to scroll
    const draw = () => renderer.render(scene, camera);
    controls.addEventListener('change', draw);
    const stage: Stage = { renderer, scene, camera, controls, model: null, boards: new Map(), framed: '', draw };
    stageRef.current = stage;

    const resize = new ResizeObserver(() => {
      const { clientWidth: w, clientHeight: h } = el;
      if (!w || !h) return;
      renderer.setSize(w, h);
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
      stage.framed = '';
      frame(stage, looking.current);
      draw();
    });
    resize.observe(el);

    // A tap picks a board; a drag turns the unit.
    let down: [number, number] | null = null;
    const onDown = (e: PointerEvent) => { down = [e.clientX, e.clientY]; };
    const onUp = (e: PointerEvent) => {
      const moved = down ? Math.hypot(e.clientX - down[0], e.clientY - down[1]) : 99;
      down = null;
      if (moved > 5) return;
      const r = renderer.domElement.getBoundingClientRect();
      const ray = new Raycaster();
      ray.setFromCamera(new Vector2(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1), camera);
      const hit = ray.intersectObjects([...stage.boards.values()].filter(m => m.visible), false)[0];
      select.current(hit ? (hit.object.userData.board as number) : null);
    };
    renderer.domElement.addEventListener('pointerdown', onDown);
    renderer.domElement.addEventListener('pointerup', onUp);

    return () => {
      resize.disconnect();
      el.removeEventListener('wheel', letPageScroll, { capture: true });
      disposeModel(stage);
      controls.dispose();
      renderer.dispose();
      renderer.domElement.remove();
      stageRef.current = null;
    };
  }, []);

  useEffect(() => {
    let stale = false;
    void (async () => {
      try {
        const model = await buildModel(parts, rails, props);
        const gltf = await new GLTFLoader().parseAsync(model.glb, '');
        const stage = stageRef.current;
        if (stale) return;
        if (!stage) throw new Error('no 3D view');
        disposeModel(stage);
        stage.model = gltf.scene;
        const found: [number, Mesh][] = [];
        gltf.scene.traverse(node => {
          const id = /^b(\d+)/.exec(node.name || node.parent?.name || '');
          if (node instanceof Mesh && id) found.push([Number(id[1]), node]);
        });
        for (const [index, mesh] of found) {
          mesh.userData.board = index;
          mesh.add(new LineSegments(new EdgesGeometry(mesh.geometry, 20), new LineBasicMaterial({ color: 0x4a3b28 })));
          stage.boards.set(index, mesh);
        }
        stage.scene.add(gltf.scene);
        frame(stage, looking.current);
        setClashes(model.clashes);
        setBuilt(n => n + 1);
        setState('ready');
      } catch (err) {
        if (stale) return;
        console.warn('3D view:', err);
        setState('failed');
      }
    })();
    return () => { stale = true; };
  }, [parts, rails, props]);

  useEffect(() => {
    if (stageRef.current) paint(stageRef.current, parts, showFronts, selected);
  }, [built, parts, showFronts, selected]);

  return (
    <>
      <div className="design-view" role="img" aria-label={t('The unit in 3D')}>
        <div ref={holder} className="design-canvas" />
        {state === 'loading' && <div className="design-note"><LoaderCircle size={20} className="spinner" /> {t('Opening the 3D view…')}</div>}
        {state === 'failed' && (
          <div className="design-note">{t('The 3D view cannot be shown on this device. The sizes below and the cutting plan still work.')}</div>
        )}
      </div>
      {state === 'ready' && clashes.length > 0 && (
        <div className="notice notice-warn" role="alert">
          {tf('{a} runs into {b}. Change the sizes before you cut.', { a: clashes[0][0], b: clashes[0][1] })}
        </div>
      )}
    </>
  );
}
