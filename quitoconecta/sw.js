self.addEventListener('push', event => {
  const id = event.data?.json()?.event;
  event.waitUntil(self.registration.showNotification('QuitoConecta · Aviso de viaje', {
    body: 'Hay un incidente cerca de tu recorrido. Consulta los detalles antes de salir.',
    tag: id, data: {id}
  }));
});
self.addEventListener('notificationclick', event => {
  event.notification.close();
  event.waitUntil((async () => {
    const pages = await self.clients.matchAll({type:'window', includeUncontrolled:true});
    const page = pages.find(p => new URL(p.url).pathname === '/');
    if (!page) return self.clients.openWindow('/#viajes');
    await page.focus();
    page.postMessage('viajes');
  })());
});
