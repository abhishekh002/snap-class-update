// Scores are detector confidence values, not probabilities of misconduct.
export const MIN_OBJECT_SCORE = 0.32;
const SAMPLE_MS = 500;
const PHONE_SCORE = 0.60;
const PHONE_SAMPLES = 4;

function validBox(box) {
  return box && [box.originX, box.originY, box.width, box.height].every(Number.isFinite)
    && box.width > 0 && box.height > 0;
}

// Allow some hand movement, but don't combine sightings in unrelated locations.
function samePhone(a, b) {
  const width = Math.min(a.originX + a.width, b.originX + b.width) - Math.max(a.originX, b.originX);
  const height = Math.min(a.originY + a.height, b.originY + b.height) - Math.max(a.originY, b.originY);
  if (width <= 0 || height <= 0) return false;
  const intersection = width * height;
  return intersection / (a.width * a.height + b.width * b.height - intersection) >= 0.2;
}

export function createObjectCheck(detector) {
  let lastCheck = -Infinity;
  let previous = [];
  return (video, now) => {
    if (now - lastCheck < SAMPLE_MS) return null;
    // Camera stalls and warning cooldowns break a run of consecutive sightings.
    if (now - lastCheck > 3 * SAMPLE_MS) previous = [];
    lastCheck = now;

    const { detections } = detector.detectForVideo(video, now);
    const current = [];
    for (const detection of detections ?? []) {
      const category = detection.categories?.[0];
      const name = category?.categoryName?.trim().toLowerCase();
      const phone = name === "cell phone" || name === "mobile phone";
      if (!phone && name !== "book" && name !== "remote") continue;
      if (!Number.isFinite(category.score) || category.score < (phone ? PHONE_SCORE : MIN_OBJECT_SCORE)) continue;
      const box = detection.boundingBox;
      if (phone && !validBox(box)) continue;

      const label = phone ? "phone" : name;
      let hits = 1;
      // Only compare with the preceding sample. Duplicate boxes in this frame
      // cannot add strikes, and a missed detection clears that object's history.
      for (const prior of previous) {
        if (prior.label === label && (!phone || samePhone(box, prior.box))) {
          hits = Math.max(hits, prior.hits + 1);
        }
      }
      if (hits >= (phone ? PHONE_SAMPLES : 2)) {
        previous = [];
        return label;
      }
      current.push({ label, hits, box });
    }
    previous = current;
    return null;
  };
}
