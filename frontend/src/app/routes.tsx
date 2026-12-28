/** 应用路由与 Tab 注册表：App、HeaderNav、DataDictionary 共用一份。 */

export const DICTIONARY_TABS = ['calendar', 'data', 'schedule'] as const;

export type DictionaryTab = (typeof DICTIONARY_TABS)[number];

export const DATA_DATASETS = ['etfs', 'etf-categories', 'macro', 'rankings', 'allweather'] as const;

export type DataDataset = (typeof DATA_DATASETS)[number];

export const DEFAULT_DATA_DATASET: DataDataset = 'etfs';

export const HOME_PATH = '/';
export const DOCS_PATH = '/docs';
export const CALENDAR_PATH = '/dictionary/calendar';
export const SCHEDULE_PATH = '/dictionary/schedule';
export const DEFAULT_DICTIONARY_PATH = CALENDAR_PATH;
export const TODAY_PATH = '/dictionary/today';
export const RECORDS_PATH = '/records';
export const FLOWS_PATH = '/flows';
export const DATA_LIBRARY_PATH = '/dictionary/data';
export const OPS_PATH = '/ops/pipeline';

/** 旧版按金融主题拆分的地址；统一重定向到数据字典的冷库子页。 */
export const LEGACY_DATA_TABS: Record<string, DataDataset> = {
  etfs: 'etfs',
  macro: 'macro',
  rankings: 'rankings',
  allweather: 'allweather',
};

export function isDictionaryTab(tab: string | undefined): tab is DictionaryTab {
  return Boolean(tab && (DICTIONARY_TABS as readonly string[]).includes(tab));
}

export function isDataDataset(dataset: string | undefined): dataset is DataDataset {
  return Boolean(dataset && (DATA_DATASETS as readonly string[]).includes(dataset));
}

export function dataLibraryPath(dataset: DataDataset = DEFAULT_DATA_DATASET): string {
  return `${DATA_LIBRARY_PATH}/${dataset}`;
}
