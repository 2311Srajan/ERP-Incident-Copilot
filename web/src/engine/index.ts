// Port of engine/index.py: TF-IDF vectors, typo correction and cosine search.
import type { Normaliser } from "./text";
import type { Config } from "./types";

type Counts = Map<string, number>;

const increment = (counts: Counts, key: string) => counts.set(key, (counts.get(key) ?? 0) + 1);
export const round = (value: number, digits: number) => Math.round(value * 10 ** digits) / 10 ** digits;

export function editDistance(a: string, b: string): number {
  let before: number[] = [];
  let prev = Array.from({ length: b.length + 1 }, (_, i) => i);
  for (let i = 1; i <= a.length; i++) {
    const row = [i];
    for (let j = 1; j <= b.length; j++) {
      const cost = a[i - 1] === b[j - 1] ? 0 : 1;
      let best = Math.min(prev[j] + 1, row[j - 1] + 1, prev[j - 1] + cost);
      if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) best = Math.min(best, before[j - 2] + 1);
      row.push(best);
    }
    before = prev;
    prev = row;
  }
  return prev[b.length];
}

export class TfidfIndex {
  private wordDf: Counts = new Map();
  private idf = new Map<string, number>();
  private vectors: Counts[];

  constructor(
    private normaliser: Normaliser,
    private weights: Config["weights"],
    texts: string[],
  ) {
    const counts = texts.map((text) => {
      const words = normaliser.words(text);
      new Set(words).forEach((w) => increment(this.wordDf, w));
      return this.counts(text, words);
    });
    const df: Counts = new Map();
    for (const c of counts) for (const f of c.keys()) increment(df, f);
    for (const [f, n] of df) this.idf.set(f, Math.log((1 + texts.length) / (1 + n)) + 1);
    this.vectors = counts.map((c) => this.vector(c));
  }

  private counts(text: string, words: string[]): Counts {
    const counts: Counts = new Map();
    words.forEach((w) => increment(counts, w));
    for (let i = 1; i < words.length; i++) increment(counts, `${words[i - 1]} ${words[i]}`);
    this.normaliser.strongFeatures(text, words).forEach((f) => increment(counts, f));
    return counts;
  }

  private vector(counts: Counts): Counts {
    const vector: Counts = new Map();
    let total = 0;
    for (const f of [...counts.keys()].sort()) {
      const idf = this.idf.get(f);
      if (idf === undefined) continue;
      const weight = f.includes(":") ? this.weights.strong : f.includes(" ") ? this.weights.bigram : this.weights.unigram;
      const value = (1 + Math.log(counts.get(f)!)) * idf * weight;
      vector.set(f, value);
      total += value * value;
    }
    const norm = Math.sqrt(total) || 1;
    for (const [f, v] of vector) vector.set(f, v / norm);
    return vector;
  }

  /** Map an unknown word to the closest known word, to survive typos. */
  correct(word: string): string {
    if (this.wordDf.has(word) || word.length < 5) return word;
    const limit = word.length >= 8 ? 2 : 1;
    let best: { distance: number; df: number; known: string } | null = null;
    for (const [known, df] of this.wordDf) {
      if (known[0] !== word[0] || known.length < 4 || Math.abs(known.length - word.length) > limit) continue;
      const distance = editDistance(word, known);
      if (distance > limit) continue;
      const better =
        !best ||
        distance < best.distance ||
        (distance === best.distance && (df > best.df || (df === best.df && known < best.known)));
      if (better) best = { distance, df, known };
    }
    return best ? best.known : word;
  }

  search(text: string): { similarity: number; position: number }[] {
    const words = this.normaliser.words(text).map((w) => this.correct(w));
    const query = this.vector(this.counts(text, words));
    return this.vectors
      .map((vector, position) => {
        let total = 0;
        for (const [f, v] of query) total += v * (vector.get(f) ?? 0);
        return { similarity: round(total, 9), position };
      })
      .sort((a, b) => b.similarity - a.similarity || a.position - b.position);
  }
}
