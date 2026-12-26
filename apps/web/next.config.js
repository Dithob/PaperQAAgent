/** @type {import('next').NextConfig} */
const nextConfig = {
  // pdfjs-dist v6 ships a browser ESM build that no longer imports the Node
  // `canvas` package, so the legacy webpack `canvas: false` fallback (needed by
  // pdfjs-dist 2.x) is gone, and `experimental.serverActions` is obsolete.
  // Turbopack is the default bundler from Next 16 on: if a future dependency
  // reintroduces a Node-only import, alias it with `turbopack.resolveAlias`
  // instead of the removed webpack hook.
};

module.exports = nextConfig;
