import { fetchStrategyCompare, fetchStrategyCompareMeta } from '../api/client';
import type { StrategyCompare } from '../api/types';

const DB_NAME = 'pentad-cache';
const DB_VERSION = 1;
const STORE = 'strategy-compare';
const CACHE_VERSION = 1;

export type CompareCacheState = 'hit' | 'refreshed' | 'miss';

export interface StrategyCompareLoad {
  data: StrategyCompare;
  /** hit=直接用 IndexedDB；refreshed=版本变了并重新拉取；miss=首次加载。 */
  cache: CompareCacheState;
  savedAt: number;
  revision: string | null;
}

interface CompareCacheRecord {
  key: string;
  start: string | null;
  end: string | null;
  revision: string;
  asOf: string | null;
  data: StrategyCompare;
  savedAt: number;
}

function cacheKey(start?: string, end?: string): string {
  return `compare:v${CACHE_VERSION}:${start ?? 'all'}:${end ?? 'latest'}`;
}

function openDb(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    if (typeof indexedDB === 'undefined') {
      reject(new Error('IndexedDB unavailable'));
      return;
    }
    const request = indexedDB.open(DB_NAME, DB_VERSION);
    request.onupgradeneeded = () => {
      const db = request.result;
      if (!db.objectStoreNames.contains(STORE)) {
        db.createObjectStore(STORE, { keyPath: 'key' });
      }
    };
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error ?? new Error('IndexedDB open failed'));
  });
}

function runRequest<T>(
  mode: IDBTransactionMode,
  operation: (store: IDBObjectStore) => IDBRequest<T>,
): Promise<T> {
  return openDb().then(
    (db) =>
      new Promise<T>((resolve, reject) => {
        const tx = db.transaction(STORE, mode);
        const request = operation(tx.objectStore(STORE));
        let result: T | undefined;
        request.onsuccess = () => {
          result = request.result;
        };
        request.onerror = () => reject(request.error ?? new Error('IndexedDB request failed'));
        tx.oncomplete = () => {
          db.close();
          resolve(result as T);
        };
        tx.onabort = () => {
          db.close();
          reject(tx.error ?? new Error('IndexedDB transaction aborted'));
        };
      }),
  );
}

async function readCache(key: string): Promise<CompareCacheRecord | null> {
  try {
    const record = await runRequest<CompareCacheRecord | undefined>('readonly', (store) => store.get(key));
    return record && Array.isArray(record.data?.dates) ? record : null;
  } catch {
    return null;
  }
}

async function writeCache(record: CompareCacheRecord): Promise<void> {
  try {
    await runRequest('readwrite', (store) => store.put(record));
  } catch {
    // IndexedDB 在隐私模式/容量满时可能不可用；缓存失败不能影响页面主流程。
  }
}

/** 清除所有策略对比缓存；返回是否成功打开并清空了存储。 */
export async function clearCompareCache(): Promise<boolean> {
  try {
    await runRequest('readwrite', (store) => store.clear());
    return true;
  } catch {
    return false;
  }
}

/**
 * 读取对比页数据：
 * 1. 先用轻量 meta 检查 revision；
 * 2. revision 未变 → 直接返回 IndexedDB，不再请求 compare；
 * 3. revision 变了或没有缓存 → 拉一次完整区间并写回 IndexedDB。
 */
export async function loadStrategyCompare(start?: string, end?: string): Promise<StrategyCompareLoad> {
  const key = cacheKey(start, end);
  const cached = await readCache(key);

  let meta = null;
  try {
    meta = await fetchStrategyCompareMeta();
  } catch {
    // meta 失败时如果已有缓存，先保证页面可用；没有缓存则继续走完整请求。
    meta = null;
  }

  if (cached && (!meta || cached.revision === meta.revision)) {
    return { data: cached.data, cache: 'hit', savedAt: cached.savedAt, revision: cached.revision };
  }

  const data = await fetchStrategyCompare(start, end);
  const savedAt = Date.now();
  if (meta?.revision) {
    await writeCache({
      key,
      start: start ?? null,
      end: end ?? null,
      revision: meta.revision,
      asOf: data.as_of,
      data,
      savedAt,
    });
  }
  return {
    data,
    cache: cached ? 'refreshed' : 'miss',
    savedAt,
    revision: meta?.revision ?? null,
  };
}
