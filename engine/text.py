"""Text normalisation: synonyms, T-codes and SAP error codes. Mirrored in web/src/engine/text.ts."""
import re


def stem(word):
    if len(word) > 5 and word.endswith("ing"):
        return word[:-3]
    if len(word) > 4 and word.endswith("ed"):
        return word[:-2]
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    return word


class Normaliser:
    def __init__(self, config, runbooks):
        self.stopwords = set(config["stopwords"])
        self.synonyms = {tuple(k.split()): v.split() for k, v in config["synonyms"].items()}
        self.longest = max(len(k) for k in self.synonyms)
        self.oos_terms = set(config["oos_terms"])
        codes = [c for r in runbooks for c in r["tcodes"]] + config["extra_tcodes"]
        self.tcodes = {c.lower(): c for c in codes}
        classes = "|".join(config["message_classes"])
        self.message_re = re.compile(rf"\b({classes})[ -]?(\d{{3}})\b", re.ASCII)
        self.status_re = re.compile(r"\b(?:status|idoc)[ :-]*(\d{2})\b", re.ASCII)

    def extract_tcodes(self, text):
        found = []
        for token in re.findall(r"[a-z0-9_]+", text.lower()):
            code = self.tcodes.get(token)
            if code and code not in found:
                found.append(code)
        return found

    def extract_errors(self, text):
        low = text.lower()
        found = [m[1].upper() + " " + m[2] for m in self.message_re.finditer(low)]
        found += ["STATUS " + m[1] for m in self.status_re.finditer(low)]
        return list(dict.fromkeys(found))

    def words(self, text):
        """Synonym-mapped, stemmed words. T-codes and numbers are left out."""
        raw = []
        for token in re.findall(r"[a-z0-9_]+", text.lower()):
            if token not in self.tcodes:
                raw += [t for t in token.split("_") if t]
        out, i = [], 0
        while i < len(raw):
            for n in range(min(self.longest, len(raw) - i), 0, -1):
                mapped = self.synonyms.get(tuple(raw[i:i + n]))
                if mapped:
                    out += mapped
                    i += n
                    break
            else:
                out.append(raw[i])
                i += 1
        return [stem(w) for w in out if w not in self.stopwords and len(w) > 1 and not re.search(r"\d", w)]

    def strong_features(self, text, words):
        features = ["tcode:" + c for c in self.extract_tcodes(text)]
        features += ["error:" + e for e in self.extract_errors(text)]
        if any(w in self.oos_terms for w in words):
            features.append("hint:non-sap")
        return features
