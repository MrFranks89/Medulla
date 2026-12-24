/** Bus eventi per invalidazione/ricarica autorevole di quote, materiali e corsi (A2). */
type Listener = (source?: string) => void;

const listeners = new Set<Listener>();

export function subscribeAccountDataChanged(listener: Listener): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export function notifyAccountDataChanged(source?: string): void {
  for (const listener of Array.from(listeners)) {
    try {
      listener(source);
    } catch {
      // Un singolo listener in errore non blocca gli altri
    }
  }
}
