import random
import re

KEYBOARD_RU = {
    "й": ["ц", "ф"], "ц": ["й", "у", "ы"], "у": ["ц", "к", "в"], "к": ["у", "е", "а"],
    "е": ["к", "н", "п"], "н": ["е", "г", "р"], "г": ["н", "ш", "о"], "ш": ["г", "щ", "л"],
    "щ": ["ш", "з", "д"], "з": ["щ", "х", "ж"], "х": ["з", "ъ", "э"], "ф": ["й", "ы", "я"],
    "ы": ["ф", "ц", "в", "ч"], "в": ["ы", "у", "а", "с"], "а": ["в", "к", "п", "м"],
    "п": ["а", "е", "р", "и"], "р": ["п", "н", "о", "т"], "о": ["р", "г", "л", "ь"],
    "л": ["о", "ш", "д", "б"], "д": ["л", "щ", "ж", "ю"], "ж": ["д", "з", "э"],
    "я": ["ф", "ы", "ч"], "ч": ["я", "ы", "с"], "с": ["ч", "в", "м"], "м": ["с", "а", "и"],
    "и": ["м", "п", "т"], "т": ["и", "р", "ь"], "ь": ["т", "о", "б"], "б": ["ь", "л", "ю"],
    "ю": ["б", "д"]
}

class Humanizer:
    def __init__(self, typo_rate=0.10, fix_rate=0.20, max_len=160):
        self.typo_rate = typo_rate
        self.fix_rate = fix_rate
        self.max_len = max_len

    def apply_style(self, text, mood="neutral", trust=50, intimacy=0):
        if not text:
            return ""
        res = text.strip()
        if not (res.startswith("http://") or res.startswith("https://")):
            res = res.lower()
        if res.endswith("."):
            res = res[:-1].strip()
        if intimacy > 60 and random.random() < 0.2:
            res += " :)"
        elif mood == "playful" and random.random() < 0.15:
            res += ")"
        elif mood == "sad" and random.random() < 0.2:
            res = res.replace("!", "")
        return res

    def introduce_typo(self, text):
        if not text or len(text) < 4:
            return text, None
        chars = list(text)
        idx = random.randint(0, len(chars) - 1)
        c = chars[idx].lower()
        if c in KEYBOARD_RU and KEYBOARD_RU[c]:
            chars[idx] = random.choice(KEYBOARD_RU[c])
            typo_text = "".join(chars)
            correction = None
            if random.random() < self.fix_rate:
                correction = f"ой, {text}" if len(text) < 20 else f"{c}*"
            return typo_text, correction
        return text, None

    def split_message(self, text):
        if not text:
            return []
        if len(text) <= self.max_len:
            return [(text, 0)]
        sentences = re.split(r"(?<=[.!?,\n])\s+", text)
        chunks = []
        cur = ""
        for s in sentences:
            if not s:
                continue
            if len(cur) + len(s) + 1 <= self.max_len:
                cur = f"{cur} {s}".strip() if cur else s
            else:
                if cur:
                    chunks.append(cur)
                if len(s) > self.max_len:
                    words = s.split()
                    sub_cur = ""
                    for w in words:
                        if len(sub_cur) + len(w) + 1 <= self.max_len:
                            sub_cur = f"{sub_cur} {w}".strip() if sub_cur else w
                        else:
                            if sub_cur:
                                chunks.append(sub_cur)
                            sub_cur = w
                    if sub_cur:
                        cur = sub_cur
                    else:
                        cur = ""
                else:
                    cur = s
        if cur:
            chunks.append(cur)
        result = []
        for i, ch in enumerate(chunks):
            delay = 0 if i == 0 else random.randint(1000, 3000)
            result.append((ch, delay))
        return result

    def humanize_pipeline(self, raw_text, mood="neutral", trust=50, intimacy=0):
        if not raw_text:
            return []
        styled = self.apply_style(raw_text, mood, trust, intimacy)
        chunks = self.split_message(styled)
        final_parts = []
        for text, delay in chunks:
            if random.random() < self.typo_rate:
                typo_str, fix_str = self.introduce_typo(text)
                final_parts.append((typo_str, delay))
                if fix_str:
                    fix_delay = random.randint(1200, 2500)
                    final_parts.append((fix_str, fix_delay))
            else:
                final_parts.append((text, delay))
        return final_parts

    def calc_typing_time(self, text):
        if not text:
            return 500
        length = len(text)
        ms = length * random.randint(25, 45)
        return min(max(ms, 600), 4000)
