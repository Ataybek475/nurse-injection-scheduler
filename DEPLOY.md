# Деплой на Render

Проект `nurse-injection-scheduler` можно развернуть на
[Render](https://render.com) как **веб-сервис** (web service). Приложение
`app.py` на FastAPI содержит интерактивную страницу медсестры и JSON API:
назначения и статусы уколов хранятся в SQLite (`data/app.db`), расписание
пересчитывается алгоритмами `greedy` или `exact`, а после добавления пациента
пересчитывается автоматически. Назначение задаётся полями `start_date`,
`interval_days`, `injection_count`, `tolerance`; дата окончания вычисляется как
`start_date + (injection_count - 1) * interval_days`. Жёсткого лимита уколов в
день нет: `max_per_day` — только ориентир для подсветки высокой нагрузки.
Существующий CLI сохранён: `/metrics` запускает `python -m scheduler demo
--output output/`, а `/benchmark` — `scripts/benchmark.py`.

Render сам передаёт переменную окружения `PORT`, сервис слушает
`0.0.0.0:$PORT` и отвечает на health check `/health`.

## Предварительные требования

- Аккаунт на GitHub или GitLab.
- Репозиторий с проектом запушен на GitHub/GitLab.
- Аккаунт на Render (достаточно бесплатного плана).
- В репозитории есть файлы `app.py`, `render.yaml`, `requirements.txt`,
  `scripts/benchmark.py` и пакет `src/scheduler/`.

Перед деплоем проверьте проект локально:

```bash
pip install -r requirements.txt
pytest
python -m scheduler demo --output output/
uvicorn app:app --host 0.0.0.0 --port 8000
```

## Вариант A: деплой через дашборд Render (рекомендуется для новичков)

1. Зайдите на [render.com](https://dashboard.render.com) и нажмите
   **New → Web Service**.
2. Нажмите **Connect GitHub** (или GitLab) и выберите репозиторий с проектом.
3. Заполните поля:
   - **Name:** `nurse-injection-scheduler`
   - **Runtime:** `Python`
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `uvicorn app:app --host 0.0.0.0 --port $PORT`
   - **Plan:** `Free`
4. Нажмите **Create Web Service**.
5. Дождитесь сборки (обычно 2–5 минут). В логах должно появиться
   `Application startup complete` и `Uvicorn running on http://0.0.0.0:...`.
6. Откройте URL вида `https://nurse-injection-scheduler.onrender.com`
   (точное имя зависит от того, занято ли оно на Render).

## Вариант B: деплой через Blueprint (`render.yaml`)

В корне репозитория лежит `render.yaml` с описанием сервиса
(Infrastructure as Code). Render прочитает его и создаст сервис сам.

1. В дашборде Render нажмите **New → Blueprint**.
2. Выберите репозиторий с проектом.
3. Render покажет сервис `nurse-injection-scheduler` из `render.yaml`.
4. Нажмите **Apply** и дождитесь окончания сборки.

Файл `render.yaml`:

```yaml
services:
  - type: web
    name: nurse-injection-scheduler
    runtime: python
    plan: free
    buildCommand: pip install -r requirements.txt
    startCommand: uvicorn app:app --host 0.0.0.0 --port $PORT
    envVars:
      - key: PYTHON_VERSION
        value: 3.10.13
    healthCheckPath: /health
    autoDeploy: true
```

## Вариант C: деплой через Render CLI

1. Установите Render CLI:

   ```bash
   # macOS
   brew install render

   # Linux / macOS
   curl -fsSL https://raw.githubusercontent.com/render-oss/cli/main/install.sh | sh
   ```

2. Войдите в аккаунт:

   ```bash
   render login
   ```

3. Создайте сервис из `render.yaml`:

   ```bash
   render services create --from render.yaml
   ```

## Что проверить после деплоя

Замените `<service>` на имя вашего сервиса на Render.

- Открыть `https://<service>.onrender.com/` — должна открыться интерактивная
  страница с заголовком «Расписание уколов», метриками, крупным блоком
  «На сегодня — <дата>» и календарём по дням недели. При первом запуске (или
  после потери файла на бесплатном плане) в SQLite автоматически загрузятся
  демо-данные.
- Открыть `https://<service>.onrender.com/api/today` — JSON уколов на
  сегодня: `{date, weekday_name, total, done, pending, items}`.
- Открыть `https://<service>.onrender.com/api/prescriptions` — JSON-список из
  9 демо-назначений с `start_date`, `interval_days`, `injection_count` и
  расчётным `end_date`.
- Открыть `https://<service>.onrender.com/api/schedule` — JSON с 82 уколами,
  днями недели и метриками; вариант
  `https://<service>.onrender.com/api/schedule?on_date=2026-03-03` фильтрует
  расписание на дату.
- Открыть `https://<service>.onrender.com/metrics` — JSON с метриками
  `total_injections`, `max_load`, `avg_load`, `std_load`, `imbalance`.
- Открыть `https://<service>.onrender.com/health` — ответ `{"status": "ok"}`.
- Открыть `https://<service>.onrender.com/static/load_chart.png` — график
  нагрузки по дням.
- Открыть `https://<service>.onrender.com/static/complexity_chart.png` —
  график сложности (появится после запроса к `/benchmark`).
- Открыть `https://<service>.onrender.com/static/schedule.ics` — скачать ICS
  для Google Calendar или Outlook.
- Открыть `https://<service>.onrender.com/benchmark` — бенчмарк для 10, 20 и 30
  пациентов с лимитом exact 5 секунд; ответ — JSON из
  `output/benchmark_results.json`.

Проверка из терминала:

```bash
curl -s https://<service>.onrender.com/health
curl -s https://<service>.onrender.com/api/today
curl -s https://<service>.onrender.com/api/schedule
curl -s "https://<service>.onrender.com/api/schedule?on_date=2026-03-03"
curl -s https://<service>.onrender.com/metrics
curl -s https://<service>.onrender.com/ | head -20
curl -sI https://<service>.onrender.com/static/load_chart.png
```

Эндпоинты:

| Метод | Путь | Что делает |
|---|---|---|
| GET | `/` | Интерактивная HTML-страница медсестры (блок «На сегодня», метрики, календарь) |
| GET | `/api/today` | Уколы на сегодня: `{date, total, done, pending, items}` |
| GET | `/api/prescriptions` | Список всех назначений |
| POST | `/api/prescriptions` | Добавить назначение (`patient_id`, `patient_name`, `start_date`, `interval_days`, `injection_count`, `tolerance`), затем автоматически пересчитать расписание greedy; ошибки валидации — 400 |
| DELETE | `/api/prescriptions/{id}` | Отменить назначение |
| POST | `/api/schedule/rebuild` | Пересчитать расписание: `algorithm=greedy` (по умолчанию) или `exact`; `max_per_day` — только ориентир подсветки, не запрет |
| GET | `/api/schedule` | Текущее расписание с датами, пациентами, статусами, сводкой `today` и метриками (`?on_date=YYYY-MM-DD` фильтрует на дату) |
| PATCH | `/api/injections/{id}/status` | Статус укола: `done`, `pending` или `cancelled` |
| GET | `/api/settings` | Ориентир подсветки `max_per_day` и флаг `needs_rebuild` |
| POST | `/api/settings` | Сохранить ориентир `max_per_day` |
| GET | `/metrics` | Запускает демо и возвращает JSON с метриками |
| GET | `/benchmark` | Запускает бенчмарк (10, 20, 30 пациентов) и возвращает JSON |
| GET | `/health` | Health check: `{"status": "ok"}` |
| GET | `/static/{filename}` | Отдаёт файл из `output/`: `calendar.html`, `load_chart.png`, `complexity_chart.png`, `schedule.ics` и другие |

## Как пользоваться интерфейсом

1. Откройте главную страницу сервиса. Сверху видны метрики: всего уколов,
   выполнено и ожидает (всего и на сегодня), отменено, макс. и средняя
   нагрузка в день, разброс (`std`) и `max − avg`. «Перегруженных дней» и
   «конфликтов» в метриках нет.
2. Сразу под метриками расположен блок **«На сегодня — <дата>»**. В нём
   пациенты на сегодняшний день: ФИО, ID пациента, интервал, статус «Ожидает»
   или «Выполнено», кнопки «Отметить выполненным» и «Вернуть в ожидание».
   Счётчик показывает «Сегодня: X уколов (выполнено Y, ожидает Z)». Если на
   сегодня ничего нет, выводится «На сегодня уколов не назначено».
3. В форме «Добавить назначение» заполните ФИО, ID пациента, дату начала,
   интервал (дней), сколько всего уколов и допуск (± дней, по умолчанию 0).
   Под формой показывается расчётная дата окончания
   `start + (count - 1) * interval`. После «Добавить» запись сохраняется в
   SQLite, а расписание **автоматически** пересчитывается greedy и сразу
   отображается.
4. В таблице «Назначения» видны ФИО, дата начала, интервал, количество уколов,
   расчётное окончание, допуск, статус и кнопка «Отменить». Отмена удаляет
   невыполненные уколы, выполненные остаются в истории.
5. Кнопки «Пересчитать расписание (greedy)» и «Точный пересчёт (exact)»
   перераспределяют уколы. Уже выполненные уколы (`done`) остаются на своей
   дате. Ориентир нагрузки в день (`max_per_day`, по умолчанию 8) меняется в
   поле рядом с кнопками и кнопкой «Сохранить ориентир»; он только подсвечивает
   дни выше ориентира и не блокирует уколы.
6. В календаре и в блоке «На сегодня» можно нажать «Отметить выполненным» —
   укол получит статус «Выполнено», его дата зафиксируется и не изменится при
   следующих пересчётах. Кнопка «Вернуть в ожидание» снимает отметку.

## Важные замечания

- **Free plan засыпает** после 15 минут неактивности. Первый запрос после сна
  может занять 30–60 секунд (cold start). Это нормально для бесплатного плана.
- **Логи** находятся в дашборде Render: выберите сервис → **Logs**. Туда
  попадают stdout/stderr, включая сообщения `scheduler.web` о запуске demo и
  ошибках.
- **Если сборка падает**, проверьте, что `requirements.txt` корректен и
  содержит `fastapi` и `uvicorn[standard]`, а Python 3.10+ доступен
  (`PYTHON_VERSION=3.10.13` задан в `render.yaml`).
- **Если demo падает с таймаутом**, уменьшите размер демо-данных или добавьте
  кэширование результата. Сейчас демо на 9 пациентах занимает меньше секунды,
  а `/benchmark` ограничен размерами 10, 20, 30 и лимитом exact 5 секунд.
- **Файлы `output/`** создаются на диске сервиса при запросе и не хранятся в
  Git. После перезапуска сервиса их создаст первый запрос к `/` или `/metrics`.
- **Данные интерфейса хранятся в SQLite** в файле `data/app.db` (папка
  `data/` в `.gitignore`). **На бесплатном плане Render диск временный
  (эфемерный):** `data/app.db` может исчезнуть при пересборке (deploy),
  перезапуске или засыпании сервиса. При рестарте приложение автоматически
  загружает демо-данные из `examples/demo_data.json` заново. Если база создана
  по несовместимой старой схеме (с обязательным `end_date`), при старте
  таблицы автоматически пересоздаются и демо-данные тоже загружаются заново —
  ошибки миграции не будет. Для постоянного хранения выберите один из
  вариантов:
  1. **Внешняя база данных** (например, PostgreSQL на Render или Supabase) —
     нужно заменить слой `storage.py` на работу с этой БД;
  2. **Платный постоянный диск Render**, смонтированный в сервис, и переменная
     окружения `SCHEDULER_DB_PATH=/var/data/app.db` (путь к файлу SQLite на
     этом диске).
- Для бесплатного плана Render доступно 512 MB RAM; демо и бенчмарк
  укладываются в этот лимит.

## Как обновлять

После изменений в коде сделайте коммит и пуш в ветку `main`:

```bash
git add .
git commit -m "Update web service"
git push origin main
```

Render автоматически пересоберёт сервис, если в `render.yaml` включено
`autoDeploy: true` (или в настройках сервиса включён Auto-Deploy).

## Как удалить

В дашборде Render откройте сервис → **Settings** → **Delete Service**.
Подтвердите удаление. Репозиторий на GitHub/GitLab при этом не меняется.
