export type SoapField = "subjective" | "objective" | "assessment" | "plan";

export interface SoapDraft {
  subjective: string;
  objective: string;
  assessment: string;
  plan: string;
}

export const EMPTY_SOAP: SoapDraft = {
  subjective: "",
  objective: "",
  assessment: "",
  plan: "",
};
