# One-prompt installation

Copy **one** of the blocks below into an AI assistant that can run commands on your computer
(Claude Code, Claude Desktop with a terminal tool, Codex, Gemini CLI, Antigravity, Cursor, Windsurf,
Copilot agent mode). Official repository: https://github.com/eztlou-spec/AE-Bridge-MCP

## English

```text
Install and set up AE Bridge MCP on this Windows computer for me. I am not a programmer, so do every step yourself and explain in simple words.
1. If the `uv` command is missing, install it with: winget install --id astral-sh.uv -e --scope user  (ask me before installing).
2. Install AE Bridge: uv tool install git+https://github.com/eztlou-spec/AE-Bridge-MCP.git  then run: uv tool update-shell
3. Make sure Revit is closed (ask me to close it if it is open), then run: ae-bridge setup  (use the full path %USERPROFILE%\.local\bin\ae-bridge.exe if the command is not found yet).
4. Show me which design applications and AI assistants were found, what was installed and configured, and every line marked [FAIL] or [WARN].
5. Ask me to open Revit and click "Always Load" when Revit asks about the AE Bridge add-in. When I say it is open, run: ae-bridge test
6. Tell me clearly which connections work, which do not and why, and any remaining manual step (for example restarting this assistant).
Do not change any other settings and do not upload any of my project files anywhere.
```

## العربية

```text
ثبّت AE Bridge MCP وأعدّه على جهاز Windows هذا. أنا لست مبرمجاً، لذا نفّذ كل خطوة بنفسك واشرح لي بكلمات بسيطة وباللغة العربية.
1. إذا لم يكن الأمر uv موجوداً فثبّته بالأمر: winget install --id astral-sh.uv -e --scope user  (استأذنّي قبل التثبيت).
2. ثبّت AE Bridge: uv tool install git+https://github.com/eztlou-spec/AE-Bridge-MCP.git  ثم نفّذ: uv tool update-shell
3. تأكد أن Revit مغلق (اطلب مني إغلاقه إن كان مفتوحاً)، ثم نفّذ: ae-bridge setup  (استخدم المسار الكامل ‎%USERPROFILE%\.local\bin\ae-bridge.exe إن لم يُعثر على الأمر بعد).
4. أخبرني بالبرامج الهندسية ومساعدات الذكاء الاصطناعي التي وُجدت، وما الذي ثُبّت وأُعدّ، وكل سطر عليه [FAIL] أو [WARN].
5. اطلب مني فتح Revit والضغط على "Always Load" عندما يسأل عن إضافة AE Bridge. وعندما أخبرك أنه مفتوح نفّذ: ae-bridge test
6. أخبرني بوضوح أي الاتصالات تعمل وأيها لا يعمل ولماذا، وأي خطوة يدوية متبقية (مثل إعادة تشغيل هذا المساعد).
لا تغيّر أي إعدادات أخرى ولا ترفع أي ملف من ملفات مشاريعي إلى أي مكان.
```

## Türkçe

```text
Bu Windows bilgisayara AE Bridge MCP'yi kur ve ayarla. Programcı değilim; her adımı sen yap ve bana basit Türkçe ile açıkla.
1. `uv` komutu yoksa şu komutla kur: winget install --id astral-sh.uv -e --scope user  (kurmadan önce bana sor).
2. AE Bridge'i kur: uv tool install git+https://github.com/eztlou-spec/AE-Bridge-MCP.git  ardından: uv tool update-shell
3. Revit'in kapalı olduğundan emin ol (açıksa kapatmamı iste), sonra çalıştır: ae-bridge setup  (komut bulunamazsa tam yolu kullan: %USERPROFILE%\.local\bin\ae-bridge.exe).
4. Bulunan tasarım uygulamalarını ve yapay zekâ asistanlarını, nelerin kurulup ayarlandığını ve [FAIL] veya [WARN] ile işaretli her satırı göster.
5. Revit'i açmamı ve AE Bridge eklentisi sorulduğunda "Always Load"a tıklamamı iste. Açık olduğunu söylediğimde çalıştır: ae-bridge test
6. Hangi bağlantıların çalıştığını, hangilerinin çalışmadığını ve nedenini, kalan elle yapılacak adımları (örneğin bu asistanı yeniden başlatmak) açıkça söyle.
Başka hiçbir ayarı değiştirme ve proje dosyalarımı hiçbir yere yükleme.
```
