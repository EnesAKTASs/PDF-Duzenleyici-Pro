# Sürüm Geçmişi (Changelog)

**PDF Düzenleyici Pro** için tüm sürümlerde yapılan yenilikler ve iyileştirmeler aşağıda listelenmiştir.
Uygulama içinden **Güncelle** butonuna basarak bu yenilikleri tek tıkla indirebilirsiniz.

## v3.9.0 — Yapay Zekâ Faz 1: Kaynaklı PDF ile Sohbet, Map-Reduce Belge Özeti, Seçili Metin AI Menüsü & Karşılaştırma AI Yorumu (2026-12-26)

- Özel 'Yapay Zekâ' Şerit Sekmesi & 4x Yüksek-DPI İkonlar: Tüm AI araçları (PDF ile Sohbet, Belge Özeti, Sayfa/Bölüm Özeti, Basitleştir, Akademik Açıkla, Maddelere Böl, Terim Çıkar, AI Çevir, El Yazısı OCR ve Karşılaştırma AI Yorum) tek bir temiz sekmede toplandı; Giriş şeridine hızlı AI Sohbet kısayolu eklendi.
- Sağ Panel 'AI Sohbet' — Kaynak Atıflı ([S.N]) Çoklu Belge RAG Asistanı: Saf Python Türkçe-uyumlu BM25 arama motoruyla (ek kütüphane olmadan) 1.000+ sayfalık PDF'lerle ve 'Açık Sekmeler' modunda birden çok belgeyle aynı anda sohbet edin. Tıklanabilir [S.N] ve [belge.pdf • S.N] atıfları ilgili sekmeye/sayfaya atlayıp alıntıyı vurgular; sohbet geçmişi belge bazında SQLite'da saklanır, tek tıkla kopyalanabilir, sesli dinlenebilir veya nota eklenebilir.
- AI Belge, Sayfa Aralığı & İçindekiler Bölümü Özeti: Yönetici Özeti, Kısa Maddeler, Çalışma & Kavramlar ve Tarih/Sayı/Kararlar biçimlerinde streaming özetleme; uzun PDF'ler için otomatik map-reduce dilimleme, işlem öncesi token/gizlilik şeridi (Bulut / Yerel Ollama), sol İçindekiler ağacına sağ tık 'Bu Bölümü AI ile Özetle', 'Sesli Özet Dinle' ve .md dışa aktarma.
- Seçili Metin 'AI ▾' Menüsü & İki PDF Karşılaştırma AI Yorumu: Seçim çubuğuna Basitleştir, Akademik Açıkla, Madde Madde Çıkar, Anahtar Terimleri Çıkar (toplu Belge Sözlüğü'ne ekleme) ve AI Sohbet'e gönder aksiyonları eklendi; çeviri balonuna Sesli Oku ve Sohbete Aktar butonları bağlandı; İki PDF Karşılaştırma penceresine '✨ AI Yorumla' risk/değişiklik analizi ve [S.N] sayfa zıplaması eklendi.

## v3.8.0 — AES-256 PDF Şifreleme, İki PDF Karşılaştırma, Masaüstü İlk Sayfa Önizlemesi, Sayfalar Arası Seçim & Derin Optimizasyon (2026-12-26)

- PDF Şifreleme & Parola Kaldırma (AES-256): Dosya menüsü, Form & İmza şeridi ve Araçlar → Şifrele / Kaldır sekmesiyle PDF'lere 256-bit AES açılış parolası ve yazdırma/kopyalama/düzenleme izin kısıtlamaları ekleme veya mevcut parola/kısıtlamaları atomik kayıtla kaldırma özelliği eklendi.
- İki PDF Karşılaştırma (Görsel & Metin Farkları — Ctrl+Shift+D): İki PDF sürümünü yan yana senkronize kaydırma, kırmızı/yeşil piksel fark vurgusu, üst üste bindirme (overlay) görünümü, Önceki/Sonraki Fark gezgini, renkli satır bazlı metin farkları ve Markdown/TXT rapor çıktısıyla karşılaştırma penceresi eklendi.
- Windows Masaüstü & Dosya Gezgini İlk Sayfa Önizlemesi: Yerel 64-bit Windows Shell IThumbnailProvider bileşeni (PdfProThumbProvider.dll, DllHost.exe izole süreci) ile masaüstü ve klasörlerdeki PDF dosyalarının ilk sayfası sağ alt köşede küçük uygulama rozetiyle birlikte canlı küçük resim olarak gösterilir.
- Sayfalar Arası Kesintisiz Metin Seçimi & Ultra-Net 1024px Uygulama İkonu: Sürekli kaydırma modunda sayfalar arası sürükleme, basılı tutarken tekerlekle seçim uzatma, Shift+Tık ile çok sayfalı seçim genişletme, kaydırma ve yakınlaştırmada seçimi koruma ve sayfa sonu tireli kelimeleri akıllı birleştirme eklendi; uygulama logosu 2048px süper-örneklemeli 1024×1024 PNG ve 9 katmanlı (16–256px) keskin ICO olarak yenilendi.
- Derin Hata & Optimizasyon Paketi: Taranmış/JPEG sayfalarda piksel sansürleme (Redaction) sonrası Ctrl+Z ile orijinal görüntü akışını birebir geri yükleme (Image/Form XObject raw stream), çoklu sekmede pasif metin/projeksiyon önbellek budaması, çevrimdışı tek karakterli tablo hücreleri için çapa destekli OCR kurtarma, dosya tutamacı güvenliği ve Tam Koyu tema iyileştirmeleri uygulandı.

## v3.7.3 — Varsayılan Sürekli Kaydırma, Büyütülmüş Alt Bar, Kapalı Gezinme Başlıkları & Zarif Ok Başları (2026-12-25)

- Varsayılan Sürekli Kayan Sayfa Modu: Uygulama ve yeni açılan PDF belgeleri artık otomatik olarak Sürekli Kayan Sayfalar (continuous + genişliğe sığdır) modunda açılır (önceden kaydedilmiş belge oturumu tercihleri korunmaya devam eder).
- Büyütülmüş Alt Sayfa & Yakınlaştırma Çubuğu: Sağ alttaki sayfa numarası, döndürme, görünüm modu ve yakınlaştırma kontrollerinin ikonları (22×22 keskin 4x DPI) ve yazı puntoları büyütülerek okunaklılık artırıldı.
- Kapalı (Collapsed) Başlayan Gezinme İçindekiler Ağacı: Gezinme panelindeki tüm başlıklar artık kapalı şekilde açılır; kullanıcı yalnızca istediği başlığı genişletebilir veya sağ üstteki ▸/▾ düğmesiyle tümünü açıp kapatabilir.
- Orantılı ve Zarif Ok Başları: Açık ok, dolgulu üçgen ok ve çift yönlü ok anotasyonlarında PyMuPDF'nin aşırı büyük varsayılan ok başları yerine çizgi kalınlığıyla dengeli, yaklaşık 3 kat daha kompakt vektör ok ucu görünümü (/AP/N), kesikli çizgide sağlam ok ucu ve uyumlu canlı çizim önizlemesi eklendi.

## v3.7.2 — 1.225+ Sayfalık Büyük PDF Sanallaştırması, İkon Karışması Düzeltmesi & Sayfa Önizleme İyileştirmeleri (2026-12-25)

- Sanallaştırılmış (Virtualized) Görsel Sayfa Düzenleme: 1.225 sayfalık 29 MB gibi büyük PDF'lerde 13.475 alt widget (HWND) oluşturarak Windows'un 10.000 handle sınırını aşıp ikonların kaybolmasına ve uygulamanın donmasına neden olan mimari tek bir tk.Canvas üzerinde çalışan gerçek sanallaştırmaya geçirildi. Artık yalnızca ekranda görünen satırlar çizilir; görünür-öncelikli arka plan küçük resim işçisi ve LRU önbellek (220 PIL / 120 PhotoImage) sayesinde binlerce sayfa anında açılır ve akıcı kaydırılır.
- İkon Önbelleği Çakışması (id Geri Dönüşümü) Düzeltildi: v3.7.1'de master_cache[id(img)] adres geri dönüşümü yüzünden Sürekli Kayan Sayfalar (mode_continuous) dahil 10 ikonun (rotate, translate, shape_rect, fit_page, file_menu, tab_view, clean_meta, measure_perim, measure_area) yanlış görselle değişmesi sorunu giderildi; tüm ikonlar 4x süper-örneklemeli gerçek şekillerine kavuşturuldu.
- Uygulama İçi Küçük Resim Önizleme İyileştirmesi: Sol Gezinme → Sayfalar panelinde kaydırma çubuğu (scrollbar) sürüklendiğinde yeni sayfa gruplarının yüklenmesi ve ilk sayfa önizlemesinin yatay ortalanması iyileştirildi. (Not: Windows Masaüstü/Dosya Gezgini .pdf simgelerinde ilk sayfa önizlemesi sistemde PDF IThumbnailProvider DLL'i olmadığından yerel C++/COM eki veya PowerToys gerektirir.)

## v3.7.1 — Araçlar Penceresi Anlık Açılış/Kapanış, 4x Yüksek-DPI Net İkonlar & Koyu Tema / Kararlılık Paketi (2026-12-18)

- Araçlar Penceresi Anlık Açılış ve Kapanış Optimizasyonu: Beş sekmenin açılışta topluca kurulması yerine gecikmeli (lazy) sekme yüklemeye geçildi (~3.5x hızlı ilk açılış); pencere kapatıldığında binlerce kart widget'ını yıkıp arayüzü dondurmak yerine <1 ms'de sıcak gizleme (withdraw) ve sonraki tıklamada anlık açılış sağlandı. Görsel Sayfa Düzenleme'ye parça parça (chunked) hızlı önizleme akışı, yerinde kart widget geri dönüşümü, paylaşımlı hafif ipucu (tooltip) yöneticisi ve hassas touchpad kaydırma desteği eklendi.
- 4x Süper-Örneklemeli Yüksek-DPI Üst Bar & Şerit İkonları: Tüm araç çubuğu ve şerit ikonları 256×256 tuvalde 4x anti-aliasing ile çizilip 128×128 ana görsel (light + dark) üzerinden Windows ekran ölçeğine (100%–200% DPI) bulanıklık olmadan doğrudan örneklenecek şekilde yenilendi; pencere ikonu PhotoImage önbelleğiyle hızlandırıldı.
- Koyu Tema, Bellek Sızıntısı & Çoklu Sekme Hata Düzeltmeleri: Tam Koyu temada AI Ayarları, Güncelleme Merkezi, Sağ Çalışma Paneli kartları, Bul düğmesi, Dönüştürücü ve Filigran kutularındaki okunaksız beyaz zemin hataları giderildi; Single-Instance IPC zamanlayıcısının _startup_jobs biriktirme sızıntısı ve kapanış .after yarışları temizlendi; El Yazısı OCR penceresine sekme değiştirildiğinde yanlış PDF'e yazmayı önleyen kaynak sekme kilidi ve Birleştir/Küçült/Filigran işlemlerine atomik dosya kaydı eklendi.

## v3.7.0 — Yapay Zekâ Destekli El Yazısı Notları → Düz Metin (OCR) & Aranabilir PDF Katmanı (2026-12-18)

- El Yazısı Notları Mevcut AI Anahtarınızla Düz Metne Çevirme: Giriş → Yapay Zekâ, Yorum & Not → Metin Tanıma, Çizim & Şekil → Düzenle, sağ tık menüsü ve Ctrl+Shift+H ile taranmış/fotoğraf el yazısı notları veya PDF kalem (Ink) çizimlerini dikdörtgen seçerek ya da sayfa/aralık halinde okuma desteği eklendi.
- Üç Okuma Biçimi & Akıllı AI Motoru: Birebir Çevir, Düzenli Notlar (İmlâ/Paragraf toparlama) ve Madde Madde Çalışma Özeti seçenekleri; Gemini, OpenAI, Anthropic Claude, OpenAI-uyumlu ve yerel Ollama ayarlarındaki mevcut DPAPI korumalı anahtarı ve ortak run_ai_vision altyapısını kullanır.
- Tek Tıkla 6 Çıktı Aksiyonu: Tanınan düzenlenebilir düz metni panoya kopyalama, doğrudan sayfaya beyaz Metin Kutusu veya Yapışkan Not olarak yerleştirme (Ctrl+Z destekli), Sağ Çalışma Notları'na ekleme, .txt/.md dışa aktarma ve Ctrl+F ile aranabilir görünmez Türkçe Unicode metin katmanı olarak PDF'e gömme özellikleri sunuldu.

## v3.6.0 — Görsel Sayfa Aralığı Seçimi & Ayrıştırma + Kablolu/Ağ Yazıcılarına Tam Yazdırma (Ctrl+P) (2026-12-18)

- Görsel Sayfa Düzenle — Akıllı Sayfa Aralığı & Toplu Ayırma: '450-460' veya '1-3, 8' gibi aralık girişi (Enter), Ctrl+A (tümünü seç), ESC (seçimi temizle), Tersini Seç, ✂ Seçilenleri Bırak (seçili sayfalar hariç tümünü tek tıkla silme) ve 📤 Seçilenleri Ayır (çalışma alanını bozmadan seçili sayfaları ayrı PDF olarak kaydetme) eklendi; kaydetme akışı atomik geçici dosya korumasıyla güçlendirildi.
- Yerel/USB, Ağ & Sanal PDF Yazıcılarına Tam Yazdırma (Ctrl+P): Dosya menüsü, Giriş → Araçlar şeridi ve Sade tek satır moduna Yazdır (Ctrl+P) düğmesi eklendi. Saf Windows WinSpool + GDI motoru kablolu/USB ve ağ/Wi-Fi yazıcılarını otomatik listeler, sürücü tercihlerini (DEVMODE) açar ve Microsoft Print to PDF için doğrudan çıktı dosyası sorar.
- Canlı Baskı Önizlemeli Yazdır Penceresi: Tümü / Geçerli / Özel Aralık + Tek-Çift sayfa alt kümesi, Kopya sayısı + Harmanla (yazılım kontrollü güvenli çoklu kopya), Otomatik/Dikey/Yatay kağıt yönlendirmesi, Sığdır / %100 Gerçek Boyut / Büyüğü Küçült ölçekleme, Siyah-Beyaz ve 150/300/600 DPI ayarlarıyla canlı A4 baskı önizlemesi ve yazdırmayı anında durdurma (AbortDoc) sunuldu.

## v3.5.1 — Görünür Şerit & Araç Grubu Ayırıcı Çizgileri Düzeltmesi (2026-12-18)

- Şerit Grupları Arası Dikey Ayırıcı Çizgi Düzeltmesi: CustomTkinter 1 px genişlikteki ayırıcı çerçevelerinin Windows DPI ölçeklemesinde beyaz zeminle karışıp görünmez kalması sorunu çözüldü; tüm şerit sekmeleri, sade tek satır mod ve üst çubuk ayırıcıları doğrudan yerel tk.Frame (1 px, #BCB8AF / #CBD5E1 / #334155) çizgilerine dönüştürülerek netleştirildi.

## v3.5.0 — Ferah Arka Plan, Şerit Ayırıcılar, Kayan/Sabitlenebilir Panel, Sade Tek Satır Modu & Okunaklı Sekmeler (2026-12-18)

- Daha Ferah Beyaza Yakın Duvar & İnce Grup Ayırıcıları: Klasik tema arka planları ve okuma duvarı (#F7F6F4) sarımsı ekru/bej tonundan arındırılarak beyaza yaklaştırıldı; tüm şerit sekmelerindeki araç grupları arasına net 1 px dikey ayırıcı çizgiler eklendi.
- Kayan / Sabitlenebilir Üst Şerit Paneli (Pin / Auto-Hide): Standart şerit sağ kenarına ve Görünüm sekmesine 📌 Sabitle / Kayan Şerit düğmesi eklendi (kısayol: Ctrl+F1). Sabitlenmediğinde şerit gizlenerek okuma alanını büyütür; sekme adlarına fareyle gelince kayan panel olarak açılır ve fareyi çekince otomatik gizlenir.
- Sade Tek Satır / Standart Görünüm Seçimi & Geniş Belge Sekmeleri: Görünüm sekmesi, Dosya menüsü ve tek tık geçiş butonuyla ilk sürümlerdeki klasik tek satır 'Sade' görünüm geri getirildi (tercih açılışta hatırlanır). Açık PDF sekme çubuğundaki dosya adı puntosu (13 pt) büyütüldü ve pencere genişliğine göre çok daha uzun isim gösterecek şekilde iyileştirildi.

## v3.4.0 — Kapsamlı Güvenlik Sertleştirme, Veri Bütünlüğü, Koordinat/Tarihçe Düzeltmeleri & Kararlılık Paketi (2026-12-17)

- Belge & Kayıt Güvenliği: Sahip parolalı (kısıtlı) PDF şifrelemesinin kayıtta korunması (PDF_ENCRYPT_KEEP), sansür/düzleştirme/metadata temizliğinden sonra artımlı kayıt yerine tam yeniden yazım (secrets purge), atomik Farklı Kaydet ve Windows Single-Instance IPC portu için SO_EXCLUSIVEADDRUSE koruması eklendi.
- Uzaktan Güncelleme & Kimlik Güvenliği: Zorunlu SHA-256 + GitHub Releases digest doğrulaması, 200 MB/2500 dosya ZIP açma ve indirme sınırı, başarısız güncelleme yedeğini koruma, PowerShell tırnak enjeksiyonu düzeltmesi, 3 başarısız açılışta otomatik gömülü sürüme dönen (overlay_boot_state.json) çökme koruması, Windows DPAPI ile API anahtarı şifrelemesi ve uzak HTTP bağlantı engeli eklendi.
- 4 Rotasyon / CropBox / Geçmiş & Eşzamanlılık Düzeltmeleri: 90°/270° görsel kaşe/logo yönelimi, kaligrafi CropBox+rotasyon yerleşimi, döndürülmüş sayfada doğrudan metin font/CSS temizliği ve tam-sayfa tablo taraması, Form XObject geri alma, 8+ sayfalı OCR Undo desteği, OCR sekme yarış durumu giderimi, UiDispatcher bütçeli tahliye ile OCR/TTS PowerShell tam-yol + başlangıç zaman aşımı koruması eklendi.

## v3.3.2 — Tablo → Excel Motoru Derin Hata Giderimi, Rotasyon/CropBox Uyumu & Çevrimdışı OCR İyileştirmesi (2026-12-16)

- Görsel Tablo Çıkarma NameError & UiDispatcher Kilitlenmesi Çözüldü: _shared.py yıldızlı aktarımının (_render_region_for_table_ocr) gizli kalması nedeniyle görsel tabloların hata vermesi ve arka plan analiz işçisinin boşta beklerken (begin_work eksikliği) sonucu arayüze aktaramaması düzeltildi; artık seçim sonrası Tablo Önizleme penceresi 2–3 saniyede güvenilir şekilde açılıyor.
- 4 Rotasyon (0°/90°/180°/270°) & CropBox Tam Uyumu: PyMuPDF'nin döndürülmüş sayfalarda koordinat uyuşmazlığı yarattığı get_text/get_drawings çağrıları display uzayına (rotation_matrix) taşındı; yan veya baş aşağı sayfalardaki tablolar, kısmi satır kırpımları, dış çerçeve içine gömülü çizgisiz tablolar ve bozuk kısmi OCR alt katmanlı görseller hatasız çıkarılıyor.
- Güncel AI Vision & Güçlendirilmiş Çevrimdışı Piksel-OCR: Kullanımdan kalkmış gemini-2.5-flash yedeği yerine gemini-3.8-flash ve gemini-3.5-flash-lite + thinkingBudget optimizasyonu eklendi, koyu zeminli beyaz yazılı tablo başlıkları ters kontrastla çözümlendi ve Tablo Önizleme penceresine açık tanı mesajı + AI Ayarları kısayolu eklendi.

## v3.3.1 — Gerçek Hız Kontrolü (WSOLA) & Sade Doğal Kadın Sesi (2026-12-16)

- Çalışan Gerçekçi Hızlandırma / Yavaşlatma (WSOLA): Ses çubuğundaki 0.8x–2.0x hız seçenekleri artık doğrudan saf Python WSOLA zaman ölçekleme motoruyla ses tonunu bozmadan konuşma hızını anında hızlandırıp yavaşlatıyor; okuma ortasında hız değiştirildiğinde ek API beklemesi olmadan mevcut cümleden hemen uygulanıyor.
- Sade Tek Doğal Kadın Sesi: Kullanıcı geri bildirimi doğrultusunda erkek ses seçenekleri ve nöral ses indirme butonu kaldırıldı; yalnızca gerçekçi doğal kadın sesi (Aoede) bırakıldı (çevrimdışıysa yerel sistem yedeğiyle).

## v3.3.0 — İnsan Doğallığında Çift Dilli Sesli Okuma & Ekran Görüntüsü Tablodan Excel (2026-12-16)

- İnsan Doğallığında Sesli Okuma (TTS) Yeniden İnşası: Varsayılan ses seçiminde robotik Windows sesi yerine varsa Gemini Studio Neural AI insan sesleri (Kadın: Aoede/Kore, Erkek: Charon/Puck/Fenrir) veya açık kaynak Piper Çevrimdışı Nöral ses paketi (TR Kadın: İlkiz, TR Erkek: Fahrettin, EN Kadın: Amy, EN Erkek: Ryan) kullanılır.
- Türkçe / İngilizce Dil Seçici & Tek Tıkla Çevrimdışı Nöral Ses Kurulumu: Üst ses çubuğuna açık 'Dil' (Otomatik / Türkçe / İngilizce) seçimi, sayfa-bağlamlı dil tespiti ve '⬇ Nöral Ses İndir' butonu eklendi.
- Başlat / Duraklat / Durdur Düzeltmesi: Windows WinMM MCI cihazlarının thread-affinity (Hata 263) sorunu tek kalıcı ses aktörüne taşınarak çözüldü; duraklatma, devam etme, ileri/geri atlama ve durdurma anında hatasız çalışır ve okunan cümleyi otomatik ekrana kaydırır.
- Görsel / Ekran Görüntüsü Tablolardan Excel Çıkarma: Metin katmanı olmayan raster resim veya ekran görüntüsü şeklindeki PDF tabloları artık seçildiğinde multimodal AI Vision (yapılandırılmışsa) ve C-hızlı PIL Piksel Izgara + WinRT OCR ile otomatik hücrelere ayrılıp Excel/CSV'ye aktarılır.

## v3.2.2 — Uzaktan Güncelleme Döngüsü Düzeltmesi (Kurulu EXE Uyumluluğu) (2026-12-16)

- Kurulu EXE'de (v2.2.x / v2.3.0 çalışma zamanı) bulunmayan stdlib 'wave' modül bağımlılığı kaldırılarak saf struct tabanlı WAV okuyucu/yazıcıya geçildi; böylece v3.2.x uzaktan güncellemesi artık geri sarma (rollback) olmadan ilk seferde devreye giriyor.
- Güncelleme paketleyicisine (build_release_update_artifacts) kurulu EXE PYZ arşivi ile otomatik modül uyumluluk denetimi ve Windows için temiz bağımsız yeniden başlatma (DETACHED_PROCESS) eklendi.

## v3.2.1 — Akıcı Çift Dilli Sesli Okuma, Alan Seçmeli Tablo → Excel & Normal Tema Geçişi (2026-12-15)

- Daha Akıcı Türkçe & İngilizce Sesli Okuma (TTS): PDF satır kırılımlarını ve tireli kelimeleri otomatik birleştirme, kısaltma/ondalık sayı bölünmesini önleme, cümle dili tespitiyle Türkçe ve İngilizce metinleri ayrı yerel/doğal seslere yönlendirme, WAV sessizlik kırpma, SSML nefes durakları, arka planda sonraki cümleyi önden hazırlama (lookahead prefetch) ve isteğe bağlı Gemini Doğal AI ses desteği eklendi.
- Ekran Kırp Gibi Alan Seçmeli Tablo → Excel: Giriş, Yorumlar/İmza ve sağ tık menüsündeki 'Tablo → Excel' komutu doğrudan çizim-seçim modunu (table_crop) açar; kullanıcının seçtiği dikdörtgen alandaki çizgili/çizgisiz tabloları (geniş başlık satırları dâhil) önizlemeye alıp Excel/CSV'ye aktarır.
- Normal Temaya Dönüş & Tam Arayüz Tema Yenilemesi: Görünüm sekmesine açık 'Normal Tema' (Klasik Krem) butonu eklendi; ayrıca 'Tam Beyaz' veya 'Tam Koyu' butonuna ikinci kez basıldığında tek tıkla Normal temaya dönülmesi ve tüm şerit/alt bar buton renklerinin eksiksiz yenilenmesi sağlandı.

## v3.2.0 — Üretkenlik & Erişilebilirlik Gücü (Tablo → Excel, Üst/Altbilgi, Sesli Okuma, Ölçüm, Tam Koyu/Beyaz Tema) (2026-12-15)

- PDF Tablosundan Tek Tıkla Excel / CSV Çıkarma: Çizgili ve çizgisiz tabloları otomatik algılama veya fareyle tablo bölgesi seçme; harici kütüphane gerektirmeyen biçimli OpenXML (.xlsx), Türkçe uyumlu UTF-8-BOM (.csv) dışa aktarım, TSV pano kopyalama ve önizleme penceresi.
- Üstbilgi / Altbilgi & Sayfa Numarası Ekleme: Sol/Orta/Sağ üstbilgi ve altbilgi alanları; {page}, {total}, {date}, {title} dinamik yer tutucuları, başlangıç numarası, sayfa aralığı ('1-3, 5'), kapak sayfasını atlama, Türkçe TrueType font desteği, 4 sayfa rotasyonu uyumu ve tam Ctrl+Z / Ctrl+Y geri alma.
- Windows Yerleşik Sesli Okuma (TTS): Harici kütüphanesiz WinRT (Microsoft Tolga tr-TR vb.) ve SAPI sesleriyle cümle bazlı sesli okuma; oynat/duraklat/sürdür, okuma hızı, ses seçimi, ileri/geri cümle atlama ve sayfa üzerinde anlık cümle vurgusu.
- Ölçüm Araçları (Mesafe, Çevre, Alan): cm, mm, m, in, pt birimleri ve 1:1–1:500 mimari/mühendislik ölçekleriyle canlı önizlemeli mesafe, çoklu çizgi çevre ve Shoelace alan ölçümü; kalıcı vektör + etiket anotasyonu, Silgi ve Ctrl+Z / Ctrl+Y uyumu.
- Tam Koyu ve Tam Beyaz Tema Eklentisi: Üst şerit, yan paneller, tablar, durum çubuğu ve belge tuvalini bütüncül dönüştüren Tam Koyu, Tam Beyaz ve Klasik Krem temaları ile açılışta seçimi hatırlama.
- Tek Örnek Çalışma & Kaldığın Yeri Hatırlama Yükseltmeleri: Dışarıdan yeni PDF açıldığında mevcut pencereyi Win32 AllowSetForegroundWindow ile öne getirme, sürekli görünüm kaydırma yüzdesini (scroll_frac_y) birebir geri yükleme ve kapanışta açık tüm sekmeleri bir sonraki açılışta kaldığı sayfalarla geri getirme.

## v3.1.1 — Sürüm Geçmişi & Güncelleme Merkezi Geliştirmesi (2026-12-15)

- Uygulama içi Uzaktan Güncelleme Merkezi penceresine tüm geçmiş sürümleri kronolojik olarak listeleyen 'Sürüm Geçmişi' sekmesi eklendi.
- Kurulu sürüm ve varsa yeni çıkacak sürüm rozetlerle ([Kurulu], [Yeni]) işaretlenerek geçmişten bugüne tüm yeniliklerin tek yerden okunması sağlandı.
- update_manifest.json içine uzak sürüm geçmişi (release_history) eklendi; eski sürüm kullanan kullanıcılar da güncellemeyi indirmeden önce tüm sürüm notlarını görebilir.
- GitHub deposuna kapsamlı README.md ve CHANGELOG.md sürüm günlüğü eklendi; guncelleme_yayinla.py aracı her yeni sürümde bu dosyaları otomatik günceller.

## v3.1.0 — Ofis & Resmî Güç (Form, İmza, Kaşe, Snapshot, Sansür) (2026-12-15)

- Etkileşimli PDF Form Doldurma (AcroForm): Metin, onay kutusu (CheckBox), radyo düğmesi ve açılır liste (ComboBox/ListBox) alanlarını algılama, 'Form Doldur' modu vurgusu ve Ctrl+Z / Ctrl+Y destekli yerinde düzenleme.
- Şeffaf El Yazısı İmzası: İmza Defteri üzerinden siyah/lacivert/kırmızı imza çizme veya kâğıda atılmış tarama/fotoğraf imzanın arka planını otomatik temizleyip kalıcı şeffaf PNG olarak kaydetme.
- Türkçe Resmî Kaşeler ve Görsel/Logo Ekleme: ONAYLANDI, TASLAK, GİZLİ, KOPYA, İNCELENDİ, ACİL, ÖDENDİ kaşeleri ile tarihli özel damgalar ve PNG/JPG/BMP/WEBP logoları 4 sayfa rotasyonunda (0°/90°/180°/270°) dik yerleştirme, sürükleyip taşıma ve sağ-alt köşeden boyutlandırma.
- 300 DPI Bölge Kırpma (Snapshot): Seçilen belge alanını 300 DPI netliğinde kesip doğrudan Windows panosuna kopyalama ve önizleme çubuğundan tek tıkla PNG olarak kaydetme.
- Kalıcı Sansürleme (Redaction), Düzleştirme (Flatten) & Meta Veri Temizliği: Altındaki metin ve görsel piksellerini kalıcı yok eden sansürleme (bölgesel kutu veya seçim çubuğundan ⬛ Sansür), form/imza/notları sayfa içeriğine kalıcı gömen Tümünü Düzleştir aracı (çok sayfalı Ctrl+Z/Y destekli) ve belge meta verilerini silme.

## v3.0.0 — Temel Altyapı & Akıcılık (2026-12-14)

- Birleşik Global Geri Al / Yinele (Ctrl+Z / Ctrl+Y): Kalem çizimleri, geometrik şekiller, vurgu/altını çiz, yapışkan not, metin kutusu, silgi, sayfa döndürme ve metin düzenleme işlemleri için tek ortak geçmiş yığını eklendi.
- Okuma Oturumu & Son Açılan Dosyalar: Tüm PDF sekmelerinde kalınan sayfa, yakınlaştırma ve okuma temasını hatırlama; Dosya menüsünde Son Açılan Dosyalar listesi eklendi.
- Şifreli PDF Desteği: Parolalı PDF belgelerini maskeli şifre penceresiyle açma ve Ctrl+S kaydında şifrelemeyi koruyarak kaydetme sağlandı.
- Tek Örnek Çalışma (Single-Instance IPC): Dışarıdan yeni bir PDF açıldığında ikinci pencere yerine açık uygulamanın içinde yeni sekmede açılması sağlandı.
- Hızlandırma & Modüler Mimari: Matris tabanlı hızlı küçük resim üretimi, sayfa düzenleme önbelleği ve 6 parçalı yeni pdf_editor/ui/reader/ modüler yapısı kuruldu.

## v2.3.0 — OCR Yenilemesi, Araçlar & Net Görev Çubuğu İkonu (2026-12-14)

- WinRT OCR Motoru Baştan Aşağı İyileştirildi: Parantez/UTF-8 rawdict çökme hatası giderildi; 220 DPI kontrast artırma, ters/yan taranmış sayfalar için otomatik yön algılama ve tek satır/karakter seçimi eklendi.
- Araçlar Penceresi İyileştirmesi: Araçlar penceresinin her zaman en önde açılması ve okuyucuda açık PDF varsa Görsel Sayfa Düzenleme sekmesine otomatik yüklenmesi sağlandı.
- Yüksek Çözünürlüklü İkon: 4x LANCZOS çoklu çözünürlüklü app_logo.ico üretimi ile Windows görev çubuğu ikonu keskinleştirildi.

## v2.2.2 — Durum Çubuğu Güncellemesi (2026-12-13)

- Alt durum çubuğuna soluk 'Design by EA and Antigravity' imzası eklendi ve uzaktan güncelleme akışı canlı test edildi.

## v2.2.1 — Dosya Açılır Menüsü, Duyarlı Şerit & GitHub Güncelleme Altyapısı (2026-12-13)

- Dosya Menüsü: Aç, Kaydet ve Farklı Kaydet işlemleri sol üstteki aşağı doğru genişleyen Dosya açılır menüsünde toplandı.
- Duyarlı İkonlu Şerit (Ribbon): Dar pencerelerde sekmelerin birbirine girmesini önleyen otomatik taşma düzeni ve ikonlu sekme başlıkları eklendi.
- GitHub Uzaktan Güncelleme Altyapısı: EnesAKTASs/PDF-Duzenleyici-Pro deposu üzerinden ~250 KB'lık hızlı kod katmanı ve SHA-256 doğrulamalı tek tıkla güncelleme akışı kuruldu.

## v2.2.0 — Klasik Sekmeli Arayüz, Çalışma Paneli, Araçlar & AI Çeviri (2026-12-13)

- Modern Şerit Üst Menü & Çoklu Sekme: Giriş, Yorum & Not, Çizim & Şekil ve Görünüm sekmeleri, çoklu PDF sekmeleri ve sağ alt gezinme/sayfa döndürme kontrolleri eklendi.
- Çizim, Not & Doğrudan Metin Düzenleme: Geometrik şekiller, ok çeşitleri, kaligrafi kalem ucu, kenardan sürüklenebilir/boyutlandırılabilir Metin Kutusu, modern Yapışkan Not, tıklanabilir içindekiler/web bağlantıları ve orijinal font algılamalı Doğrudan Metin Düzenleme eklendi.
- Çalışma Paneli & OCR / Dönüştürücü Araçları: Kişisel Çalışma Not Defteri dışa aktarma, Windows yerleşik OCR ile taranmış PDF metinleştirme, PDF Birleştirme/Sıkıştırma/Filigran/Sayfa Düzenleme, Office ↔ PDF ve JPG/JPEG/PNG ↔ PDF dönüştürücü araçları eklendi.
- Hibrit Yapay Zekâ Çeviri & Kurulum: Seçili metinde anlık çeviri balonu ve vurgula/altını çiz/üstü çizili hızlı aksiyonlar, Google Gemini / OpenAI uyumlu / yerel Ollama desteği, SQLite önbelleği ve tek tıkla Windows kurulum sihirbazı (.exe) hazırlandı.
