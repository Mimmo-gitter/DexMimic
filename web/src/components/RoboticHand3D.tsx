import { useEffect, useRef, useState } from 'react';
import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import type { NormalizedChannelTelemetry } from '../lib/iot';

interface RoboticHand3DProps {
  channels: NormalizedChannelTelemetry[];
  safetyState: string;
  translatorSource: string;
  onQuickCalibrate?: () => void;
  calibrating?: boolean;
}

type CameraPreset = 'iso' | 'palm' | 'back' | 'side';

const CAMERA_PRESETS: Record<CameraPreset, { pos: [number, number, number]; target: [number, number, number] }> = {
  iso: { pos: [2.25, 1.85, 3.05], target: [0.05, 0.72, 0.05] },
  palm: { pos: [0.0, 0.95, 3.55], target: [0.0, 0.75, 0.0] },
  back: { pos: [0.0, 0.95, -3.55], target: [0.0, 0.75, 0.0] },
  side: { pos: [3.4, 0.95, 0.2], target: [0.0, 0.75, 0.0] },
};

const DEG2RAD = Math.PI / 180;

interface FingerRig {
  channelId: number;
  mcp: THREE.Group;
  pip: THREE.Group;
  dip: THREE.Group;
  accentMats: THREE.MeshStandardMaterial[];
  servoLedMat: THREE.MeshStandardMaterial;
}

interface ThumbRig {
  oppPivot: THREE.Group;
  mcp: THREE.Group;
  ip: THREE.Group;
  oppAccentMat: THREE.MeshStandardMaterial;
  curlAccentMats: THREE.MeshStandardMaterial[];
  oppLedMat: THREE.MeshStandardMaterial;
  curlLedMat: THREE.MeshStandardMaterial;
}

interface HandRig {
  root: THREE.Group;
  fingers: FingerRig[];
  thumb: ThumbRig;
}

function createRoundedSegment(
  width: number,
  length: number,
  depth: number,
  material: THREE.Material
): THREE.Mesh {
  const geo = new THREE.BoxGeometry(width, length, depth);
  const mesh = new THREE.Mesh(geo, material);
  mesh.position.y = length * 0.5;
  mesh.castShadow = true;
  mesh.receiveShadow = true;
  return mesh;
}

function createJointPin(
  radius: number,
  width: number,
  pinMat: THREE.Material,
  ringMat: THREE.Material
): THREE.Group {
  const g = new THREE.Group();
  const axle = new THREE.Mesh(new THREE.CylinderGeometry(radius, radius, width * 1.12, 16), pinMat);
  axle.rotation.z = Math.PI * 0.5;
  axle.castShadow = true;
  g.add(axle);

  const ringGeo = new THREE.TorusGeometry(radius * 1.05, radius * 0.2, 8, 20);
  const ringL = new THREE.Mesh(ringGeo, ringMat);
  ringL.rotation.y = Math.PI * 0.5;
  ringL.position.x = -width * 0.54;
  g.add(ringL);

  const ringR = ringL.clone();
  ringR.position.x = width * 0.54;
  g.add(ringR);

  return g;
}

function buildHandRig(isGhost: boolean): HandRig {
  const root = new THREE.Group();

  const shellMat = isGhost
    ? new THREE.MeshBasicMaterial({
        color: 0x0284c7,
        wireframe: true,
        transparent: true,
        opacity: 0.26,
      })
    : new THREE.MeshStandardMaterial({
        color: 0xe3e9f0,
        metalness: 0.22,
        roughness: 0.42,
      });

  const frameMat = isGhost
    ? new THREE.MeshBasicMaterial({
        color: 0x0369a1,
        wireframe: true,
        transparent: true,
        opacity: 0.2,
      })
    : new THREE.MeshStandardMaterial({
        color: 0x26323f,
        metalness: 0.55,
        roughness: 0.45,
      });

  const pinMat = isGhost
    ? shellMat
    : new THREE.MeshStandardMaterial({
        color: 0x94a3b8,
        metalness: 0.8,
        roughness: 0.25,
      });

  const tendonMat = new THREE.MeshStandardMaterial({
    color: 0x334155,
    metalness: 0.4,
    roughness: 0.6,
  });

  const makeAccentMat = () =>
    isGhost
      ? new THREE.MeshBasicMaterial({
          color: 0x0ea5e9,
          wireframe: true,
          transparent: true,
          opacity: 0.25,
        })
      : new THREE.MeshStandardMaterial({
          color: 0x0b7a5c,
          emissive: 0x0b7a5c,
          emissiveIntensity: 0.55,
          metalness: 0.2,
          roughness: 0.35,
        });

  const servoLedMats: THREE.MeshStandardMaterial[] = [];
  for (let i = 0; i < 6; i++) {
    servoLedMats.push(
      new THREE.MeshStandardMaterial({
        color: 0x10b981,
        emissive: 0x10b981,
        emissiveIntensity: 0.85,
        roughness: 0.3,
      })
    );
  }

  // Forearm housing containing 6 smart servos (STS3215)
  const forearm = new THREE.Mesh(new THREE.BoxGeometry(0.92, 1.05, 0.42), frameMat);
  forearm.position.set(0, -0.68, 0);
  forearm.castShadow = !isGhost;
  forearm.receiveShadow = !isGhost;
  root.add(forearm);

  if (!isGhost) {
    // 6 visible STS3215 servo blocks (2 rows of 3 on the forearm)
    for (let i = 0; i < 6; i++) {
      const col = (i % 3) - 1;
      const row = Math.floor(i / 3);
      const servo = new THREE.Mesh(
        new THREE.BoxGeometry(0.24, 0.34, 0.46),
        new THREE.MeshStandardMaterial({ color: 0x1b2430, metalness: 0.4, roughness: 0.5 })
      );
      servo.position.set(col * 0.28, -0.46 - row * 0.42, 0.01);
      servo.castShadow = true;
      root.add(servo);

      const led = new THREE.Mesh(new THREE.BoxGeometry(0.12, 0.035, 0.02), servoLedMats[i]);
      led.position.set(col * 0.28, -0.34 - row * 0.42, 0.245);
      root.add(led);
    }
  }

  // Wrist collar
  const wrist = new THREE.Mesh(new THREE.CylinderGeometry(0.36, 0.42, 0.22, 20), frameMat);
  wrist.scale.set(1.22, 1.0, 0.62);
  wrist.position.set(0, -0.05, 0);
  wrist.castShadow = !isGhost;
  root.add(wrist);

  // Sculpted palm chassis
  const palmCore = new THREE.Mesh(new THREE.BoxGeometry(0.96, 1.02, 0.26), shellMat);
  palmCore.position.set(0.01, 0.54, 0);
  palmCore.castShadow = !isGhost;
  palmCore.receiveShadow = !isGhost;
  root.add(palmCore);

  if (!isGhost) {
    // Dorsal reinforcement plate & subtle palm pad
    const palmPad = new THREE.Mesh(new THREE.BoxGeometry(0.8, 0.72, 0.05), frameMat);
    palmPad.position.set(0.01, 0.49, 0.145);
    palmPad.castShadow = true;
    root.add(palmPad);

    const dorsalPlate = new THREE.Mesh(new THREE.BoxGeometry(0.84, 0.78, 0.045), frameMat);
    dorsalPlate.position.set(0.01, 0.54, -0.14);
    dorsalPlate.castShadow = true;
    root.add(dorsalPlate);
  }

  // Knuckle bridge bar
  const knuckleBridge = new THREE.Mesh(new THREE.BoxGeometry(1.0, 0.12, 0.24), frameMat);
  knuckleBridge.position.set(0.0, 1.02, 0.0);
  knuckleBridge.castShadow = !isGhost;
  root.add(knuckleBridge);

  // Right-hand layout (palm facing +Z, thumb on +X)
  const fingerDefs = [
    { channelId: 3, x: 0.37, y: 1.06, segs: [0.46, 0.32, 0.24], w: 0.165, d: 0.16 }, // Index
    { channelId: 4, x: 0.12, y: 1.11, segs: [0.52, 0.36, 0.25], w: 0.17, d: 0.165 }, // Middle
    { channelId: 5, x: -0.14, y: 1.06, segs: [0.47, 0.33, 0.23], w: 0.162, d: 0.155 }, // Ring
    { channelId: 6, x: -0.38, y: 0.96, segs: [0.36, 0.25, 0.2], w: 0.142, d: 0.14 }, // Pinky
  ];

  const fingers: FingerRig[] = fingerDefs.map((def) => {
    const accentMat = makeAccentMat();
    const mcp = new THREE.Group();
    mcp.position.set(def.x, def.y, 0);
    mcp.add(createJointPin(def.d * 0.52, def.w, pinMat, accentMat));

    const prox = createRoundedSegment(def.w, def.segs[0], def.d, shellMat);
    mcp.add(prox);

    if (!isGhost) {
      const tendon = new THREE.Mesh(new THREE.CylinderGeometry(0.012, 0.012, def.segs[0] * 0.92, 8), tendonMat);
      tendon.position.set(0, def.segs[0] * 0.5, def.d * 0.54);
      mcp.add(tendon);
    }

    const pip = new THREE.Group();
    pip.position.set(0, def.segs[0], 0);
    pip.add(createJointPin(def.d * 0.45, def.w * 0.92, pinMat, accentMat));
    mcp.add(pip);

    const mid = createRoundedSegment(def.w * 0.92, def.segs[1], def.d * 0.9, shellMat);
    pip.add(mid);

    const dip = new THREE.Group();
    dip.position.set(0, def.segs[1], 0);
    dip.add(createJointPin(def.d * 0.4, def.w * 0.85, pinMat, accentMat));
    pip.add(dip);

    const dist = createRoundedSegment(def.w * 0.84, def.segs[2], def.d * 0.82, shellMat);
    dip.add(dist);

    if (!isGhost) {
      const tip = new THREE.Mesh(new THREE.SphereGeometry(def.w * 0.41, 14, 12), accentMat);
      tip.position.set(0, def.segs[2], 0.008);
      tip.scale.set(1.0, 0.82, 0.95);
      dip.add(tip);
    }

    root.add(mcp);
    return {
      channelId: def.channelId,
      mcp,
      pip,
      dip,
      accentMats: [accentMat as THREE.MeshStandardMaterial],
      servoLedMat: servoLedMats[def.channelId - 1],
    };
  });

  // 2-axis Right-Hand Thumb (CH1 = CMC opposition, CH2 = MCP+IP curl) on +X side
  const oppAccentMat = makeAccentMat();
  const curlAccentMat = makeAccentMat();

  const oppPivot = new THREE.Group();
  oppPivot.rotation.order = 'YXZ';
  oppPivot.position.set(0.48, 0.46, 0.14);
  oppPivot.add(createJointPin(0.11, 0.22, pinMat, oppAccentMat));

  const metacarpal = createRoundedSegment(0.21, 0.46, 0.19, frameMat);
  oppPivot.add(metacarpal);

  const thumbMcp = new THREE.Group();
  thumbMcp.position.set(0, 0.46, 0);
  thumbMcp.add(createJointPin(0.088, 0.19, pinMat, curlAccentMat));
  oppPivot.add(thumbMcp);

  const thumbProx = createRoundedSegment(0.185, 0.38, 0.17, shellMat);
  thumbMcp.add(thumbProx);

  const thumbIp = new THREE.Group();
  thumbIp.position.set(0, 0.38, 0);
  thumbIp.add(createJointPin(0.075, 0.165, pinMat, curlAccentMat));
  thumbMcp.add(thumbIp);

  const thumbDist = createRoundedSegment(0.165, 0.3, 0.155, shellMat);
  thumbIp.add(thumbDist);

  if (!isGhost) {
    const thumbTip = new THREE.Mesh(new THREE.SphereGeometry(0.082, 14, 12), curlAccentMat);
    thumbTip.position.set(0, 0.3, 0.008);
    thumbTip.scale.set(1.0, 0.85, 0.95);
    thumbIp.add(thumbTip);
  }

  root.add(oppPivot);

  return {
    root,
    fingers,
    thumb: {
      oppPivot,
      mcp: thumbMcp,
      ip: thumbIp,
      oppAccentMat: oppAccentMat as THREE.MeshStandardMaterial,
      curlAccentMats: [curlAccentMat as THREE.MeshStandardMaterial],
      oppLedMat: servoLedMats[0],
      curlLedMat: servoLedMats[1],
    },
  };
}

function getChannelColorHex(ch: NormalizedChannelTelemetry | undefined, safetyState: string): number {
  if (!ch || ch.sensor_status !== 'ok') return 0xef4444;
  if (safetyState === 'contact_halt' || ch.servo_current_ma >= 500) return 0xdc2626;
  if (safetyState === 'link_loss_hold') return 0xf59e0b;
  if (ch.servo_current_ma >= 350) return 0xd97706;
  return 0x0b7a5c;
}

function applyPose(rig: HandRig, anglesDeg: number[], channelsById: Map<number, NormalizedChannelTelemetry>, safetyState: string, isGhost: boolean): void {
  const norm = (idx: number) => Math.max(0, Math.min(1, (anglesDeg[idx] ?? 0) / 80));

  // Fingers CH3..CH6
  for (const f of rig.fingers) {
    const u = norm(f.channelId - 1);
    f.mcp.rotation.x = u * 85 * DEG2RAD;
    f.pip.rotation.x = u * 95 * DEG2RAD;
    f.dip.rotation.x = u * 65 * DEG2RAD;

    if (!isGhost) {
      const hex = getChannelColorHex(channelsById.get(f.channelId), safetyState);
      for (const m of f.accentMats) {
        m.color.setHex(hex);
        m.emissive.setHex(hex);
      }
      f.servoLedMat.color.setHex(hex);
      f.servoLedMat.emissive.setHex(hex);
    }
  }

  // Thumb: CH1 = opposition across palm, CH2 = curl (Euler YXZ; pinch meets index @ u~0.55)
  const uOpp = norm(0);
  const uCurl = norm(1);
  rig.thumb.oppPivot.rotation.y = -(10 + uOpp * 42) * DEG2RAD;
  rig.thumb.oppPivot.rotation.x = (12 + uOpp * 24) * DEG2RAD;
  rig.thumb.oppPivot.rotation.z = -(40 - uOpp * 34) * DEG2RAD;
  rig.thumb.mcp.rotation.x = uCurl * 40 * DEG2RAD;
  rig.thumb.ip.rotation.x = uCurl * 54 * DEG2RAD;

  if (!isGhost) {
    const oppHex = getChannelColorHex(channelsById.get(1), safetyState);
    const curlHex = getChannelColorHex(channelsById.get(2), safetyState);
    rig.thumb.oppAccentMat.color.setHex(oppHex);
    rig.thumb.oppAccentMat.emissive.setHex(oppHex);
    rig.thumb.oppLedMat.color.setHex(oppHex);
    rig.thumb.oppLedMat.emissive.setHex(oppHex);
    for (const m of rig.thumb.curlAccentMats) {
      m.color.setHex(curlHex);
      m.emissive.setHex(curlHex);
    }
    rig.thumb.curlLedMat.color.setHex(curlHex);
    rig.thumb.curlLedMat.emissive.setHex(curlHex);
  }
}

export function RoboticHand3D({
  channels,
  safetyState,
  translatorSource,
  onQuickCalibrate,
  calibrating = false,
}: RoboticHand3DProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const channelsRef = useRef<NormalizedChannelTelemetry[]>(channels);
  const safetyRef = useRef<string>(safetyState);
  const showGhostRef = useRef<boolean>(false);
  const cameraRef = useRef<THREE.PerspectiveCamera | null>(null);
  const controlsRef = useRef<OrbitControls | null>(null);

  const [showGhost, setShowGhost] = useState(false);
  const [preset, setPreset] = useState<CameraPreset>('iso');
  const [webglError, setWebglError] = useState<string | null>(null);

  channelsRef.current = channels;
  safetyRef.current = safetyState;
  showGhostRef.current = showGhost;

  const applyPreset = (p: CameraPreset) => {
    setPreset(p);
    const cfg = CAMERA_PRESETS[p];
    if (cameraRef.current && controlsRef.current) {
      cameraRef.current.position.set(...cfg.pos);
      controlsRef.current.target.set(...cfg.target);
      controlsRef.current.update();
    }
  };

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: false });
    } catch {
      setWebglError('WebGL unavailable in this browser context.');
      return;
    }

    const width = el.clientWidth || 640;
    const height = el.clientHeight || 380;
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setSize(width, height);
    renderer.setClearColor(0xf3f6fa, 1);
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    el.innerHTML = '';
    el.appendChild(renderer.domElement);

    const scene = new THREE.Scene();

    const camera = new THREE.PerspectiveCamera(36, width / height, 0.1, 50);
    camera.position.set(...CAMERA_PRESETS.iso.pos);
    cameraRef.current = camera;

    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;
    controls.dampingFactor = 0.08;
    controls.target.set(...CAMERA_PRESETS.iso.target);
    controls.minDistance = 1.6;
    controls.maxDistance = 7.0;
    controls.update();
    controlsRef.current = controls;

    // Clean studio lighting
    scene.add(new THREE.HemisphereLight(0xffffff, 0xcbd5e1, 0.95));

    const keyLight = new THREE.DirectionalLight(0xffffff, 1.1);
    keyLight.position.set(3.2, 4.5, 4.0);
    keyLight.castShadow = true;
    keyLight.shadow.mapSize.set(1024, 1024);
    keyLight.shadow.camera.near = 0.5;
    keyLight.shadow.camera.far = 14;
    keyLight.shadow.camera.left = -2.2;
    keyLight.shadow.camera.right = 2.2;
    keyLight.shadow.camera.top = 2.5;
    keyLight.shadow.camera.bottom = -2.2;
    scene.add(keyLight);

    const rimLight = new THREE.DirectionalLight(0xbae6fd, 0.55);
    rimLight.position.set(-3.0, 2.5, -3.5);
    scene.add(rimLight);

    // Subtle studio floor + grid
    const floor = new THREE.Mesh(
      new THREE.PlaneGeometry(10, 10),
      new THREE.ShadowMaterial({ opacity: 0.08 })
    );
    floor.rotation.x = -Math.PI * 0.5;
    floor.position.y = -1.24;
    floor.receiveShadow = true;
    scene.add(floor);

    const grid = new THREE.GridHelper(6, 12, 0xcbd5e1, 0xe2e8f0);
    grid.position.y = -1.238;
    scene.add(grid);

    const actualRig = buildHandRig(false);
    const ghostRig = buildHandRig(true);
    ghostRig.root.visible = false;
    scene.add(actualRig.root);
    scene.add(ghostRig.root);

    const smoothActual = [0, 0, 0, 0, 0, 0];
    const smoothTarget = [0, 0, 0, 0, 0, 0];
    const channelsMap = new Map<number, NormalizedChannelTelemetry>();

    let rafId = 0;
    let lastTime = performance.now();

    const animate = (now: number) => {
      rafId = window.requestAnimationFrame(animate);
      const dt = Math.min(0.05, (now - lastTime) / 1000);
      lastTime = now;
      const lerpFactor = 1 - Math.exp(-dt * 28);

      const list = channelsRef.current;
      channelsMap.clear();
      for (const ch of list) {
        channelsMap.set(ch.channel_id, ch);
      }

      for (let i = 0; i < 6; i++) {
        const ch = channelsMap.get(i + 1);
        const goalActual = ch ? ch.actual_angle_deg : 0;
        const goalTarget = ch ? ch.target_angle_deg : 0;
        smoothActual[i] += (goalActual - smoothActual[i]) * lerpFactor;
        smoothTarget[i] += (goalTarget - smoothTarget[i]) * lerpFactor;
      }

      applyPose(actualRig, smoothActual, channelsMap, safetyRef.current, false);
      ghostRig.root.visible = showGhostRef.current;
      if (ghostRig.root.visible) {
        applyPose(ghostRig, smoothTarget, channelsMap, safetyRef.current, true);
      }

      controls.update();
      renderer.render(scene, camera);
    };
    rafId = window.requestAnimationFrame(animate);

    const onResize = () => {
      if (!el) return;
      const w = el.clientWidth || 640;
      const h = el.clientHeight || 380;
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
      renderer.setSize(w, h);
    };
    const ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(onResize) : null;
    ro?.observe(el);

    return () => {
      window.cancelAnimationFrame(rafId);
      ro?.disconnect();
      controls.dispose();
      renderer.dispose();
      cameraRef.current = null;
      controlsRef.current = null;
    };
  }, []);

  const shortLabels = ['Opp', 'Thm', 'Idx', 'Mid', 'Rng', 'Pnk'];

  return (
    <section className="card">
      <div className="card-header" style={{ flexWrap: 'wrap', gap: 8 }}>
        <div>
          <h2 className="card-title">3D Robotic Hand Preview (Right Hand · 6-DoF)</h2>
          <div style={{ fontSize: 12, color: 'var(--text-muted)', marginTop: 2 }}>
            Drag to orbit · Scroll to zoom · Mode:{' '}
            <strong className="mono">{translatorSource}</strong> · Safety:{' '}
            <strong className="mono">{safetyState}</strong>
          </div>
        </div>
        <div className="row" style={{ gap: 6, flexWrap: 'wrap' }}>
          {(['iso', 'palm', 'back', 'side'] as CameraPreset[]).map((p) => (
            <button
              key={p}
              type="button"
              className={`btn btn-sm ${preset === p ? 'btn-primary' : ''}`}
              onClick={() => applyPreset(p)}
              style={{ textTransform: 'capitalize' }}
            >
              {p}
            </button>
          ))}
          <button
            type="button"
            className={`btn btn-sm ${showGhost ? 'btn-ok' : ''}`}
            onClick={() => setShowGhost((v) => !v)}
          >
            Target Ghost {showGhost ? 'ON' : 'OFF'}
          </button>
          {onQuickCalibrate && (
            <button
              type="button"
              className="btn btn-sm btn-warn"
              disabled={calibrating}
              onClick={onQuickCalibrate}
            >
              {calibrating ? 'Sweeping (5s)...' : 'Calibrate Range (5s)'}
            </button>
          )}
        </div>
      </div>

      {webglError ? (
        <div className="empty-state">{webglError}</div>
      ) : (
        <div
          ref={containerRef}
          style={{
            width: '100%',
            height: 410,
            borderRadius: 8,
            overflow: 'hidden',
            border: '1px solid #d8e0ea',
            background: '#f3f6fa',
            cursor: 'grab',
          }}
        />
      )}

      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(6, minmax(0, 1fr))',
          gap: 6,
          marginTop: 10,
        }}
      >
        {shortLabels.map((lbl, idx) => {
          const ch = channels.find((c) => c.channel_id === idx + 1);
          const angle = ch?.actual_angle_deg ?? 0;
          const target = ch?.target_angle_deg ?? 0;
          return (
            <div
              key={lbl}
              style={{
                padding: '6px 8px',
                borderRadius: 6,
                background: '#f8fafc',
                border: '1px solid #e2e8f0',
                fontSize: 11.5,
                textAlign: 'center',
              }}
            >
              <div className="mono" style={{ fontWeight: 700, color: 'var(--text-secondary)' }}>
                CH{idx + 1} · {lbl}
              </div>
              <div className="mono tabular" style={{ fontSize: 13.5, fontWeight: 700 }}>
                {angle.toFixed(1)}°
              </div>
              <div className="mono" style={{ fontSize: 10.5, color: 'var(--text-muted)' }}>
                tgt {target.toFixed(1)}°
              </div>
            </div>
          );
        })}
      </div>
    </section>
  );
}
