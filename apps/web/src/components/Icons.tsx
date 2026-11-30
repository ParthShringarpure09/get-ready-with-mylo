// Line icons, 24px grid, 1.6 stroke. Decorative unless given a label.
import type { SVGProps } from "react";

type P = SVGProps<SVGSVGElement> & { size?: number };

function Svg({ size = 20, children, ...rest }: P & { children: React.ReactNode }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor"
         strokeWidth={1.6} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" {...rest}>
      {children}
    </svg>
  );
}

export const Hanger = (p: P) => (
  <Svg {...p}>
    <path d="M12 7.5a2 2 0 1 1 2-2" />
    <path d="M12 7.5v1.2L3.2 15.1a1.3 1.3 0 0 0 .8 2.4h16a1.3 1.3 0 0 0 .8-2.4L12 8.7" />
  </Svg>
);
export const Camera = (p: P) => (
  <Svg {...p}>
    <path d="M4 8.5A1.5 1.5 0 0 1 5.5 7h2l1.4-2h6.2l1.4 2h2A1.5 1.5 0 0 1 20 8.5v9a1.5 1.5 0 0 1-1.5 1.5h-13A1.5 1.5 0 0 1 4 17.5z" />
    <circle cx="12" cy="13" r="3.5" />
  </Svg>
);
export const Review = (p: P) => (
  <Svg {...p}>
    <rect x="5" y="4" width="14" height="17" rx="2" />
    <path d="M9 4.5V3h6v1.5M8.5 11l2 2 4-4M8.5 17h7" />
  </Svg>
);
export const Search = (p: P) => (
  <Svg {...p}>
    <circle cx="11" cy="11" r="6.5" />
    <path d="M20 20l-4.2-4.2" />
  </Svg>
);
export const User = (p: P) => (
  <Svg {...p}>
    <circle cx="12" cy="8.5" r="3.5" />
    <path d="M5 20c.8-3.5 3.6-5.5 7-5.5s6.2 2 7 5.5" />
  </Svg>
);
export const Plus = (p: P) => <Svg {...p}><path d="M12 5v14M5 12h14" /></Svg>;
export const Check = (p: P) => <Svg {...p}><path d="M5 12.5l4.5 4.5L19 7.5" /></Svg>;
export const Back = (p: P) => <Svg {...p}><path d="M15 5l-7 7 7 7" /></Svg>;
export const Chevron = (p: P) => <Svg {...p}><path d="M6 9l6 6 6-6" /></Svg>;
export const Alert = (p: P) => (
  <Svg {...p}><circle cx="12" cy="12" r="9" /><path d="M12 7.5v5.5M12 16.5v.01" /></Svg>
);
export const Info = (p: P) => (
  <Svg {...p}><circle cx="12" cy="12" r="9" /><path d="M12 11v5.5M12 7.5v.01" /></Svg>
);
export const Sparkle = (p: P) => (
  <Svg {...p}><path d="M12 3.5l1.8 5.2 5.2 1.8-5.2 1.8L12 17.5l-1.8-5.2L5 10.5l5.2-1.8zM18.5 16l.7 2 2 .7-2 .7-.7 2-.7-2-2-.7 2-.7z" /></Svg>
);
export const Pencil = (p: P) => (
  <Svg {...p}><path d="M14.5 5.5l4 4M4 20l1-5L15.5 4.5a1.4 1.4 0 0 1 2 0l2 2a1.4 1.4 0 0 1 0 2L9 19z" /></Svg>
);
export const Trash = (p: P) => (
  <Svg {...p}><path d="M4.5 7h15M10 4h4M6.5 7l.8 12.2a1.5 1.5 0 0 0 1.5 1.3h6.4a1.5 1.5 0 0 0 1.5-1.3L17.5 7M10 11v6M14 11v6" /></Svg>
);
export const Download = (p: P) => <Svg {...p}><path d="M12 4v11M7 10.5l5 5 5-5M5 20h14" /></Svg>;
export const SignOut = (p: P) => (
  <Svg {...p}><path d="M14 4h4.5A1.5 1.5 0 0 1 20 5.5v13a1.5 1.5 0 0 1-1.5 1.5H14M10 16l4-4-4-4M14 12H4" /></Svg>
);
export const Image = (p: P) => (
  <Svg {...p}><rect x="3.5" y="4.5" width="17" height="15" rx="2" /><circle cx="9" cy="10" r="1.8" /><path d="M20 16l-5-5-8 8" /></Svg>
);
export const Sun = (p: P) => (
  <Svg {...p}><circle cx="12" cy="12" r="4" /><path d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4" /></Svg>
);
export const Frame = (p: P) => (
  <Svg {...p}><path d="M4 8V5.5A1.5 1.5 0 0 1 5.5 4H8M16 4h2.5A1.5 1.5 0 0 1 20 5.5V8M20 16v2.5a1.5 1.5 0 0 1-1.5 1.5H16M8 20H5.5A1.5 1.5 0 0 1 4 18.5V16" /><path d="M9 9h6v6H9z" /></Svg>
);
export const Layers = (p: P) => (
  <Svg {...p}><path d="M12 4l8.5 4.5L12 13 3.5 8.5z" /><path d="M3.5 12.5L12 17l8.5-4.5M3.5 16.5L12 21l8.5-4.5" /></Svg>
);
export const Refresh = (p: P) => (
  <Svg {...p}><path d="M19.5 12a7.5 7.5 0 1 1-2.2-5.3M19.5 4.5v4h-4" /></Svg>
);
export const Similar = (p: P) => (
  <Svg {...p}><rect x="3.5" y="5.5" width="10" height="13" rx="2" /><path d="M16.5 7.5h2a2 2 0 0 1 2 2v7a2 2 0 0 1-2 2h-2" /></Svg>
);
export const ArrowUp = (p: P) => <Svg {...p}><path d="M12 19V6M6.5 11.5L12 6l5.5 5.5" /></Svg>;
export const Close = (p: P) => <Svg {...p}><path d="M6 6l12 12M18 6L6 18" /></Svg>;
export const Settings = (p: P) => (
  <Svg {...p}><circle cx="12" cy="12" r="3" /><path d="M12 2.5v3M12 18.5v3M2.5 12h3M18.5 12h3M5.3 5.3l2.1 2.1M16.6 16.6l2.1 2.1M5.3 18.7l2.1-2.1M16.6 7.4l2.1-2.1" /></Svg>
);
export const Tee = (p: P) => (
  <Svg {...p}>
    <path d="M9 4.5 5 6 2.8 9.6l3 1.8L7 10.5V20h10v-9.5l1.2.9 3-1.8L19 6l-4-1.5a3 3 0 0 1-6 0z" />
  </Svg>
);
export const Home = (p: P) => (
  <Svg {...p}>
    <path d="M4 10.5 12 4l8 6.5V19a1.5 1.5 0 0 1-1.5 1.5H15v-6h-6v6H5.5A1.5 1.5 0 0 1 4 19z" />
  </Svg>
);
export const Receipt = (p: P) => (
  <Svg {...p}>
    <path d="M6 3.5h12v17l-2-1.3-2 1.3-2-1.3-2 1.3-2-1.3-2 1.3z" />
    <path d="M9 8h6M9 11.5h6M9 15h3.5" />
  </Svg>
);
export const Bell = (p: P) => (
  <Svg {...p}>
    <path d="M6.5 16.5V11a5.5 5.5 0 0 1 11 0v5.5l1.5 1.5H5z" />
    <path d="M10.2 20a1.9 1.9 0 0 0 3.6 0" />
  </Svg>
);
export const Suitcase = (p: P) => (
  <Svg {...p}>
    <rect x="5" y="7" width="14" height="13" rx="2.2" />
    <path d="M9.5 7V5.2A1.2 1.2 0 0 1 10.7 4h2.6a1.2 1.2 0 0 1 1.2 1.2V7M9 11.5h6M8.5 20v1M15.5 20v1" />
  </Svg>
);
export const Newspaper = (p: P) => (
  <Svg {...p}>
    <rect x="4.5" y="4" width="15" height="16" rx="2" />
    <path d="M8 8h8M8 11.5h3.5v3.5H8zM14 11.5h2M14 15h2M8 17.5h8" />
  </Svg>
);
export const Sparkles = (p: P) => (
  <Svg {...p}>
    <path d="M10 3.5c.6 3.6 2.4 5.4 6 6-3.6.6-5.4 2.4-6 6-.6-3.6-2.4-5.4-6-6 3.6-.6 5.4-2.4 6-6z" />
    <path d="M17.5 14.5c.3 1.7 1.1 2.5 2.8 2.8-1.7.3-2.5 1.1-2.8 2.8-.3-1.7-1.1-2.5-2.8-2.8 1.7-.3 2.5-1.1 2.8-2.8z" />
  </Svg>
);
export const Stylist = (p: P) => (
  <Svg {...p}>
    <path d="M8 9.5a4 4 0 0 1 8 0c0 1.6-.6 2.6-1.5 3.3" />
    <path d="M9.5 12.8C8.6 12.1 8 11.1 8 9.5" />
    <path d="M5 20c.6-3.2 3.3-5 7-5s6.4 1.8 7 5" />
    <path d="M10 15.2 12 17.5l2-2.3" />
  </Svg>
);
export const ArrowRight = (p: P) => <Svg {...p}><path d="M5 12h14M13.5 6.5 19 12l-5.5 5.5" /></Svg>;
export const ChevronDown = (p: P) => <Svg {...p}><path d="M6.5 9.5 12 15l5.5-5.5" /></Svg>;
export const ArrowLeft = (p: P) => <Svg {...p}><path d="M19 12H5M10.5 6.5 5 12l5.5 5.5" /></Svg>;
export const Blueprint = (p: P) => (
  <Svg {...p}>
    <rect x="3.5" y="4.5" width="17" height="15" rx="2" />
    <path d="m8.5 10-2 2 2 2M15.5 10l2 2-2 2M13 9l-2 6" />
  </Svg>
);
