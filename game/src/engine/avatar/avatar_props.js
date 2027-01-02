/**
 * Double-walled iron-clay alms bowl (patta) with optional cooked white-rice mound.
 */
import * as THREE from "three";
import { hash2 } from "../math_utils.js";
import { createRiceTextures } from "./avatar_textures.js";

export function buildAlmsBowl() {
  const pattaGroup = new THREE.Group();
  pattaGroup.name = "prop_alms_bowl";
  pattaGroup.visible = false;

  const bowlPts = [
    new THREE.Vector2(0.0, 0.0),
    new THREE.Vector2(0.048, 0.004),
    new THREE.Vector2(0.088, 0.025),
    new THREE.Vector2(0.114, 0.068),
    new THREE.Vector2(0.118, 0.112),
    new THREE.Vector2(0.107, 0.150),
    // Rounded lip (~6 mm wall thickness)
    new THREE.Vector2(0.1045, 0.156),
    new THREE.Vector2(0.1005, 0.1565),
    new THREE.Vector2(0.098, 0.151),
    // Inner wall
    new THREE.Vector2(0.111, 0.111),
    new THREE.Vector2(0.107, 0.069),
    new THREE.Vector2(0.082, 0.030),
    new THREE.Vector2(0.044, 0.011),
    new THREE.Vector2(0.0, 0.008),
  ];
  const bowlGeo = new THREE.LatheGeometry(bowlPts, 32);
  const bowlMat = new THREE.MeshStandardMaterial({
    color: "#3d3530",
    roughness: 0.34,
    metalness: 0.26,
    side: THREE.FrontSide,
  });
  const bowlMesh = new THREE.Mesh(bowlGeo, bowlMat);
  bowlMesh.castShadow = true;
  bowlMesh.receiveShadow = true;

  const ricePts = [
    new THREE.Vector2(0.106, 0.118),
    new THREE.Vector2(0.095, 0.132),
    new THREE.Vector2(0.076, 0.143),
    new THREE.Vector2(0.052, 0.152),
    new THREE.Vector2(0.025, 0.158),
    new THREE.Vector2(0.0, 0.160),
  ];
  const riceGeo = new THREE.LatheGeometry(ricePts, 32);
  const rPos = riceGeo.attributes.position;
  for (let i = 0; i < rPos.count; i++) {
    const vx = rPos.getX(i);
    const vy = rPos.getY(i);
    const vz = rPos.getZ(i);
    const rad = Math.hypot(vx, vz);
    if (rad < 0.092) {
      const bump = (hash2(vx * 37.3 + 1.1, vz * 41.7 + 2.3) - 0.5) * 0.005 * (1 - rad / 0.10);
      rPos.setY(i, vy + bump);
    }
  }
  riceGeo.computeVertexNormals();
  const riceTex = createRiceTextures();
  const riceMat = new THREE.MeshStandardMaterial({
    color: "#f4eee2",
    map: riceTex.map,
    normalMap: riceTex.normalMap,
    normalScale: new THREE.Vector2(0.75, 0.75),
    roughness: 0.80,
    metalness: 0.0,
    side: THREE.FrontSide,
  });
  const riceMesh = new THREE.Mesh(riceGeo, riceMat);
  riceMesh.name = "prop_alms_rice";
  riceMesh.castShadow = true;
  riceMesh.receiveShadow = true;
  riceMesh.visible = false;

  pattaGroup.add(bowlMesh, riceMesh);
  pattaGroup.userData.riceMesh = riceMesh;
  return pattaGroup;
}
