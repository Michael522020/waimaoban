<div dir="rtl">

# Waimaoban (外贸伴)

[English](README.md) · [简体中文](README.zh-CN.md) · [繁體中文](README.zh-TW.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [Deutsch](README.de.md) · [Français](README.fr.md) · [Español](README.es.md) · [Português](README.pt-BR.md) · **العربية**

[![CI](https://github.com/Michael522020/waimaoban/actions/workflows/ci.yml/badge.svg)](https://github.com/Michael522020/waimaoban/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

مساعد محلي للتجارة الخارجية والتجارة الإلكترونية العابرة للحدود. تبقى بيانات أعمالك في خادم MySQL الخاص بك، ولا يخرج من الجهاز سوى نداءات النماذج.

## البدء السريع

1. ثبّت Python 3.12 و**MySQL 8.0**، وأنشئ قاعدة بيانات فارغة (مثل `waimaoban`).
2. نفّذ `uv sync` داخل مجلد المشروع.
3. اضبط اتصال قاعدة البيانات عبر متغيرات البيئة، أو في `~/.waimaoban/config.json`:

   ```bash
   export WAIMAOBAN_MYSQL_HOST=127.0.0.1
   export WAIMAOBAN_MYSQL_PORT=3306
   export WAIMAOBAN_MYSQL_USER=root
   export WAIMAOBAN_MYSQL_PASSWORD=your-password
   export WAIMAOBAN_MYSQL_DATABASE=waimaoban
   ```

4. أنشئ حساب المدير: `uv run waimaoban init`.
5. شغّله: `uv run waimaoban run`، ثم افتح `http://127.0.0.1:8088` في المتصفح.
6. في صفحة **النماذج**، سجّل خدمة متوافقة مع OpenAI أو نموذج Ollama محلي، ثم أنشئ خبيرًا وابدأ المحادثة.

تُحفظ مفاتيح API في `secrets/` داخل مجلد البيانات أو في ملف `.env` بجذر المشروع. لا تُرفع إلى المستودع أبدًا. وكذلك كلمة مرور قاعدة البيانات: لا تكتبها في الشيفرة.

## البنية المعمارية

```mermaid
graph LR
    server[تجميع الخدمة] --> api[واجهة الويب]
    server --> agent[بيئة تشغيل الخبراء]
    server --> channels[محوّلات القنوات]
    server --> cron[المجدول]
    agent --> llm[النماذج]
    agent --> tools[الأدوات والموافقات]
    agent --> kb[قاعدة المعرفة]
    cron --> agent
    channels --> agent
```

تمرّ واجهة الويب والمجدول عبر بيئة تشغيل الخبراء نفسها. Telegram وWeChat مجرد واجهات محوّل فقط، دون إنشاء اتصال حقيقي. نتيجة المهمة المجدولة تظهر في قائمة الإشعارات بصفحة **المجدول**.

## الأوامر

- `waimaoban init` — إنشاء مجلد البيانات وقاعدة البيانات والمدير.
- `waimaoban run` — تشغيل واجهة الويب والمجدول ومحوّلات القنوات.
- `waimaoban backup` — حزم مجلد البيانات في أرشيف بطابع زمني (دون البيئة الافتراضية).
- `waimaoban restore backup.zip` — الاستعادة من أرشيف. تُرفض الأرشيفات من إصدار أحدث غير معروف.

مجلد البيانات الافتراضي هو `~/.waimaoban`. ويمكن تغييره بمتغير `WAIMAOBAN_DATA_DIR`.

## التجارة الخارجية والعابرة للحدود

- تتضمن الخبراء شخصيات جاهزة للتجارة الخارجية والعابرة للحدود.
- **فحص المستندات** يطابق خطاب الاعتماد والفاتورة التجارية وبوليصة الشحن. النتائج للاسترشاد فقط، والمستندات الرسمية تحتاج مراجعة بشرية. لا يوجد تكامل مع أنظمة التخليص الجمركي.
- **العابر للحدود** يستورد بيانات الكلمات المفتاحية لإنشاء تقرير أسبوعي. أي بُعد ناقص يُوسم بأن «لا توجد بيانات لهذا البُعد» بدل ملئه بأرقام مختلقة. وتُرفض طلبات نسخ العلامات التجارية أو الشعارات.
- **إنشاء الفيديو** بلا مفتاح افتراضيًا؛ الصفحة وواجهة API كلتاهما ترشد إلى وضع المفتاح في `secrets/media/video.credential`.

## الأسئلة الشائعة

**فشل تسجيل الدخول.** تأكد من تنفيذ `waimaoban init` أولًا. كلمة المرور 8 محارف على الأقل وتحتوي حروفًا وأرقامًا معًا.

**الخبير لا يرد.** راجع العنوان والمفتاح في صفحة **النماذج**، وتأكد من ربط نموذج بالخبير.

**المهام المجدولة لا تصل إلى WeChat.** لم يتم ربط WeChat وTelegram فعليًا بعد. راجع قائمة الإشعارات في صفحة **المجدول**.

**مخطط الجداول متأخر بعد الاستعادة.** ينفّذ `restore` الترحيلات التي لم تُطبّق بعد. وتُرفض الأرشيفات من إصدار أعلى غير معروف.

## النشر

- Windows: `deploy/windows/install-task.ps1` يسجّل التشغيل التلقائي عند تسجيل الدخول. عليك التحقق من أذونات «مجدول المهام» بنفسك.
- Linux: `deploy/systemd/waimaoban.service`.
- Docker: `deploy/docker/compose.yaml` مثال تجريبي — لا تُضمّن المفاتيح في الصورة.

## التطوير والاختبار

تعمل الاختبارات على MySQL حقيقي دون محاكاة قاعدة البيانات. ينشئ `tests/conftest.py` قاعدة فارغة لكل اختبار، ويطبّق كل الترحيلات، ثم يحذفها في النهاية، لذا لا تتعارض التشغيلات المتوازية.

```bash
# 1. تثبيت الاعتماديات، مع أدوات الاختبار
uv sync --extra dev

# 2. الإشارة إلى MySQL 8.0 صالح للاستخدام (يحتاج الحساب إلى صلاحية CREATE/DROP DATABASE)
export WAIMAOBAN_TEST_MYSQL_HOST=127.0.0.1
export WAIMAOBAN_TEST_MYSQL_PORT=3306
export WAIMAOBAN_TEST_MYSQL_USER=root
export WAIMAOBAN_TEST_MYSQL_PASSWORD=your-password

# 3. تشغيل الاختبارات والفحوص الثابتة
uv run pytest -q                      # الحزمة السريعة (slow مستبعدة افتراضيًا)
uv run pytest -m slow -q              # slow فقط، نحو 80 ثانية
uv run pytest -m "" -q                # الكل، نحو 8 دقائق
uv run ruff check src tests scripts
uv run mypy            # strict، دون ملاحظات
```

يفعل GitHub Actions الشيء نفسه: يشغّل `.github/workflows/ci.yml` حاوية خدمة `mysql:8.0`، ثم ينفّذ مهمة `lint` كلا من ruff وmypy، وتنفّذ مهمة `test` كامل حزمة pytest. يستخدم MySQL 8 افتراضيًا مصادقة `caching_sha2_password` التي تتطلب `cryptography`، وهي مضمنة أصلًا في إضافات `dev`.

### الحالات البطيئة

بعض الحالات تنتظر زمنًا حقيقيًا أو تشغّل عمليات حقيقية: مهمة مجدولة تنتهي مهلتها، خادم MCP يتوقف، عملية فرعية تشغّل خادم الويب، تجزئة bcrypt. هذه موسومة بـ `@pytest.mark.slow` و**مستبعدة افتراضيًا** (`addopts = "-m 'not slow'"`) لتبقى حزمة PR سريعة. ويشغّلها `.github/workflows/nightly.yml` مرة يوميًا.

أي حالة تنتظر ساعة حقيقية أو تشغّل عملية تُوسم بهذا الوسم:

```python
@pytest.mark.slow
def test_call_timeout_is_told_to_the_model(...) -> None:
    ...
```

### التوثيق متعدد اللغات

تتوفّر هذه الوثيقة بعشر لغات، ويربط بينها شريط تبديل اللغة في أعلى كل ملف. ويمنع سكربت التحقق من تباعدها عن بعضها:

```bash
uv run python scripts/check_readme_i18n.py
```

يفحص ما يلي: هل يشير شريط التبديل إلى بقية اللغات (هل هناك عنصر واحد فقط بخط عريض، وهو اللغة الحالية)، وهل بنية الأقسام متطابقة، وهل المحتوى القابل للتنفيذ في كل كتلة شيفرة متطابق حرفيًا بين اللغات، وهل تتشارك مخططات mermaid تسلسل العُقد نفسه، وهل تشير الشارات إلى العناوين نفسها، وهل الملف العربي وحده ملفوف بـ `<div dir="rtl">`. أما التعليقات فيجوز ترجمتها، أما الأوامر وأسماء المتغيرات فلا يجوز. وتُنفَّذ الفحوص نفسها ضمن `pytest` أيضًا (`tests/unit/test_readme_i18n.py`)، لذا يوقف أي انحراف عملية البناء.

### عقد الأنواع

تُكتب توقيعات طبقة المستودع مقابل بروتوكولي `Connection` و`Row` في `db/types.py`، لا مقابل أي نوع من أنواع المشغّلات:

```python
from waimaoban.db.types import Connection, Row

async def get_admin_id(connection: Connection) -> str | None:
    cursor = await connection.execute("SELECT id FROM users WHERE role = 'admin' LIMIT 1")
    row = await cursor.fetchone()
    return None if row is None else str(row["id"])
```

لا يرث التنفيذ في `db/mysql_compat.py` من هذين البروتوكولين، بل يلبّيهما بنيويًا. ولا يتطلب تغيير المشغّل سوى السطح الأدنى `execute` / `executemany` / `executescript` / `commit` / `rollback` / `close`، دون تغيير سطر واحد من شيفرة الأعمال. ولأن المشغّلين أنفسهما (aiomysql وpymysql) لا يوفّران تعريفات أنواع، يخفّف `pyproject.toml` خيار `ignore_missing_imports` لهاتين الحزمتين فقط — فيتوقف `Any` عند حدود المشغّل ولا يتسرب إلى شيفرة الأعمال.

## الترخيص

MIT — راجع [LICENSE](LICENSE).

</div>
