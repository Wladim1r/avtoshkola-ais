import { defineConfig } from 'vite';

export default defineConfig({
  server: {
    // Бэкенд принимает запросы только с адреса http://localhost:5173 (его настройка ALLOWED_ORIGINS).
    // strictPort не даёт взять другой порт, если 5173 занят, — иначе бэкенд отвечал бы 403.
    port: 5173,
    strictPort: true,
    proxy: {
      // Запросы к /api страница отправляет дев-серверу Vite, а тот пересылает их бэкенду.
      '/api': { target: 'http://127.0.0.1:8000' },
    },
  },
});
