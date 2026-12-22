# Деплой на Render

Проект `nurse-injection-scheduler` можно развернуть на
[Render](https://render.com) как **веб-сервис** (web service). Веб-обёртка
`app.py` на FastAPI сохраняет весь существующий CLI и алгоритмы: она запускает
`python -m scheduler demo --output output/` и `scripts/benchmark.py`, а затем
отдаёт календарь, метрики, ICS и графики по HTTP.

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

- Открыть `https://<service>.onrender.com/` — должен открыться HTML-календарь
  с заголовком «Расписание уколов».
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
curl -s https://<service>.onrender.com/metrics
curl -s https://<service>.onrender.com/ | head -20
curl -sI https://<service>.onrender.com/static/load_chart.png
```

Эндпоинты:

| Метод | Путь | Что делает |
|---|---|---|
| GET | `/` | Запускает демо и возвращает HTML-календарь |
| GET | `/metrics` | Запускает демо и возвращает JSON с метриками |
| GET | `/benchmark` | Запускает бенчмарк (10, 20, 30 пациентов) и возвращает JSON |
| GET | `/health` | Health check: `{"status": "ok"}` |
| GET | `/static/{filename}` | Отдаёт файл из `output/`: `calendar.html`, `load_chart.png`, `complexity_chart.png`, `schedule.ics` и другие |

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
- **База данных не нужна**: всё хранится в памяти и файлах `output/`.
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
