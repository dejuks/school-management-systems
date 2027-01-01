/** A school compound in the morning. Drawn here, in the colours of the theme. */

type Look = { x: number; y?: number; s?: number; skin: string; top: string; low: string; hair: "short" | "braids" | "scarf" | "cap" | "puffs" | "netela"; skirt?: boolean; gown?: boolean; bag?: string; flip?: boolean; book?: boolean; wave?: boolean };

function Person({ x, y = 0, s = 1, skin, top, low, hair, skirt, gown, bag, flip, book, wave }: Look) {
  const dark = "#1d1513";
  return (
    <g transform={`translate(${x} ${y}) scale(${flip ? -s : s} ${s})`} strokeLinecap="round" strokeLinejoin="round">
      <ellipse cx="2" cy="3" rx="24" ry="4.5" fill="#000" opacity=".16" />
      {bag && <rect x="-25" y="-87" width="17" height="31" rx="6" fill={bag} />}
      <g fill="none" strokeWidth="9" stroke={skirt || gown ? skin : low}><path d="M-5 -42 L-9 -5" /><path d="M6 -42 L11 -5" /></g>
      <g stroke={dark} strokeWidth="8"><path d="M-9 -2 h6" /><path d="M11 -2 h6" /></g>
      {gown ? <path d="M-13 -86 Q0 -92 13 -86 L22 -22 Q0 -14 -22 -22 Z" fill={top} /> : <>
        {skirt ? <path d="M-12 -58 H12 L19 -29 Q0 -23 -19 -29 Z" fill={low} /> : <path d="M-12 -60 H12 L12 -42 H-12 Z" fill={low} />}
        <path d="M-13 -80 Q-12 -87 -5 -88 H5 Q12 -87 13 -80 L13 -54 H-13 Z" fill={top} />
        <path d="M-5 -88 L0 -79 L5 -88 Z" fill="#fff" /></>}
      <g fill="none" stroke={top} strokeWidth="8"><path d="M-11 -80 L-18 -58" /><path d={wave ? "M11 -80 L24 -96" : book ? "M11 -80 L17 -66 L8 -60" : "M11 -80 L19 -59"} /></g>
      <circle cx="-19" cy="-54" r="4.2" fill={skin} /><circle cx={wave ? 27 : book ? 6 : 20} cy={wave ? -101 : book ? -59 : -55} r="4.2" fill={skin} />
      {book && <path d="M-7 -69 h15 v13 h-15 z" fill="var(--accent)" stroke="#fff" strokeWidth="1.5" />}
      {gown && <path d="M-6 -88 L0 -72 L6 -88" fill="none" stroke="var(--accent)" strokeWidth="5" />}
      <path d="M0 -92 v5" stroke={skin} strokeWidth="8" />
      {hair === "scarf" && <path d="M-15 -101 Q-16 -119 0 -119 Q16 -119 15 -101 L18 -82 Q0 -74 -18 -82 Z" fill={low} />}
      {hair === "netela" && <path d="M-16 -100 Q-16 -120 0 -120 Q16 -120 16 -100 L21 -66 Q12 -62 9 -84 Q0 -78 -9 -84 Q-12 -62 -21 -66 Z" fill="#fffdf6" stroke="var(--accent)" strokeWidth="2" />}
      {hair === "braids" && <g stroke={dark} strokeWidth="5" fill="none"><path d="M-12 -103 L-16 -85" /><path d="M12 -103 L16 -85" /></g>}
      {hair === "puffs" && <g fill={dark}><circle cx="-12" cy="-112" r="7.5" /><circle cx="12" cy="-112" r="7.5" /></g>}
      <circle cx="0" cy="-102" r="12.5" fill={skin} />
      {hair !== "scarf" && hair !== "netela" && <path d="M-13 -101 Q-15 -117 0 -117 Q15 -117 13 -101 Q9 -109 0 -109 Q-9 -109 -13 -101 Z" fill={dark} />}
      {hair === "cap" && <g><path d="M-11 -114 h22 v7 q-11 -4 -22 0 z" fill={low} /><path d="M-23 -117 L0 -126 L23 -117 L0 -108 Z" fill={low} /><path d="M17 -117 v13" stroke="var(--accent)" strokeWidth="2.5" /><circle cx="17" cy="-102" r="2.6" fill="var(--accent)" /></g>}
      <g fill={dark}><circle cx="-4.4" cy="-101" r="1.5" /><circle cx="4.8" cy="-101" r="1.5" /></g>
      <path d="M-3.6 -96.4 Q.2 -93 4 -96.4" fill="none" stroke={dark} strokeWidth="1.5" />
    </g>
  );
}

const Acacia = ({ x, y, s = 1, far }: { x: number; y: number; s?: number; far?: boolean }) => (
  <g transform={`translate(${x} ${y}) scale(${s})`}>
    <path d="M-4 0 Q-2 -50 -30 -92 M-1 -46 Q6 -74 34 -96 M0 -30 Q0 -70 2 -104" stroke="#5b4030" strokeWidth="8" fill="none" strokeLinecap="round" />
    <g fill={far ? "#6f9a5c" : "#4f8247"}><ellipse cx="0" cy="-112" rx="82" ry="17" /><ellipse cx="-34" cy="-97" rx="44" ry="12" /><ellipse cx="42" cy="-101" rx="42" ry="12" /></g>
    <ellipse cx="-12" cy="-119" rx="52" ry="8" fill={far ? "#86ad6f" : "#6a9c58"} />
  </g>
);

const Window = ({ x }: { x: number }) => <g><rect x={x} y="470" width="58" height="50" fill="var(--side)" /><path d={`M${x + 4} 474 h50 v42 h-50 z`} fill="#bfe0ee" /><path d={`M${x + 4} 516 L${x + 36} 474 h14 L${x + 18} 516 z`} fill="#fff" opacity=".55" /><path d={`M${x + 29} 472 v46 M${x} 495 h58`} stroke="var(--side)" strokeWidth="4" /><rect x={x - 4} y="519" width="66" height="6" fill="#d9c39a" /></g>;
const Door = ({ x }: { x: number }) => <g><rect x={x} y="462" width="48" height="98" fill="var(--side)" /><rect x={x + 5} y="467" width="38" height="93" fill="var(--ink)" /><circle cx={x + 36} cy="516" r="3" fill="var(--accent)" /></g>;

export function SchoolScene() {
  return (
    <svg className="scene" viewBox="0 0 1200 800" preserveAspectRatio="xMinYMax slice" aria-hidden="true" focusable="false">
      <defs>
        <linearGradient id="sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="var(--tint)" /><stop offset=".62" stopColor="#fff6e2" /></linearGradient>
        <linearGradient id="yard" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#dcb987" /><stop offset="1" stopColor="#c79a63" /></linearGradient>
      </defs>
      <rect width="1200" height="800" fill="url(#sky)" />
      <circle cx="566" cy="330" r="106" fill="var(--accent)" opacity=".16" /><circle cx="566" cy="330" r="72" fill="var(--accent)" opacity=".85" />
      <g className="clouds" fill="#fff"><path transform="translate(-40 70)" d="M840 150 q8 -26 36 -20 q14 -26 44 -12 q30 -6 34 20 q24 2 20 18 h-142 q-6 -4 8 -6z" /></g>
      <path d="M0 400 L70 372 L120 384 L210 322 L262 330 L300 318 L372 372 L440 352 L520 396 L600 366 L664 372 L740 326 L812 334 L884 384 L960 356 L1060 392 L1130 372 L1200 396 V620 H0 Z" fill="var(--ink)" opacity=".3" />
      <path d="M0 452 Q130 402 300 436 T640 428 T930 440 T1200 420 V640 H0 Z" fill="#a9c187" /><path d="M0 500 Q200 462 420 488 T860 476 T1200 490 V640 H0 Z" fill="#8fb06d" />
      <Acacia x={1120} y={560} s={1.25} far /><Acacia x={40} y={566} s={1.15} />
      <rect y="552" width="1200" height="248" fill="url(#yard)" />
      <path d="M0 552 h1200 v10 h-1200 z" fill="#7ea05c" />

      <g>
        <rect x="128" y="438" width="690" height="124" fill="#f6e6c4" /><rect x="128" y="536" width="690" height="26" fill="var(--ink)" opacity=".85" />
        <path d="M100 440 L134 386 H812 L846 440 Z" fill="var(--ink)" /><g stroke="var(--ink-deep)" strokeWidth="2" opacity=".35">{Array.from({ length: 23 }, (_, i) => <path key={i} d={`M${150 + i * 29} 387 L${138 + i * 30.5} 439`} />)}</g><path d="M96 438 h754 v8 h-754 z" fill="var(--side)" />
        <Window x={158} /><Door x={238} /><Window x={306} /><Window x={584} /><Door x={664} /><Window x={734} />
        <rect x="394" y="404" width="160" height="158" fill="#fff4da" /><path d="M376 408 L474 340 L572 408 Z" fill="var(--side)" /><path d="M404 402 L474 354 L544 402 Z" fill="#fff4da" />
        <circle cx="474" cy="384" r="12" fill="var(--accent)" /><path d="M474 377 v7 h6" stroke="var(--side)" strokeWidth="2.5" fill="none" strokeLinecap="round" />
        <rect x="402" y="414" width="144" height="42" fill="var(--side)" /><text x="474" y="432" textAnchor="middle" fill="#fff" fontSize="15" fontWeight="700">Mana Barumsaa</text><text x="474" y="449" textAnchor="middle" fill="#fff" fontSize="14">ትምህርት ቤት</text>
        <rect x="438" y="468" width="72" height="94" fill="var(--side)" /><rect x="443" y="473" width="30" height="89" fill="var(--ink)" /><path d="M475 473 h30 v89 h-30 z" fill="#3b2a20" /><path d="M505 473 l16 8 v88 l-16 -7 z" fill="var(--ink)" />
        {[120, 384, 556, 820].map((x) => <rect key={x} x={x} y="446" width="9" height="116" fill="#fff8e6" />)}
        <path d="M424 562 h100 l10 10 h-120 z" fill="#efe0bd" />
      </g>

      <path d="M440 572 H508 Q560 680 700 800 H250 Q420 690 440 572 Z" fill="#f0d9ac" />
      <g transform="translate(-226 0)"><rect x="872" y="236" width="7" height="332" fill="#eef1f5" /><circle cx="875.500" cy="234" r="6" fill="var(--accent)" /><rect x="852" y="560" width="48" height="12" fill="#efe0bd" />
        <g className="flag"><path d="M879 246 q27 -9 54 0 t54 0 v21 q-27 9 -54 0 t-54 0 z" fill="#0b8f43" /><path d="M879 267 q27 -9 54 0 t54 0 v21 q-27 9 -54 0 t-54 0 z" fill="#fcd116" /><path d="M879 288 q27 -9 54 0 t54 0 v21 q-27 9 -54 0 t-54 0 z" fill="#da1a2a" /><circle cx="933" cy="277" r="15" fill="#1f4fa8" /><path d="M933 266 l2.700 7.600 8 .2 -6.400 4.900 2.300 7.700 -6.600 -4.600 -6.600 4.600 2.300 -7.700 -6.400 -4.900 8 -.2 z" fill="none" stroke="#fcd116" strokeWidth="1.500" /></g></g>
      <g fill="none" stroke="#5b4030" strokeWidth="2.500" strokeLinecap="round" transform="translate(-190 100)"><path d="M560 196 q8 -8 14 0 q6 -8 14 0" /><path d="M604 222 q6 -6 11 0 q5 -6 11 0" /><path d="M524 226 q5 -5 9 0 q4 -5 9 0" /></g>

      <Person x={412} y={612} s={0.72} skin="#8a5636" top="var(--accent)" low="var(--side)" hair="short" bag="var(--c3)" />
      <Person x={548} y={618} s={0.75} skin="#6b3f26" top="var(--accent)" low="var(--side)" hair="braids" skirt bag="var(--c2)" flip />
      <Person x={120} y={706} s={1.5} skin="#7a4a2d" top="#fffdf6" low="#fffdf6" hair="netela" skirt /><Person x={186} y={710} s={0.92} skin="#8a5636" top="var(--accent)" low="var(--c3)" hair="puffs" skirt bag="var(--c2)" wave />
      <Person x={292} y={714} s={1.14} skin="#6b3f26" top="var(--ink)" low="var(--side)" hair="short" bag="var(--accent)" />
      <Person x={392} y={722} s={1.3} skin="#8f5d3b" top="var(--ink)" low="var(--side)" hair="scarf" skirt book />
      <Person x={500} y={726} s={1.46} skin="#5e3721" top="#fff" low="var(--side)" hair="short" bag="var(--c3)" flip />
      <Person x={622} y={730} s={1.62} skin="#7a4a2d" top="var(--side)" low="var(--side-end)" hair="cap" gown wave />
      <g fill="#4f8247"><path d="M0 800 v-44 q20 -26 34 4 q16 -34 34 0 q18 -24 30 8 q16 -10 22 32 z" /><path d="M1200 800 v-60 q-22 -24 -36 8 q-18 -32 -36 4 q-20 -22 -32 14 q-16 -8 -24 34 z" /></g>
      <g><circle cx="26" cy="760" r="6" fill="var(--accent)" /><circle cx="70" cy="764" r="6" fill="var(--c3)" /><circle cx="1146" cy="756" r="6" fill="var(--accent)" /><circle cx="1182" cy="752" r="6" fill="var(--c3)" /></g>
    </svg>
  );
}
