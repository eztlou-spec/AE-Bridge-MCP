# AE Bridge MCP

**Bağlan. Tasarla. Otomatikleştir.**
Yapay zekâ asistanlarını (Claude, Codex, Gemini/Antigravity, Cursor, Windsurf, Copilot…) tasarım ve
mühendislik uygulamalarına — önce **Autodesk Revit**'e — doğrudan bağlayan bir
[Model Context Protocol](https://modelcontextprotocol.io) sunucusu.

Kurucu: Mimar **Ahmed Eztlou** · <https://ahmedeztlou.com>

## Kurulum (iki komut)

```powershell
uv tool install git+https://github.com/eztlou-spec/AE-Bridge-MCP.git
ae-bridge setup
```

`ae-bridge setup`; kurulu uygulamaları ve sürümlerini, yapay zekâ asistanlarını bulur, Revit eklentisini
kurar, AE Bridge'i her asistana kaydeder (mevcut ayarları korur ve yedek alır), bağlantıları test eder
ve yeniden başlatılması gerekenleri söyler. Ardından Revit'i açın, bir kez **Always Load**'a tıklayın ve
asistanınıza sorun: *"AE Bridge'in Revit bağlantısını kontrol et."*

Programlama bilmiyor musunuz? [Tek komutluk kurulum metnini](../../prompts/install-prompt.md) (Türkçe bölüm)
asistanınıza yapıştırın.

## Güncel durum

| Entegrasyon | Durum |
|---|---|
| **Revit 2026** | **Test edildi** – gerçek Revit üzerinde gerçek MCP oturumuyla ([test raporu](../test-report.md)) |
| Revit 2025 | Deneysel (canlı test edilmedi) |
| Revit 2023/2024 | Deneysel (.NET Framework 4.8, canlı test edilmedi) |
| AutoCAD 2025/2026 ve tabanlı ürünler (Architecture, MEP, Electrical, Civil 3D, Plant 3D, Advance Steel) | **Deneysel** (v0.2.0.dev0). Eklenti Autodesk'in resmi başvuru derlemeleriyle hatasız derleniyor ancak **henüz AutoCAD içinde çalıştırılmadı**. Yalnızca genel çizim araçları |
| 3ds Max 2023+, Maya 2023+, Fusion | **Deneysel**. Resmi Python API'lerine göre yazıldı, **henüz çalıştırılmadı** |
| Inventor, Robot Structural Analysis | **Deneysel**. Resmi COM otomasyonu (eklentisiz), **henüz çalıştırılmadı** |
| Navisworks, Forma, ACC, InfraWorks, ReCap, Dynamo | Planlandı. Nedenleri [uygulamalar](../applications.md) sayfasında |

## Revit'te neler yapılabilir

* **İnceleme**: belgeler, seçim, kategori/kata göre elemanlar, parametreler, tipler, katlar, görünüşler, mahaller, malzemeler.
* **Oluşturma**: kat, aks, duvar (**katmanlı duvar tipleri** dahil), döşeme, asma tavan, çatı, kapı ve pencere (duvara otomatik), mobilya/kolon/her aile, kiriş, duvar temeli, mahal, malzeme, plan/kesit/3B görünüş, pafta ve çizelge.
* **Analiz**: metraj (adet, uzunluk, alan, hacim) ve model denetimi.
* **Dışa aktarma**: DWG, IFC, PNG.
* **Güvenlik**: hep-ya-hiç toplu işlem, geri alma, yedekleme, silmeden önce açık onay, salt-okunur mod, sınırlı dışa aktarma klasörleri, denetim kaydı.

Birimler: her araç `units` = m / cm / mm / ft / in alır (varsayılan metre). Türkçe, İngilizce veya Arapça yazabilirsiniz.

## Sorun giderme

Önce `ae-bridge doctor` çalıştırın; ayrıntılar [troubleshooting.md](../troubleshooting.md).

## Lisans

MIT. Autodesk ve Revit, Autodesk, Inc.'in ticari markalarıdır; bu proje Autodesk ile bağlantılı değildir.
