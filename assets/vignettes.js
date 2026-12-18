// Captures des tableaux de bord des projets vitrines, servies localement depuis la racine du dépôt.
const { chromium } = require('playwright');
const VITRINES = ['pilotage-portefeuille-projets', 'integration-bailleur-social', 'pipeline-energie', 'jumeau-numerique-marseille',
  'marketing-incrementalite', 'moteur-decision-credit', 'wikipedia-ia-recherche', 'couche-semantique-dvf', 'etude-produit-pav'];
(async () => {
  const b = await chromium.launch({ args: ['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] });
  for (const p of VITRINES) {
    const page = await b.newPage({ viewport: { width: 1280, height: 800 }, deviceScaleFactor: 1 });
    await page.goto(`http://localhost:8790/${p}/docs/index.html`, { waitUntil: 'networkidle', timeout: 90000 }).catch(() => {});
    await page.waitForTimeout(p.startsWith('jumeau') ? 15000 : 3000);
    await page.screenshot({ path: `assets/vitrines/${p}.png` });
    console.log('ok', p);
    await page.close();
  }
  await b.close();
})();
