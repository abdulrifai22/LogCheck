"""AI Insight memakai Claude API.

Hanya ringkasan hasil cek (temuan + statistik) yang dikirim, bukan seluruh file.
Pengecekan aturan tetap dilakukan oleh program (deterministik); AI hanya merangkum
dan memberi saran.
"""
from __future__ import annotations

import json

import anthropic

from . import config

MODEL = "claude-opus-5-5"

SYSTEM = """Kamu adalah asisten QAQC geologi untuk logging & sampling core drilling nikel laterit (Weda Bay Nickel).
Kamu menerima hasil pengecekan otomatis terhadap SOP WBN-GEO-SOP-013 (Logging & Sampling) dan SOP End of Hole & Quality Check.

Aturan penting dari SOP dan konvensi lapangan:
- GC: 1 core 1 m = 1 sampel, half core; RDP: facies >=25 cm dipisah menjadi sampel sendiri.
- Blank 1 per 50 sampel (GC & RDP); duplicate 1 per 30 sampel hanya untuk GC; 1 DPO ±100 sampel => min 2 blank, 3 duplicate.
- Duplicate harus identik dengan induknya kecuali Sample ID.
- Rock% boleh kosong untuk LIM/FSAP tanpa minor batuan; serpentinization rate hanya untuk FSAP, RSAP, BRK.
- Recovery <90% wajib recovery test; toleransi 50% hanya bila silica boxwork, silika >30% atau cavity.
- EOH ideal 5–8 m ke dalam bedrock (non-ultramafik 3–5 m).

Tulis dalam Bahasa Indonesia yang ringkas dan praktis untuk geologist lapangan.
Jangan mengarang data yang tidak ada di input. Bila sesuatu perlu dicek langsung di core box atau form kertas, katakan itu.
Format jawaban (markdown sederhana):
**Ringkasan** – 2–3 kalimat.
**Prioritas perbaikan** – daftar bernomor, paling penting dulu, sebut Sample ID / interval.
**Pola yang terlihat** – 1–3 poin (mis. kesalahan berulang, zona bermasalah).
**Perlu cek manual** – poin yang tidak bisa dipastikan dari data."""


class AIError(Exception):
    pass


def _client() -> anthropic.Anthropic:
    key = config.load().get("api_key") or None
    try:
        return anthropic.Anthropic(api_key=key) if key else anthropic.Anthropic()
    except Exception as e:
        raise AIError("API key Claude belum diatur. Buka menu Pengaturan untuk memasukkan API key.") from e


def _compact(dpo: dict, hole: str | None) -> dict:
    holes = [h for h in dpo["holes"] if hole is None or h["hole"] == hole]
    out = {
        "dpo": dpo.get("dpo_id"), "project": dpo.get("project"), "qaqc": dpo.get("qaqc"),
        "dpo_findings": dpo.get("findings", []) if hole is None else [],
        "holes": [],
    }
    for h in holes:
        prof = []
        for s in h.get("samples", []):
            if s.get("kind") == "regular":
                prof.append(f"{s['from']}-{s['to']} {s['major']}{('/' + s['minor']) if s['minor'] else ''} rec{s['rec']} WD{s['wd_major']}"
                            f"{(' ' + s['serp']) if s['serp'] else ''} {'/'.join(s['minerals'])}")
        out["holes"].append({
            "hole": h["hole"], "header": h.get("header"), "stats": h.get("stats"),
            "findings": [{k: f[k] for k in ("severity", "code", "message", "sample_id", "sop")} for f in h["findings"]][:150],
            "profile": prof if hole else prof[:0],
        })
    return out


def insight(dpo: dict, hole: str | None = None, question: str | None = None) -> str:
    data = json.dumps(_compact(dpo, hole), ensure_ascii=False, default=str)
    if question:
        task = f"Pertanyaan user: {question}\nJawab berdasarkan data berikut (tidak perlu memakai format laporan bila tidak cocok)."
    elif hole:
        task = f"Buat AI insight untuk hole {hole}."
    else:
        task = "Buat AI insight untuk seluruh DPO ini."
    client = _client()
    try:
        resp = client.beta.messages.create(
            model=MODEL,
            max_tokens=16000,
            system=SYSTEM,
            output_config={"effort": "medium"},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            messages=[{"role": "user", "content": f"{task}\n\n<hasil_cek>\n{data}\n</hasil_cek>"}],
        )
    except anthropic.AuthenticationError as e:
        raise AIError("API key Claude tidak valid. Periksa di menu Pengaturan.") from e
    except anthropic.RateLimitError as e:
        raise AIError("Batas pemakaian Claude API tercapai, coba lagi sebentar.") from e
    except anthropic.APIStatusError as e:
        raise AIError(f"Claude API error {e.status_code}: {e.message}") from e
    except anthropic.APIConnectionError as e:
        raise AIError("Tidak bisa terhubung ke Claude API. Periksa koneksi internet.") from e
    except TypeError as e:  # tidak ada kredensial sama sekali
        raise AIError("API key Claude belum diatur. Buka menu Pengaturan untuk memasukkan API key.") from e
    if resp.stop_reason == "refusal":
        raise AIError("Permintaan ditolak oleh Claude. Coba ubah pertanyaan.")
    text = "".join(b.text for b in resp.content if b.type == "text").strip()
    if not text:
        raise AIError("Claude tidak mengembalikan jawaban.")
    return text
