export type CalendarCategory = 'data' | 'policy' | 'system';
export type CalendarStatus = 'confirmed' | 'tentative' | 'scheduled';
export type CalendarLayer = 'liquidity' | 'growth' | 'inflation' | 'external' | 'policy' | 'system' | 'macro';

export interface CalendarEvent {
  id: string;
  start_date: string;
  end_date: string | null;
  event_time: string | null;
  region: string;
  category: CalendarCategory;
  title: string;
  importance: number;
  status: CalendarStatus;
  source: string;
  source_url: string | null;
  notes: string | null;
  actual: string | null;
  forecast: string | null;
  previous: string | null;
  layer: CalendarLayer;
  why: string;
  watch: string;
}

export interface CalendarTask {
  id: string;
  name: string;
  schedule: string;
  short_schedule: string;
  scheduled: boolean;
}

export interface CalendarResponse {
  start_date: string;
  end_date: string;
  region: string | null;
  events: CalendarEvent[];
  system_tasks: CalendarTask[];
  policy_note: string;
  last_synced_at: string | null;
  last_attempt_at: string | null;
  last_sync_status: 'ok' | 'partial' | 'failed' | string | null;
  last_sync_error: string | null;
  fetched_until: string | null;
  data_until: string | null;
}

export interface CalendarRefreshStatus {
  state: 'idle' | 'running' | 'done' | 'failed';
  done?: number;
  total?: number;
  msg?: string;
  result?: Record<string, unknown>;
  error?: string;
}
