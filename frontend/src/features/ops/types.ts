/** 数据运维：调度状态、数据水位与任务历史。 */

export type OpsTaskStatus = 'queued' | 'running' | 'done' | 'failed';

export interface OpsTask {
  id: string;
  task_key: string;
  task: string;
  status: OpsTaskStatus;
  started_at: string | null;
  finished_at: string | null;
  detail: string | null;
  result: unknown;
  error: string | null;
}

export interface OpsTasks {
  active: OpsTask | null;
  recent: OpsTask[];
}

export interface OpsScheduler {
  enabled: boolean;
  started: boolean;
  lock_held: boolean;
  last_snapshot_at: string | null;
  last_error: string | null;
}

export interface OpsStatus {
  server_now: string;
  watermarks: Record<string, string | null>;
  tasks: OpsTasks;
  scheduler: OpsScheduler;
}

export interface OpsTriggerResponse {
  task_id: string;
  status: string;
}
