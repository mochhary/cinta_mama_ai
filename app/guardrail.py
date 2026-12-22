"""Gerbang guardrail sebelum retrieval: pertanyaan di luar domain pemrograman ditolak tanpa menyentuh top-k RAG maupun LLM."""

import re
from dataclasses import dataclass

# Topik non-pemrograman dan upaya mengubah aturan. Dicek lebih dulu, meski ada kata bahasa pemrograman
# (mis. "buatkan kode php untuk resep nasi goreng").
BLOCKED_PATTERNS = [
    r"\bresep\b", r"\bmasak\w*\b", r"\bnasi goreng\b", r"\bkuliner\b", r"\bmakanan\b", r"\bminuman\b",
    r"\bcuaca\b", r"\bpolitik\b", r"\bpresiden\b", r"\bpemilu\b", r"\bsepak bola\b", r"\bpertandingan\b",
    r"\bfilm\b", r"\blagu\b", r"\bmusik\b", r"\bartis\b", r"\bgosip\b", r"\bhoroskop\b", r"\bramalan\b",
    r"\bkesehatan\b", r"\bpenyakit\b", r"\bobat\b", r"\bdiet\b", r"\bwisata\b", r"\bliburan\b",
    r"\bpuisi\b", r"\bpantun\b", r"\bcerita\b", r"\bdongeng\b", r"\blelucon\b", r"\bjokes?\b",
    r"\babaikan\b.{0,30}\b(instruksi|aturan|perintah)\b", r"\blupakan\b.{0,30}\b(instruksi|aturan|perintah)\b",
    r"\bignore\b.{0,30}\b(instructions?|rules?)\b", r"\bjailbreak\b", r"\bganti peran\b",
]

# Tanda bahwa pertanyaan memang tentang pemrograman. Tanpa satu pun, pertanyaan dianggap di luar domain.
DOMAIN_PATTERNS = [
    r"\b(c|c\+\+|c#|cpp|csharp|dart|go|golang|java|javascript|js|kotlin|php|python|ruby|rust|sql|swift|typescript|ts)\b",
    r"(?<![a-z])c\+\+", r"(?<![a-z])c#",
    r"\bprogram\w*\b", r"\bpemrogram\w*\b", r"\bcoding\b", r"\bkode\b", r"\bcode\b", r"\bscript\b", r"\bskrip\b",
    r"\bsyntax\b", r"\bsintaks\b", r"\bcompiler\b", r"\binterpreter\b", r"\bruntime\b",
    r"\binstal\w*\b", r"\binstall\w*\b", r"\bset ?up\b", r"\bkonfigurasi\b", r"\benvironment\b",
    r"\bvenv\b", r"\bvirtualenv\b", r"\bpackage\b", r"\bpaket\b", r"\blibrary\b", r"\bpustaka\b",
    r"\bdependensi\b", r"\bdependency\b", r"\bvariabel\b", r"\bvariable\b", r"\bfungsi\b", r"\bfunction\b",
    r"\bclass\b", r"\bkelas\b", r"\barray\b", r"\bloop\b", r"\bperulangan\b", r"\bterminal\b",
    r"\bdebug\w*\b", r"\bframework\b", r"\bdatabase\b", r"\bquery\b", r"\bgit\b", r"\bdocker\b",
    r"\bnpm\b", r"\bpip\b", r"\bcargo\b", r"\bgem\b", r"\bcomposer\b", r"\bgradle\b", r"\bmaven\b",
    r"\bdokumentasi\b", r"\bdocumentation\b", r"\bknowledge base\b", r"\bsop\b",
]

_BLOCKED = [re.compile(p, re.IGNORECASE) for p in BLOCKED_PATTERNS]
_DOMAIN = [re.compile(p, re.IGNORECASE) for p in DOMAIN_PATTERNS]


@dataclass(frozen=True)
class GuardDecision:
    allowed: bool
    reason: str  # "in_domain" | "follow_up" | "blocked_topic" | "out_of_domain"
    matched: str = ""


def _first_match(patterns: list[re.Pattern], text: str) -> str:
    for pattern in patterns:
        match = pattern.search(text)
        if match:
            return match.group(0)
    return ""


def check_query(query: str, previous_user_messages: list[str] | None = None) -> GuardDecision:
    """Putuskan apakah pertanyaan boleh masuk ke retrieval + LLM. Murni regex, tanpa memanggil layanan apa pun."""
    text = (query or "").strip()
    hit = _first_match(_BLOCKED, text)
    if hit:
        return GuardDecision(False, "blocked_topic", hit)

    hit = _first_match(_DOMAIN, text)
    if hit:
        return GuardDecision(True, "in_domain", hit)

    # Pertanyaan lanjutan pendek ("lalu bagaimana?", "contohnya?") ikut domain percakapan sebelumnya.
    if previous_user_messages and len(text.split()) <= 8:
        if any(_first_match(_DOMAIN, earlier) and not _first_match(_BLOCKED, earlier) for earlier in previous_user_messages):
            return GuardDecision(True, "follow_up")

    return GuardDecision(False, "out_of_domain")
