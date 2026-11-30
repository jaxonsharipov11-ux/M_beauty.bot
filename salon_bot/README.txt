GO'ZALLIK SALONI TELEGRAM BOTI
==============================
aiogram 3 + SQLite. Mijozlar vaqt band qiladi, ustalar jadvalini boshqaradi,
admin hamma narsani nazorat qiladi.


1. FAYLLAR
----------
bot.py             - bot kodi
requirements.txt   - kutubxonalar (aiogram, tzdata)
README.txt         - shu qo'llanma


2. MUHIT O'ZGARUVCHILARI
------------------------
BOT_TOKEN   (majburiy)   BotFather bergan token
ADMIN_IDS   (ixtiyoriy)  Admin Telegram ID lari, vergul bilan: 8098379405,123456
                         (ID ni @userinfobot orqali bilib olasiz)
DB_PATH     (ixtiyoriy)  Baza fayli yo'li. Standart: salon.db
                         Render Disk bilan: /var/data/salon.db
PROXY_URL   (ixtiyoriy)  Telegram bloklangan tarmoq uchun, masalan socks5://127.0.0.1:1080
PORT        (avtomatik)  Render o'zi beradi. Lokal ishlatsangiz kerak emas.

Tokenni hech qachon kodga yoki GitHub'ga yozmang.


3. KOMPYUTERDA ISHGA TUSHIRISH
------------------------------
python -m pip install -r requirements.txt

Windows CMD:         set BOT_TOKEN=123:ABC...
Windows PowerShell:  $env:BOT_TOKEN="123:ABC..."
Linux / Mac:         export BOT_TOKEN="123:ABC..."

python bot.py


4. RENDER'GA JOYLASH
--------------------
1) bot.py va requirements.txt ni GitHub repozitoriyga yuklang.
2) render.com -> New + -> Web Service -> repozitoriyni ulang.
3) Sozlamalar:
     Runtime        : Python 3
     Build Command  : pip install -r requirements.txt
     Start Command  : python bot.py
4) Environment bo'limiga qo'shing:
     BOT_TOKEN = (tokeningiz)
     ADMIN_IDS = (sizning Telegram ID ingiz)
     DB_PATH   = /var/data/salon.db      (Disk ulagan bo'lsangiz)
5) Create Web Service bosing.
6) Deploy tugagach https://<nomi>.onrender.com/health manzili "OK" qaytarishi kerak.


5. BOT UXLAB QOLMASLIGI UCHUN
-----------------------------
Render bepul Web Service 15 daqiqa so'rov bo'lmasa uxlaydi. Bot polling
ishlatadi, eslatma va kunlik xulosa ham fon tsiklida ishlaydi, shuning uchun
uxlasa hammasi to'xtaydi.

Yechim: uptimerobot.com da HTTP monitor oching:
  URL: https://<nomi>.onrender.com/health
  Interval: har 5 daqiqa

Bepul reja shartlari o'zgarib turadi, Render saytida tekshirib oling.


6. MA'LUMOTLAR YO'QOLISHI (MUHIM)
---------------------------------
Render bepul rejasida disk doimiy emas. SQLite fayli har deploy yoki
qayta ishga tushganda o'chadi, ya'ni barcha buyurtmalar, mijozlar va
sozlamalar yo'qoladi.

Yechimlar:
  a) Pullik rejada Disk ulang (Mount Path: /var/data) va DB_PATH=/var/data/salon.db
  b) Tashqi PostgreSQL ga o'ting (kodni o'zgartirish kerak)
  c) VPS (kichik server) da ishlating, faylli baza o'sha yerda saqlanadi


7. FOYDALANISH
--------------
Mijoz:
  /start                     - bosh menyu
  Vaqt band qilish           - yo'nalish -> xizmat -> kun -> vaqt -> ism -> telefon -> tasdiq
  Narxlar, Buyurtmalarim, Aloqa
  /cancel                    - joriy amalni bekor qilish

Usta (/usta):
  Bugungi va ertangi jadval, buyurtmani bekor qilish
  Ish vaqti va ish kunlari
  Dam olish kuni belgilash
  Tanaffus qo'shish va o'chirish
  Shaxsiy statistika

  Usta panelini ochish uchun admin ustaga uning Telegram ID sini biriktirishi kerak.

Admin (/admin):
  Ustalar: qo'shish, Telegram ID biriktirish, ish vaqti, faol/nofaol
  Xizmatlar: qo'shish, narx, davomiylik, nom, usta, faol/nofaol
  Ish jadvali va bugungi buyurtmalar
  Salon sozlamalari: nom, telefon, manzil, oldindan yozilish kunlari,
                     interval, minimal oldindan vaqt, eslatma, kunlik xulosa vaqti
  Statistika (ustalar bo'yicha ham), buyurtmalar, mijozlar bazasi


8. YANGI USTA QO'SHISH
----------------------
/admin -> Ustalar -> Yangi usta qo'shish, quyidagi formatda yuboring:
  kalit | Ism | tg_id(yoki 0) | yo_nalishlar
  Masalan: dilnoza | Dilnoza | 0 | manikur,pedikur

Keyin /admin -> Xizmatlar -> Yangi xizmat qo'shish:
  yo_nalish_kodi | Yo'nalish nomi | Xizmat nomi | Narx | Davomiylik | usta_kaliti
  Masalan: manikur | 💅 Manikur | Yapon manikuri | 140000 | 60 | dilnoza


9. TEZ-TEZ UCHRAYDIGAN MUAMMOLAR
--------------------------------
"BOT_TOKEN yo'q"             - muhit o'zgaruvchisi o'rnatilmagan.
"BOT_TOKEN noto'g'ri"        - BotFather -> /mybots -> API Token -> Revoke, yangi token oling.
"Conflict: terminated by     - bir vaqtda ikkita nusxa ishlayapti (deploy paytida yoki lokal
 other getUpdates"             va Render birga). Bittasini to'xtating.
Render "no open ports"       - Web Service ishlatilgan, lekin PORT eshitilmayapti. bot.py
                               yangi versiyasida health-server bor, to'g'ri fayl yuklanganini tekshiring.
Bot javob bermayapti         - Render Logs bo'limini oching, xato matnini o'qing.
Vaqtlar noto'g'ri            - bot Asia/Tashkent vaqt zonasida ishlaydi (kodda TZ).
Buyurtmalar yo'qoldi         - 6-bo'limga qarang (doimiy disk kerak).
