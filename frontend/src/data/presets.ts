import type { DisruptionEventType, TrustTier } from "../types/asci";

export interface PresetIncident {
  primaryEntityId: string;
  headline: string;
  text: string;
  trustTier: TrustTier;
  eventType: DisruptionEventType;
  severity: number;
  estimatedDurationDays: number;
  affectedEntityIds: string[];
}

export interface ScenarioPreset {
  id: string;
  label: string;
  subtitle: string;
  headline: string;
  text: string;
  trustTier: TrustTier;
  affectedIds: string[];
  badgeTone: "amber" | "sky" | "purple" | "red";
  incidents?: PresetIncident[];
}

// The platform runs on live reports only: events come from "Sync feeds" or from a real report
// an operator pastes into the workbench. The authored demo scenarios were removed.
export const SCENARIO_PRESETS: ScenarioPreset[] = [];
