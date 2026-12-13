// Dziennik zdarzeń: kto, co i kiedy zmienił. Czytany przez raport i ekran faktury.

export function record(db, type, data, at = new Date().toISOString()) {
  const event = { id: db.nextId("events"), type, at, ...data };
  db.events.push(event);
  return event;
}

export function eventsFor(db, entity, entityId) {
  return db.events.filter((e) => e.entity === entity && e.entityId === entityId);
}
