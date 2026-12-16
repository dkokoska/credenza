import { execSync } from "node:child_process";
import { readFileSync } from "node:fs";
import path from "node:path";
import { defineConfig, type Plugin } from "vite";
import react from "@vitejs/plugin-react";

const pkg = JSON.parse(readFileSync(new URL("./package.json", import.meta.url), "utf8")) as {
  version?: string;
};

let appVersion = `v${pkg.version || "1.4.0"}`;
let appCommit = "";
try {
  const tag = execSync("git describe --tags --abbrev=0", {
    encoding: "utf8",
    stdio: ["ignore", "pipe", "ignore"],
  }).trim();
  if (tag) appVersion = tag;
} catch {
  // fall back to package.json version
}
try {
  appCommit = execSync("git rev-parse --short HEAD", {
    encoding: "utf8",
    stdio: ["ignore", "pipe", "ignore"],
  }).trim();
} catch {
  // ignore when git is unavailable
}

function stripOptionalPluginsPlugin(): Plugin {
  const corePluginsLower = path
    .resolve(__dirname, "src/core/plugins.ts")
    .replace(/\\/g, "/")
    .toLowerCase();
  const emptyPluginsPath = path.resolve(__dirname, "src/demo/emptyPlugins.ts");
  return {
    name: "credenza-demo-strip-optional-plugins",
    enforce: "pre",
    resolveId(source, importer) {
      if (!importer || !source.startsWith(".")) return null;
      const cleanImporter = importer.split("?")[0];
      const candidate = path
        .resolve(path.dirname(cleanImporter), source)
        .replace(/\\/g, "/")
        .toLowerCase();
      if (
        candidate === corePluginsLower ||
        `${candidate}.ts` === corePluginsLower ||
        `${candidate}.tsx` === corePluginsLower
      ) {
        return emptyPluginsPath;
      }
      return null;
    },
  };
}

export default defineConfig({
  base: "./",
  plugins: [stripOptionalPluginsPlugin(), react()],
  define: {
    __APP_VERSION__: JSON.stringify(appVersion),
    __APP_COMMIT__: JSON.stringify(appCommit),
    "import.meta.env.VITE_DEMO_MODE": JSON.stringify("true"),
  },
  build: {
    outDir: "dist-demo",
    emptyOutDir: true,
  },
});
