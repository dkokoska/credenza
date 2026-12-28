import { execSync } from "node:child_process";
import { existsSync, readFileSync, renameSync } from "node:fs";
import path from "node:path";
import { defineConfig, type Plugin } from "vite";
import react from "@vitejs/plugin-react";

const pkg = JSON.parse(readFileSync(new URL("./package.json", import.meta.url), "utf8")) as {
  version?: string;
};

let appVersion = `v${pkg.version || "1.0.0"}`;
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

function alphaDemoAliasesPlugin(): Plugin {
  const aliases: Array<[string, string]> = [
    [
      path.resolve(__dirname, "src/core/plugins.ts").replace(/\\/g, "/").toLowerCase(),
      path.resolve(__dirname, "src/demo/emptyPlugins.ts"),
    ],
    [
      path.resolve(__dirname, "src/demo/demoRouter.ts").replace(/\\/g, "/").toLowerCase(),
      path.resolve(__dirname, "src/demo/alphaDemoRouter.ts"),
    ],
    [
      path.resolve(__dirname, "src/core/pages/system/AppsTab.tsx").replace(/\\/g, "/").toLowerCase(),
      path.resolve(__dirname, "src/demo/emptyAppsTab.tsx"),
    ],
    [
      path.resolve(__dirname, "src/apps/sitroom/api.ts").replace(/\\/g, "/").toLowerCase(),
      path.resolve(__dirname, "src/demo/emptySitroom.ts"),
    ],
    [
      path.resolve(__dirname, "src/apps/sitroom/useSitRoomRefresh.ts").replace(/\\/g, "/").toLowerCase(),
      path.resolve(__dirname, "src/demo/emptySitroom.ts"),
    ],
  ];
  return {
    name: "alpha-demo-aliases",
    enforce: "pre",
    resolveId(source, importer) {
      if (!importer || !source.startsWith(".")) return null;
      const cleanImporter = importer.split("?")[0];
      const candidate = path
        .resolve(path.dirname(cleanImporter), source)
        .replace(/\\/g, "/")
        .toLowerCase();
      for (const [targetLower, replacement] of aliases) {
        if (
          candidate === targetLower ||
          `${candidate}.ts` === targetLower ||
          `${candidate}.tsx` === targetLower
        ) {
          return replacement;
        }
      }
      return null;
    },
  };
}

const demoBase = process.env.VITE_DEMO_BASE || "./";
const demoOutDir = process.env.VITE_DEMO_OUT_DIR || "dist-alpha-demo";

function emitAlphaIndexHtmlPlugin(): Plugin {
  return {
    name: "alpha-demo-emit-index-html",
    closeBundle() {
      const outDir = path.resolve(__dirname, demoOutDir);
      const alphaHtml = path.join(outDir, "alpha.html");
      const indexHtml = path.join(outDir, "index.html");
      if (existsSync(alphaHtml)) {
        renameSync(alphaHtml, indexHtml);
      }
    },
  };
}

export default defineConfig({
  base: demoBase,
  plugins: [alphaDemoAliasesPlugin(), react(), emitAlphaIndexHtmlPlugin()],
  define: {
    __APP_VERSION__: JSON.stringify(appVersion),
    __APP_COMMIT__: JSON.stringify(appCommit),
    "import.meta.env.VITE_ALPHA_STANDALONE": JSON.stringify("true"),
    "import.meta.env.VITE_DEMO_MODE": JSON.stringify("true"),
  },
  build: {
    outDir: demoOutDir,
    emptyOutDir: true,
    rollupOptions: {
      input: path.resolve(__dirname, "alpha.html"),
    },
  },
});
