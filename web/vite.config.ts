import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

const isVercel = process.env.VERCEL === "1";

export default defineConfig({
  // Keep GitHub Pages project URLs while using root-relative assets on Vercel.
  base: isVercel ? "/" : "/ERP-Incident-Copilot/",
  plugins: [react()],
  server: { fs: { allow: [".."] } },
  // Vercel expects dist; GitHub Pages continues to publish docs.
  build: {
    outDir: isVercel ? "dist" : "../docs",
    emptyOutDir: true,
  },
});
