# Запуск, резервные копии и эксплуатация

Документ для того, кто разворачивает бота на сервере и потом им владеет. Команды даны для Linux-сервера;
на Windows с Docker Desktop они работают так же в PowerShell из папки проекта.

## 1. Что нужно

- Сервер (VPS): 2 ядра, 2 ГБ памяти, 20 ГБ диска хватит для 10 000 пользователей. Фото занимают около
  100–150 КБ каждое, то есть 10 000 анкет по 3 фото это примерно 3–4 ГБ.
- Docker и плагин Docker Compose.
- Для webhook: домен, указывающий на сервер, и открытые порты 80 и 443. Для разработки хватает long polling
  без домена.
- Токен бота от [@BotFather](https://t.me/BotFather) и ваш Telegram ID (узнать у @userinfobot).

## 2. Первый запуск

```bash
git clone https://github.com/ONETAP-iwnl/dating-bot.git && cd dating-bot
cp .env.example .env
```

Заполните `.env`:

| Переменная | Что указать |
| --- | --- |
| `BOT_TOKEN` | токен от @BotFather, без кавычек и пробелов |
| `ADMIN_IDS` | ваш Telegram ID (несколько админов через запятую) |
| `POSTGRES_PASSWORD` и `DATABASE_URL` | один и тот же пароль, только буквы и цифры |
| `WEBHOOK_URL`, `WEBHOOK_SECRET` | для webhook, см. раздел 3; для polling оставьте `WEBHOOK_URL` пустым |
| `OPENAI_API_KEY` | ключ OpenAI для автомодерации изображений; если не задан, фото безопасно отправляются на ручную проверку |
| `PHOTO_MODERATION_ENABLED` | `true` для автомодерации (по умолчанию), `false` — все фото на ручную проверку |

```bash
docker compose up -d --build
docker compose ps                     # bot, worker, postgres, redis, backup: Up
docker compose logs bot --tail 20     # ищите http_started и polling_started

Миграция `0005` создаёт журнал событий анкет. После обновления запускайте `docker compose up -d --build`; миграции применяются при старте контейнера.
```

Пароль базы меняется только до первого запуска. Потом PostgreSQL помнит старый пароль, и бот не сможет
подключиться (`password authentication failed`). Если данных ещё нет, сбросьте тома: `docker compose down -v`.

## 3. Webhook и HTTPS

1. Направьте A-запись домена на IP сервера.
2. Выпустите сертификат (nginx ещё не запущен, порт 80 свободен):

   ```bash
   sudo certbot certonly --standalone -d bot.example.com
   mkdir -p nginx/certs
   sudo cp /etc/letsencrypt/live/bot.example.com/fullchain.pem /etc/letsencrypt/live/bot.example.com/privkey.pem nginx/certs/
   sudo chmod 644 nginx/certs/*.pem
   ```
3. В `nginx/nginx.conf` замените `bot.example.com` на ваш домен.
4. В `.env`: `WEBHOOK_URL=https://bot.example.com/webhook` и длинный случайный `WEBHOOK_SECRET`
   (`openssl rand -hex 32`).
5. Запуск вместе с прокси: `docker compose --profile proxy up -d --build`.
6. Сертификат Let's Encrypt живёт 90 дней. Раз в два месяца повторяйте шаги 2 (остановив nginx:
   `docker compose --profile proxy stop nginx`) и перезапускайте прокси.

Наружу открыты только `/webhook` (с проверкой секрета) и `/health`.

## 4. Где лежат данные

Всё хранится в томах Docker, поэтому переживает перезапуск и пересборку контейнеров.

| Что | Том | Внутри контейнера |
| --- | --- | --- |
| Фото | `photos` | `/data/photos` (папки `aa/bb/<uuid>.webp` плюс `_thumb`) |
| База данных | `pgdata` | `/var/lib/postgresql/data` |
| Очереди и состояния диалогов | `redisdata` | `/data` |
| Резервные копии | папка `backups/` рядом с `docker-compose.yml` | `/backups` |

Имя тома начинается с имени папки проекта, например `dating-bot-main_photos`. Список:
`docker volume ls`. Подробности: `docker volume inspect dating-bot-main_photos`.

**Как посмотреть фото и сколько они занимают:**

```bash
docker compose exec bot du -sh /data/photos          # размер
docker compose exec bot ls /data/photos              # папки первого уровня
docker compose cp bot:/data/photos ./photos-copy     # скопировать на свой компьютер
```

На Windows с Docker Desktop том лежит внутри виртуальной машины WSL2. Обычным проводником его не найти,
поэтому для просмотра используйте `docker compose cp`. Если нужна обычная папка на диске, замените в
`docker-compose.yml` строку `photos:/data/photos` на `./data/photos:/data/photos` (в `x-app` и в `backup`).
Уже загруженные фото при этом нужно перенести заранее командой выше.

Файлы фото именуются случайным UUID. Связь с пользователем есть только в базе (таблица `photos`).

## 5. Резервные копии

Сервис `backup` запускается вместе с остальными и каждый день в 03:00 UTC (`BACKUP_HOUR_UTC` в `.env`):

- делает дамп PostgreSQL в `backups/db/dating-ГГГГММДД-ЧЧММСС.dump`; дампы старше 7 дней
  (`BACKUP_KEEP_DAYS`) удаляются;
- проверяет, что дамп читается и содержит таблицу `users`; иначе копия отбрасывается с ошибкой в логе;
- копирует каталог фото в `backups/photos/photos-ГГГГММДД-ЧЧММСС`; хранятся две последние копии, потому что
  WebP не сжимается и копии занимают столько же места, сколько сами фото.

Если дамп не создавался больше 36 часов, бот пришлёт админам оповещение (раздел 6).

**Ручной запуск и проверка:**

```bash
docker compose run --rm backup sh /scripts/backup.sh          # сделать копию сейчас
docker compose run --rm backup sh /scripts/verify-backup.sh   # развернуть свежую копию во временную базу
```

Проверку восстановления нужно сделать один раз до запуска для реальных пользователей и затем раз в
несколько месяцев. Скрипт показывает число строк в основных таблицах и удаляет временную базу.

**Хранить копии только на этом же сервере нельзя:** при потере диска пропадут и данные, и копии. Раз в день
копируйте папку `backups/` на другой компьютер или в облако (`rsync`, `rclone`, любой облачный диск).

**Восстановление базы:**

```bash
docker compose stop bot worker
docker compose cp backups/db/dating-ГГГГММДД-ЧЧММСС.dump postgres:/tmp/restore.dump
docker compose exec postgres pg_restore -U dating -d dating --clean --if-exists --no-owner /tmp/restore.dump
docker compose start bot worker
```

(`dating` в командах это значения `POSTGRES_USER` и `POSTGRES_DB` из `.env`.)

**Восстановление фото:**

```bash
docker compose cp backups/photos/photos-ГГГГММДД-ЧЧММСС/. bot:/data/photos/
docker compose exec -u root bot chown -R bot:bot /data/photos
```

Резервные копии содержат данные, которые пользователи позже удалили (дампы до 7 дней). Это нужно учитывать
в политике конфиденциальности. Права на папку `backups/` лучше ограничить.

## 6. Оповещения админам

Бот раз в 5 минут проверяет состояние и пишет всем админам в личные сообщения. Одно и то же оповещение
не повторяется чаще раза в 6 часов; когда проблема ушла, счётчик сбрасывается.

| Оповещение | Порог |
| --- | --- |
| Диск, где лежат фото | заполнен больше чем на 80% |
| Очередь уведомлений не разбирается (воркер не работает) | больше 20 сообщений ждут дольше 5 минут |
| Много неудавшихся доставок | больше 20 за час |
| Резервная копия базы устарела | старше 36 часов |

Если упал сам бот, он оповестить не может. Для этого подключите внешний мониторинг к
`https://ваш-домен/health` (UptimeRobot, Better Stack и подобные). Ответ `{"status": "ok"}` означает, что бот,
база и Redis работают. Контейнеры также перезапускаются Docker автоматически (`restart: unless-stopped`).

Логи: `docker compose logs bot --tail 50`, `docker compose logs worker --tail 50`. Это JSON-строки; тексты
сообщений и описания анкет в них не попадают.

Метрики Prometheus не включены (в ТЗ они «по желанию»). Статистику с цифрами по пользователям, оценкам,
жалобам и размерам данных показывает админ-панель: `/admin`, раздел «Статистика».

## 7. Обновление

```bash
git pull                              # или скачайте новый ZIP и перенесите .env
docker compose up -d --build          # миграции применятся сервисом migrate
docker compose ps
```

Перед обновлением сделайте свежую копию: `docker compose run --rm backup sh /scripts/backup.sh`.

**Откат миграции** (если новая версия сломала базу, откатывайте на одну миграцию назад и возвращайте
прежнюю версию кода):

```bash
docker compose run --rm migrate alembic downgrade -1
```

## 8. Нагрузочная проверка

Целевая нагрузка из ТЗ: 10 000 пользователей, до 500 одновременно активных, не более 300 мс на 95-м
перцентиле обработки на стороне бота.

```bash
docker compose stop worker        # иначе воркер будет слать уведомления несуществующим пользователям
docker compose exec bot python scripts/loadtest.py --users 10000 --calls 500 --concurrency 20
docker compose exec bot python scripts/loadtest.py --cleanup     # удалить тестовые данные
docker compose start worker
```

Скрипт создаёт тестовых пользователей (Telegram ID от 9 000 000 000 000) со 30 оценками у каждого, затем
замеряет подбор анкеты (с пустой очередью, то есть худший случай) и запись оценки. Код возврата 0, если оба
показателя уложились в 300 мс. Запускайте на копии базы или в нерабочее время, а после проверки удаляйте
тестовые данные.

Обратите внимание на `--concurrency`: при 20 одновременных вызовах время каждого растёт за счёт очереди
на одном процессе и базе, а не из-за медленного запроса. Для времени одного вызова запустите с
`--concurrency 1`.

Что измерено при подготовке: аналогичный SQL-запрос подбора анкет на PostgreSQL 16 при 10 000 анкет и
300 000 оценок отрабатывает за 5 мс (95-й перцентиль). Это замер запроса, а не всего бота. Сам скрипт
нужно запустить на вашем сервере.

## 9. Безопасность

- Файл `.env` не попадает в Git (он в `.gitignore`). Права: `chmod 600 .env`. Токен бота нельзя
  отправлять в чаты и скриншоты. Если токен утёк: @BotFather, `/mybots`, **Revoke current token**, новый токен
  в `.env`, `docker compose up -d --force-recreate bot worker`.
- Порты PostgreSQL и Redis наружу не публикуются, они доступны только сервисам Docker.
- Закройте на сервере все порты, кроме SSH, 80 и 443 (`ufw allow 22,80,443/tcp && ufw enable`). Вход по SSH
  только по ключу.
- Роли модераторов выдаёт только админ. Список админов задаётся в `ADMIN_IDS`.
- Бот не может проверить возраст пользователей: подтверждение 18+ это их заявление. Об этом нужно
  знать владельцу проекта и отразить в правилах.

## 10. Частые проблемы

| Симптом | Причина и решение |
| --- | --- |
| `Unauthorized` в логе бота | неверный `BOT_TOKEN` в `.env`; после правки `docker compose up -d --force-recreate bot worker` |
| `password authentication failed` в логе `migrate` | пароль в `.env` не совпадает с тем, с которым создан том; верните старый пароль или `docker compose down -v` (сотрёт данные) |
| Воркер `Restarting` | смотрите `docker compose logs worker --tail 30`; пришлите последние строки |
| Уведомления об оценках не приходят | воркер не работает (`docker compose ps`), у человека заблокирован бот, либо оценка ниже `NOTIFY_MIN_SCORE` (по умолчанию 6) |
| `no space left on device` | диск заполнен: удалите старые копии в `backups/`, очистите Docker (`docker system prune`) или расширьте диск |
| Оповещение «не доставлено N уведомлений» | Строки со статусом `failed` в таблице `outbox`. Посмотрите, кому и почему: `docker compose exec postgres psql -U dating -d dating -c "SELECT type, count(*), min(user_id), max(user_id) FROM outbox WHERE status='failed' AND created_at > now() - interval '1 hour' GROUP BY type;"`. Причины в логе воркера: `docker compose logs worker --tail 3000` (PowerShell: добавьте `\| Select-String outbox_`). `chat not found` значит, что человека нет в Telegram: так бывает у тестовых пользователей из `scripts/loadtest.py` (ID от 9 000 000 000 000), их удаляет `loadtest.py --cleanup`. Если `user_id` настоящие, это люди, заблокировавшие бота: это нормально, бот перестаёт им писать |

## Проверка рекламы в тексте и на фото (бесплатно, локально)

- **Текст.** Правила в `app/core/ad_filter.py` ищут рекламные слова, цены, телефоны и упоминания соцсетей.
  Срабатывание отправляет анкету на ручную проверку, а не отклоняет её. Слова меняются в `AD_WORDS`,
  затем нужна пересборка `docker compose up -d --build`.
- **Фото.** OpenCV ищет QR-коды, Tesseract распознаёт текст (русский и английский). Фото никуда не отправляются.
  Если надписей на фото пять и больше (слова с уверенностью от 70 %), оно тоже уходит на проверку как мем или баннер.
  Пороги заданы в `app/core/scan_rules.py` и подобраны на тестовых картинках, а не на реальных фото:
  если модераторы видят много лишних срабатываний, поднимите `MIN_WORD_CONF` или `MANY_WORDS`.
- **Ресурсы.** Образ бота стал больше на 150–250 МБ (OpenCV и Tesseract). Распознавание одного фото занимает
  около секунды процессорного времени, одновременно обрабатывается не больше двух фото.
- **Выключение.** `AD_FILTER_ENABLED` и `PHOTO_SCAN_ENABLED` в админ-панели. Если Tesseract недоступен,
  проверка фото тихо пропускается (в логе `image_scan_unavailable` или `image_scan_failed`).
