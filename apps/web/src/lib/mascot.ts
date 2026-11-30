// Mylo's states, driven by real pipeline events (never timers), shared by
// the Stylist page and the floating corner Mylo.
//
// Each state maps to a pose. Today a pose is the layered Mylo from the
// homepage plus a CSS pose and a small prop; when the final pose sheet
// arrives, set `image` (a transparent WebP) and the stage crossfades to it.
// A Rive or Lottie animation can replace the stage the same way: nothing
// in the chat or the pipeline changes.

import installed from "./mascot-poses.json";

export type MascotState =
  | "idle" | "listening" | "researching" | "crafting" | "searching"
  | "hmm" | "tailoring" | "reveal" | "celebrate" | "oops";

export interface Pose {
  /** Short description of the gesture (also the accessible label). */
  gesture: string;
  /** Default status line when the event brings none. */
  line?: string;
  /** Final pose image (transparent WebP), once the pose sheet exists. */
  image?: string;
  /** Prop shown with the interim pose. */
  prop?: "phone" | "notepad" | "hanger" | "bulb" | "pin" | "sparkles" | "thumbs" | "sweat";
}

export const POSES: Record<MascotState, Pose> = {
  idle: { gesture: "Mylo, ready to style you" },
  listening: { gesture: "Mylo leaning in, listening" },
  researching: { gesture: "Mylo checking his phone", line: "Looking things up…", prop: "phone" },
  crafting: { gesture: "Mylo sketching on a notepad", line: "Sketching your look…", prop: "notepad" },
  searching: { gesture: "Mylo rummaging through the rail", line: "Raiding your wardrobe…", prop: "hanger" },
  hmm: { gesture: "Mylo scratching his head, then a lightbulb", line: "Hmm… I've got a plan…", prop: "bulb" },
  tailoring: { gesture: "Mylo pinning a garment", line: "Adding the finishing touches…", prop: "pin" },
  reveal: { gesture: "Mylo doing a ta-da", line: "Here's your look ✨", prop: "sparkles" },
  celebrate: { gesture: "Mylo giving a thumbs up", line: "Saved!", prop: "thumbs" },
  oops: { gesture: "Mylo with a sheepish shrug", line: "Give me a sec…", prop: "sweat" },
};

// Final pose images, once generated and approved
// (apps/api/scripts/make_mylo_poses.py --install writes mascot-poses.json).
for (const [state, image] of Object.entries(installed as Record<string, string>)) {
  if (state in POSES) POSES[state as MascotState].image = image;
}

/** States that come from the server's status events. */
export function fromServer(state: string): MascotState {
  return (state in POSES ? state : "idle") as MascotState;
}

export const MIN_HOLD_MS = 600;
