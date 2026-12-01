import path from 'node:path';
import { defineConfig } from 'vite';
import vue from '@vitejs/plugin-vue';
import yaml from '@rollup/plugin-yaml';
import { aliases, vueOptions } from './vite.shared';

export default defineConfig({
  base: '/vite/',
  plugins: [vue(vueOptions), yaml()],
  resolve: { alias: aliases },
  css: { preprocessorOptions: { scss: { api: 'modern-compiler' } } },
  publicDir: false,
  build: {
    manifest: true,
    rollupOptions: {
      input: path.resolve('app/javascript/entrypoints/widget.js'),
    },
  },
});
