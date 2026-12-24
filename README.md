<p align="center"><img src="static/logo_wordmark.png" alt="Sovereign Studio" width="620"></p>

# Sovereign Studio — AI Video & Gambar Generator (v3.0)

## Produksi sinematik 1080p

Versi gratis memakai Ollama lokal untuk ide dan naskah, Edge TTS untuk 20 voice-over,
Pillow/Blender untuk visual, serta FFmpeg untuk encoding. Tidak ada kewajiban API berbayar
untuk membuat konten dasar. Gemini tetap tersedia sebagai opsi opsional.

## Versi mobile dan akses LAN

Interface otomatis menyesuaikan layar tablet dan smartphone. Untuk membuka aplikasi di
browser ponsel pada Wi-Fi privat yang sama, pastikan server desktop berhenti lalu klik dua
kali `run-lan.bat`. Mode ini memakai port 8770, membuka server di jaringan lokal, dan
mewajibkan akun dengan kata sandi minimal 12 karakter. Data akun disimpan di
`data/lan-auth.sqlite`; proyek, pengaturan, dan hasil render tiap akun dipisahkan. Jika
port sedang terpakai, jalankan `stop.bat`, lalu coba `run-lan.bat` lagi.

Cari alamat IPv4 PC dengan menjalankan `ipconfig`, lalu buka `http://IP-PC:8770/` di browser
ponsel dan buat akun. Biarkan jendela terminal `run-lan.bat` tetap terbuka saat digunakan.
Jika Windows Firewall bertanya, izinkan Python hanya pada jaringan **Private**.
`stop.bat` menghentikan server lokal maupun LAN.

**Peringatan:** mode LAN memakai HTTP tanpa enkripsi. Gunakan hanya di Wi-Fi rumah/pribadi
yang Anda percaya; jangan gunakan Wi-Fi publik, jangan aktifkan port forwarding router,
dan jangan bagikan alamat server ke jaringan yang tidak dipercaya. Server dan render tetap
berjalan di PC pengguna. Jalankan `run.bat` untuk mode desktop biasa yang hanya dapat
diakses dari PC itu sendiri.

APK Android juga dapat disambungkan ke server lokal: masukkan `http://IP-PC:8770` di layar
hubungkan server, dengan ponsel dan PC pada Wi-Fi privat yang sama. APK membatasi HTTP ke
alamat IPv4 privat pada port 8770; HTTPS tetap tersedia untuk backend publik. Koneksi HTTP
tidak terenkripsi, jadi jangan gunakan pada Wi-Fi publik. Jika server berjalan di PC Anda,
server berhenti saat PC dimatikan atau kehilangan internet. Agar APK tetap online saat PC
mati, backend harus dipindahkan ke mesin lain yang selalu hidup (misalnya layanan cloud
berbayar); tunnel saja tidak membuat PC yang mati tetap menjalankan server.

Versi proyek ini mendukung pratinjau dan render 1920×1080, 24 FPS, durasi 1–30 menit,
serta batas export 300 MB. Kalkulasi bitrate otomatis memakai ruang untuk audio AAC
dan overhead MP4. Jika encoder HEVC/H.265 tersedia, export menggunakan HEVC; jika tidak,
pipeline melaporkan dependency yang hilang dan tidak boleh mengklaim bahwa hasilnya sudah
HEVC. Semua 26 gaya visual memiliki aset gambar pratinjau 1080p dan mesin animasi yang
durasi klipnya mengikuti pilihan durasi pengguna.

Aplikasi lokal (Windows + Python) untuk membuat konten secara otomatis dalam **2 mode**:

1. **Konten Video** → naskah AI + narasi suara + **video MP4 (H.264 + AAC) ala YouTube** lengkap dengan subtitle `.srt`, thumbnail, dan naskah `.txt`. **Semua 26 gaya visual beranimasi penuh** — bukan slide teks statis: latar bergerak, elemen hidup sesuai tema (hujan, bintang, roda gigi berputar, lampu kilat, bus berjalan, dsb.), teks kinetik kata-per-kata, pil nama pembicara, bar progres, dan ticker berita. Gaya **Kartun Cerita** & **Kartun Anak** memakai mesin kartun beranimasi; 24 gaya lain memakai mesin **motion graphics**.
2. **Konten Gambar** → naskah AI + narasi suara + **paket slide gambar HD** (tanpa video), berisi `cover.jpg`, `slides/slide_001.jpg …`, `narration.mp3`, `subtitle.srt`, `script.txt` — semuanya dikemas dalam satu **`bundle.zip`** siap diunggah sebagai konten carousel / slide show. Gaya Kartun Cerita / Kartun Anak memakai **adegan kartun + subtitle**; gaya lain memakai kartu gambar bergaya (tetap statis, tanpa animasi).

Keduanya memakai pengaturan yang sama: **ide & naskah** disusun oleh **Google Gemini** (gratis dengan API key dari Google AI Studio), **narasi suara** dibuat otomatis lewat Microsoft Edge TTS (gratis, tanpa API key) dengan **20 karakter suara** (10 Pria + 10 Wanita, genre berbeda), dan gambar digambar lokal dengan Pillow memakai salah satu dari **26 gaya visual** (setiap gaya menampilkan gambar pratinjau di panel pilihan). Untuk cerita berkarakter, **suara narator + suara tiap tokoh dicampur otomatis** — satu tokoh mendapat satu suara berbeda (lihat [Gaya visual beranimasi & suara karakter](#gaya-visual-beranimasi--suara-karakter-ala-youtube)).

Durasi bisa dipilih bebas mulai **1 menit sampai 30 menit**, dengan pilihan bahasa Indonesia / English, suara narator, kecepatan narasi, gaya konten, rasio 16:9 / 9:16 / 1:1, **jeda antar adegan / perpindahan slide (detik)**, dan **kepadatan teks adegan / slide**.

---

## Cara menjalankan

1. Pastikan Python 3.10+ terpasang. Jika paket belum ada, jalankan sekali di folder ini:
   ```
   pip install -r requirements.txt
   ```
2. Klik dua kali **`run.bat`**, atau dari terminal folder ini:
   ```
   python app.py
   ```
3. Aplikasi terbuka dalam **jendela aplikasi khusus** (Chrome/Edge mode `--app`, tanpa tab & kolom alamat) ke **http://127.0.0.1:8770/** — hanya bisa diakses dari komputer ini. Jendela aplikasi dipakai agar suara narasi & musik pembuka boleh berbunyi otomatis tanpa klik. Jika Chrome/Edge tidak ditemukan, aplikasi membuka browser biasa sebagai cadangan.
   - Jika aplikasi sudah berjalan, `run.bat` hanya membuka jendela aplikasi baru ke server yang sama (tidak membuat server ganda).
   - Untuk mematikan aplikasi: klik dua kali **`stop.bat`** (atau tutup proses `pythonw.exe` di Task Manager).

Launcher desktop selalu membuka server lokal pada `127.0.0.1` dan menyimpan proyek di
penyimpanan lokal laptop. Untuk render 30 menit, biarkan laptop tersambung ke daya, pastikan
ruang disk cukup, dan hindari menjalankan pekerjaan berat lain. Durasi maksimum tersedia,
tetapi waktu proses bergantung pada CPU, RAM, disk, dan opsi render; tidak ada jaminan semua
laptop menyelesaikannya dalam waktu yang sama.

### Persiapan deployment cloud

Deployment publik untuk APK/browser tetap mengharuskan `SOVEREIGN_STUDIO_AUTH_REQUIRED=1`
dan `DATABASE_URL` ke database yang tersedia. Database menyimpan akun, sesi, dan status job;
file hasil render membutuhkan disk persisten atau object storage yang dikonfigurasi. File
`render.yaml` tidak menyediakan database atau disk persisten dengan sendirinya. Jalur ini
terpisah dari launcher PC yang tetap merender secara lokal.

> Tanpa API key, aplikasi tetap jalan dalam **MODE DEMO** memakai ide & naskah contoh bawaan (berguna untuk uji coba, tanpa memakai token). Untuk ide & naskah AI asli, isi API key Gemini.

### Mengisi API key Gemini (gratis)

1. Buka https://aistudio.google.com/apikey (login akun Google).
2. Klik **Create API key** lalu salin key-nya.
3. Di aplikasi, klik **⚙ PENGATURAN**, tempel key, pilih model (default `gemini-3.8-flash`), lalu **SIMPAN**.
4. Status di kanan atas berubah menjadi **[ GEMINI READY ]**.

Key disimpan hanya di `config.json` pada folder aplikasi dan tidak pernah ditampilkan penuh di layar.

---

## Tampilan pembuka & Main Menu

### Animasi pembuka
- Layar boot sinematik **"Welcome To Sovereign Studio"** dengan narasi pria berat (Inggris) dan **musik pembuka** orkestral-synth 8 detik (`static/intro_music.mp3`) plus bar equalizer yang bergerak.
- Suara & musik berjalan otomatis di jendela aplikasi (launcher memakai mode `--app` dengan izin autoplay). Jika jendela aplikasi tidak bisa dipakai dan terbuka di browser biasa, klik/tekan tombol apa saja untuk menyalakan suara. Bisa dilewati lewat tombol **LEWATI**, klik, Esc, atau Enter/Space.
- Setelah musik selesai, layar pembuka menutup sendiri dan masuk ke **Main Menu**.

### Main Menu
- **Dua pilihan mode:**
  1. **Konten Video** — naskah AI → narasi suara → video MP4 + subtitle `.srt`.
  2. **Konten Gambar** — naskah AI → narasi suara → slide gambar HD + `bundle.zip`.
- **Statistik cepat:** 20 suara narator, 26 gaya visual, 2 mode konten, durasi maksimal 30 menit, 3 langkah mudah.
- **Fitur utama** (12 kartu): 3 pilihan ide AI, naskah bisa diedit, durasi 1–30 menit, 20 suara narator, 26 gaya visual, konten video MP4, konten gambar + ZIP, jeda & kepadatan teks, rasio fleksibel, gaya konten & kecepatan, token AI 5 jam, 100% lokal & privat.
- **Apa itu Sovereign Studio?** — penjelasan singkat aplikasi, fitur, dan 4 langkah pemakaian (01 Tulis tema & pilih ide → 02 Atur gaya konten → 03 Pratinjau & edit → 04 Generate & unduh).
- Tombol **▤ RIWAYAT PROYEK** (menampilkan jumlah proyek) untuk membuka riwayat dari halaman menu.
- Tombol **◀ KEMBALI KE MENU** tersedia di dalam workspace untuk berganti mode kapan saja.

---

## Alur pemakaian (3 langkah, sama untuk kedua mode)

### Langkah 1 — Tema / Ide Konten
- Tulis tema/ide (contoh: *"seorang anggota kopassus terlempar ke masa penjajahan belanda"*), pilih bahasa, lalu tekan **✦ BUAT 3 PILIHAN IDE** (1 token AI).
- AI memberi **3 pilihan ide berbeda** yang sesuai tema. Pilih salah satu, atau pilih kartu **PAKAI IDE SENDIRI** lalu tulis ide/judul versi Anda.
- Tekan **LANJUT: ATUR VIDEO ↓** atau **LANJUT: ATUR GAMBAR ↓** sesuai mode.

### Langkah 2 — Advanced Settings
- **Durasi** (1–30 menit), **gaya konten**, **rasio video/gambar**, **kecepatan narasi**, **jeda antar adegan** (mode video) / **jeda perpindahan slide** (mode gambar) (0–3 detik; default 0,5 dtk), **kepadatan teks adegan / slide** (28 / 42 / 56 kata).
- **Suara narator AI** — **20 karakter**, 2 kelompok (10 Pria + 10 Wanita, masing-masing genre berbeda):
  - **Pria:** Bima (Berwibawa — Sejarah/Dokumenter), Danu (Tenang, Edukatif — Edukasi/Penjelasan), Raka (Energik, Motivasi — Motivasi/Inspirasi), Galih (Hangat, Storytelling — Cerita/Dongeng), Fajar (Misterius, Horor — Misteri/Horor), Arjuna (Tegas, Militer — Aksi/Petualangan), Bagas (Santai, Vlog — Traveling/Vlog), Cakra (Wibawa, Bisnis — Bisnis/Profesional), Damar (Jenaka, Komedi — Komedi/Parodi), Eka (Hikmat, Spiritual — Renungan/Spiritual)
  - **Wanita:** Rani (Ceria, Nyaman — Santai/Lifestyle), Sari (Lembut, Ramah Anak — Anak/Dongeng), Maya (Profesional, Berita — Berita/Formal), Laras (Elegan, Promosi — Promosi/Iklan), Nadia (Santai, Komedi — Komedi/Hiburan), Kirana (Cerdas, Sains — Sains/Teknologi), Melati (Anggun, Budaya — Budaya/Sejarah), Putri (Ramah, Tutorial — Tutorial/Panduan), Sekar (Misterius, Thriller — Misteri/Thriller), Ayu (Bersemangat, Olahraga — Olahraga/Energik)
- **Suara karakter cerita** — pilih **Narator + suara karakter (dicampur)** atau **Narator saja**. Saat naskah disusun, AI menulis dialog dengan format `Nama: "kalimat"` (narasi biasa `Narator: "..."`), lalu tiap tokoh otomatis dipasangkan suara berbeda dari 20 suara yang ada (tidak memakai ulang suara narator). Contoh chip yang muncul: `Budi → Raka (Energik, Motivasi)`, `Siti → Rani (Ceria, Nyaman)`. Pilihan ini mengikuti gaya visual otomatis (aktif untuk gaya cerita/animasi seperti Kartun Cerita, Kartun Anak, Dongeng Fantasi, Kartun Ceria), dan bisa Anda ubah manual kapan saja.
- **Grafik video / gaya visual** — **26 pilihan** (tiap kartu menampilkan gambar pratinjau gaya; di mode video semua kartu diberi badge **▶ ANIMASI** karena semuanya menghasilkan video bergerak): **Horor** (gelap mencekam, merah darah), **Sinematik** (layar lebar bioskop, grain film), **Stickman** (coretan stickman di kertas putih), **Anime** (langit cerah, garis kecepatan), **Cyberpunk** (neon cyan-magenta, scanline), **Retro 80-an** (synthwave, matahari neon & grid), **Noir Klasik** (hitam-putih detektif, hujan), **Dokumenter Sejarah** (sepia tua, arsip foto), **Dongeng Fantasi** (malam berbintang, bulan sabit), **Kartun Ceria** (langit biru, awan, bukit hijau), **Kartun Cerita** (kartun 2D beranimasi ala cerita pendek: karakter bermata besar bergerak & bicara, latar rumah, pohon, bukit, matahari & awan bergerak), **Kartun Anak** (kartun 3D beranimasi ala lagu anak: langit biru, matahari, bus kuning beroda berputar dengan anak di jendela, jalan raya bergerak & karakter semangka bernyanyi), **HUD Sains** (radar & grid teknologi), **Papan Tulis** (kapur warna di papan hijau), **Poster Motivasi** (semburan cahaya & tipografi tebal), **Berita TV** (ticker & blok merah-biru siaran), **Luar Angkasa** (bintang, planet bercincin & nebula), **Emas Royal** (hitam-emas mewah, ornamen & kilau bangsawan), **Matriks Hijau** (hujan kode hijau neon), **Pastel Lembut** (warna pastel, bulatan & kilau manis), **Minimalis Putih** (ruang putih bersih, garis tipis), **Alam Hijau** (bukit hijau berkabut & sinar pagi), **Senja Pantai** (langit jingga-ungu & ombak), **Komik Pop** (panel komik, titik halftone & ledakan warna), **Koran Vintage** (kertas koran tua, tinta hitam), **Steampunk** (tembaga & kuningan, roda gigi & uap). Default: **Sinematik**.
- Baris perkiraan menampilkan jumlah kata, bagian, slide/adegan animasi, kecepatan suara, tambahan suara karakter, jeda, dan gaya visual yang dipilih.
- Tekan **✦ SUSUN PRATINJAU NASKAH (1 TOKEN)**. AI menulis naskah lengkap tanpa merender video/gambar.

### Langkah 3 — Panel Video / Panel Gambar (pratinjau & edit sebelum generate)
- **Tampilan ide:** pratinjau sampul (COVER) dan contoh adegan (CONTOH ADEGAN) sesuai gaya visual, rasio, judul, dan teks yang sedang diedit. Di mode video, pratinjau menampilkan **frame adegan beranimasi** dari mesin motion graphics / kartun (dengan elemen hidup tema & teks kinetik pembicara). Di mode gambar, pratinjau menampilkan slide statis. Pratinjau tidak memakai token.
- **Teks suara (naskah) bisa diedit:** ubah judul, judul bagian, dan teks narasi per bagian. Jumlah kata, estimasi jumlah slide, dan estimasi durasi ikut diperbarui.
- Jika pengaturan atau ide diubah setelah naskah disusun, aplikasi menandai draft **basi** dan meminta **↻ SUSUN ULANG PRATINJAU** sebelum generate.
- Tekan **▶ GENERATE VIDEO** atau **▶ GENERATE GAMBAR**. Progres muncul di panel **PROSES & HASIL** dan di **bar progres di bagian bawah layar** (selalu terlihat saat menggulir).

### Hasil
- **Konten Video:** video diputar langsung, tombol unduh **MP4 / SRT / NASKAH**, dan kartu proyek di **RIWAYAT PROYEK** (dengan badge VIDEO).
- **Konten Gambar:** galeri slide (geser dengan tombol ‹ ›, klik thumbnail, atau langsung klik panah), penghitung **SLIDE X / N**, pemutar **NARASI MP3**, tombol unduh **ZIP GAMBAR** (`bundle.zip`) / **NARASI MP3** / **SRT** / **NASKAH**, dan kartu proyek di **RIWAYAT PROYEK** (dengan badge GAMBAR).
- Isi `bundle.zip` konten gambar: `info.txt`, `cover.jpg`, `slides/slide_001.jpg …`, `narration.mp3`, `subtitle.srt`, `script.txt`.

---

## Gaya visual beranimasi & suara karakter (ala YouTube)

Di **Konten Video**, *tidak ada lagi* gaya visual yang hanya berupa latar diam dengan teks slide. **Semua 26 gaya visual menghasilkan video beranimasi penuh** — pendekatan motion graphics ala channel YouTube (referensi: contoh motion graphics/kinetic typography di YouTube, Wyzowl, B2W & Creative Bloq). Aplikasi merender frame demi frame dengan Pillow lalu menggabungkannya dengan narasi suara menjadi `video.mp4` (H.264 + AAC).

- **Kecepatan render (fps) adaptif:** 12 fps untuk durasi ≤ 5 menit, 10 fps ≤ 10 menit, 8 fps ≤ 20 menit, 6 fps di atasnya — makin panjang videonya, makin ringan render-nya.
- **Dua mesin animasi:**
  - **Kartun beranimasi** — **Kartun Cerita** & **Kartun Anak** (karakter, latar, matahari, awan, bus bergerak).
  - **Motion graphics** — 24 gaya lainnya (Horor, Sinematik, Stickman, Anime, Cyberpunk, Retro 80-an, Noir, Dokumenter Sejarah, Dongeng Fantasi, Kartun Ceria, HUD Sains, Papan Tulis, Poster Motivasi, Berita TV, Luar Angkasa, Emas Royal, Matriks, Pastel, Minimalis, Alam, Senja Pantai, Komik Pop, Koran, Steampunk).
- **Elemen hidup per gaya (contoh):**
  - **Horor:** cahaya merah berdenyut di sisi layar, kabut menyusup, bara api naik, kilat sesekali.
  - **Sinematik:** berkas cahaya diagonal bergerak, debu melayang, grain film, bar letterbox atas-bawah.
  - **Stickman:** stickman berjalan di dasar layar (badan naik-turun, kaki-tangan mengayun) + kilau berputar.
  - **Anime:** awan bergerak, kilau berkelip, kelopak bunga berjatuhan.
  - **Cyberpunk:** hujan digital, garis scan, blok glitch.
  - **Retro 80-an:** grid perspektif bergerak, garis matahari turun, bintang berkelip, pendar horizon.
  - **Noir Klasik:** hujan diagonal, sorot lampu berayun, grain film.
  - **Dokumenter Sejarah:** kedip proyektor, goresan & debu film.
  - **Dongeng Fantasi:** kunang-kunang, halo bulan, bintang jatuh berkala.
  - **Kartun Ceria:** sinar matahari berputar, awan berjalan, burung mengepak, konfeti.
  - **HUD Sains:** sapuan radar berputar, titik target, cincin pulsa, bar berkedip, garis scan.
  - **Papan Tulis:** debu kapur, kilau, sapuan cahaya.
  - **Poster Motivasi:** sinar berputar, bara naik, cincin mengembang.
  - **Berita TV:** strip bergerak di band atas, **ticker berita berjalan** di bawah (16:9).
  - **Luar Angkasa:** 3 lapis bintang parallax, bintang jatuh, bulan mengorbit, nebula berdenyut.
  - **Emas Royal:** debu emas melayang, kilau, sudut ornamen.
  - **Matriks Hijau:** kolom glyph hijau jatuh (efek hujan kode).
  - **Pastel Lembut:** gelembung naik, kilau.
  - **Minimalis Putih:** bar atas bergeser, busur berputar, kotak memantul.
  - **Alam Hijau:** sinar matahari, kabut mengalir, daun jatuh, kunang-kunang.
  - **Senja Pantai:** awan bergerak, halo matahari berdenyut, 4 lapis ombak sinus, burung.
  - **Komik Pop:** titik halftone berdenyut, ledakan kata **POW! WOW! ZAP! BOOM!** bergantian di sudut, garis kecepatan.
  - **Koran Vintage:** kedip kertas, debu, cap berputar, sapuan cetak.
  - **Steampunk:** roda gigi berputar (selaras dengan gigi latar), uap naik, bara.
  - **Kartun Cerita:** karakter bermata besar (sesuai tokoh naskah) berkedip, mengangguk, melambai, membuka mulut saat bicara, menoleh ke pembicara + label nama; matahari berwajah bersinar berputar, awan, kupu-kupu, bunga.
  - **Kartun Anak:** bus kuning dengan roda berputar & anak di jendela, garis jalan bergerak, semangka bernyanyi, not musik, matahari & awan.
- **Tipografi kinetik (semua gaya video):** teks adegan muncul **kata demi kata** mengikuti waktu ucapannya (pop + naik + ganti warna aksen), dengan pil nama pembicara (`BUDI`, atau nama tokoh lain) saat dialog, garis bawah animasi, dan titik akhir; teks otomatis mengecil agar muat 4 baris di 16:9 / 9:16 / 1:1.
- **Chrome / lapisan info:** pil merek **SOVEREIGN** di kiri atas, pil tema di kanan atas, pil judul bagian di bawah merek, penghitung `ADEGAN 02/05`, judul samar di kaki layar (kecuali Berita TV yang memakai ticker), dan **bar progres** aksen di dasar layar.
- **Cover beranimasi:** panel judul dengan pop kata-per-kata, garis bawah aksen yang memanjang, topik, dan baris meta (durasi • rasio • suara • bahasa); gaya terang memakai panel krem, gaya gelap memakai panel gelap.
- **Adegan rapi:** naskah dipecah per adegan tepat di batas dialog/kalimat, sehingga subtitle video, `subtitle.srt` (`Budi: “...”` untuk dialog, teks polos untuk narator), dan suara karakter tidak pernah terpotong di tengah kalimat atau kehilangan nama pembicara.
- **Konten Gambar (tidak berubah):** mode gambar tetap statis. Untuk **Kartun Cerita / Kartun Anak**, `cover.jpg` dan tiap `slides/slide_00N.jpg` berupa **adegan kartun statis + subtitle pembicara**; gaya lain berupa kartu gambar bergaya (latar pola + judul/teks). Badge **KARTUN** hanya muncul untuk dua gaya kartun di mode gambar.
- **Suara karakter dicampur otomatis:**
  - AI menulis naskah dengan dialog `Nama: "kalimat"` dan narasi `Narator: "..."`, lalu setiap tokoh dipasangkan suara berbeda dari 20 suara yang tersedia (tidak memakai ulang suara narator; pria/wanita disesuaikan dengan tokoh).
  - Setiap potongan dialog disintesis dengan suara tokohnya masing-masing, lalu digabung dengan jeda **0,10 detik** setiap kali pembicara berganti — jadi tiap tokoh terdengar berbeda suaranya.
  - Tanpa API key (mode demo), naskah cerita sudah berisi contoh dialog Budi & Siti sehingga suara karakter tetap bisa dicampur.
  - Bisa dimatikan lewat **SUARA KARAKTER CERITA → Narator saja**; bisa juga diaktifkan untuk gaya visual lain yang berisi dialog.
  - Info peran (cast) tampil di panel pengaturan (`Narator → Bima`, `Budi → Raka`, `Siti → Rani`), di pratinjau Langkah 3, di meta hasil (`3 suara karakter dicampur`), dan tersimpan di `meta.json` (`animated`, `motion`, `char_voices`, `cast`).

---

## Sistem Token AI

Di bagian atas halaman ada kotak **TOKEN** yang menunjukkan sisa kuota panggilan AI, misalnya `5/20`.

| Aksi | Biaya token |
|---|---|
| BUAT 3 PILIHAN IDE | 1 token |
| SUSUN PRATINJAU NASKAH | 1 token |
| SUSUN ULANG PRATINJAU | 1 token |
| Pratinjau gambar, ubah naskah, GENERATE VIDEO/GAMBAR, mode demo | 0 token |

- Token memakai jendela bergulir **5 jam** (default 20 token per 5 jam; bisa diubah 1–200 di **⚙ PENGATURAN → TOKEN AI PER 5 JAM**).
- Jika token habis, tombol AI dinonaktifkan dan kotak token menampilkan **HABIS • tunggu Xj Ym**. Token kembali otomatis setelah jendela 5 jam berlalu (penghitung mundur berjalan sendiri; aplikasi memuat ulang sisa token saat mencapai nol).
- Token hanya dipakai jika panggilan AI **berhasil**; jika AI error/limit, token tidak berkurang.
- Di **MODE DEMO** (tanpa API key) token tidak terpakai.

---

## Fitur lain

| Fitur | Keterangan |
|---|---|
| Mode konten | **Konten Video** (MP4) dan **Konten Gambar** (slide HD + `bundle.zip`); pengaturan sama, hasil berbeda |
| Durasi | 1–30 menit; naskah dibagi per bagian (3–20 bagian) agar sesuai panjang target. Di mode gambar, durasi = panjang narasi/estimasi durasi audio |
| Bahasa | Indonesia, English |
| Suara | 20 karakter dalam 2 kelompok (10 Pria / 10 Wanita), masing-masing trait & genre berbeda |
| Suara karakter | Mode **Narator + suara karakter**: tiap tokoh cerita mendapat suara berbeda (tidak memakai ulang suara narator), disintesis terpisah dengan jeda 0,10 dtk antar pembicara; dialog `Nama: "kalimat"`, narasi `Narator: "..."` |
| Kecepatan | Normal, Cepat (+15%), Sangat cepat (+30%) |
| Gaya | Informatif, Storytelling, Edukasi, Promosi/Persuasif, Motivasi |
| Rasio | 16:9 (1280×720), 9:16 (720×1280), 1:1 (1080×1080) |
| Jeda slide | 0 / 0,25 / 0,5 / 0,75 / 1 / 1,5 / 2 / 3 detik; membuat hening sejenak di audio dan mengatur durasi tampil tiap slide |
| Kepadatan teks | 28 / 42 / 56 kata per slide |
| Grafik / gaya | 26 gaya visual (dengan gambar pratinjau di panel pilihan): Horor, Sinematik, Stickman, Anime, Cyberpunk, Retro 80-an, Noir Klasik, Dokumenter Sejarah, Dongeng Fantasi, Kartun Ceria, Kartun Cerita (▶ ANIMASI), Kartun Anak (▶ ANIMASI), HUD Sains, Papan Tulis, Poster Motivasi, Berita TV, Luar Angkasa, Emas Royal, Matriks Hijau, Pastel Lembut, Minimalis Putih, Alam Hijau, Senja Pantai, Komik Pop, Koran Vintage, Steampunk. Di mode video **semua** beranimasi (badge ▶ ANIMASI) |
| Animasi video | **Semua 26 gaya** dirender frame-per-frame (12/10/8/6 fps sesuai durasi) + narasi suara → `video.mp4`. Kartun Cerita & Kartun Anak: karakter berkedip/bicara/melambai, matahari berputar, awan, bus beroda berputar, semangka bernyanyi. 24 gaya lain: motion graphics (latar & elemen tema bergerak: hujan, bintang, radar, roda gigi, ombak, hujan kode, ticker berita, dsb.) + teks kinetik kata-per-kata + pil pembicara + bar progres. Di Konten Gambar, slide tetap statis (kartun: adegan kartun + subtitle; gaya lain: kartu gambar bergaya) |
| Output video | `video.mp4`, `subtitle.srt`, `script.txt`, `thumbnail.jpg`, `cover.jpg`, `meta.json` |
| Output gambar | `cover.jpg`, `thumbnail.jpg`, `slides/slide_001.jpg …`, `narration.mp3`, `bundle.zip`, `subtitle.srt`, `script.txt`, `meta.json` |
| Riwayat | Daftar proyek tersimpan di `data/projects.json`; proyek bisa dilihat lagi, diunduh, dihapus (file ikut terhapus) |
| Batalkan | Tombol **BATALKAN PROYEK** tersedia saat proses berjalan; file sementara dibersihkan |
| Pembuka | Animasi boot sinematik **"Welcome To Sovereign Studio"** + narasi pria berat (Inggris) + **musik pembuka** (`static/intro_music.mp3`, 8,4 dtk) dengan equalizer bergerak. File statis (tanpa internet, tanpa token) |
| Launcher | Jendela aplikasi khusus (Chrome/Edge `--app`, ukuran 1280×900) memakai profil terpisah `data/app_profile/` + izin autoplay + bahasa Indonesia, agar suara & musik pembuka langsung berbunyi otomatis; satu server saja (buka ulang `run.bat` saat aplikasi berjalan hanya membuka jendela baru) |
| Main Menu | Setelah animasi: 2 mode (Konten Video / Konten Gambar), statistik, 12 kartu fitur, bagian **Apa itu Sovereign Studio**, tombol riwayat |
| Privasi | Mode lokal tetap berjalan di komputer ini; mode cloud memakai akun dan pemisahan data per pengguna. Berkas hanya dikirim ke layanan eksternal yang dipilih (misalnya Gemini untuk ide/naskah) |

### Perkiraan waktu proses

| Durasi | Perkiraan total (mode AI) |
|---|---|
| 1 menit | ± 1–2 menit |
| 5 menit | ± 4–6 menit |
| 10 menit | ± 8–12 menit |
| 30 menit | ± 20–35 menit |

Mode **Konten Gambar** biasanya lebih cepat daripada video karena tidak ada proses encode video MP4. Tergantung koneksi internet (untuk Gemini + suara) dan kecepatan CPU (untuk render). Durasi panjang sebaiknya dijalankan saat komputer tidak dipakai untuk hal berat.

---

## Struktur folder

```
SovereignStudio/
├─ run.bat              → klik dua kali untuk menjalankan aplikasi
├─ stop.bat             → klik dua kali untuk mematikan aplikasi
├─ stop.py              → helper untuk stop.bat
├─ app.py               → launcher (server tunggal + jendela aplikasi Chrome/Edge mode --app)
├─ server.py            → web server lokal + API + streaming media
├─ studio.py            → mesin pipeline (Gemini, ide, TTS, 26 tema, audio, FFmpeg, ZIP gambar, token, proyek)
├─ requirements.txt     → edge-tts, pillow, imageio-ffmpeg
├─ config.json          → (dibuat otomatis) API key, model Gemini, token_limit — JANGAN DIBAGIKAN
├─ static/
│  ├─ index.html
│  ├─ styles.css
│  ├─ app.js
│  ├─ logo_mark.png      → lambang/emblem Sovereign Studio (transparan, dipakai di topbar, hero & animasi pembuka)
│  ├─ logo_wordmark.png  → logo lengkap (emblem + tulisan SOVEREIGN//STUDIO) untuk materi promosi
│  ├─ favicon.ico        → ikon tab browser
│  ├─ intro_voice.mp3   → suara narasi pembuka "Welcome to Sovereign Studio"
│  └─ intro_music.mp3   → musik pembuka (8,4 detik)
└─ data/
   ├─ projects.json     → indeks riwayat proyek
   ├─ tokens.json       → (dibuat otomatis) catatan pemakaian token 5 jam
   ├─ theme_thumbs/     → (dibuat otomatis) gambar pratinjau 26 gaya visual
   ├─ server.pid        → (dibuat otomatis) PID + port server yang sedang berjalan
   ├─ server.log        → (dibuat otomatis) catatan start/stop launcher
   ├─ server.lock       → (dibuat otomatis) pengunci satu-instance
   ├─ app_profile/      → (dibuat otomatis) profil browser khusus jendela aplikasi (autoplay suara)
   └─ projects/<id>/    → (video) video.mp4, cover.jpg, thumbnail.jpg, subtitle.srt, script.txt, meta.json
                          (gambar) cover.jpg, thumbnail.jpg, slides/slide_001.jpg …, narration.mp3,
                                   bundle.zip, subtitle.srt, script.txt, meta.json
```

File sementara TTS/slide dihapus otomatis setelah render selesai (atau saat dibatalkan/gagal).

---

## Catatan untuk menjual aplikasi ini

- **Jangan sertakan `config.json` berisi API key Anda** saat menjual/mengirim aplikasi. Pembeli harus memakai API key Gemini miliknya sendiri (gratis dari Google AI Studio). Hapus `config.json`, folder `data/`, dan `__pycache__/` sebelum dikemas.
- Jika menjual sebagai produk jadi, pertimbangkan membuat installer (misal Inno Setup / PyInstaller) yang sekaligus memasang Python + dependensi, atau sediakan panduan `pip install -r requirements.txt`.
- **Gemini API free tier (Desember 2026)**: gratis tanpa kartu kredit, tetapi:
  - model Flash bisa sesekali membalas "server sibuk" (HTTP 503) atau lambat; aplikasi otomatis pindah ke model cadangan (`gemini-3.5-flash-lite`, `gemini-3.1-flash-lite`, `gemini-flash-lite-latest`, `gemini-3-flash-preview`, dst.) dan mematikan mode "thinking" yang menghabiskan kuota output;
  - prompt & respons **dapat digunakan Google untuk meningkatkan model** dan ditinjau manusia — jangan kirim data rahasia;
  - pengguna di **EEA/UK/Swiss** harus memakai layanan berbayar (tidak bisa free tier);
  - kuota gratis ditampilkan per proyek di AI Studio dan dibatasi per menit/hari; jika terkena limit (HTTP 429 dari Gemini), tunggu atau ganti model di Settings. Batas token 5 jam di aplikasi adalah pengatur kuota lokal tambahan, bukan pengganti kuota Google.
  - Untuk produk berbayar dengan volume tinggi, sebaiknya arahkan pembeli ke API key berbayar atau model cadangan.
- **Suara narasi** memakai layanan TTS online Microsoft Edge (`edge-tts`, gratis tanpa key, butuh internet). Untuk pemakaian komersial skala besar, cek ketentuan layanan Microsoft atau ganti ke TTS berlisensi.
- **Font** slide memakai font sistem Windows (Consolas, Segoe UI, Georgia, Impact, Comic Sans) dengan cadangan Arial/Consolas jika tidak tersedia. Font Impact/Comic Sans/Georgia umumnya tersedia di Windows 10/11.
- Naskah AI bisa saja mengandung ketidakakuratan; pemilik konten tetap bertanggung jawab memeriksa isi sebelum dipublikasikan. Panel pratinjau (langkah 3) disediakan untuk memeriksa & memperbaiki naskah serta tampilan sebelum render.
- Aplikasi ini berjalan lokal di komputer masing-masing pembeli; setiap pembeli memakai kuota Gemini-nya sendiri sehingga tidak saling berebut limit.

---

## Troubleshooting

| Masalah | Solusi |
|---|---|
| `Python tidak ditemukan` saat klik `run.bat` | Pasang Python 3.10+ (centang *Add Python to PATH*), atau jalankan `python app.py` dari terminal |
| `FFmpeg tidak ditemukan` | Jalankan `pip install -r requirements.txt` (paket `imageio-ffmpeg` sudah membawa FFmpeg) |
| Gagal membuat suara narasi (edge-tts) | Pastikan internet aktif; coba lagi. Jaringan yang memblokir WebSocket/port 443 bisa gagal |
| Animasi pembuka tidak bersuara | Pastikan aplikasi dibuka lewat **`run.bat`** (jendela aplikasi dengan profil `data/app_profile/`, bukan browser biasa). Jika tetap hening, cek volume Windows / volume mixer untuk Chrome; di browser biasa klik layar pembuka atau tekan tombol apa saja, atau lewati dengan **LEWATI** / Esc |
| `Token AI habis` | Tunggu sampai kotak TOKEN menunjukkan sisa > 0 (penghitung mundur 5 jam), atau naikkan batas di **⚙ PENGATURAN → TOKEN AI PER 5 JAM** |
| `Kuota Gemini gratis tercapai (HTTP 429)` | Itu limit dari Google (bukan token aplikasi) — tunggu beberapa menit, atau ganti model di Settings (`gemini-3.6-flash`, `gemini-3.5-flash-lite`, dll.) |
| `API key Gemini ditolak (HTTP 403)` | Periksa key di Settings; pastikan Generative Language API aktif untuk key tersebut |
| Model error / sibuk / tidak tersedia | Aplikasi otomatis pindah ke model cadangan saat model sibuk (HTTP 429/5xx), timeout, atau tidak tersedia: model `-lite` dicoba lebih dulu karena paling stabil & cepat, model "thinking" dibatasi waktunya, error 5xx dicoba ulang sekali, dan model yang terakhir berhasil diingat selama 10 menit. Bisa juga pilih model lain di Pengaturan |
| Tombol GENERATE VIDEO / GAMBAR tidak aktif | Naskah mungkin sudah basi (pengaturan/ide berubah) — klik **↻ SUSUN ULANG PRATINJAU**; atau tunggu proses pratinjau selesai |
| Video terputus-putus saat diputar | Unduh dulu MP4 lalu putar dengan pemutar lokal (VLC / Windows Media Player) |
| Proyek gambar tidak muncul di galeri | Buka lewat **RIWAYAT PROYEK** → **LIHAT**; pastikan folder `data/projects/<id>/slides/` tidak dihapus manual |
| Port 8770 dipakai aplikasi lain | Aplikasi otomatis mencoba port 8771–8799; cek alamat di jendela aplikasi atau `data/server.log` |

---

## Keamanan

- Server hanya mendengarkan di `127.0.0.1` (tidak bisa diakses dari jaringan/internet).
- API key hanya dikirim ke `generativelanguage.googleapis.com` dan disimpan di `config.json` lokal; UI hanya menampilkan versi tersamar.
- Semua file proyek tersimpan di folder `data/projects/` — menghapus proyek di aplikasi akan menghapus file video/gambarnya.
