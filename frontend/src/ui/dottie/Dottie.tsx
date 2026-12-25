import { useId, type Ref } from "react";

import { AGENTS, type AgentId } from "@/lib/agents";
import { cx } from "@/lib/cx";

import "./dottie.css";
import { POSES, type DottieMood, type Pose } from "./moods";

/** dot and peek are the drop and her eyes; perch and stage are all of
 * her. A stage fills the width it is given, up to a limit. */
export type DottieSize = "dot" | "peek" | "perch" | "stage";

export interface DottieProps {
  mood?: DottieMood;
  size?: DottieSize;
  /** Agents running now: one dot each circles her while she works. */
  agents?: readonly AgentId[];
  /** Never move. */
  still?: boolean;
  className?: string;
  ref?: Ref<SVGSVGElement>;
}

const SIZE_CLASS: Record<DottieSize, string> = {
  dot: "w-5",
  peek: "w-8",
  perch: "w-24",
  stage: "w-full max-w-md",
};

const DROP =
  "M120 26C112 66 50 96 50 162C50 206 82 234 120 234S190 206 190 162C190 102 142 82 144 44C145 24 124 10 120 26Z";

const NO_AGENTS: readonly AgentId[] = [];

/**
 * Dottie, NEXORA's character: a drop of ink from the first ledger.
 *
 * She is decoration, hidden from assistive technology: whatever she
 * acts out must also be on the screen in words.
 */
export function Dottie({
  mood = "hello",
  size = "perch",
  agents = NO_AGENTS,
  still = false,
  className,
  ref,
}: DottieProps) {
  const small = size === "dot" || size === "peek";
  return (
    <svg
      ref={ref}
      viewBox={small ? "44 10 152 230" : "-22 -2 284 298"}
      aria-hidden="true"
      focusable="false"
      data-mood={mood}
      data-size={size}
      data-still={still || undefined}
      className={cx("dottie h-auto shrink-0", SIZE_CLASS[size], className)}
    >
      {small ? <Face mood={mood} /> : <Figure key={mood} mood={mood} agents={agents} />}
    </svg>
  );
}

/** The small sizes: only what still reads at 20 pixels. */
function Face({ mood }: { mood: DottieMood }) {
  const { eyes }: Pose = POSES[mood];
  return (
    <>
      <path d={DROP} className="dottie-body dottie-edge" style={{ strokeWidth: 12 }} />
      {eyes === "happy" || eyes === "shut" ? (
        <g className="dottie-line" style={{ strokeWidth: 12 }}>
          {[96, 146].map((x) => (
            <path
              key={x}
              d={eyes === "happy" ? `M${x - 15} 162q15-24 30 0` : `M${x - 15} 154h30`}
            />
          ))}
        </g>
      ) : (
        <g className="dottie-blink dottie-pupil">
          {[98, 144].map((x) => (
            <ellipse key={x} cx={x} cy="154" rx="11" ry={eyes === "narrow" ? 9 : 20} />
          ))}
        </g>
      )}
    </>
  );
}

function Figure({ mood, agents }: { mood: DottieMood; agents: readonly AgentId[] }) {
  const clip = useId();
  const pose: Pose = POSES[mood];
  const spilled = pose.prop === "puddle";
  return (
    <>
      <defs>
        <clipPath id={clip}>
          <path d={DROP} />
        </clipPath>
      </defs>

      <ellipse
        cx="120"
        cy="286"
        rx={spilled ? 104 : 66}
        ry={spilled ? 10 : 7}
        className={spilled ? "dottie-shade" : "dottie-ground"}
      />
      <Limb path="M100 228Q96 252 98 270" />
      <Limb path="M140 228Q144 252 142 270" />
      <path
        d="M108 286H72q-2-20 18-20 18 0 18 20zM132 286h36q2-20-18-20-18 0-18 20z"
        className="dottie-coral dottie-edge"
      />

      <g className="dottie-bob">
        <g transform={pose.tilt ? `rotate(${pose.tilt} 120 230)` : undefined}>
          {mood === "working" && <Dots agents={agents} />}
          <Limb path={pose.left.path} />

          <path d={DROP} className="dottie-body" />
          <g clipPath={`url(#${clip})`}>
            <path d="M176 70C176 160 170 214 70 222L120 250 210 230V70z" className="dottie-shade" />
            <path d="M72 128q-10 16-9 34" className="dottie-shine" strokeWidth="8" opacity="0.75" />
          </g>
          <path d={DROP} className="dottie-line" style={{ strokeWidth: 6 }} />

          <Eye x={99} eyes={pose.eyes} />
          <Eye x={143} eyes={pose.eyes} />
          {pose.brows?.map((d) => (
            <path key={d} d={d} className="dottie-line" />
          ))}
          <Mouth mouth={pose.mouth} />
          <Visor down={pose.visorDown} />
          {pose.prop && <Prop prop={pose.prop} />}

          <g className={pose.waving ? "dottie-wave" : pose.tapping ? "dottie-tap" : undefined}>
            <Limb path={pose.right.path} />
            <Hand at={pose.right.hand} />
          </g>
          <Hand at={pose.left.hand} />
        </g>
      </g>
    </>
  );
}

function Limb({ path }: { path: string }) {
  return (
    <>
      <path d={path} className="dottie-hose" />
      <path d={path} className="dottie-hose-ink" />
    </>
  );
}

function Hand({ at: [x, y] }: { at: readonly [number, number] }) {
  return <circle cx={x} cy={y} r="13" className="dottie-body dottie-edge" />;
}

/** One dot per running agent, in the agents' fixed order. */
function Dots({ agents }: { agents: readonly AgentId[] }) {
  const running = AGENTS.filter((agent) => agents.includes(agent.id));
  return (
    <g className="dottie-orbit">
      {running.map((agent, index) => {
        const angle = (index / running.length) * 2 * Math.PI;
        return (
          <circle
            key={agent.id}
            data-agent={agent.id}
            cx={(120 + 126 * Math.cos(angle)).toFixed(1)}
            cy={(140 + 126 * Math.sin(angle)).toFixed(1)}
            r="13"
            className={agent.fillClass}
          />
        );
      })}
    </g>
  );
}

const EYE_HEIGHT: Partial<Record<Pose["eyes"], number>> = { wide: 24, narrow: 13 };
const GAZE: Partial<Record<Pose["eyes"], readonly [number, number]>> = {
  up: [4, -8],
  down: [0, 7],
  aside: [-7, 0],
};

function Eye({ x, eyes }: { x: number; eyes: Pose["eyes"] }) {
  if (eyes === "happy") return <path d={`M${x - 14} 152q14-22 28 0`} className="dottie-line" />;
  if (eyes === "shut") return <path d={`M${x - 13} 148q13 12 26 0`} className="dottie-line" />;
  const height = EYE_HEIGHT[eyes] ?? 20;
  const [dx, dy] = GAZE[eyes] ?? [0, 1];
  return (
    <g className="dottie-blink">
      <ellipse cx={x} cy="148" rx="16" ry={height} className="dottie-paper dottie-edge" />
      <g className={eyes === "open" || eyes === "wide" ? "dottie-gaze" : undefined}>
        <ellipse
          cx={x + dx}
          cy={148 + dy}
          rx="7.5"
          ry={Math.min(10, height - 3)}
          className="dottie-pupil"
        />
        <circle cx={x + dx + 3} cy={144 + dy} r="2.6" className="dottie-paper" />
      </g>
    </g>
  );
}

function Mouth({ mouth }: { mouth: Pose["mouth"] }) {
  switch (mouth) {
    case "grin":
      return (
        <>
          <path d="M98 180q22 5 44 0q-3 27-22 27t-22-27z" className="dottie-mouth dottie-edge" />
          <path d="M107 200q13-11 26 0q-6 6-13 6t-13-6z" className="dottie-coral" />
        </>
      );
    case "talk":
      return (
        <ellipse
          cx="120"
          cy="192"
          rx="14"
          ry="12"
          className="dottie-mouth dottie-edge dottie-talk"
        />
      );
    case "smile":
      return <path d="M106 186q14 13 28 0" className="dottie-line" />;
    case "flat":
      return <path d="M107 190h26" className="dottie-line" />;
    case "sad":
      return <path d="M104 197q16-16 32 0" className="dottie-line" />;
    case "none":
      return null;
  }
}

/** The bookkeeper's green eyeshade. */
function Visor({ down = false }: { down?: boolean }) {
  return (
    <g transform={down ? "translate(0 10)" : undefined}>
      <path d="M76 104q44-20 90 0l22 20q-68-20-134 0z" className="dottie-visor dottie-edge" />
      <path d="M80 101q42-17 82 0" className="dottie-line" style={{ strokeWidth: 9 }} />
      <path d="M84 114q34-10 60-6" className="dottie-shine" strokeWidth="4" opacity="0.55" />
    </g>
  );
}

function Prop({ prop }: { prop: NonNullable<Pose["prop"]> }) {
  switch (prop) {
    case "thought":
      return (
        <g className="dottie-paper dottie-edge">
          <circle cx="196" cy="86" r="6" />
          <circle cx="212" cy="62" r="9" />
          <circle cx="236" cy="32" r="13" />
        </g>
      );
    case "pen":
      return (
        <>
          <path d="M52 214l62-9 8 42-62 9z" className="dottie-paper dottie-edge" />
          <path d="M84 220l22-4M72 236l36-6" className="dottie-line" style={{ strokeWidth: 3 }} />
          <path d="M220 168l-60 56-9 17 18-7 60-57z" className="dottie-coral dottie-edge" />
        </>
      );
    case "sparks":
      return <path d="M22 74L10 58M44 62l-4-20M218 74l12-16M196 62l4-20" className="dottie-mark" />;
    case "question":
      return (
        <g transform="rotate(8 216 84)">
          <rect x="190" y="44" width="54" height="66" rx="7" className="dottie-paper dottie-edge" />
          <path
            d="M206 68c0-15 23-15 23 0 0 9-12 9-12 18M217 97v.1"
            className="dottie-line"
            style={{ strokeWidth: 6.5 }}
          />
        </g>
      );
    case "halt":
      return <path d="M240 110l12-8M243 128h15M238 146l12 8" className="dottie-mark" />;
    case "taps":
      return <path d="M192 96l-7-12M208 92V78M224 98l9-11" className="dottie-mark" />;
    case "snore": {
      const zs = "M188 74h12l-12 14h12M206 44h16l-16 19h16M230 8h20l-20 24h20";
      return (
        <>
          <path d={zs} className="dottie-snore-edge" />
          <path d={zs} className="dottie-snore" />
        </>
      );
    }
    case "puddle":
      // Drawn on the ground, behind her feet (see Figure).
      return null;
  }
}
