# Инкрементальное обновление AI-SU в сети КазНУ

Этот пакет содержит только изменения приложения относительно исходного архива предыдущего деплоя от 22.10.2026. Он не заменяет и не содержит предыдущий пакет, Docker-образы, `.env`, базу данных, снимок данных, локальную модель или архив открытой воды. Последний архив открытой воды пока не включён: текущий трёхлетний набор ещё не прошёл полный 111/111 месячный контроль.

## Перед началом

Нужны уже развёрнутый AI-SU, доступ на сервер/узел приложения, Docker Compose v2, архив `AI-SU-KazNU-incremental-update-20261022.zip` и доступ в сеть КазНУ. Сначала перенесите архив на сервер и проверьте SHA-256 по файлу `.sha256`, который передаётся рядом. Не распаковывайте поверх каталога данных/снимка.

Найдите существующий каталог исходников приложения — в стандартном комплекте это `runtime/AI-For-Energy` рядом с `start.sh`. Перед обновлением убедитесь, что сервисы текущего проекта действительно используют этот каталог:

```bash
cd /ПУТЬ/К/КАТАЛОГУ/AI-For-Energy
docker compose --env-file ../../.env -f docker-compose.yml ps
```

Если исходный каталог находится в другом месте, используйте его фактический путь и фактический `.env`; не создавайте новый проект и не запускайте первичную установку повторно.

## Обновить приложение, не трогая состояние

Распакуйте только кодовую дельту поверх существующего корня репозитория. ZIP имеет верхний каталог `AI-For-Energy/`:

```bash
unzip -o /ПУТЬ/AI-SU-KazNU-incremental-update-20261022.zip 'AI-For-Energy/*' -d /ПУТЬ/К/РОДИТЕЛЮ/КАТАЛОГА
```

Например, если текущий код находится в `/srv/ai-su/runtime/AI-For-Energy`, каталог назначения — `/srv/ai-su/runtime`. Не используйте `sudo unzip` без необходимости: файлы приложения должны принадлежать пользователю, который обслуживает проект.

Перед пересозданием сделайте резервную копию конфигурации и проверьте, что архив не содержит `.env`, дампов/снимков БД, локальной модели или растровых архивов:

```bash
cp -a /srv/ai-su/.env /srv/ai-su/.env.before-kaznu-update
```

Не удаляйте Docker volumes. Обновление приложения не требует сброса/восстановления PostgreSQL или GraphDB. Убедитесь, что в `.env` сохранены прежние секреты, пароли и пути данных, а публичные параметры соответствуют домену КазНУ:

```dotenv
ALLOWED_HOSTS=aisu.kaznu.kz,localhost,127.0.0.1
CORS_ORIGINS=https://aisu.kaznu.kz
FRONTEND_URL=https://aisu.kaznu.kz
SESSION_COOKIE_SECURE=true
REGISTRATION_ENABLED=false
PASSWORD_RESET_DEV_MODE=false
AI_SU_BIND_ADDRESS=127.0.0.1
AI_SU_PORT=8000
```

Сохраните остальные существующие переменные `.env`, включая все секреты и параметры хранилищ. Не копируйте пример `.env` из архива поверх рабочего файла.

Проверьте Compose-конфигурацию, пересоберите приложение, отдельно запустите штатную миграцию и затем пересоздайте только API-контейнер:

```bash
docker compose --project-directory /srv/ai-su/runtime/AI-For-Energy \
  --file /srv/ai-su/runtime/AI-For-Energy/docker-compose.yml \
  --env-file /srv/ai-su/.env --profile core config --quiet
docker compose --project-directory /srv/ai-su/runtime/AI-For-Energy \
  --file /srv/ai-su/runtime/AI-For-Energy/docker-compose.yml \
  --env-file /srv/ai-su/.env --profile core build app
docker compose --project-directory /srv/ai-su/runtime/AI-For-Energy \
  --file /srv/ai-su/runtime/AI-For-Energy/docker-compose.yml \
  --env-file /srv/ai-su/.env --profile core run --rm app-migrate
docker compose --project-directory /srv/ai-su/runtime/AI-For-Energy \
  --file /srv/ai-su/runtime/AI-For-Energy/docker-compose.yml \
  --env-file /srv/ai-su/.env --profile core up -d --no-deps app
```

Подставьте свой фактический путь вместо `/srv/ai-su`. Если текущий стек работает с дополнительным `compose.local.yml`, укажите его вторым `--file` во всех четырёх командах. `--no-deps` не перезапускает базы данных и другие сервисы. Не выполняйте миграцию без свежей резервной копии БД и согласованного окна обновления. Следите за готовностью и логом:

```bash
curl --fail --show-error http://127.0.0.1:8000/api/ready
docker compose --project-directory /srv/ai-su/runtime/AI-For-Energy \
  --file /srv/ai-su/runtime/AI-For-Energy/docker-compose.yml \
  --env-file /srv/ai-su/.env --profile core logs --tail 150 app
```

## Домен и Nginx без Cloudflare

Нужна внутренняя DNS-запись `aisu.kaznu.kz` на выданный КазНУ внутренний IP Nginx/входного узла. Я не подставляю адрес: его должен подтвердить сетевой администратор. TLS-сертификат и ключ выдаёт/устанавливает КазНУ согласно своей PKI. Не публикуйте приложение в интернет и не открывайте Docker/PostgreSQL порты наружу.

Если Nginx работает на том же сервере, что и Docker-приложение, сохраните loopback-привязку `127.0.0.1:8000` и используйте такой server block (пути к сертификату замените на выданные КазНУ):

```nginx
server {
    listen 80;
    server_name aisu.kaznu.kz;
    return 301 https://$host$request_uri;
}

server {
    listen 443 ssl;
    server_name aisu.kaznu.kz;

    ssl_certificate     /ПУТЬ/К/СЕРТИФИКАТУ/aisu.kaznu.kz.crt;
    ssl_certificate_key /ПУТЬ/К/КЛЮЧУ/aisu.kaznu.kz.key;

    client_max_body_size 100m;
    proxy_read_timeout 300s;
    proxy_send_timeout 300s;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto https;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
    }
}
```

Проверьте синтаксис и перечитайте конфигурацию Nginx по процедуре КазНУ, например `sudo nginx -t && sudo systemctl reload nginx`. Перед DNS-переключением проверьте с клиента внутри сети: `getent hosts aisu.kaznu.kz`, `curl -I https://aisu.kaznu.kz/api/ready` и вход в интерфейс. Проверьте, что сертификат доверенный, HTTP перенаправляет на HTTPS, cookie помечены Secure, а внутренний адрес приложения `http://127.0.0.1:8000` не доступен с других машин.

Если Nginx находится на отдельном узле, текущая привязка приложения к loopback ему недоступна. Не меняйте её на `0.0.0.0` вслепую: сначала КазНУ должен предоставить закрытую подсеть/ACL между Nginx и app-хостом, после чего можно привязать порт только к выделенному внутреннему интерфейсу и ограничить firewall источником Nginx. Альтернатива — согласованный внутренний reverse-proxy/L4-маршрут. Сертификат и TLS могут завершаться на Nginx или на централизованном входном прокси КазНУ; приложение всё равно должно получать корректный `Host` и `X-Forwarded-Proto: https`.

## Проверка и откат

После обновления проверьте readiness, вход, карту, аналитику/табличный сценарий, спутниковый импорт и консоль ошибок браузера. Проверьте также выбранный AI-SU provider: кодовый пакет не переносит веса локальной модели и не обновляет `aisu-local` Docker-образ.

Для отката восстановите резервную копию исходников, соберите прежний app image и пересоздайте только `app`; `.env` и Docker volumes оставьте нетронутыми. Выполняйте миграционный откат только по отдельной проверенной инструкции и с резервной копией БД.

## Ограничения этой поставки

- ZIP — дельта исходного кода, документации, UI-ресурсов и тестов; Docker-образы не включены. На сервере потребуется сборка нового приложения из локального кода, поэтому проверьте доступ Docker build к требуемым базовым образам/пакетам либо подготовьте сборочный кэш отдельно.
- Предыдущая база/снимок/локальная модель остаются как есть. Изменения схемы данных должны проходить штатные миграции приложения; не восстанавливайте старый снимок поверх текущей БД.
- Анализ открытой воды за три года в эту поставку не включён как готовый продукт: архив ещё не набрал все 111 месячных публикаций и не прошёл полный контроль. Его следует передать отдельным архивом данных только после строгой проверки.
- Пакет не утверждает, что уже проверен на инфраструктуре КазНУ: финальный сетевой тест, внутренний IP, сертификат и правила firewall зависят от выданной площадки.
