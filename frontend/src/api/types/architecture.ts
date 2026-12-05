/** 数据架构：后端 services/architecture.py 的 canonical spec。 */

export type ArchitectureLayerId = 'source' | 'L1' | 'L2' | 'L3' | 'page';

export interface ArchitectureLayer {
  id: ArchitectureLayerId;
  label: string;
  description: string;
}

export interface ArchitectureProducer {
  pipeline: string;
  pipeline_name: string;
  step: string;
}

export type ArchitectureRole = 'raw' | 'fact' | 'read_model' | 'legacy';

export interface ArchitectureTable {
  name: string;
  layer: ArchitectureLayerId;
  kind: 'remote' | 'seed' | 'computed' | 'cache' | 'manual';
  role: ArchitectureRole;
  canonical?: string;
  overlaps?: string[];
  replacement?: string;
  planned_merge?: string;
  origin: string;
  description: string;
  optional?: boolean;
  producers: ArchitectureProducer[];
  readers: string[];
  pages: string[];
}

export interface ArchitectureApiDetail {
  id: string;
  name: string;
  reads: string[];
}

export interface ArchitectureApi {
  id: string;
  method: 'GET' | 'POST';
  path: string;
  name: string;
  handler: string;
  reads: string[];
  writes: string[];
  description: string;
  pages: string[];
}

export interface ArchitecturePage {
  route: string;
  name: string;
  apis: string[];
  description: string;
  tables: string[];
  api_details: ArchitectureApiDetail[];
}

export interface ArchitectureStep {
  name: string;
  reads: string[];
  writes: string[];
  algorithm: string;
  note: string;
}

export interface ArchitecturePipeline {
  id: string;
  name: string;
  trigger: string;
  schedule: string;
  description: string;
  steps: ArchitectureStep[];
}

export interface ArchitecturePayload {
  layers: ArchitectureLayer[];
  tables: ArchitectureTable[];
  apis: ArchitectureApi[];
  pages: ArchitecturePage[];
  pipelines: ArchitecturePipeline[];
  counts: { tables: number; apis: number; pages: number; pipelines: number };
}
