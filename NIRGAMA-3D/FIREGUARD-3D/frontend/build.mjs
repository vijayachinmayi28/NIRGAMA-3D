// Bundles the React/Three.js app into dist/ with esbuild (no dev server needed: the Python server serves dist/).
import { build } from 'esbuild';
import { copyFileSync, mkdirSync } from 'node:fs';

mkdirSync('dist', { recursive: true });
await build({
  entryPoints: ['src/main.jsx'],
  bundle: true,
  minify: true,
  sourcemap: true,
  outfile: 'dist/app.js',
  loader: { '.jsx': 'jsx', '.js': 'jsx' },
  jsx: 'automatic',
  target: ['es2020'],
  define: { 'process.env.NODE_ENV': '"production"' },
  logLevel: 'info',
});
copyFileSync('index.html', 'dist/index.html');
console.log('frontend built -> frontend/dist');
