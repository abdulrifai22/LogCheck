# LogCheck

Aplikasi desktop (Windows) untuk mendeteksi kesalahan input/penulisan logging & sampling core drilling
sesuai **WBN-GEO-SOP-013 Logging & Sampling Rev05** dan **SOP End of Hole & Quality Check**, untuk project **GC** dan **RDP**.

## Cara pakai

1. Download `LogCheck-vX.Y.Z.zip` dari halaman **Releases**, ekstrak ke folder sendiri (mis. `D:\Aplikasi\LogCheck`).
2. Jalankan `LogCheck.exe`.
3. Klik **Pilih Folder DPO…** → pilih folder DPO (berisi folder-folder Hole ID) atau satu folder Hole ID.
4. Lihat ringkasan QAQC DPO, status tiap hole, lalu klik hole untuk melihat baris yang salah.
5. **Export laporan Excel** untuk daftar temuan yang bisa dicentang saat perbaikan.

Type project dideteksi otomatis dari Hole ID: **3 huruf** di depan (mis. `KRG7913`) = GC, **2 huruf** = RDP.
Bisa diganti manual di pilihan *Type project*.

Sheet Excel dikenali dari **isinya**, bukan namanya: sheet yang punya tabel *From / To / Sample ID* dibaca sebagai
sample log (boleh lebih dari satu sheet), sheet yang punya tabel *Drill run / Core recovery* dibaca sebagai recovery log,
sheet lain diabaikan. Judul kolom juga boleh bervariasi (mis. `Depth From` / `From (m)`, `Sample ID` / `Sample No`,
`Remark` / `Keterangan`).

### Struktur folder yang dibaca

```
DPO/
  KRG7913/
    KRG7913.xlsx            ← sheet logging & recovery (nama bebas: LOGGING, Log, Log 2, Rec, …)
    KRG7913A/0-4.jpg …      ← foto core box, nama = from-to
    KRG7913B/0-4.jpg …
    KARUNG/…
    COORDINATE DOCUMENTATION/…
    BLANK OPEN.jpg, BLANK CLOSE.jpg, DUP 21-22.jpg
  KRG7914/ …
```

## Yang dicek

| Area | Contoh aturan |
|---|---|
| Header | EOH, tebal LIM, tebal SAP, Total Rec = hasil hitung; Number of samples cocok dengan Sample ID & jumlah baris; Hole ID folder = file = RECOVERY |
| Sample ID | HOLEID + 01, 02, … ; salah ketik, loncat, dobel, spasi, huruf O |
| Kedalaman | 0 → EOH bersambung, 0,25–1 m, GC 1 m = 1 sampel, Rec% = length/(To−From) |
| Kode | Major/Minor/Rock type/Mineral sesuai kamus; RZ hanya minor; WD 0–6; Serp L/M/H |
| Logika | Rock% wajib bila ada batuan (boleh kosong untuk LIM/FSAP tanpa minor batuan); serp rate hanya FSAP/RSAP/BRK |
| QAQC | Blank 1/50, Duplicate 1/30 (GC saja); duplicate FD harus identik dengan induk P kecuali Sample ID |
| Recovery | core/run, total rec, rumus pipa, <90% wajib recovery test, toleransi 50% silika/cavity |
| EOH | 5–8 m ke bedrock (non-ultramafik 3–5 m) |
| Folder | Excel, foto core box menutup 0→EOH ukuran 5–10 MB, foto blank/dup, karung, koordinat |

## AI Insight

Isi API key Claude di menu **Pengaturan** (dibuat di console.anthropic.com). Key disimpan hanya di
`%APPDATA%\LogCheck\config.json`. Yang dikirim ke Claude hanya ringkasan hasil cek, bukan file Excel/foto.

## Update otomatis

Saat dibuka, aplikasi memeriksa rilis terbaru di GitHub. Bila ada versi baru:
**Download update** → tunggu progress selesai → **Restart sekarang**. Pengaturan tidak hilang.

## Untuk developer: merilis versi baru

```bash
# 1. ubah kode, naikkan __version__ di logcheck/__init__.py (mis. 1.1.0)
python -m unittest discover -s tests
git commit -am "Tambah cek X"
git tag v1.1.0
git push origin main --tags     # GitHub Actions membangun .exe dan membuat Release
```

Menjalankan dari source: `pip install -r requirements.txt` lalu `python main.py`.
