// Starts the landing page's menu, motion and diagrams, in this order. LandingView adds it once the
// page is drawn. It is a plain file because the security policy allows neither inline scripts nor eval.
try {
  await import('/assets/system.js');
  await import('/assets/motion/motion.js');
  await import('/assets/layout/layout.js');
  await import('/assets/moments/moments.js');
  const diagram = await import('/assets/diagrams/diagram.js');
  diagram.default?.auto(document);
} catch (err) {
  console.error('Boardline landing kit init failed:', err);
}
