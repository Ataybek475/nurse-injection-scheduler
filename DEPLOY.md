# Деплой на Render

Проект `nurse-injection-scheduler` можно развернуть на
[Render](https://render.com) как **веб-сервис** (web service). Приложение
`app.py` на FastAPI содержит интерактивную страницу медсестры и JSON API:
назначения и статусы уколов хранятся в SQLite (`data/app.db`), расписание
пересчитывается по кнопке алгоритмами `greedy` или `exact`. Существующий CLI
и алгоритмы не изменились: `/metrics` запускает `python -m scheduler demo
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
  страница с заголовком «Расписание уколов», метриками и календарём по дням
  недели. При первом запуске в SQLite автоматически загрузятся демо-данные.
- Открыть `https://<service>.onrender.com/api/prescriptions` — JSON-список из
  9 демо-назначений.
- Открыть `https://<service>.onrender.com/api/schedule` — JSON с 82 уколами,
  днями недели и метриками.
- Открыть `https://<service>.onrender.com/metrics` — JSON с метриками
  `total_injections`, `max_load`, `avg_load`, `std_load`, `imbalance`,
  `conflicts`.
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
curl -s https://<service>.onrender.com/api/schedule
curl -s https://<service>.onrender.com/metrics
curl -s https://<service>.onrender.com/ | head -20
curl -sI https://<service>.onrender.com/static/load_chart.png
```

Эндпоинты:

| Метод | Путь | Что делает |
|---|---|---|
| GET | `/` | Интерактивная HTML-страница медсестры |
| GET | `/api/prescriptions` | Список всех назначений |
| POST | `/api/prescriptions` | Добавить назначение (JSON), ошибки валидации — 400 |
| DELETE | `/api/prescriptions/{id}` | Отменить назначение |
| POST | `/api/schedule/rebuild` | Пересчитать расписание: `algorithm=greedy` (по умолчанию) или `exact` |
| GET | `/api/schedule` | Текущее расписание с датами, пациентами и статусами |
| PATCH | `/api/injections/{id}/status` | Статус укола: `done`, `pending` или `cancelled` |
| GET | `/api/settings` | Текущий лимит `max_per_day` |
| POST | `/api/settings` | Сохранить лимит `max_per_day` |
| GET | `/metrics` | Запускает демо и возвращает JSON с метриками |
| GET | `/benchmark` | Запускает бенчмарк (10, 20, 30 пациентов) и возвращает JSON |
| GET | `/health` | Health check: `{"status": "ok"}` |
| GET | `/static/{filename}` | Отдаёт файл из `output/`: `calendar.html`, `load_chart.png`, `complexity_chart.png`, `schedule.ics` и другие |

## Как пользоваться интерфейсом

1. Откройте главную страницу сервиса. Сверху видны метрики: всего уколов,
   выполнено, ожидает, отменено, макс. и средняя нагрузка, перегруженные дни.
2. В форме «Добавить назначение» заполните ФИО, ID пациента, даты начала и
   окончания, интервал (дней) и допуск (± дней), затем нажмите «Добавить».
3. Нажмите «Пересчитать расписание (greedy)» или «Точный пересчёт (exact)».
   Лимит уколов в день (`max_per_day`, по умолчанию 8) меняется в поле рядом с
   кнопками и кнопкой «Сохранить лимит».
4. В календаре нажмите «Отметить выполненным» у нужного укола. Укол получит
   статус «Выполнен», его дата зафиксируется и не изменится при следующих
   пересчётах. Кнопка «Вернуть в ожидание» снимает отметку.
5. Чтобы отменить назначение, нажмите «Отменить» в таблице «Назначения».
   Невыполненные уколы будут удалены, выполненные останутся в истории.
6. После добавления или отмены пациента нажмите «Пересчитать расписание»,
   чтобы остальные уколы перебалансировались.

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
  `data/` в `.gitignore`). При первом запуске с пустой базой автоматически
  загружаются демо-данные из `examples/demo_data.json`.
- **На бесплатном плане Render диск эфемерный**: файл `data/app.db` может
  сброситься при пересборке (deploy) или перезапуске сервиса. После этого
  снова загрузятся демо-данные. Для постоянного хранения выберите один из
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
