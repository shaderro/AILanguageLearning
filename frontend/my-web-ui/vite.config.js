import { defineConfig } from "vite"
import react from "@vitejs/plugin-react"

export default defineConfig({
	plugins: [react()],
	build: { rollupOptions: { input: { main: 'index.html', analyzeAuth: 'analyze-auth.html' } } },
	server: {
		port: 5173,
		host: true,
		strictPort: true
	}
})
