module.exports = function (/* ctx */) {
  return {
    boot: ['api', 'saml-sso', 'theme', 'icons', 'i18n', 'errors', 'vue-konva'],

    css: ['app.css'],

    framework: {
      config: {
        brand: {
          primary: '#3F873F',
          secondary: '#26A69A',
          accent: '#35A853',
          dark: '#0C1114',
          positive: '#3F873F',
          negative: '#E65656',
          info: '#3F873F',
          warning: '#F7B84B',
        },
      },
      plugins: ['Dark', 'Notify', 'Dialog'],
      lang: 'en-US',
      iconSet: 'material-icons',
    },

    build: {
      target: {
        browser: ['es2022'],
        node: 'node20',
      },
      vueRouterMode: 'history',
      distDir: 'dist/pwa',
      defineEnv: {
        API_BASE_URL: process.env.API_BASE_URL || 'http://localhost:8010',
      },
    },

    devServer: {
      host: '0.0.0.0',
      port: 9010,
      open: false,
      // Proxy API calls to the backend so the browser talks same-origin and
      // never trips CORS preflights during local dev / E2E. The browser calls
      // http://localhost:9010/api/v1/... (same origin as the dev server) and
      // Vite forwards /api to the API service. `API_PROXY_TARGET` lets the
      // target be overridden (e.g. for a different network alias).
      proxy: {
        '/api': {
          target: process.env.API_PROXY_TARGET || 'http://api:8010',
          changeOrigin: true,
          ws: true,
        },
      },
    },

    // PWA mode (issue #380): `npm run build` builds with `-m pwa`. The service worker precaches the
    // app shell so the installed app opens offline; job data is NOT cached here but in IndexedDB
    // by app code (src/utils/offline/), which sign-out can clear. `quasar dev` stays a plain SPA,
    // so the e2e run (dev server) has no service worker.
    pwa: {
      workboxMode: 'GenerateSW',
      // index.html already carries the theme colour and touch icons
      injectPWAMetaTags: false,
      swFilename: 'sw.js',
      manifestFilename: 'manifest.json',
      extendPWAGenerateSWOptions(cfg) {
        // a new deploy waits until the user picks "Reload" (src/utils/offline/swUpdate.js)
        cfg.skipWaiting = false;
        // env-config.js is written at container start (docker-entrypoint.d): never precache the
        // build's copy; read it from the network first and fall back to the last one fetched
        cfg.globIgnores = [...(cfg.globIgnores || []), '**/env-config.js'];
        cfg.runtimeCaching = [
          {
            urlPattern: /\/env-config\.js$/,
            handler: 'NetworkFirst',
            options: { cacheName: 'runtime-config', networkTimeoutSeconds: 4 },
          },
        ];
        // the plot/3D chunks are large; a chunk left out would break that screen offline
        cfg.maximumFileSizeToCacheInBytes = 20 * 1024 * 1024;
        // the API is never answered by the app shell (dev proxies it on the same origin)
        cfg.navigateFallbackDenylist = [...(cfg.navigateFallbackDenylist || []), /^\/api\//];
      },
    },

    sourceFiles: {
      rootComponent: 'src/App.vue',
      router: 'src/router/index.js',
      store: 'src/stores/index.js',
    },

    packageJson: {
      productName: 'Stagewire',
      description: 'Stage plots & patch sheets',
      author: 'SJ Tech Sweden',
    },

    extras: ['material-icons'],
  };
};
