import { getMotionPreference, type MotionPreference } from "../motion/motionPreference";
import { browserPrefersReducedMotion } from "../motion/reducedMotion";

export type BurstIntensity = "small" | "large";
export type BurstOrigin = { x: number; y: number } | DOMRect;

export interface BurstEnvironment {
  random: () => number;
  document: Document;
  prefersReducedMotion: () => boolean;
  getMotion: () => MotionPreference;
}

export const PARTICLE_COUNTS: Readonly<
  Record<MotionPreference, Readonly<Record<BurstIntensity, number>>>
> = {
  calm: { small: 0, large: 40 },
  playful: { small: 60, large: 150 },
};

export const PARTICLE_CLASS = "celebrate-particle";

const MIN_DURATION_MS = 1500;
const DURATION_SPREAD_MS = 500;
const MAX_DELAY_MS = 200;
const SPREAD_X_PX = 1000;
const SPREAD_Y_PX = 800;
const MAX_ROTATION_DEG = 520;
const MIN_SIZE_PX = 4;
const SIZE_SPREAD_PX = 5;
const MIN_GLOW_PX = 10;
const GLOW_SPREAD_PX = 10;
const WARM_HUE = { from: 30, spread: 50, saturation: 100 };
const COOL_HUE = { from: 200, spread: 50, saturation: 70 };
const COOL_SHARE = 0.25;
const EASING = "cubic-bezier(0, .9, .57, 1)";

export function viewportCenter(): BurstOrigin {
  return { x: window.innerWidth / 2, y: window.innerHeight / 2 };
}

export function particleCount(motion: MotionPreference, intensity: BurstIntensity): number {
  return PARTICLE_COUNTS[motion][intensity];
}

function centerOf(origin: BurstOrigin): { x: number; y: number } {
  if ("width" in origin) {
    return { x: origin.left + origin.width / 2, y: origin.top + origin.height / 2 };
  }
  return origin;
}

function particleColor(random: () => number): string {
  const hue = random() < COOL_SHARE ? COOL_HUE : WARM_HUE;
  return `hsl(${random() * hue.spread + hue.from}, ${hue.saturation}%, 50%)`;
}

function launchParticle({ x, y }: { x: number; y: number }, env: BurstEnvironment): void {
  const { random } = env;
  const particle = env.document.createElement("div");
  // Browsers without the Web Animations API would leave the particles on the page for good.
  if (typeof particle.animate !== "function") {
    return;
  }

  const color = particleColor(random);
  const size = random() * SIZE_SPREAD_PX + MIN_SIZE_PX;
  particle.className = PARTICLE_CLASS;
  particle.style.background = color;
  particle.style.boxShadow = `0 0 ${Math.floor(random() * GLOW_SPREAD_PX + MIN_GLOW_PX)}px ${color}`;
  particle.style.width = `${size}px`;
  particle.style.height = `${size}px`;
  env.document.body.appendChild(particle);

  const endX = x + (random() - 0.5) * SPREAD_X_PX;
  const endY = y + (random() - 0.5) * SPREAD_Y_PX;
  const animation = particle.animate(
    [
      { transform: `translate(-50%, -50%) translate(${x}px, ${y}px) rotate(0deg)`, opacity: 1 },
      {
        transform: `translate(-50%, -50%) translate(${endX}px, ${endY}px) rotate(${random() * MAX_ROTATION_DEG}deg)`,
        opacity: 0,
      },
    ],
    {
      duration: MIN_DURATION_MS + random() * DURATION_SPREAD_MS,
      delay: random() * MAX_DELAY_MS,
      easing: EASING,
    },
  );
  const remove = () => {
    particle.remove();
  };
  animation.onfinish = remove;
  animation.oncancel = remove;
}

function createBrowserEnvironment(): BurstEnvironment {
  return {
    random: Math.random,
    document,
    prefersReducedMotion: browserPrefersReducedMotion,
    getMotion: getMotionPreference,
  };
}

/**
 * A burst of particles from a point or from the centre of a rectangle. The amount follows
 * the motion preference; nothing is drawn under reduced motion.
 */
export function burstFrom(
  origin: BurstOrigin,
  intensity: BurstIntensity,
  env: BurstEnvironment = createBrowserEnvironment(),
): void {
  if (env.prefersReducedMotion()) {
    return;
  }
  const center = centerOf(origin);
  const count = particleCount(env.getMotion(), intensity);
  for (let launched = 0; launched < count; launched += 1) {
    launchParticle(center, env);
  }
}
