# One-prompt installation

Copy **one** of the blocks below into an AI assistant that can run commands on your computer
(Claude Code, Claude Desktop with a terminal tool, Codex, Gemini CLI, Antigravity, Cursor, Windsurf,
Copilot agent mode). The assistant runs the commands in a terminal for you.

- Official repository: https://github.com/eztlou-spec/AE-Bridge-MCP
- The prompt installs the tested release **v0.1.0** (Revit 2025/2026). The `git+https://…@v0.1.0` line is a
  command for `uv`, not a web page, so opening it in a browser shows "Not Found".

## English

```text
Set up AE Bridge MCP on this Windows computer to connect my engineering applications with AI. I am not a programmer, so run every step yourself and explain in simple words.

1. If the `uv` command is missing, ask me first, then install it with:
   winget install --id astral-sh.uv -e --scope user
2. Install AE Bridge (pinned to the tested release):
   uv tool install git+https://github.com/eztlou-spec/AE-Bridge-MCP.git@v0.1.0
   then run: uv tool update-shell
3. Make sure Revit is closed (ask me to close it if it is open), then run:
   ae-bridge setup
   If the command is not found yet, use the full path: %USERPROFILE%\.local\bin\ae-bridge.exe
4. Show me which design applications and AI assistants were detected, what was installed and configured, and every line marked [FAIL] or [WARN].
5. Ask me to open Revit and click "Always Load" when it asks about the AE Bridge add-in. When I confirm, run:
   ae-bridge test
6. Report the real status of each connection: what works, what does not, and why. Never claim a connection works unless the test confirms it.
7. Tell me which applications need to be restarted, including this AI assistant so it can load the new tools.

Preserve my existing settings and project files, do not change anything else, and do not upload any of my files anywhere.

AE Bridge MCP — Connect. Design. Automate.
```

## العربية

```text
ثبّت AE Bridge MCP وأعدّه على جهاز Windows هذا لربط برامجي الهندسية بالذكاء الاصطناعي. أنا لست مبرمجاً، لذا نفّذ كل خطوة بنفسك واشرح لي بكلمات بسيطة وباللغة العربية.

1. إذا لم يكن الأمر uv موجوداً فاستأذنّي أولاً، ثم ثبّته بالأمر:
   winget install --id astral-sh.uv -e --scope user
2. ثبّت AE Bridge (مثبّتاً على الإصدار المُختبَر):
   uv tool install git+https://github.com/eztlou-spec/AE-Bridge-MCP.git@v0.1.0
   ثم نفّذ: uv tool update-shell
3. تأكد أن Revit مغلق (اطلب مني إغلاقه إن كان مفتوحاً)، ثم نفّذ:
   ae-bridge setup
   إن لم يُعثر على الأمر بعد فاستخدم المسار الكامل: %USERPROFILE%\.local\bin\ae-bridge.exe
4. أخبرني بالبرامج الهندسية ومساعدات الذكاء الاصطناعي التي اكتُشفت، وما الذي ثُبّت وأُعدّ، وكل سطر عليه [FAIL] أو [WARN].
5. اطلب مني فتح Revit والضغط على "Always Load" عندما يسأل عن إضافة AE Bridge. وعندما أؤكد لك نفّذ:
   ae-bridge test
6. أخبرني بالحالة الحقيقية لكل اتصال: ما يعمل، وما لا يعمل، ولماذا. لا تقل إن اتصالاً يعمل ما لم يؤكد الاختبار ذلك.
7. أخبرني بالبرامج التي تحتاج إلى إعادة تشغيل، ومنها هذا المساعد نفسه حتى يحمّل الأدوات الجديدة.

حافظ على إعداداتي وملفات مشاريعي الحالية، ولا تغيّر أي شيء آخر، ولا ترفع أي ملف من ملفاتي إلى أي مكان.

AE Bridge MCP — Connect. Design. Automate.
```

## Türkçe

```text
Mühendislik uygulamalarımı yapay zekâya bağlamak için bu Windows bilgisayara AE Bridge MCP'yi kur ve ayarla. Programcı değilim; her adımı sen yap ve bana basit Türkçe ile açıkla.

1. `uv` komutu yoksa önce bana sor, sonra şu komutla kur:
   winget install --id astral-sh.uv -e --scope user
2. AE Bridge'i kur (test edilmiş sürüme sabitlenmiş):
   uv tool install git+https://github.com/eztlou-spec/AE-Bridge-MCP.git@v0.1.0
   ardından çalıştır: uv tool update-shell
3. Revit'in kapalı olduğundan emin ol (açıksa kapatmamı iste), sonra çalıştır:
   ae-bridge setup
   Komut henüz bulunamazsa tam yolu kullan: %USERPROFILE%\.local\bin\ae-bridge.exe
4. Algılanan tasarım uygulamalarını ve yapay zekâ asistanlarını, nelerin kurulup ayarlandığını ve [FAIL] veya [WARN] ile işaretli her satırı göster.
5. Revit'i açmamı ve AE Bridge eklentisi sorulduğunda "Always Load"a tıklamamı iste. Onayladığımda çalıştır:
   ae-bridge test
6. Her bağlantının gerçek durumunu bildir: ne çalışıyor, ne çalışmıyor ve neden. Test doğrulamadıkça bir bağlantının çalıştığını asla söyleme.
7. Hangi uygulamaların yeniden başlatılması gerektiğini söyle; yeni araçları yükleyebilmesi için bu yapay zekâ asistanı da dahil.

Mevcut ayarlarımı ve proje dosyalarımı koru, başka hiçbir şeyi değiştirme ve dosyalarımı hiçbir yere yükleme.

AE Bridge MCP — Connect. Design. Automate.
```
