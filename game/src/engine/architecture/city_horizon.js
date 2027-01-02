/**
 * Ultra-light instanced 5th-century BCE outer-city skyline for the 760x760 terrain horizon.
 * Renders 140-220 distant sala houses, courtyard mansions, and watchtowers in just 3
 * InstancedMesh draw calls (~90-140 tris each, castShadow = false), replacing perimeter
 * forest behind fortified mahanagara cities.
 */
import * as THREE from "three";
import { MeshChunk } from "../mesh_chunk.js";
import { makeLocalFrame, addBarrelVaultRoof } from "./arch_primitives.js";

function buildSalaHouseGeo() {
  const ch = new MeshChunk("horizon", { withBend: false });
  const f = makeLocalFrame(0, 0, 0, 0);
  // Vertex colors matched to PBR-textured foreground houses (untextured material has no 0.37 texture lum)
  f.addBox(ch, 0, -0.4, 0, 7.2, 2.2, 5.4, 0x6c4230, 0.88, 0.25);
  f.addBox(ch, 0, 2.4, 0, 6.8, 3.6, 5.0, 0x746048, 0.96, 0.25);
  f.addBox(ch, 0, 2.3, 2.52, 6.9, 0.24, 0.14, 0x423020, 0.92, 0.3);
  f.addBox(ch, 0, 1.35, 2.54, 1.2, 1.85, 0.12, 0x1c140e, 0.8, 0.3);
  addBarrelVaultRoof(ch, ch, ch, f, 6.8, 5.0, 4.15, 2.15, 0.58, {
    roofHex: 0x7a3d28,
    finials: 1,
    withGavaksa: false,
    segArc: 6,
  });
  return ch.buildGeometry();
}

function buildCourtyardMansionGeo() {
  const ch = new MeshChunk("horizon", { withBend: false });
  const f = makeLocalFrame(0, 0, 0, 0);
  f.addBox(ch, 0, -0.3, 0, 11.4, 2.4, 9.6, 0x6e5a44, 0.90, 0.2);
  f.addBox(ch, 0, 0.95, 0, 11.8, 0.24, 10.0, 0x723c28, 0.94, 0.2);
  f.addBox(ch, 0, 3.6, -1.6, 8.6, 5.4, 5.2, 0x7c664c, 0.98, 0.25);
  f.addBox(ch, 0, 3.4, 1.08, 8.8, 0.34, 0.65, 0x4a3424, 0.94, 0.3);
  addBarrelVaultRoof(ch, ch, ch, f, 8.6, 5.2, 6.25, 2.55, 0.65, {
    roofHex: 0x743824,
    finials: 2,
    withGavaksa: false,
    segArc: 6,
  });
  return ch.buildGeometry();
}

function buildBastionTowerGeo() {
  const ch = new MeshChunk("horizon", { withBend: false });
  const f = makeLocalFrame(0, 0, 0, 0);
  f.addBox(ch, 0, 2.4, 0, 4.6, 7.6, 4.6, 0x683f2d, 0.94, 0.25);
  f.addBox(ch, 0, 6.6, 0, 5.2, 1.2, 5.2, 0x4c3626, 0.96, 0.3);
  addBarrelVaultRoof(ch, ch, ch, f, 5.0, 5.0, 7.2, 1.9, 0.55, {
    roofHex: 0x6e3622,
    finials: 1,
    withGavaksa: false,
    segArc: 6,
  });
  return ch.buildGeometry();
}

export function buildCityHorizonArchetypes() {
  return {
    sala_house: buildSalaHouseGeo(),
    courtyard_mansion: buildCourtyardMansionGeo(),
    bastion_tower: buildBastionTowerGeo(),
  };
}

/**
 * Populates the outer city sector of the 760x760 world with instanced rooftops & towers.
 * Returns the disposable material used (or null if none placed).
 */
export function mountCityHorizon({
  root,
  terrainField,
  rand,
  qualityProfile,
  citySectorFn,
  horizonArchetypes,
  applyShader,
  baseCount = 175,
}) {
  if (!citySectorFn || !horizonArchetypes) return;

  const targetCount = Math.round(baseCount * (qualityProfile?.cityHorizonMul ?? 1.0));
  const buckets = {
    sala_house: [],
    courtyard_mansion: [],
    bastion_tower: [],
  };
  const tints = ["#ffffff", "#f4eadc", "#eadcc6", "#f8f0e2", "#e4d2bc"];
  const placed = [];

  // Grid-aligned urban blocks with subtle organic jitter
  let tries = 0;
  while (placed.length < targetCount && tries < 6500) {
    tries++;
    const bx = Math.round((-150 + rand() * 340) / 15) * 15;
    const bz = Math.round((-290 + rand() * 255) / 15) * 15;
    const x = bx + (rand() - 0.5) * 4.2;
    const z = bz + (rand() - 0.5) * 4.2;
    const dist = Math.hypot(x, z);
    if (dist > 315) continue;
    if (!citySectorFn(x, z, true)) continue;
    if (terrainField.getWaterSignedDistance(x, z) < 7.5) continue;
    if (terrainField.getSlope(x, z) > 0.28) continue;

    let clash = false;
    for (const p of placed) {
      if (Math.hypot(x - p.x, z - p.z) < 11.2) {
        clash = true;
        break;
      }
    }
    if (clash) continue;

    const r = rand();
    const kind = r < 0.11 ? "bastion_tower" : r < 0.42 ? "courtyard_mansion" : "sala_house";
    const yaw = (Math.floor(rand() * 4) * Math.PI * 0.5) + (rand() - 0.5) * 0.08;
    const sc = kind === "bastion_tower" ? 0.92 + rand() * 0.30 : 0.88 + rand() * 0.34;
    const y = terrainField.getTerrainHeight(x, z);
    const entry = {
      x,
      y,
      z,
      yaw,
      scaleXZ: sc,
      scaleY: sc * (0.92 + rand() * 0.22),
      tint: tints[Math.floor(rand() * tints.length)],
    };
    buckets[kind].push(entry);
    placed.push(entry);
  }

  if (placed.length === 0) return;

  const mat = new THREE.MeshStandardMaterial({
    color: "#ffffff",
    vertexColors: true,
    roughness: 0.90,
    side: THREE.DoubleSide,
  });
  if (applyShader) applyShader(mat, "arch");

  const dummy = new THREE.Object3D();
  const cTmp = new THREE.Color();
  for (const [kind, list] of Object.entries(buckets)) {
    if (list.length === 0) continue;
    const geo = horizonArchetypes[kind];
    const mesh = new THREE.InstancedMesh(geo, mat, list.length);
    mesh.name = `city_horizon_${kind}`;
    list.forEach((b, i) => {
      dummy.position.set(b.x, b.y - 0.35, b.z);
      dummy.rotation.set(0, b.yaw, 0);
      dummy.scale.set(b.scaleXZ, b.scaleY, b.scaleXZ);
      dummy.updateMatrix();
      mesh.setMatrixAt(i, dummy.matrix);
      cTmp.set(b.tint);
      mesh.setColorAt(i, cTmp);
    });
    mesh.instanceMatrix.needsUpdate = true;
    if (mesh.instanceColor) mesh.instanceColor.needsUpdate = true;
    mesh.castShadow = false;
    mesh.receiveShadow = true;
    root.add(mesh);
  }
}
