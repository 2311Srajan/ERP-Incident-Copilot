export interface Runbook {
  id: string;
  module: string;
  title: string;
  symptoms: string[];
  root_cause: string;
  steps: string[];
  tcodes: string[];
  default_priority: string;
  escalation_team: string;
  user_reply: string;
}

export interface Ticket {
  id: string;
  template: string;
  text: string;
  runbook: string;
  module: string;
  priority: string;
}

export interface PriorityRule {
  priority: string;
  reason: string;
  pattern: string;
}

export interface RedactionRule {
  pattern: string;
  ignore_case: boolean;
  replace: string;
}

export interface Config {
  weights: { unigram: number; bigram: number; strong: number };
  k: number;
  strength_ref: number;
  threshold: number;
  stopwords: string[];
  synonyms: Record<string, string>;
  message_classes: string[];
  extra_tcodes: string[];
  oos_terms: string[];
  priority_rules: PriorityRule[];
  redaction: RedactionRule[];
}

export interface Similar {
  id: string;
  text: string;
  runbook: string;
  similarity: number;
}

export interface Triage {
  module: string;
  priority: string;
  priorityReason: string;
  runbook: Runbook | null;
  outOfScope: boolean;
  confidence: number;
  needsReview: boolean;
  tcodesFound: string[];
  errorsFound: string[];
  similar: Similar[];
  draftReply: string;
}
