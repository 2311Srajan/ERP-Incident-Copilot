import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  base: "/ERP-Incident-Copilot/",
  plugins: [react()],
  server: { fs: { allow: [".."] } },
  build: { outDir: "../docs", emptyOutDir: true },
});
