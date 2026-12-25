import type { BaseEntity } from "./common";

export interface MetricEvent extends BaseEntity {
  name?: string;
  value?: number;
}
