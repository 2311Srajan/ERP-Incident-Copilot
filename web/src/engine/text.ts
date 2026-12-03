// Port of engine/text.py. Keep both in step: tests/parity.test.ts compares them.
import type { Config, Runbook } from "./types";

export function stem(word: string): string {
  if (word.length > 5 && word.endsWith("ing")) return word.slice(0, -3);
  if (word.length > 4 && word.endsWith("ed")) return word.slice(0, -2);
  if (word.length > 3 && word.endsWith("s") && !/(ss|us|is)$/.test(word)) return word.slice(0, -1);
  return word;
}

const tokens = (text: string): string[] => text.toLowerCase().match(/[a-z0-9_]+/g) ?? [];

export class Normaliser {
  private stopwords: Set<string>;
  private synonyms: Map<string, string[]>;
  private longest: number;
  private oosTerms: Set<string>;
  private tcodes: Map<string, string>;
  private messageRe: RegExp;

  constructor(config: Config, runbooks: Runbook[]) {
    this.stopwords = new Set(config.stopwords);
    this.synonyms = new Map(Object.entries(config.synonyms).map(([k, v]) => [k, v.split(" ")]));
    this.longest = Math.max(...Object.keys(config.synonyms).map((k) => k.split(" ").length));
    this.oosTerms = new Set(config.oos_terms);
    const codes = [...runbooks.flatMap((r) => r.tcodes), ...config.extra_tcodes];
    this.tcodes = new Map(codes.map((c) => [c.toLowerCase(), c]));
    this.messageRe = new RegExp(`\\b(${config.message_classes.join("|")})[ -]?(\\d{3})\\b`, "g");
  }

  extractTcodes(text: string): string[] {
    const found = tokens(text).flatMap((t) => this.tcodes.get(t) ?? []);
    return [...new Set(found)];
  }

  extractErrors(text: string): string[] {
    const low = text.toLowerCase();
    const messages = [...low.matchAll(this.messageRe)].map((m) => `${m[1].toUpperCase()} ${m[2]}`);
    const statuses = [...low.matchAll(/\b(?:status|idoc)[ :-]*(\d{2})\b/g)].map((m) => `STATUS ${m[1]}`);
    return [...new Set([...messages, ...statuses])];
  }

  /** Synonym-mapped, stemmed words. T-codes and numbers are left out. */
  words(text: string): string[] {
    const raw = tokens(text)
      .filter((t) => !this.tcodes.has(t))
      .flatMap((t) => t.split("_").filter(Boolean));
    const out: string[] = [];
    let i = 0;
    while (i < raw.length) {
      let n = Math.min(this.longest, raw.length - i);
      while (n > 0 && !this.synonyms.has(raw.slice(i, i + n).join(" "))) n--;
      if (n > 0) {
        out.push(...this.synonyms.get(raw.slice(i, i + n).join(" "))!);
        i += n;
      } else {
        out.push(raw[i]);
        i++;
      }
    }
    return out.filter((w) => !this.stopwords.has(w) && w.length > 1 && !/\d/.test(w)).map(stem);
  }

  strongFeatures(text: string, words: string[]): string[] {
    const features = [
      ...this.extractTcodes(text).map((c) => `tcode:${c}`),
      ...this.extractErrors(text).map((e) => `error:${e}`),
    ];
    if (words.some((w) => this.oosTerms.has(w))) features.push("hint:non-sap");
    return features;
  }
}
