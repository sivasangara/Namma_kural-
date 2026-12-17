import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";

const projectDir = fileURLToPath(new URL(".", import.meta.url));
const nammaKuralFrontend = resolve(projectDir, "../../../namkura/frontend");

export default defineConfig(({ command }) => {
  const servingNammaKural = command === "serve";

  return {
    root: servingNammaKural ? nammaKuralFrontend : projectDir,
    plugins: servingNammaKural ? [] : [react()],
    server: {
      host: "127.0.0.1",
      port: 5173,
      strictPort: true,
      proxy: {
        "/api": {
          target: "http://[::1]:8000",
          changeOrigin: true,
        },
      },
    },
    build: {
      outDir: servingNammaKural ? resolve(projectDir, "dist") : nammaKuralFrontend,
      assetsDir: "traffic-pulse-assets",
      emptyOutDir: false,
      rollupOptions: {
        input: resolve(projectDir, "traffic-pulse.html"),
        output: {
          entryFileNames: "traffic-pulse-assets/app.js",
          chunkFileNames: "traffic-pulse-assets/[name].js",
          assetFileNames: "traffic-pulse-assets/[name][extname]",
        },
      },
    },
  };
});
