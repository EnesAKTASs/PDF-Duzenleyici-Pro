# PDF Düzenleyici Pro

Windows için PyMuPDF ve CustomTkinter tabanlı, **modern şerit arayüzlü**, **Türkçe OCR** ve **Hibrit Yapay Zekâ Çeviri** destekli hızlı PDF okuyucu ve ofis düzenleme aracı.

> **Hemen Kur:** [Son Kurulum Dosyasını İndir (`PDF_Duzenleyici_Pro_Kurulum.exe`)](https://github.com/EnesAKTASs/PDF-Duzenleyici-Pro/releases/latest/download/PDF_Duzenleyici_Pro_Kurulum.exe)  
> Kurulu uygulamayı açtıktan sonra sağ üstteki **Güncelle** butonuna tıklayarak en yeni özellikleri saniyeler içinde (~350 KB paketle) otomatik çekebilirsiniz.

---

## Öne Çıkan Özellikler

- **Okuma, Çoklu Sekme, İki PDF Karşılaştırma & Tam Temalar:** Otomatik **Sürekli Kayan Sayfalar** + Tek/Çift sayfa modları, **sayfalar arası kesintisiz metin seçimi**, yan yana senkronize **İki PDF Karşılaştırma (`Ctrl+Shift+D`)**, **AES-256 PDF Şifreleme & Parola Kaldırma**, Windows Masaüstü/Dosya Gezgini **ilk sayfa küçük resim önizlemesi**, Tam Koyu / Tam Beyaz / Klasik Krem temalar ve Tek Örnek (Single-Instance) pencere yönetimi.
- **Ofis & Resmî İşler (Tablo → Excel, Üst/Altbilgi, Form, İmza, Kaşe, Sansür):** Tek tıkla **PDF Tablosundan Excel (.xlsx) / CSV Çıkarma**, **Üstbilgi / Altbilgi & Sayfa Numarası Ekleme**, etkileşimli **AcroForm** form doldurma, kâğıt arka planını temizleyen **Şeffaf El Yazısı İmzası**, 7 Türkçe resmî kaşe + logo, **300 DPI Bölge Kırpma (Snapshot)**, kalıcı **Sansürleme (Redaction)**, **Tümünü Düzleştir (Flatten)** ve meta veri temizliği.
- **Ölçüm, Çizim, Not & Sesli Okuma:** Ölçekli **Mesafe / Çevre / Alan Ölçümü**, **Windows Yerleşik Sesli Okuma (TTS)** ile canlı cümle takibi, kalem/fosforlu, şekil/oklar, **Metin Kutusu**, **Yapışkan Not**, içindekiler/web bağlantıları ve **Doğrudan Metin Düzenleme** (`Ctrl+Z` / `Ctrl+Y` tüm işlemler için global geri/ileri alma).
- **Yapay Zekâ Asistanı (Faz 1 — `v3.9.0`):** Özel **Yapay Zekâ** şerit sekmesi, sağ panelde **kaynaklı (`[S.N]`) PDF ile Sohbet** (saf Python Türkçe-uyumlu BM25 RAG + **Açık Sekmeler** çoklu belge sohbeti + SQLite geçmiş), **Belge / Bölüm / Aralık Özeti** (map-reduce + **Sesli Özet Dinle** + token/gizlilik şeridi), seçim çubuğunda **`AI ▾`** hızlı menüsü (**Basitleştir / Açıkla / Maddeler / Toplu Terim Çıkar**), **İki PDF Karşılaştırma → `✨ AI Yorumla`**, bağlamsal çeviri (Gemini, OpenAI, Claude, OpenAI-uyumlu, çevrimdışı Ollama) ve El Yazısı OCR.
- **WinRT OCR & PDF Araçları:** Windows yerleşik OCR motoruyla taranmış ve yan/ters dönmüş PDF'lerden metin tanıma, görsel sayfa düzenleme, birleştirme, sıkıştırma, filigran ve Office / JPG-PNG ↔ PDF dönüştürücü.

---

## Sürüm Geçmişi Özeti

Tüm sürümlerde yapılan değişikliklerin ayrıntılı listesi için [CHANGELOG.md](./CHANGELOG.md) dosyasını veya uygulama içi **Güncelle → Sürüm Geçmişi** sekmesini inceleyebilirsiniz.

| Sürüm | Tarih | Öne Çıkan Yenilikler |
| :--- | :--- | :--- |
| **v3.9.0** | 2026-12-26 | **Yapay Zekâ Faz 1 (Sohbet, Özet, Seçim AI & Fark Yorumu):** Özel **Yapay Zekâ** şerit sekmesi; sağ panelde tıklanabilir `[S.N]` atıflı **PDF ile Sohbet** (Türkçe BM25 RAG, çoklu sekme, SQLite geçmiş); map-reduce **Belge/Bölüm/Aralık Özeti** (İçindekiler sağ tık + **Sesli Özet Dinle** + gizlilik/token şeridi); seçim çubuğu **`AI ▾`** menüsü (**Basitleştir / Açıkla / Maddeler / Terim Çıkar → Sözlük**); ve **İki PDF Karşılaştırma → `✨ AI Yorumla`** |
| **v3.8.0** | 2026-12-26 | **PDF Şifreleme, İki PDF Karşılaştırma, İlk Sayfa Önizlemesi & Kesintisiz Seçim:** **AES-256 PDF Şifreleme / Parola Kaldırma**, yan yana görsel+metin **İki PDF Karşılaştırma (`Ctrl+Shift+D`)**, masaüstü/Dosya Gezgini **ilk sayfa küçük resim önizlemesi** (`PdfProThumbProvider.dll`), **sayfalar arası kesintisiz metin seçimi** (`Shift+Tık`, tekerlek, zoom/kaydırma koruma, tire birleştirme), **1024px/9-katmanlı yeni uygulama ikonu** ve taranmış JPEG sansür `Ctrl+Z` + çoklu sekme bellek optimizasyonu |
| **v3.7.3** | 2026-12-25 | **Varsayılan Sürekli Görünüm, Alt Bar & Zarif Ok Başları:** Yeni belgeler otomatik **Sürekli Kayan Sayfalar** (`width`) modunda açılır; alt sağ sayfa/yakınlaştırma barı ikon (`22×22`) ve puntoları büyütüldü; **Gezinme → İçindekiler** başlıkları varsayılan olarak kapalı (*collapsed*) gelir; **açık, dolgulu ve çift okların** aşırı büyük uçları ~3x küçültülerek orantılı vektör `/AP/N` görünümüne kavuşturuldu |
| **v3.7.2** | 2026-12-25 | **Büyük PDF Sanallaştırması & İkon Düzeltmesi:** `Araçlar → Görsel Sayfa Düzenleme` tek-`tk.Canvas` gerçek sanallaştırmaya + LRU görünür-öncelikli işçiye geçirildi (1.225+ sayfada 0 donma / 0 kayıp ikon); `id(img)` önbellek çakışması nedeniyle yanlış görünen **Sürekli Kayan Sayfalar** dahil 10 ikon 4x net gerçek şekillerine döndürüldü; sol **Sayfalar** küçük resim paneli scrollbar akışı iyileştirildi |
| **v3.7.1** | 2026-12-18 | **Hız, 4x Yüksek-DPI İkonlar & Hata Giderimi:** **Araçlar** penceresinde gecikmeli (lazy) sekme kurulumu + `<1 ms` anlık kapanış/yeniden açılış + yerinde kart geri dönüşümü; **4x süper-örneklemeli yüksek-DPI şerit ikonları**; Tam Koyu tema diyalog düzeltmeleri, IPC zamanlayıcı sızıntısı giderimi, çoklu sekme güvenliği ve atomik PDF araç kayıtları |
| **v3.7.0** | 2026-12-18 | **AI El Yazısı → Düz Metin (`Ctrl+Shift+H`):** Mevcut AI anahtarınızla (Gemini/OpenAI/Claude/Ollama) taranmış el yazısı ve kalem çizimlerini seçerek veya sayfa/aralık halinde okuma (**Birebir / Düzenli / Özet**), doğrudan sayfaya **Metin Kutusu / Yapışkan Not / Aranabilir Metin Katmanı** (`Ctrl+F`) ekleme ve çalışma notlarına gönderme |
| **v3.6.0** | 2026-12-18 | **Akıllı Sayfa Aralığı Yönetimi & Gelişmiş Yazdırma (`Ctrl+P`):** Görsel Sayfa Düzenleme'de aralıkla seçim (`450-460`), `Ctrl+A`, **Tersini Seç**, **Seçilenleri Bırak** ve **Seçilenleri Ayır**; canlı baskı önizlemeli kablolu/USB + ağ yazıcısı + Print to PDF destekli Windows GDI yazdırma penceresi |
| **v3.5.1** | 2026-12-18 | **Görünür Şerit Ayırıcıları Düzeltmesi:** Windows DPI ölçeklemesinde beyaz zeminle kaybolan `1 px` `CTkFrame` grup ayırıcıları yerel `tk.Frame` dikey çizgilerine geçirilerek `Araçlar / Düzenle & Not / Çizim & Şekil / Sayfa Görünümü / Yapay Zekâ` ve diğer şerit sekmelerindeki ayraçlar netleştirildi |
| **v3.5.0** | 2026-12-18 | **Arayüz Konforu & Özelleştirme:** Beyaza yakın ferah duvar tonu, **📌 Sabitlenebilir / Kayan Üst Panel (`Ctrl+F1`)**, klasik tek satır **Sade / Standart Görünüm** modu ve daha büyük/uzun açık PDF sekme isimleri |
| **v3.4.0** | 2026-12-17 | **Kapsamlı Güvenlik, Veri Bütünlüğü & Kararlılık Sürümü:** Sahip-parolalı PDF şifre koruma, sansür/metadata tam yeniden yazım, atomik Farklı Kaydet, zorunlu SHA-256 + ZIP/indirme sınırları ve 3-açılışta otomatik güncelleme kurtarma; API anahtarları için Windows DPAPI şifrelemesi & HTTPS zorlaması; `90°/270°` kaşe yönelimi, kaligrafi CropBox uyumu, döndürülmüş metin/tablo düzeltmeleri, 8+ sayfa OCR Undo, Form XObject geçmişi ve bütçeli `UiDispatcher` |
| **v3.3.2** | 2026-12-16 | **Tablo → Excel Hata Giderimi & Güçlendirme:** `_shared.py` görsel kırpım `NameError` ve boşta bekleyen `UiDispatcher` kilitlenmesi düzeltildi; `0°/90°/180°/270°` döndürülmüş + `CropBox` sayfalarda display-uzayı tablo çıkarımı, güncel Gemini 3.8 AI Vision ve koyu başlık destekli çevrimdışı Piksel-OCR eklendi |
| **v3.3.1** | 2026-12-16 | **Hız Kontrolü (WSOLA) & Sade Kadın Sesi:** Ton bozmayan saf Python `0.8x–2.0x` WSOLA konuşma hızlandırma/yavaşlatma, yalnızca doğal kadın sesi seçimi ve gereksiz indirme butonunun kaldırılması |
| **v3.3.0** | 2026-12-16 | **Doğal Ses & Görsel Tablo → Excel:** Gemini Studio + 1-tık Piper Çevrimdışı Nöral Kadın/Erkek TR+EN sesler, `Dil` seçici, WinMM aktörü ile anlık Başlat/Duraklat/Durdur ve **ekran görüntüsü/raster PDF tablolarından** AI Vision + Piksel-OCR ile Excel çıkarma |
| **v3.2.2** | 2026-12-16 | **Güncelleme Döngüsü Düzeltmesi:** Kurulu EXE (`v2.2.x` / `v2.3.0`) içinde bulunmayan `wave` bağımlılığı saf `struct` koduna geçirildi; EXE modül uyumluluk koruması ile tek tıkta kalıcı güncelleme |
| **v3.2.1** | 2026-12-15 | **Akıcılık & UX Düzeltmeleri:** Paragraf birleştirmeli akıcı TR/EN sesli okuma (lookahead + WAV kırpma + çift dil), Ekran Kırp gibi alan seçmeli **Tablo → Excel** ve **Normal Tema** geri dönüş butonu/toggle |
| **v3.2.0** | 2026-12-15 | **Üretkenlik & Erişilebilirlik Gücü:** Tek tıkla PDF Tablosu → Excel (`.xlsx`)/.CSV çıkarma, Üstbilgi/Altbilgi & Sayfa Numarası, Windows yerleşik Sesli Okuma (TTS), Mesafe/Çevre/Alan Ölçüm araçları, Tam Koyu/Beyaz tema ve çoklu sekme oturumu geri yükleme |
| **v3.1.1** | 2026-12-15 | Uygulama içi Güncelleme Merkezi'ne **Sürüm Geçmişi** sekmesi, uzak `release_history` senkronizasyonu ve GitHub `README.md` / `CHANGELOG.md` sürüm günlüğü |
| **v3.1.0** | 2026-12-15 | **Ofis & Resmî Güç:** AcroForm form doldurma, şeffaf el yazısı imzası & Türkçe kaşe/logo (boyutlandırma + 4 rotasyon), 300 DPI Snapshot, kalıcı Sansürleme (Redaction), Flatten & Meta Veri Temizliği |
| **v3.0.0** | 2026-12-14 | Birleşik Global `Ctrl+Z` / `Ctrl+Y`, okuma oturumu ve son dosyalar hafızası, şifreli PDF desteği, Single-Instance sekme açma ve 6 modüllü `reader/` mimarisi |
| **v2.3.0** | 2026-12-14 | WinRT OCR yenilemesi (220 DPI kontrast + otomatik yön algılama), Araçlar penceresi ön odak/otomatik PDF yükleme, net 4x LANCZOS görev çubuğu ikonu |
| **v2.2.2** | 2026-12-13 | Alt durum çubuğu `Design by EA and Antigravity` imzası ve canlı uzaktan güncelleme doğrulaması |
| **v2.2.1** | 2026-12-13 | Açılır **Dosya** menüsü, duyarlı (responsive) ikonlu şerit düzeni ve GitHub uzaktan güncelleme sistemi |
| **v2.2.0** | 2026-12-13 | Sekmeli şerit arayüz, çoklu PDF sekmeleri, doğrudan metin düzenleme, şekiller/oklar, OCR, JPG/PNG dönüştürücü, Hibrit AI çeviri ve tek tıkla Windows kurulumu |

---

## Geliştiriciler İçin

```powershell
python main.py
```

Yeni sürüm paketi üretmek ve GitHub + sürüm günlüğünü güncellemek için:

```powershell
python guncelleme_yayinla.py --version 3.5.1 --notes "..." --push
```
