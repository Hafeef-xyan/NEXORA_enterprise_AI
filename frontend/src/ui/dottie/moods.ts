/** Where a hand is, and the curve of the arm that reaches it. */
interface Arm {
  path: string;
  hand: readonly [x: number, y: number];
}

type Eyes = "open" | "wide" | "up" | "down" | "aside" | "narrow" | "happy" | "shut";
type Mouth = "grin" | "talk" | "smile" | "flat" | "sad" | "none";
type Prop = "thought" | "pen" | "sparks" | "question" | "puddle" | "halt" | "snore" | "taps";

export interface Pose {
  /** What the mood says, in words, for the kit and for status text. */
  label: string;
  left: Arm;
  right: Arm;
  eyes: Eyes;
  mouth: Mouth;
  /** Two strokes over the eyes. */
  brows?: readonly [string, string];
  prop?: Prop;
  /** Degrees; the head leans to listen. */
  tilt?: number;
  /** The free arm waves. */
  waving?: boolean;
  /** She taps on the glass, towards the person. */
  tapping?: boolean;
  /** The eyeshade comes down. */
  visorDown?: boolean;
}

const LEFT_DOWN: Arm = { path: "M58 172Q26 188 38 216", hand: [38, 216] };
const RIGHT_DOWN: Arm = { path: "M182 172Q214 188 202 216", hand: [202, 216] };
const RAISED_BROWS = ["M84 122q12-8 24-2", "M132 118q14-6 24 4"] as const;

/** Dottie's moods, drawn in one 240-wide space (see Dottie.tsx). */
export const POSES = {
  hello: {
    label: "Hello",
    left: LEFT_DOWN,
    right: { path: "M182 172Q222 160 218 112", hand: [218, 112] },
    eyes: "open",
    mouth: "grin",
    waving: true,
  },
  listening: {
    label: "Listening",
    left: LEFT_DOWN,
    right: { path: "M182 172Q228 168 200 138", hand: [200, 138] },
    eyes: "wide",
    mouth: "smile",
    tilt: 5,
  },
  thinking: {
    label: "Thinking",
    left: LEFT_DOWN,
    right: { path: "M182 176Q218 218 158 208", hand: [158, 208] },
    eyes: "up",
    mouth: "flat",
    brows: RAISED_BROWS,
    prop: "thought",
  },
  working: {
    label: "Working",
    left: { path: "M58 172Q18 150 34 112", hand: [34, 112] },
    right: { path: "M182 172Q222 150 206 112", hand: [206, 112] },
    eyes: "wide",
    mouth: "grin",
  },
  writing: {
    label: "Writing",
    left: { path: "M58 172Q30 214 74 222", hand: [74, 222] },
    right: { path: "M182 172Q220 186 196 214", hand: [196, 214] },
    eyes: "down",
    mouth: "smile",
    prop: "pen",
  },
  speaking: {
    label: "Speaking",
    left: LEFT_DOWN,
    right: { path: "M182 172Q224 176 220 138", hand: [220, 138] },
    eyes: "open",
    mouth: "talk",
    brows: RAISED_BROWS,
  },
  delighted: {
    label: "Delighted",
    left: { path: "M58 172Q14 146 40 104", hand: [40, 104] },
    right: { path: "M182 172Q226 146 200 104", hand: [200, 104] },
    eyes: "happy",
    mouth: "grin",
    prop: "sparks",
  },
  curious: {
    label: "Curious",
    left: LEFT_DOWN,
    right: { path: "M182 172Q220 168 212 124", hand: [212, 124] },
    eyes: "open",
    mouth: "smile",
    brows: ["M84 126h24", "M132 112q14-8 26 2"],
    prop: "question",
  },
  sorry: {
    label: "Sorry",
    left: { path: "M58 180Q40 210 60 232", hand: [60, 232] },
    right: { path: "M182 180Q200 210 180 232", hand: [180, 232] },
    eyes: "down",
    mouth: "sad",
    brows: ["M82 128l24-9", "M158 128l-24-9"],
    prop: "puddle",
  },
  firm: {
    label: "Firm",
    left: { path: "M58 172Q30 196 62 206", hand: [62, 206] },
    right: { path: "M182 172Q226 170 216 126", hand: [216, 126] },
    eyes: "narrow",
    mouth: "flat",
    brows: ["M82 124l28 10", "M158 124l-28 10"],
    prop: "halt",
    visorDown: true,
  },
  noticed: {
    label: "Noticed something",
    left: LEFT_DOWN,
    right: { path: "M182 172Q216 166 206 122", hand: [206, 122] },
    eyes: "wide",
    mouth: "smile",
    brows: RAISED_BROWS,
    prop: "taps",
    tapping: true,
  },
  discreet: {
    label: "Discreet",
    left: LEFT_DOWN,
    right: { path: "M182 176Q220 214 128 190", hand: [128, 190] },
    eyes: "aside",
    mouth: "none",
    brows: RAISED_BROWS,
  },
  dozing: {
    label: "Dozing",
    left: LEFT_DOWN,
    right: RIGHT_DOWN,
    eyes: "shut",
    mouth: "smile",
    prop: "snore",
  },
} satisfies Record<string, Pose>;

export type DottieMood = keyof typeof POSES;

export const DOTTIE_MOODS = Object.keys(POSES) as DottieMood[];
