import random
import re
from utils import clamp_int, now_ts

KEYBOARD_RU = {
    "а": ["в", "с", "ф", "ы", "щ", "з", "х", "ъ", "э", "е", "ё", "т", "ь", "ю", "я"],
    "б": ["в", "г", "ю", "я", "й", "ы"],
    "в": ["а", "б", "г", "ы", "ь"],
    "г": ["д", "в", "б"],
    "д": ["е", "в", "г"],
    "е": ["ё", "ж", "ю", "я", "и", "л"],
    "ж": ["ш", "з", "х", "э"],
    "з": ["х", "ш", "ж"],
    "и": ["ш", "й", "к", "л", "м", "н", "п", "р", "с", "т", "у", "ф", "х", "ц", "ч", "ш", "щ", "ъ", "ы", "ь", "э", "ю", "я", "а", "б", "в", "г", "д", "е", "ё", "ж", "з", "и"],
    "й": ["у", "к", "н", "м", "б", "в", "г", "д", "е", "ё", "ж", "з", "и", "й", "к", "л", "м", "н", "о", "п", "р", "с", "т", "у", "ф", "х", "ц", "ч", "ш", "щ", "ъ", "ы", "ь", "э", "ю", "я"],
    "к": ["л", "й", "м", "н", "о", "п", "р", "с", "т", "у", "ф", "х", "ц", "ч", "ш", "щ", "ъ", "ы", "ь", "э", "ю", "я", "а", "б", "в", "г", "д", "е", "ё", "ж", "з", "и", "к"],
    "л": ["м", "к", "о", "п", "р", "с", "т", "у", "ф", "х", "ц", "ч", "ш", "щ", "ъ", "ы", "ь", "э", "ю", "я", "а", "б", "в", "г", "д", "е", "ё", "ж", "з", "и", "й", "к", "л"],
    "м": ["н", "л", "п", "р", "с", "т", "у", "ф", "х", "ц", "ч", "ш", "щ", "ъ", "ы", "ь", "э", "ю", "я", "а", "б", "в", "г", "д", "е", "ё", "ж", "з", "и", "й", "к", "л", "м"],
    "н": ["о", "м", "п", "р", "с", "т", "у", "ф", "х", "ц", "ч", "ш", "щ", "ъ", "ы", "ь", "э", "ю", "я", "а", "б", "в", "г", "д", "е", "ё", "ж", "з", "и", "й", "к", "л", "м", "н"],
    "о": ["п", "н", "р", "с", "т", "у", "ф", "х", "ц", "ч", "ш", "щ", "ъ", "ы", "ь", "э", "ю", "я", "а", "б", "в", "г", "д", "е", "ё", "ж", "з", "и", "й", "к", "л", "м", "н", "о"],
    "п": ["р", "о", "с", "т", "у", "ф", "х", "ц", "ч", "ш", "щ", "ъ", "ы", "ь", "э", "ю", "я", "а", "б", "в", "г", "д", "е", "ё", "ж", "з", "и", "й", "к", "л", "м", "н", "о", "п"],
    "р": ["с", "п", "т", "у", "ф", "х", "ц", "ч", "ш", "щ", "ъ", "ы", "ь", "э", "ю", "я", "а", "б", "в", "г", "д", "е", "ё", "ж", "з", "и", "й", "к", "л", "м", "н", "о", "п", "р"],
    "с": ["т", "р", "у", "ф", "х", "ц", "ч", "ш", "щ", "ъ", "ы", "ь", "э", "ю", "я", "а", "б", "в", "г", "д", "е", "ё", "ж", "з", "и", "й", "к", "л", "м", "н", "о", "п", "р", "с"],
    "т": ["у", "с", "ф", "х", "ц", "ч", "ш", "щ", "ъ", "ы", "ь", "э", "ю", "я", "а", "б", "в", "г", "д", "е", "ё", "ж", "з", "и", "й", "к", "л", "м", "н", "о", "п", "р", "с", "т"],
    "у": ["ф", "т", "х", "ц", "ч", "ш", "щ", "ъ", "ы", "ь", "э", "ю", "я", "а", "б", "в", "г", "д", "е", "ё", "ж", "з", "и", "й", "к", "л", "м", "н", "о", "п", "р", "с", "т", "у"],
    "ф": ["ы", "у", "х", "ц", "ч", "ш", "щ", "ъ", "ы", "ь", "э", "ю", "я", "а", "б", "в", "г", "д", "е", "ё", "ж", "з", "и", "й", "к", "л", "м", "н", "о", "п", "р", "с", "т", "у", "ф"],
    "х": ["ъ", "ф", "ц", "ч", "ш", "щ", "ъ", "ы", "ь", "э", "ю", "я", "а", "б", "в", "г", "д", "е", "ё", "ж", "з", "и", "й", "к", "л", "м", "н", "о", "п", "р", "с", "т", "у", "ф", "х"],
    "ц": ["ч", "х", "ш", "щ", "ъ", "ы", "ь", "э", "ю", "я", "а", "б", "в", "г", "д", "е", "ё", "ж", "з", "и", "й", "к", "л", "м", "н", "о", "п", "р", "с", "т", "у", "ф", "х", "ц"],
    "ч": ["ш", "ц", "щ", "ъ", "ы", "ь", "э", "ю", "я", "а", "б", "в", "г", "д", "е", "ё", "ж", "з", "и", "й", "к", "л", "м", "n", "о", "п", "р", "с", "т", "у", "ф", "х", "ц", "ч"],
    "ш": ["щ", "ч", "ъ", "ы", "ь", "э", "ю", "я", "а", "б", "в", "г", "д", "е", "ё", "ж", "з", "и", "й", "к", "л", "м", "н", "о", "п", "р", "с", "т", "у", "ф", "х", "ц", "ч", "ш"],
    "щ": ["з", "ш", "ъ", "ы", "ь", "э", "ю", "я", "а", "б", "в", "г", "д", "е", "ё", "ж", "з", "и", "й", "к", "л", "м", "н", "о", "п", "р", "с", "т", "у", "ф", "х", "ц", "ч", "ш", "щ"],
    "ъ": ["ы", "щ", "ь", "э", "ю", "я", "а", "б", "в", "г", "д", "е", "ё", "ж", "з", "и", "й", "к", "л", "м", "н", "о", "п", "р", "с", "т", "у", "ф", "х", "ц", "ч", "ш", "щ", "ъ"],
    "ы": ["ь", "ъ", "э", "ю", "я", "а", "б", "в", "г", "д", "е", "ё", "ж", "з", "и", "й", "к", "л", "м", "н", "о", "п", "р", "с", "т", "у", "ф", "х", "ц", "ч", "ш", "щ", "ъ", "ы"],
    "ь": ["э", "ы", "ю", "я", "а", "б", "в", "г", "д", "е", "ё", "ж", "з", "и", "й", "к", "л", "м", "н", "о", "п", "р", "с", "т", "у", "ф", "х", "ц", "ч", "ш", "щ", "ъ", "ы", "ь"],
    "э": ["ю", "ь", "я", "а", "б", "в", "г", "д", "е", "ё", "ж", "з", "и", "й", "к", "л", "м", "н", "о", "п", "р", "с", "т", "у", "ф", "х", "ц", "ч", "ш", "щ", "ъ", "ы", "ь", "э"],
    "ю": ["я", "э", "а", "б", "в", "г", "д", "е", "ё", "ж", "з", "и", "й", "к", "л", "м", "н", "о", "п", "р", "с", "т", "у", "ф", "х", "ц", "ч", "ш", "щ", "ъ", "ы", "ь", "э", "ю"],
    "я": ["а", "ю", "б", "в", "г", "д", "е", "ё", "ж", "з", "и", "й", "к", "л", "м", "н", "о", "п", "р", "с", "т", "у", "ф", "х", "ц", "ч", "ш", "щ", "ъ", "ы", "ь", "э", "ю", "я"],
}

NEAR_KEYS = {
    "а": "ф", "о": "щ", "е": "т", "и": "ш", "н": "т", "т": "и", "с": "ы", "р": "к", "к": "е",
    "в": "а", "г": "с", "д": "з", "з": "х", "х": "ъ", "л": "д", "м": "ь", "б": "и", "ю": ".",
    "п": "з", "ь": ".", "ы": "ь", "у": "в", "ч": "й", "й": "у", "э": "ы", "я": "ч", "щ": "о",
    "ц": "у", "ш": "щ", "ъ": "ы", "ё": "т",
}

VOWEL_SWAP = {"а": "о", "о": "а", "е": "и", "и": "е", "у": "ю", "э": "е"}

PROFANITY = ["бля", "ну и", "блин", "чёрт", "блинский", "пиздец", "хрень", "ерунда", "бздёж", "хуйня", "да ебать", "нахуй", "похуй", "офигеть"]
SOFT_PROFANITY = ["блин", "чушь", "ерунда", "бздёж", "чёрт", "ну ты даёшь"]

FILLERS = ["ну", "а", "ага", "эм", "короче", "типа", "блин", "о", "эх", "хм", "да ладно", "чё", "ну чо"]
SMILEYS = ["=)", ":)", ")", "xD", "хех", "хах", "ахах", "ех", "ну ок)"]

LAUGHS = ["ахах", "хах", "хех", "эх", "ха", "хз", "кек", "ах"]
DOUBT = ["не знаю", "хз", "без понятия", "не ведаю", "а и хз"]

MOOD_TIPS = {
    "happy": {"shorten": 1.05, "typo_mul": 1.15, "laugh": 0.25, "split_boost": 1.2},
    "bored": {"shorten": 0.8, "typo_mul": 1.3, "laugh": 0.05, "split_boost": 0.7},
    "annoyed": {"shorten": 0.7, "typo_mul": 1.2, "laugh": 0.02, "split_boost": 0.6},
    "sad": {"shorten": 0.75, "typo_mul": 1.0, "laugh": 0.0, "split_boost": 0.6},
    "playful": {"shorten": 1.1, "typo_mul": 1.4, "laugh": 0.4, "split_boost": 1.4},
    "tired": {"shorten": 0.6, "typo_mul": 1.5, "laugh": 0.03, "split_boost": 0.5},
    "angry": {"shorten": 0.65, "typo_mul": 1.1, "laugh": 0.0, "split_boost": 0.8},
    "neutral": {"shorten": 1.0, "typo_mul": 1.0, "laugh": 0.1, "split_boost": 1.0},
}


class Humanizer:
    def __init__(self, config_path=None, settings=None):
        self.settings = settings or {}
        self.config_path = config_path
        self.typo_rate = 0.14
        self.fix_rate = 0.25
        self.max_chars = self.settings.get("limits", {}).get("max_chars_per_msg", 160)
        self.profanity_budget = 2
        self.profanity_window = 80
        self._recent = []

    def reload(self, settings=None):
        if settings:
            self.settings = settings
            self.max_chars = settings.get("limits", {}).get("max_chars_per_msg", 160)

    def _tip(self, mood):
        return MOOD_TIPS.get(mood, MOOD_TIPS["neutral"])

    def _remember(self, text):
        self._recent.append(text)
        if len(self._recent) > self.profanity_window:
            self._recent = self._recent[-self.profanity_window:]

    def profanity_used_recent(self):
        low = " ".join(self._recent).lower()
        return sum(1 for word in PROFANITY if word in low)

    def allow_profanity(self, mood="neutral"):
        used = self.profanity_used_recent()
        if used >= self.profanity_budget:
            return False
        hot = mood in ("angry", "annoyed", "playful")
        return random.random() < (0.35 if hot else 0.08)

    def soften(self, text):
        out = text.strip()
        out = re.sub(r"[.!]{2,}$", "", out)
        out = out.rstrip(".。")
        if not out:
            return out
        out = out[0].lower() + out[1:] if out[0].isupper() and not re.match(r"^[A-ZА-Я]{2,}", out[:3]) else out
        out = re.sub(r"\s+", " ", out)
        out = out[0].lower() + out[1:]
        return out

    def truncate(self, text, mood="neutral"):
        limit = int(self.max_chars * self._tip(mood)["shorten"])
        limit = clamp_int(limit, 40, self.max_chars)
        if len(text) <= limit:
            return text
        cut = text[:limit]
        tail = text[limit:]
        m = re.search(r"[,.]", tail[:25])
        if m:
            cut = text[:limit + m.start()]
        sp = cut.rfind(" ")
        if sp > limit * 0.5:
            cut = cut[:sp]
        cut = cut.rstrip(" ,;:-")
        return cut

    def split_message(self, text):
        if not text:
            return []
        parts = re.split(r"\n+", text)
        out = []
        buf = ""
        for para in parts:
            para = para.strip()
            if not para:
                if buf:
                    out.append(buf)
                    buf = ""
                continue
            sentences = [s for s in re.split(r"(?<=[!?.])\s+", para) if s]
            for s in sentences:
                if len(buf) + len(s) + 1 <= self.max_chars:
                    buf = (buf + " " + s).strip()
                else:
                    if buf:
                        out.append(buf)
                    while len(s) > self.max_chars:
                        idx = s.rfind(" ", 0, self.max_chars)
                        idx = idx if idx > self.max_chars // 2 else self.max_chars
                        out.append(s[:idx].strip())
                        s = s[idx:].strip()
                    buf = s
        if buf:
            out.append(buf)
        return out

    def introduce_typo(self, text):
        if not text or len(text) < 5:
            return text
        words = list(re.finditer(r"[а-яёa-z]{4,}", text.lower()))
        if not words:
            return text
        pick = random.choice(words)
        idx, word = pick.start(), pick.group()
        mode = random.choice(["adjacent", "swap", "skip", "double"])
        new_word = word
        if mode == "adjacent":
            pos = random.randrange(len(word))
            ch = word[pos]
            near = NEAR_KEYS.get(ch)
            if near:
                new_word = word[:pos] + near + word[pos + 1:]
        elif mode == "swap" and len(word) > 2:
            pos = random.randrange(len(word) - 1)
            lst = list(word)
            lst[pos], lst[pos + 1] = lst[pos + 1], lst[pos]
            new_word = "".join(lst)
        elif mode == "skip":
            pos = random.randrange(len(word))
            new_word = word[:pos] + word[pos + 1:]
        elif mode == "double":
            pos = random.randrange(len(word))
            new_word = word[:pos] + word[pos] + word[pos:]
        if new_word == word or len(new_word) < 2:
            return text
        return text[:idx] + new_word + text[idx + len(word):]

    def fix_typo(self, typo_text, original):
        return random.choice([
            f"*{original}",
            f"тьфу, {original}",
            f"а, {original}",
            f"* {original}",
        ])

    def maybe_split(self, text, mood="neutral"):
        chunks = self.split_message(text)
        if len(chunks) <= 1:
            return [(text, 0)]
        tip = self._tip(mood)["split_boost"]
        parts = chunks[:3]
        result = []
        for i, chunk in enumerate(parts):
            chunk = self.truncate(chunk, mood)
            delay = 0 if i == 0 else round(random.uniform(1.0, 4.0) / max(0.4, tip), 1)
            result.append((chunk, delay))
        return result

    def calc_typing_time(self, text):
        base = 320 + len(text or "") * random.uniform(45, 95)
        return clamp_int(base, 400, 6500)

    def calc_reply_delay(self, mood="neutral", is_owner=False, energy=80, sleeping=False):
        if sleeping:
            if random.random() < 0.5:
                return None
            return random.uniform(1200, 3600)
        base = random.uniform(1.5, 9.0)
        if is_owner:
            base *= 0.7
        if energy < 40:
            base *= 1.6
        mood_mul = {"tired": 1.8, "bored": 1.4, "sad": 1.5, "angry": 1.1, "playful": 0.7, "happy": 0.8}
        base *= mood_mul.get(mood, 1.0)
        return clamp_int(base, 1, 45) * 1.0

    def should_answer(self, mood="neutral", trust=50, intimacy=0, is_owner=False, is_group=False, energy=80):
        if is_owner and not is_group:
            p = 0.92
        elif is_group:
            p = 0.25 + min(trust, 80) / 320
        else:
            p = 0.45 + min(trust, 90) / 200 + min(intimacy, 60) / 300
        p -= max(0, (35 - energy)) / 100
        p += {"playful": 0.1, "happy": 0.08, "bored": -0.08, "annoyed": -0.12, "sad": -0.15, "tired": -0.2, "angry": -0.2}.get(mood, 0)
        return random.random() < clamp_float(p, 0.05, 0.97)

    def humanize_pipeline(self, text, mood="neutral", trust=50, intimacy=0, is_owner=False):
        if not text:
            return []
        cleaned = self.soften(text)
        cleaned = self.truncate(cleaned, mood)

        tip = self._tip(mood)
        if random.random() < tip["laugh"]:
            laugh = random.choice(LAUGHS)
            if not cleaned.lower().startswith(laugh):
                cleaned = f"{laugh}, {cleaned}" if random.random() < 0.5 else f"{cleaned} {laugh}"
        if random.random() < 0.12 and intimacy > 55 and not is_owner:
            cleaned = f"{random.choice(FILLERS)}, {cleaned}"
        if self.allow_profanity(mood) and random.random() < 0.12 and intimacy > 45:
            cleaned = f"{cleaned} {random.choice(PROFANITY[:6])}" if len(cleaned) < self.max_chars - 12 else cleaned
        if mood in ("playful", "happy") and random.random() < 0.18:
            cleaned = f"{cleaned} {random.choice(['=)', ':)', ')', 'xD'])}"
        if mood in ("tired", "sad") and random.random() < 0.25:
            cleaned = cleaned.lower()

        parts = self.maybe_split(cleaned, mood)
        out = []
        for chunk, delay in parts:
            rate = self.typo_rate * tip["typo_mul"] * (1.3 if len(chunk) > 60 else 1.0)
            if random.random() < min(0.45, rate) and len(chunk) > 6:
                typo = self.introduce_typo(chunk)
                if typo != chunk:
                    out.append((typo, delay))
                    if random.random() < self.fix_rate:
                        out.append((self.fix_typo(typo, chunk), random.uniform(0.8, 2.2)))
                    self._remember(chunk)
                    continue
            out.append((chunk, delay))
            self._remember(chunk)
        return out

    def style_reaction(self, mood="neutral"):
        if mood in ("annoyed", "angry"):
            return random.choice(["🙄", "👎", None, "❗"])
        if mood in ("happy", "playful"):
            return random.choice(["🔥", "😼", "❤️", "😂", "✨"])
        if mood in ("sad", "tired"):
            return random.choice(["🥲", "🫠", None, "🌫"])
        return random.choice(["👍", "👀", None, None, "🙂"])


def clamp_float(v, lo, hi):
    return max(lo, min(hi, float(v)))
