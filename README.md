# Oracle A1 Auto Retry — Asentum validator (Aa)

Script ini merebut slot **VM.Standard.A1.Flex 2 OCPU / 8 GB** di
**Singapore (ap-singapore-1, AD-1)** begitu Oracle punya kapasitas kosong.
Jalan sendiri di GitHub Actions tiap 15 menit. Gratis, tanpa PC/HP menyala.

> **Aturan kunci:** private key API dan SSH **jangan pernah dikirim ke
> siapa pun, termasuk ke Neneng, dan jangan ditempel di chat.**
> Yang Aa isi sendiri cuma di GitHub Secrets (langkah 3 di bawah).

## 1. Manfaatnya

- **Menangkap jendela slot yang cuma terbuka sebentar.** Kapasitas gratis
  muncul acak saat ada yang menghapus instance / Oracle menambah host.
  Klik manual hampir selalu telat; script yang sedang polling saat itu
  yang dapat.
- **Tidak perlu begadang / klik berulang.** GitHub yang menjalankan,
  Aa tinggal menunggu kabar instance jadi + IP publik.
- **Aman dari dobel dan dari rate limit.** Sebelum mencoba, script cek
  dulu apakah instance bernama `asentum-validator-auto` sudah ada.
  Kalau kena 429, script menunggu 180 detik, bukan ngegas.
  Kalau error-nya soal konfigurasi/autentikasi (401/403/400), script
  **berhenti** supaya Aa bisa perbaiki, bukan mengulang kesalahan yang sama.
- **Tidak mengubah region/shape dan tidak upgrade ke PAYG.** Tetap
  Always Free: 2 OCPU / 8 GB, Ubuntu 22.04 Minimal aarch64,
  VCN/subnet lama, IP publik Yes.
- **Berhenti sendiri setelah berhasil.** Run berikutnya melihat instance
  sudah ada lalu keluar. Matikan juga workflow-nya manual setelah jadi.

## 2. Logika pemikiran di balik script

1. **Cek dulu, baru mencoba.** `list_instances` dengan nama
   `asentum-validator-auto`. Kalau sudah ada (PROVISIONING/RUNNING),
   keluar — mencegah dua instance dan dua tagihan/kuota.
2. **Jangan kunci fault domain.** Oracle sendiri menyarankan mencoba
   tanpa fault domain tertentu saat `Out of host capacity`, supaya
   Oracle bisa menaruh instance di fault domain mana pun yang masih
   punya slot di AD-1. Singapore cuma punya 1 availability domain,
   jadi pindah AD tidak mungkin — fault domain adalah satu-satunya
   ruang gerak di dalam AD-1.
3. **Bedakan 3 jenis gagal.**
   - `500 Out of host capacity` → tunggu 60 detik, coba lagi
     (maks 12x per run, lalu jadwal 15 menit berikutnya lanjut).
   - `429 Too Many Requests` → tunggu 180 detik (3x lipat).
   - Error lain (400/401/403) → **berhenti (exit 2)**. Ini soal
     konfigurasi/izin, bukan kapasitas; mengulang tidak membantu.
4. **Verifikasi sampai RUNNING.** Setelah `LaunchInstance` berhasil,
   script menunggu status RUNNING (maks ~10 menit), lalu membaca
   IP publik dari VNIC dan menampilkannya di log.
5. **Jadwal 15 menit, bukan tiap detik.** Cukup rapat untuk menangkap
   jendela slot, cukup sopan untuk tidak kena rate limit Oracle
   maupun batas GitHub Actions.

## 3. Cara buatnya (dari HP Aa)

### Langkah A — Buat repo di GitHub

1. Buka github.com (login sebagai **d71an**) → New repository.
2. Nama: `oracle-a1-retry`, Public, centang Add README — Create.
3. Upload 3 file ini ke repo itu (Add file → Upload files):
   - `oracle_sniper.py` (di root repo)
   - `.github/workflows/oracle-retry.yml`
   - `README.md` ini
4. Buka tab **Actions** repo itu → kalau diminta, klik
   **"I understand my workflows, go ahead and enable them"**.

### Langkah B — Buat OCI API key (di console Oracle, dari HP)

1. Console Oracle → ikon profil kanan atas → **My profile**.
2. Di bawah, **API Keys** → **Add API Key**.
3. Pilih **Generate API key pair** → **Download private key**
   (file `.pem`, simpan di HP — **jangan kirim ke siapa pun**)
   → **Add**.
4. Catat yang tampil di layar: **Fingerprint**, **User OCID**,
   **Tenancy OCID** (juga ada di My profile).
5. **Compartment OCID:** Identity → Compartments → `sxegass (root)`
   → salin OCID-nya.
6. **Subnet OCID:** Networking → Virtual cloud networks →
   `vcn-20261210-1127` → Subnets → `subnet-20261210-1127`
   → salin OCID-nya.
7. **SSH public key:** pakai public key yang sudah Aa buat untuk
   instance validator (yang tampil `ssh-rsa AAAA...` di halaman
   Review). Jangan pakai private key SSH di sini — yang dimasukkan
   ke secret adalah **public key**-nya saja.
   Kalau belum ada: di halaman Create instance → Add SSH keys →
   Generate a key pair → Download private key (simpan di HP),
   salin public key-nya.
8. **Image ID (opsional, boleh dikosongkan):** kalau dikosongkan,
   script otomatis mencari image Ubuntu 22.04 Minimal aarch64
   terbaru untuk shape A1.Flex.

> API key (langkah B.3) **beda** dengan SSH key (langkah B.7).
> Jangan tertukar, dan jangan pernah mengirim keduanya di chat.

### Langkah C — Isi GitHub Secrets (Aa sendiri, jangan via chat)

Repo → **Settings → Secrets and variables → Actions →
New repository secret**. Buat satu per satu:

| Secret | Isi |
|---|---|
| `OCI_TENANCY_OCID` | Tenancy OCID (B.4) |
| `OCI_USER_OCID` | User OCID (B.4) |
| `OCI_FINGERPRINT` | Fingerprint API key (B.4) |
| `OCI_PRIVATE_KEY` | **Seluruh isi** file `.pem` dari B.3, termasuk baris `-----BEGIN PRIVATE KEY-----` dan `-----END PRIVATE KEY-----` |
| `OCI_COMPARTMENT_OCID` | Compartment OCID (B.5) |
| `OCI_SUBNET_OCID` | Subnet OCID (B.6) |
| `OCI_SSH_PUBLIC_KEY` | Public key SSH (B.7) |
| `OCI_IMAGE_ID` | Opsional, kosongkan saja dulu |

### Langkah D — Jalankan sekali manual

Repo → **Actions → Oracle A1 Auto Retry → Run workflow →
Run workflow**. Lihat log run-nya:

- `Out of host capacity` berulang = normal, tunggu jadwal berikutnya.
- `DAPAT SLOT! ... IP PUBLIK: ...` = berhasil.
- `CONFIG SALAH` / `BERHENTI — bukan soal kapasitas` = perbaiki
  secret yang disebut di log, lalu Run workflow lagi.

Setelah instance RUNNING, **matikan workflow**: Actions →
Oracle A1 Auto Retry → titik tiga → **Disable workflow**.
Lalu lanjut ke langkah validator (buka TCP 9000, installer Asentum).

## 4. Yang tidak dilakukan script ini

- Tidak mengganti region, shape, atau VCN/subnet.
- Tidak upgrade ke Pay As You Go, tidak memakai kartu.
- Tidak menghapus stack lama (`asentum-validator` dan
  `Asentum-Validator-8gb` tetap jadi cadangan).
- Tidak menyimpan / mengirim private key ke mana pun — key hanya
  dibaca dari GitHub Secrets saat run berjalan.

## 5. Kalau bocor / mau berhenti

- API key bocor / tidak sengaja terkirim: segera hapus di
  Console → My profile → API Keys → Delete key itu, lalu buat
  yang baru dan ganti secret `OCI_PRIVATE_KEY` + `OCI_FINGERPRINT`.
- Berhenti total: Disable workflow di GitHub, lalu hapus repo
  `oracle-a1-retry` kalau sudah tidak dipakai.
