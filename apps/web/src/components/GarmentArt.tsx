// Flat garment illustrations for basics (garments added without a photo).
// One shape per kind, filled with the garment's colour; outlines and seams
// are a darker shade of it (a lighter one for very dark colours).

const BODY_LONG =
  "M36 12 L22 16 Q14 19 13 28 L8 78 L19 80 L26 40 L26 90 L74 90 L74 40 L81 80 L92 78 L87 28 Q86 19 78 16 L64 12 Q50 20 36 12 Z";
const BODY_TEE =
  "M36 12 L22 17 L8 32 L18 44 L26 38 L26 90 L74 90 L74 38 L82 44 L92 32 L78 17 L64 12 Q50 22 36 12 Z";
const LEGS = "M28 8 L72 8 L77 93 L58 93 L50 34 L42 93 L23 93 Z";

function shade(hex: string): { line: string; detail: string } {
  const m = /^#?([0-9a-f]{6})$/i.exec(hex);
  const n = m ? parseInt(m[1], 16) : 0x888888;
  const c = [(n >> 16) & 255, (n >> 8) & 255, n & 255];
  const lum = (0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]) / 255;
  const mix = (t: number, to: number) => `rgb(${c.map((v) => Math.round(v + (to - v) * t)).join(",")})`;
  return lum < 0.22 ? { line: mix(0.32, 255), detail: mix(0.22, 255) } : { line: mix(0.38, 0), detail: mix(0.26, 0) };
}

function Shape({ kind, d }: { kind: string; d: { line: string; detail: string } }) {
  const seam = { fill: "none", stroke: d.detail, strokeWidth: 1.4, strokeLinecap: "round" as const };
  switch (kind) {
    case "tshirt":
      return <><path d={BODY_TEE} /><path d="M37 12.5 Q50 24 63 12.5" {...seam} /></>;
    case "polo":
      return (
        <>
          <path d={BODY_TEE} />
          <path d="M37 12 L44 25 L50 17 L56 25 L63 12" {...seam} />
          <path d="M50 17 V34" {...seam} />
          <circle cx="50" cy="24" r="1.3" fill={d.detail} /><circle cx="50" cy="30" r="1.3" fill={d.detail} />
        </>
      );
    case "shirt":
      return (
        <>
          <path d={BODY_LONG} />
          <path d="M36 12 L43 23 L50 15 L57 23 L64 12" {...seam} />
          <path d="M50 15 V90 M9.5 70 L20.5 72 M90.5 70 L79.5 72" {...seam} />
          {[32, 46, 60, 74].map((y) => <circle key={y} cx="50" cy={y} r="1.3" fill={d.detail} />)}
        </>
      );
    case "jumper":
    case "sweatshirt":
      return (
        <>
          <path d={BODY_LONG} />
          <path d="M37 12.5 Q50 22 63 12.5 M27 84 H73 M9 72 L20 74 M91 72 L80 74" {...seam} />
          {kind === "jumper" && <path d="M38 15 Q50 25 62 15" {...seam} />}
        </>
      );
    case "hoodie":
      return (
        <>
          <path d="M36 14 Q34 1 50 1 Q66 1 64 14 Q50 24 36 14 Z" />
          <path d={BODY_LONG} />
          <path d="M37 13 Q50 23 63 13 M46 19 V32 M54 19 V32 M35 62 H65 L69 79 H31 Z M27 85 H73" {...seam} />
        </>
      );
    case "jeans":
    case "trousers":
      return (
        <>
          <path d={LEGS} />
          <path d="M28.5 14 H71.5 M50 14 V34" {...seam} />
          {kind === "jeans"
            ? <path d="M30 15 Q34 24 42 22 M70 15 Q66 24 58 22 M50 20 Q47 28 46 32" {...seam} />
            : <path d="M33 15 L36 26 M67 15 L64 26 M37 40 L35 92 M63 40 L65 92" {...seam} />}
        </>
      );
    case "joggers":
      return (
        <>
          <path d="M28 8 L72 8 L74 82 L76 93 L58 93 L58 82 L50 34 L42 82 L42 93 L24 93 L26 82 Z" />
          <path d="M28.5 15 H71.5 M26 84 H42 M58 84 H74 M47 15 L45 24 M53 15 L55 24" {...seam} />
        </>
      );
    case "shorts":
      return (
        <>
          <path d="M26 20 L74 20 L80 70 L56 73 L50 44 L44 73 L20 70 Z" />
          <path d="M26.5 26 H73.5 M50 26 V44 M30 27 L33 36 M70 27 L67 36" {...seam} />
        </>
      );
    case "jacket":
      return (
        <>
          <path d={BODY_LONG} />
          <path d="M36 12 L42 26 L50 18 L58 26 L64 12 M50 18 V90 M31 34 H45 V46 H31 Z M55 34 H69 V46 H55 Z M27 82 H73" {...seam} />
          {[30, 50, 70].map((y) => <circle key={y} cx="52.5" cy={y} r="1.3" fill={d.detail} />)}
        </>
      );
    case "puffer":
      return (
        <>
          <path d="M38 6 H62 V14 Q50 20 38 14 Z" />
          <path d={BODY_LONG} />
          <path d="M50 14 V90 M26 30 H74 M26 46 H74 M26 62 H74 M26 78 H74 M13 36 L24 38 M11 54 L22 56 M87 36 L76 38 M89 54 L78 56" {...seam} />
        </>
      );
    case "coat":
      return (
        <>
          <path d="M36 8 L22 12 Q14 15 13 24 L9 80 L20 82 L26 36 L25 97 L75 97 L74 36 L80 82 L91 80 L87 24 Q86 15 78 12 L64 8 Q50 16 36 8 Z" />
          <path d="M36 8 L44 36 L50 30 L56 36 L64 8 M50 30 V97 M29 62 H39 M61 62 H71" {...seam} />
          {[44, 58, 72].map((y) => <circle key={y} cx="44" cy={y} r="1.5" fill={d.detail} />)}
          {[44, 58, 72].map((y) => <circle key={y} cx="56" cy={y} r="1.5" fill={d.detail} />)}
        </>
      );
    case "trainers":
      return (
        <>
          <path d="M10 60 Q11 44 26 45 L42 38 Q54 34 62 43 L82 50 Q93 53 93 63 L93 66 H10 Z" />
          <path d="M9 66 H94 Q94 74 86 74 H16 Q9 74 9 66 Z" fill="#fbfbfa" stroke={d.line} />
          <path d="M44 42 L50 50 M50 40 L56 48 M56 41 L61 47 M26 46 Q24 54 30 60" {...seam} />
        </>
      );
    case "boots":
      return (
        <>
          <path d="M33 10 H56 Q58 10 58 13 L58 50 Q59 55 66 56.5 L83 60 Q93 62.5 93 71 V76 H29 L30 13 Q30 10 33 10 Z" />
          <path d="M28 76 H94 V79 Q94 83 90 83 H40 V86 H28 Z" fill={d.detail} stroke={d.line} />
          <path d="M44 11 L46.5 44 Q50 49 53.5 44 L56 11" fill={d.detail} stroke={d.line} strokeWidth={1.2} />
          <path d="M30.5 10 V4.5 H37 V10" {...seam} />
        </>
      );
    case "shoes":
      return (
        <>
          <path d="M8 66 Q9 52 22 51 L46 47 Q62 45 76 54 Q92 58 93 66 V70 H8 Z" />
          <path d="M7 70 H94 Q94 76 88 76 H12 Q7 76 7 70 Z M8 70 V78 H22 V70" fill={d.detail} stroke={d.line} />
          <path d="M46 48 Q52 58 66 54 M52 50 L56 47 M56 52 L60 49 M60 54 L64 51" {...seam} />
        </>
      );
    case "belt":
      return (
        <>
          <rect x="6" y="44" width="88" height="12" rx="3" />
          <rect x="18" y="40" width="14" height="20" rx="2.5" fill="none" stroke="#b9b2a5" strokeWidth={2.6} />
          <path d="M25 50 H40 M60 48 V52 M70 48 V52 M80 48 V52" {...seam} />
        </>
      );
    case "tee-fitted":
      return (
        <>
          <path d="M38 13 L27 17 L17 27 L24 35 L30 31 Q28 48 31 58 Q28 74 29 90 L71 90 Q72 74 69 58 Q72 48 70 31 L76 35 L83 27 L73 17 L62 13 Q50 22 38 13 Z" />
          <path d="M39 13.5 Q50 23 61 13.5" {...seam} />
        </>
      );
    case "cami":
      return (
        <>
          <path d="M38 24 L40 7 M62 24 L60 7" fill="none" stroke={d.line} strokeWidth={2} strokeLinecap="round" />
          <path d="M35 26 Q50 33 65 26 L70 46 Q66 62 69 90 L31 90 Q34 62 30 46 Z" />
          <path d="M36 30 Q50 37 64 30" {...seam} />
        </>
      );
    case "blouse":
      return (
        <>
          <path d={BODY_LONG} />
          <path d="M37 12.5 Q41 23 50 17 Q59 23 63 12.5 M50 17 V60 M9 70 Q14 74 20.5 72 M91 70 Q86 74 79.5 72" {...seam} />
          {[26, 36, 46, 56].map((y) => <circle key={y} cx="50" cy={y} r="1.1" fill={d.detail} />)}
        </>
      );
    case "cardigan":
      return (
        <>
          <path d={BODY_LONG} />
          <path d="M37 12.5 L50 46 L63 12.5 M50 46 V90 M27 84 H73 M9 72 L20 74 M91 72 L80 74" {...seam} />
          {[54, 64, 74].map((y) => <circle key={y} cx="52.5" cy={y} r="1.4" fill={d.detail} />)}
        </>
      );
    case "wide":
      return (
        <>
          <path d="M29 8 L71 8 L84 93 L56 93 L50 36 L44 93 L16 93 Z" />
          <path d="M29.5 14 H70.5 M50 14 V36 M37 30 L30 92 M63 30 L70 92" {...seam} />
        </>
      );
    case "leggings":
      return (
        <>
          <path d="M31 8 L69 8 L66 93 L55 93 L50 34 L45 93 L34 93 Z" />
          <path d="M31.5 15 H68.5" {...seam} />
        </>
      );
    case "skirt":
      return (
        <>
          <path d="M35 12 L65 12 L80 88 L20 88 Z" />
          <path d="M35.5 18 H64.5 M44 18 L38 88 M56 18 L62 88" {...seam} />
        </>
      );
    case "skirt-mini":
      return (
        <>
          <path d="M32 24 L68 24 L76 68 L24 68 Z" />
          <path d="M32.5 30 H67.5 M50 30 V48 M36 31 Q40 40 46 38 M64 31 Q60 40 54 38" {...seam} />
        </>
      );
    case "dress-tee":
      return (
        <>
          <path d="M38 10 L26 14 L14 26 L22 35 L29 30 L28 52 L22 93 L78 93 L72 52 L71 30 L78 35 L86 26 L74 14 L62 10 Q50 19 38 10 Z" />
          <path d="M39 10.5 Q50 20 61 10.5" {...seam} />
        </>
      );
    case "dress-slip":
      return (
        <>
          <path d="M38 22 L41 5 M62 22 L59 5" fill="none" stroke={d.line} strokeWidth={2} strokeLinecap="round" />
          <path d="M36 23 Q50 30 64 23 L67 40 Q64 50 66 56 L77 95 L23 95 L34 56 Q36 50 33 40 Z" />
          <path d="M34.5 56 Q50 60 65.5 56" {...seam} />
        </>
      );
    case "trench":
      return (
        <>
          <path d="M36 8 L22 12 Q14 15 13 24 L9 80 L20 82 L26 36 L23 97 L77 97 L74 36 L80 82 L91 80 L87 24 Q86 15 78 12 L64 8 Q50 16 36 8 Z" />
          <rect x="25" y="52" width="50" height="5" fill={d.detail} stroke={d.line} strokeWidth={1.2} />
          <path d="M36 8 L45 34 L50 28 L55 34 L64 8 M50 28 V97" {...seam} />
          {[38, 46, 64].map((y) => <circle key={`a${y}`} cx="43" cy={y} r="1.4" fill={d.detail} />)}
          {[38, 46, 64].map((y) => <circle key={`b${y}`} cx="57" cy={y} r="1.4" fill={d.detail} />)}
        </>
      );
    case "boots-heel":
      return (
        <>
          <path d="M36 16 H58 Q60 16 60 19 L60 52 Q76 56 87 66 Q93 71 90 77 H36 Z" />
          <path d="M47 77 H91 V80 Q91 82 88 82 H47 Z M36 77 H46 L44.5 91 H37.5 Z" fill={d.detail} stroke={d.line} />
          <path d="M55 20 V50" {...seam} />
        </>
      );
    case "sandals":
      return (
        <>
          <path d="M10 68 Q10 60 20 60 H84 Q94 60 94 68 Q94 75 84 75 H20 Q10 75 10 68 Z" fill={d.detail} stroke={d.line} />
          <path d="M28 62 Q31 42 52 41 Q73 42 76 62 Z" />
          <path d="M34 56 Q52 48 70 56" {...seam} />
        </>
      );
    case "tote":
      return (
        <>
          <path d="M37 40 Q37 14 50 14 Q63 14 63 40" fill="none" stroke={d.line} strokeWidth={3.2} strokeLinecap="round" />
          <path d="M20 38 H80 L75 90 H25 Z" />
          <path d="M22 46 H78" {...seam} />
        </>
      );
    default:
      return <path d={BODY_TEE} />;
  }
}

export function GarmentArt({ kind, hex, className, stretch = false }: {
  kind: string; hex: string; className?: string;
  /** Fill the box instead of keeping the square (the stylist's mannequin). */
  stretch?: boolean;
}) {
  const d = shade(hex);
  return (
    <svg viewBox="0 0 100 100" className={className ?? "garment-art"} aria-hidden="true"
      preserveAspectRatio={stretch ? "none" : undefined}>
      <g fill={hex} stroke={d.line} strokeWidth={1.6} strokeLinejoin="round">
        <Shape kind={kind} d={d} />
      </g>
    </svg>
  );
}
