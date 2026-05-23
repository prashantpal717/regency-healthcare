import type { Config } from "tailwindcss";

const config: Config = {
  darkMode: ["class"],
  content: [
    "./pages/**/*.{ts,tsx}",
    "./components/**/*.{ts,tsx}",
    "./app/**/*.{ts,tsx}",
    "./lib/**/*.{ts,tsx}",
  ],
  theme: {
    container: {
      center: true,
      padding: "2rem",
      screens: { "2xl": "1400px" },
    },
    extend: {
      colors: {
        border: "hsl(var(--border))",
        input: "hsl(var(--input))",
        ring: "hsl(var(--ring))",
        background: "hsl(var(--background))",
        foreground: "hsl(var(--foreground))",
        primary: {
          DEFAULT: "hsl(var(--primary))",
          foreground: "hsl(var(--primary-foreground))",
        },
        secondary: {
          DEFAULT: "hsl(var(--secondary))",
          foreground: "hsl(var(--secondary-foreground))",
        },
        destructive: {
          DEFAULT: "hsl(var(--destructive))",
          foreground: "hsl(var(--destructive-foreground))",
        },
        muted: {
          DEFAULT: "hsl(var(--muted))",
          foreground: "hsl(var(--muted-foreground))",
        },
        accent: {
          DEFAULT: "hsl(var(--accent))",
          foreground: "hsl(var(--accent-foreground))",
        },
        popover: {
          DEFAULT: "hsl(var(--popover))",
          foreground: "hsl(var(--popover-foreground))",
        },
        card: {
          DEFAULT: "hsl(var(--card))",
          foreground: "hsl(var(--card-foreground))",
        },
        // Regency brand colors
        regency: {
          50: "#eff6ff",
          100: "#dbeafe",
          200: "#bfdbfe",
          500: "#1d4ed8",
          600: "#1e40af",
          700: "#1e3a8a",
          900: "#1e3a8a",
        },
        teal: {
          500: "#0d9488",
          600: "#0f766e",
        },
      },
      borderRadius: {
        lg: "var(--radius)",
        md: "calc(var(--radius) - 2px)",
        sm: "calc(var(--radius) - 4px)",
      },
      keyframes: {
        "accordion-down": {
          from: { height: "0" },
          to: { height: "var(--radix-accordion-content-height)" },
        },
        "accordion-up": {
          from: { height: "var(--radix-accordion-content-height)" },
          to: { height: "0" },
        },
        "fade-in": {
          from: { opacity: "0", transform: "translateY(4px)" },
          to: { opacity: "1", transform: "translateY(0)" },
        },
        "pulse-dot": {
          "0%, 80%, 100%": { opacity: "0.3", transform: "scale(0.8)" },
          "40%": { opacity: "1", transform: "scale(1)" },
        },
        // Ambient motion for the marketing surfaces. Pure CSS — no JS deps.
        // ----------------------------------------------------------------
        // `blob`:    slow, organic translation of a coloured blur — used for
        //            the hero's mesh-gradient background and the Aria card
        //            glow. Three offset instances feel organic rather than
        //            mechanical.
        // `float`:   tiny vertical bob for cards / chips on hover-idle.
        // `shimmer`: diagonal sweep used on the "Why Regency" feature cards.
        // `gradient-shift`: animates the position of a multi-stop gradient
        //            so brand bands feel alive without aggressive motion.
        blob: {
          "0%, 100%": { transform: "translate(0px, 0px) scale(1)" },
          "33%":      { transform: "translate(30px, -50px) scale(1.1)" },
          "66%":      { transform: "translate(-20px, 20px) scale(0.9)" },
        },
        float: {
          "0%, 100%": { transform: "translateY(0px)" },
          "50%":      { transform: "translateY(-8px)" },
        },
        shimmer: {
          "0%":   { backgroundPosition: "-200% 0" },
          "100%": { backgroundPosition: "200% 0" },
        },
        "gradient-shift": {
          "0%, 100%": { backgroundPosition: "0% 50%" },
          "50%":      { backgroundPosition: "100% 50%" },
        },
        // Logo lifeline — a short bright "pulse" segment sweeps across the
        // ECG polyline left-to-right, just like a hospital cardiac monitor.
        // The polyline uses `pathLength="100"` so dash math is in % units;
        // segment is 14 long and the offset goes 100 → -14 to enter from
        // the left edge and exit cleanly off the right.
        "ecg-sweep": {
          "0%":   { strokeDashoffset: "100" },
          "100%": { strokeDashoffset: "-14" },
        },
        // Logo centerpiece — gentle scale on the medical cross synced to the
        // ECG cycle so the whole mark reads as one beating heart. Peak is
        // timed (around 50% of the 3 s cycle) to roughly coincide with the
        // sweep crossing the badge centre.
        "heart-beat": {
          "0%, 30%, 100%": { transform: "scale(1)" },
          "45%":           { transform: "scale(1.14)" },
          "60%":           { transform: "scale(1.04)" },
        },
        // Ambient "AI aura" for specialty icon chips. A soft halo behind
        // the icon breathes — opacity rides up and back down once every
        // ~3.6 s so the grid of specialties feels alive without
        // distracting from scanning. Paired with `aura-spin` (below) for
        // the conic-gradient sheen, the chip reads as "futuristic 2026"
        // without screaming for attention.
        "aura-pulse": {
          "0%, 100%": { opacity: "0.35", transform: "scale(1)" },
          "50%":      { opacity: "0.75", transform: "scale(1.08)" },
        },
        // Very slow rotation for a conic-gradient sheen sitting under
        // the icon. 14 s keeps it sub-perceptual unless you stare at the
        // chip directly — that "alive but not noisy" tech vibe.
        "aura-spin": {
          "0%":   { transform: "rotate(0deg)" },
          "100%": { transform: "rotate(360deg)" },
        },
        // Aria FAB attention rig — see frontend/components/aria/AriaWidget.tsx
        // ----------------------------------------------------------------
        // `aria-fab-entrance`: one-shot slide-in-from-right + tiny bounce.
        //                     Played once per session on first visit.
        // `aria-fab-wave`   : 1.4s side-to-side tilt every ~9s so the
        //                     avatar "waves" at the user when idle.
        // `aria-fab-ping`   : concentric cyan halo expands outward like a
        //                     notification ring, re-mounted per tick.
        // `aria-fab-sparkle`: small amber sparkle that twinkles in/out
        //                     beside the FAB during the same tick.
        // `aria-fab-greet-in`: gentle fade-in for the "Hi! Ask me anything"
        //                     bubble that floats next to the FAB.
        "aria-fab-entrance": {
          "0%":   { opacity: "0", transform: "translateX(80px) scale(0.6)" },
          "60%":  { opacity: "1", transform: "translateX(-6px) scale(1.08)" },
          "80%":  {                transform: "translateX(2px)  scale(0.98)" },
          "100%": {                transform: "translateX(0)    scale(1)"    },
        },
        "aria-fab-wave": {
          "0%":   { transform: "rotate(0deg)   scale(1)" },
          "15%":  { transform: "rotate(-12deg) scale(1.06)" },
          "30%":  { transform: "rotate(10deg)  scale(1.06)" },
          "45%":  { transform: "rotate(-8deg)  scale(1.04)" },
          "60%":  { transform: "rotate(6deg)   scale(1.02)" },
          "75%":  { transform: "rotate(-3deg)  scale(1.01)" },
          "100%": { transform: "rotate(0deg)   scale(1)" },
        },
        "aria-fab-ping": {
          "0%":   { transform: "scale(1)",   opacity: "0.55" },
          "80%":  {                            opacity: "0.05" },
          "100%": { transform: "scale(1.9)", opacity: "0"    },
        },
        "aria-fab-sparkle": {
          "0%":   { opacity: "0", transform: "scale(0.5) rotate(-30deg)" },
          "40%":  { opacity: "1", transform: "scale(1.15) rotate(10deg)" },
          "70%":  { opacity: "1", transform: "scale(1)    rotate(0deg)" },
          "100%": { opacity: "0", transform: "scale(0.7)  rotate(0deg)" },
        },
        "aria-fab-greet-in": {
          "0%":   { opacity: "0", transform: "translateY(-50%) translateX(8px)" },
          "100%": { opacity: "1", transform: "translateY(-50%) translateX(0)"   },
        },
      },
      animation: {
        "accordion-down": "accordion-down 0.2s ease-out",
        "accordion-up":   "accordion-up 0.2s ease-out",
        "fade-in":        "fade-in 0.3s ease-out",
        "pulse-dot":      "pulse-dot 1.4s infinite ease-in-out",
        blob:             "blob 18s infinite ease-in-out",
        float:            "float 5s infinite ease-in-out",
        shimmer:          "shimmer 2.4s infinite linear",
        "gradient-shift": "gradient-shift 12s infinite ease-in-out",
        "ecg-sweep":      "ecg-sweep 3s infinite linear",
        "heart-beat":     "heart-beat 3s infinite ease-in-out",
        "aura-pulse":     "aura-pulse 3.6s infinite ease-in-out",
        "aura-spin":      "aura-spin 14s infinite linear",
        // Aria FAB attention animations — all one-shot (run once per
        // trigger, no `infinite`). Period is driven by React mount cycles.
        "aria-fab-entrance": "aria-fab-entrance 1.2s cubic-bezier(.34,1.56,.64,1) both",
        "aria-fab-wave":     "aria-fab-wave 1.4s ease-in-out",
        "aria-fab-ping":     "aria-fab-ping 1.6s ease-out",
        "aria-fab-sparkle":  "aria-fab-sparkle 1.6s ease-in-out",
        "aria-fab-greet-in": "aria-fab-greet-in 0.5s ease-out 0.6s both",
      },
      fontFamily: {
        sans: ["Inter", "system-ui", "sans-serif"],
        hindi: ["Noto Sans Devanagari", "sans-serif"],
      },
    },
  },
  plugins: [require("tailwindcss-animate")],
};

export default config;
