/** Small IndexedDB store shared by intake drafts and locally queued attachments. */
function openDrafts(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open("takrarsetu-intake", 1);
    request.onupgradeneeded = () => { request.result.createObjectStore("drafts"); };
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

async function runDraftRequest<T>(
  mode: IDBTransactionMode, action: (store: IDBObjectStore) => IDBRequest<T>,
): Promise<T> {
  const db = await openDrafts();
  try {
    return await new Promise<T>((resolve, reject) => {
      const transaction = db.transaction("drafts", mode);
      const request = action(transaction.objectStore("drafts"));
      transaction.oncomplete = () => resolve(request.result);
      transaction.onerror = () => reject(transaction.error);
      transaction.onabort = () => reject(transaction.error);
    });
  } finally {
    db.close();
  }
}

export async function readOfflineDraft<T>(key: string): Promise<T | undefined> {
  try {
    return await runDraftRequest<T | undefined>("readonly", (store) => store.get(key));
  } catch {
    return undefined;
  }
}

export async function saveOfflineDraft<T>(key: string, value: T): Promise<boolean> {
  try {
    await runDraftRequest("readwrite", (store) => store.put(value, key));
    return true;
  } catch {
    return false;
  }
}

export async function removeOfflineDraft(key: string): Promise<void> {
  try {
    await runDraftRequest("readwrite", (store) => store.delete(key));
  } catch {
    // Browsers that block storage still support online submission.
  }
}
