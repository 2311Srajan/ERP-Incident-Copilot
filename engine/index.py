"""TF-IDF vectors, typo correction and cosine search. Mirrored in web/src/engine/index.ts."""
import math


def edit_distance(a, b):
    """Edit distance that counts a swap of two neighbouring letters as one edit."""
    before, prev = [], list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        row = [i]
        for j in range(1, len(b) + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            best = min(prev[j] + 1, row[j - 1] + 1, prev[j - 1] + cost)
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                best = min(best, before[j - 2] + 1)
            row.append(best)
        before, prev = prev, row
    return prev[-1]


class TfidfIndex:
    def __init__(self, normaliser, weights, texts):
        self.normaliser = normaliser
        self.weights = weights
        self.word_df = {}
        parsed = []
        for text in texts:
            words = normaliser.words(text)
            for w in set(words):
                self.word_df[w] = self.word_df.get(w, 0) + 1
            parsed.append((text, words))
        counts = [self._counts(text, words) for text, words in parsed]
        df = {}
        for c in counts:
            for f in c:
                df[f] = df.get(f, 0) + 1
        self.idf = {f: math.log((1 + len(texts)) / (1 + n)) + 1 for f, n in df.items()}
        self.vectors = [self._vector(c) for c in counts]

    def _counts(self, text, words):
        counts = {}
        features = words + [f"{a} {b}" for a, b in zip(words, words[1:])]
        for f in features + self.normaliser.strong_features(text, words):
            counts[f] = counts.get(f, 0) + 1
        return counts

    def _vector(self, counts):
        vector, total = {}, 0.0
        for f in sorted(counts):
            if f not in self.idf:
                continue
            kind = "strong" if ":" in f else "bigram" if " " in f else "unigram"
            value = (1 + math.log(counts[f])) * self.idf[f] * self.weights[kind]
            vector[f] = value
            total += value * value
        norm = math.sqrt(total) or 1.0
        return {f: v / norm for f, v in vector.items()}

    def correct(self, word):
        """Map an unknown word to the closest known word, to survive typos."""
        if word in self.word_df or len(word) < 5:
            return word
        limit = 2 if len(word) >= 8 else 1
        best = None
        for known, df in self.word_df.items():
            if known[0] != word[0] or len(known) < 4 or abs(len(known) - len(word)) > limit:
                continue
            distance = edit_distance(word, known)
            if distance <= limit and (best is None or (distance, -df, known) < best):
                best = (distance, -df, known)
        return best[2] if best else word

    def search(self, text):
        """[(similarity, document position)] for every document, best first."""
        words = [self.correct(w) for w in self.normaliser.words(text)]
        query = self._vector(self._counts(text, words))
        scores = []
        for position, vector in enumerate(self.vectors):
            total = 0.0
            for f, v in query.items():
                if f in vector:
                    total += v * vector[f]
            scores.append((round(total, 9), position))
        return sorted(scores, key=lambda s: (-s[0], s[1]))
