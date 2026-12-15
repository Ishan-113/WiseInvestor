// This file is copied into the web build and processed by the Flutter tool,
// which replaces the {{...}} placeholders with the engine loader and the
// generated build configuration.
{{flutter_js}}
{{flutter_build_config}}

_flutter.loader.load({
  config: {
    // Serve CanvasKit from the local host instead of waiting on gstatic.com CDN.
    canvasKitBaseUrl: 'canvaskit/',
  },
  onEntrypointLoaded: async function (engineInitializer) {
    const appRunner = await engineInitializer.initializeEngine();
    await appRunner.runApp();

    // The Flutter app has painted its first frame; fade out the HTML splash.
    const splash = document.getElementById('app-splash');
    if (splash) {
      splash.classList.add('app-splash--hidden');
      window.setTimeout(() => splash.remove(), 250);
    }
  },
});
