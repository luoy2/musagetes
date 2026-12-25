self.addEventListener('install', () => self.skipWaiting())
self.addEventListener('activate', e => e.waitUntil(self.clients.claim()))
self.addEventListener('push', e => { const d = e.data.json(); e.waitUntil(Promise.all([self.registration.showNotification(d.title, { body: d.body, icon: '/icon.png', tag: d.id, data: { id: d.id } }), self.navigator.setAppBadge?.(d.badge)])) })
self.addEventListener('notificationclick', e => { e.notification.close(); const id = e.notification.data.id
  e.waitUntil(self.clients.matchAll({ type: 'window' }).then(async ([c]) => { if (!c) return self.clients.openWindow(id ? '/t/' + id : '/'); await c.focus().catch(() => {}); c.postMessage({ open: id }) })) })
