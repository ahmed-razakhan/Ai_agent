module.exports = async () => {
  const { defineConfig } = await import("vite");
  const react = (await import("@vitejs/plugin-react")).default;

  return defineConfig({
    plugins: [react()],
    base: "./",
    server: {
      host: "127.0.0.1",
      port: 5173,
      strictPort: true,
    },
    build: {
      outDir: "dist",
      emptyOutDir: true,
    },
  });
};
