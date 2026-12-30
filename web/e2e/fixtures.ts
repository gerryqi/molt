import { readFileSync } from "node:fs";
import { join } from "node:path";
import type {
  ArtifactResponse,
  EventsResponse,
  OpsResponse,
  RequirementDetailResponse,
  RequirementsResponse,
  Summary,
  TaskDetailResponse,
  TasksResponse,
  WorkspaceListResponse,
} from "../src/lib/types";

function load<T>(name: string): T {
  const path = join(process.cwd(), "src", "test", "fixtures", `${name}.json`);
  return JSON.parse(readFileSync(path, "utf-8")) as T;
}

export const summary = load<Summary>("summary");
export const requirements = load<RequirementsResponse>("requirements");
export const requirementDetail = load<RequirementDetailResponse>("requirement_detail");
export const tasks = load<TasksResponse>("tasks");
export const taskDetail = load<TaskDetailResponse>("task_detail");
export const artifact = load<ArtifactResponse>("artifact");
export const events = load<EventsResponse>("events");
export const ops = load<OpsResponse>("ops");
export const workshop = load<WorkspaceListResponse>("workshop");
