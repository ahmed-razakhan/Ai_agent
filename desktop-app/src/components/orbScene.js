// NEXA orb: a three.js scene for the home screen. GSAP runs the intro and the
// listening state, and the frame loop runs on GSAP's ticker.
import * as THREE from "three";
import gsap from "gsap";

// Theme colours for the orb. Change these to change the look.
export const ORB_PALETTE = {
  core: 0x04262b, // deep teal centre
  glow: 0x2dd4bf, // teal
  gold: 0xfbbf24, // gold accent ring
  mint: 0x5eead4, // light mint ring
  spark: 0xa7f3d0, // particles
};

export function createOrbScene(container, palette = ORB_PALETTE) {
  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.setClearColor(0x000000, 0);
  renderer.domElement.className = "orb-canvas";
  container.appendChild(renderer.domElement);

  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(42, 1, 0.1, 100);
  camera.position.z = 5.3;

  const group = new THREE.Group();
  scene.add(group);

  // Core: a solid dark sphere with a lit wireframe on top.
  const core = new THREE.Mesh(
    new THREE.IcosahedronGeometry(1, 4),
    new THREE.MeshBasicMaterial({ color: palette.core }),
  );
  const wire = new THREE.Mesh(
    new THREE.IcosahedronGeometry(1.015, 2),
    new THREE.MeshBasicMaterial({
      color: palette.glow,
      wireframe: true,
      transparent: true,
      opacity: 0.28,
    }),
  );
  group.add(core, wire);

  // Three rings, each tilted differently.
  const ringSpecs = [
    { radius: 1.5, tube: 0.022, color: palette.glow, tilt: [1.2, 0.1, 0], speed: 0.9 },
    { radius: 1.78, tube: 0.014, color: palette.gold, tilt: [0.6, 1.1, 0.3], speed: -0.6 },
    { radius: 2.05, tube: 0.01, color: palette.mint, tilt: [1.9, 0.5, 1.0], speed: 0.4 },
  ];
  const rings = ringSpecs.map((spec) => {
    const mesh = new THREE.Mesh(
      new THREE.TorusGeometry(spec.radius, spec.tube, 12, 180),
      new THREE.MeshBasicMaterial({ color: spec.color, transparent: true, opacity: 0.9 }),
    );
    mesh.rotation.set(...spec.tilt);
    group.add(mesh);
    return { mesh, speed: spec.speed };
  });

  // Floating particles around the orb.
  const count = 420;
  const positions = new Float32Array(count * 3);
  for (let i = 0; i < count; i++) {
    const radius = 2.3 + Math.random() * 0.9;
    const theta = Math.random() * Math.PI * 2;
    const phi = Math.acos(2 * Math.random() - 1);
    positions[i * 3] = radius * Math.sin(phi) * Math.cos(theta);
    positions[i * 3 + 1] = radius * Math.sin(phi) * Math.sin(theta);
    positions[i * 3 + 2] = radius * Math.cos(phi);
  }
  const particleGeometry = new THREE.BufferGeometry();
  particleGeometry.setAttribute("position", new THREE.BufferAttribute(positions, 3));
  const particles = new THREE.Points(
    particleGeometry,
    new THREE.PointsMaterial({ color: palette.spark, size: 0.025, transparent: true, opacity: 0.85 }),
  );
  group.add(particles);

  // GSAP tweens these values. energy goes up while NEXA listens or speaks; level follows the voice.
  const state = { energy: 0, level: 0 };

  // Intro: the orb grows in.
  group.scale.set(0.6, 0.6, 0.6);
  gsap.to(group.scale, { x: 1, y: 1, z: 1, duration: 1.3, ease: "power3.out" });

  function frame() {
    const time = performance.now() / 1000;
    const speed = 1 + state.energy * 2.2;

    rings.forEach((ring) => {
      ring.mesh.rotation.z += ring.speed * 0.006 * speed;
    });

    particles.rotation.y += 0.0015 * speed;
    group.rotation.y = Math.sin(time * 0.25) * 0.25;

    const pulse = 1 + Math.sin(time * 1.6) * 0.02 + state.energy * state.level * 0.18;
    core.scale.setScalar(pulse);
    wire.scale.setScalar(pulse);

    renderer.render(scene, camera);
  }
  gsap.ticker.add(frame);

  function resize() {
    const width = container.clientWidth || 340;
    const height = container.clientHeight || width;
    renderer.setSize(width, height, false);
    camera.aspect = width / height;
    camera.updateProjectionMatrix();
  }
  const observer = new ResizeObserver(resize);
  observer.observe(container);
  resize();

  return {
    setActive(active) {
      gsap.to(state, { energy: active ? 1 : 0, duration: 0.7, ease: "power2.out" });
    },
    setLevel(level) {
      gsap.to(state, {
        level: Math.max(0, Math.min(1, level)),
        duration: 0.12,
        ease: "power1.out",
      });
    },
    destroy() {
      gsap.ticker.remove(frame);
      observer.disconnect();
      gsap.killTweensOf(state);
      gsap.killTweensOf(group.scale);
      scene.traverse((object) => {
        if (object.geometry) object.geometry.dispose();
        if (object.material) object.material.dispose();
      });
      renderer.dispose();
      renderer.domElement.remove();
    },
  };
}
