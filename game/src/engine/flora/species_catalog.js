/**
 * Real-world botanical height ranges, allometric scaling helpers, species sampling,
 * and regional Ancient Indian flora color palettes.
 */

// Real-world botanical height ranges (meters) for Gangetic Plain & Terai species
// Sources: Wikipedia, World Agroforestry, FAO, PFAF, Flowers of India, Useful Tropical Plants
// Tuple: [min_young_m, max_mature_m]
export const SPECIES_HEIGHT_RANGES = {
  sala:    [7.0, 38.0], // Shorea robusta: avg 18-32 m, max 35-50 m
  banyan:  [6.5, 28.0], // Ficus benghalensis: up to 20-30 m (vast spread)
  pipal:   [6.5, 32.0], // Ficus religiosa: up to 25-30 m (occ. 35 m)
  mango:   [5.0, 26.0], // Mangifera indica: unpruned up to 20-30 m
  bamboo:  [6.0, 26.0], // D. strictus (8-16 m) to Bambusa bambos (25-35 m)
  palmyra: [7.0, 30.0], // Borassus flabellifer: frequently 20-30 m
  palasa:  [4.5, 17.5], // Butea monosperma: typically 10-15 m, max 15-20 m
  nimba:   [5.5, 24.0], // Azadirachta indica: 15-20 m, occ. up to 30 m
  acacia:  [4.5, 17.0], // Vachellia nilotica / Senegalia catechu: 5-20 m (avg 10-15 m)
  campaka: [6.5, 36.0], // Magnolia champaca: canopy tree up to 30-50 m
  simsapa: [6.0, 26.0], // Dalbergia sissoo: typically 20-25 m, occ. 30 m
};

// Skewed multi-aged woodland distribution:
//   25% young saplings (0.0-0.28), 55% mature canopy (0.28-0.78), 20% towering emergents (0.78-1.0)
export function sampleHeightT(r) {
  if (r < 0.25) return (r / 0.25) * 0.28;
  if (r < 0.80) return 0.28 + ((r - 0.25) / 0.55) * 0.50;
  return 0.78 + ((r - 0.80) / 0.20) * 0.22;
}

export function treeHeightForSpecies(species, r) {
  const [lo, hi] = SPECIES_HEIGHT_RANGES[species] || [6.0, 24.0];
  return lo + (hi - lo) * sampleHeightT(r);
}

export function treeTraits(rFn, landmark = false) {
  if (landmark) {
    return {
      girth: 0.96 + rFn() * 0.24,
      foliage: 1.04 + rFn() * 0.28,
      spread: 0.96 + rFn() * 0.18,
    };
  }
  return {
    girth: 0.68 + rFn() * 0.72,
    foliage: 0.55 + rFn() * 0.90,
    spread: 0.78 + rFn() * 0.46,
  };
}

export function pickWeightedSpecies(weights, r) {
  const entries = Object.entries(weights).filter(([, w]) => w > 0);
  const total = entries.reduce((s, [, w]) => s + w, 0) || 1;
  let acc = r * total;
  for (const [k, w] of entries) {
    acc -= w;
    if (acc <= 0) return k;
  }
  return entries[0]?.[0] || "sala";
}

// Sublinear allometric scaling: keeps towering 25-38m trees stately instead of ballooning trunks/crowns
export function alloR(h, refH, refR, girth = 1.0) {
  return refR * Math.pow(Math.max(0.35, h / refH), 0.62) * girth;
}

export function alloSpan(h, refH, refSpan) {
  return refSpan * Math.pow(Math.max(0.45, h / refH), 0.54);
}

export function getBotanicalPalettes(aridity = 0.22) {
  return {
    greens: aridity > 0.6
      ? [0x7e8a42, 0x949a4c, 0x627036, 0xaba454, 0x74803e, 0x8d8848]
      : [0x588435, 0x6c963c, 0x3e652a, 0x869e44, 0x4b7732, 0x345a2c, 0x94aa46],
    salaPalette: [0x366226, 0x2c5222, 0x4f7d2f, 0x638c36, 0x446d2c, 0x76963c],
    banyanPalette: [0x2d5824, 0x39682a, 0x4a782f, 0x24491f, 0x5c8434],
    pipalPalette: [0x2e6426, 0x3c772d, 0x4f8c35, 0x649b3f, 0x94a846, 0xb87e42],
    mangoPalette: [0x244e23, 0x2f5e27, 0x3c6d2c, 0x567f30, 0x6b8f34],
    bambooPalette: [0x6e8d38, 0x829f42, 0x5a792e, 0x98af4e],
    palmPalette: [0x4c6f2f, 0x5f8236, 0x3e5e26, 0x749040],
    palasaLeafPalette: [0x466d2d, 0x587e34, 0x68883a],
    palasaBloomPalette: [0xe8481d, 0xf46d22, 0xff942e, 0xd83b18],
    nimbaPalette: [0x467430, 0x5a8838, 0x6b9840, 0x3e6628],
    acaciaPalette: [0x586d34, 0x6b803d, 0x7c8e46, 0x4d602c],
    campakaPalette: [0x285626, 0x36682c, 0x467932, 0x558638],
    simsapaPalette: [0x4b7334, 0x5e843c, 0x709244, 0x3d5e2b],
    dryLeaves: [0xbc7c36, 0xa1622a, 0xd49a48, 0x8a512a, 0xc98b3e, 0x7c4f2b],
    stoneTints: [0xffffff, 0xe2ddd2, 0xc8c2b4, 0xbab4a6, 0xc9bfa8],
    cardPalettes: aridity > 0.6
      ? {
          sala:    [0x9ab66a, 0xacc478, 0xbcd286, 0x8aa45c],
          banyan:  [0x88aa62, 0x9ab870, 0xaec67e, 0x7c9c56],
          pipal:   [0x9ec06c, 0xb0ce7c, 0xc4da8c, 0xd4c278],
          mango:   [0x86a65e, 0x98b46c, 0xa8c27a, 0x789852],
          nimba:   [0x98ba6a, 0xaac878, 0xbad486, 0x88a85c],
          acacia:  [0xacb66e, 0xbec67c, 0xcad48a, 0x9aa460],
          simsapa: [0x98b46a, 0xaac278, 0xbcce84, 0x88a45e],
          bamboo:  [0xb4cc72, 0xc6da80, 0xa2bc64, 0xd2e28e],
          palmyra: [0xa6be6e, 0xb8ce7e, 0xc6dc8c, 0x96ae60],
          palasa:  [0xf6f2ec, 0xffece0, 0xffe4d2],
          campaka: [0x98b86a, 0xaac678, 0xbcd486],
        }
      : {
          sala:    [0x86b466, 0x9ac476, 0xacd484, 0xbce094],
          banyan:  [0x76a25c, 0x88b46a, 0x9cc478, 0xaed286],
          pipal:   [0x88b866, 0x9cc876, 0xb4da86, 0xc8e498, 0xd8c67c],
          mango:   [0x6e9c58, 0x82b066, 0x96c074, 0xa8cc82],
          nimba:   [0x84b668, 0x98c678, 0xacd488, 0xbce096],
          acacia:  [0x9ab268, 0xaec476, 0xc0d484, 0x8ea45e],
          simsapa: [0x86b268, 0x9ac278, 0xaed088, 0x7aa45e],
          bamboo:  [0xa6c86e, 0xbad87e, 0x92b860, 0xcce28e],
          palmyra: [0x98be6c, 0xacce7c, 0xc0dc8c, 0x88ae60],
          palasa:  [0xf6f2ec, 0xffece0, 0xffe4d2],
          campaka: [0x84b468, 0x98c478, 0xacd488],
        },
  };
}
