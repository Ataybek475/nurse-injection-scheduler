# Руководство пользователя

## 1. Установка

Нужен Python 3.10 или новее.

```bash
python -m venv .venv
source .venv/bin/activate        # Linux / macOS
# .venv\Scripts\Activate.ps1     # Windows PowerShell

pip install -r requirements.txt
pip install -e .
```

`pip install -e .` устанавливает пакет `scheduler` в editable-режиме, после
чего команда `python -m scheduler` работает из любой папки. Если не хотите
устанавливать пакет, запускайте модуль с указанием пути к `src`:

```bash
# Linux / macOS
PYTHONPATH=src python -m scheduler demo --output output/

# Windows PowerShell
$env:PYTHONPATH = "src"; python -m scheduler demo --output output/
```

Скрипты из `scripts/` сами добавляют `src` в `sys.path`, поэтому их можно
запускать и без editable-установки:

```bash
python scripts/run_demo.py
```

## 2. Команды CLI

Общий вид:

```bash
python -m scheduler {run,demo,benchmark} [опции]
```

### 2.1. `run` — расчёт по JSON

```bash
# Жадный алгоритм
python -m scheduler run \
  --input examples/demo_data.json \
  --algorithm greedy \
  --output output/

# Точный поиск (ориентир подсветки 8 уколов в день)
python -m scheduler run \
  --input examples/demo_data.json \
  --algorithm exact \
  --max-per-day 8 \
  --output output/
```

Опции:

| Опция | По умолчанию | Описание |
|---|---|---|
| `--input` | обязательна | Путь к JSON с назначениями |
| `--algorithm` | `greedy` | `greedy` или `exact` |
| `--max-per-day` | из `settings.max_per_day` | Ориентир высокой нагрузки для подсветки (не запрет) |
| `--time-limit` | `30` | Лимит времени exact в секундах |
| `--output` | `output` | Папка для результатов |

Команда печатает текстовый календарь, метрики и пути к файлам. Жёсткого
лимита уколов в день нет: алгоритмы всегда ставят все уколы. Точный алгоритм
при исчерпании `--time-limit` возвращает лучшее найденное расписание (не хуже
жадного), а не ошибку.

### 2.2. `demo` — встроенная демонстрация

```bash
python -m scheduler demo --output output/
```

Команда создаёт `output/demo_data.json` (9 пациентов, 82 укола), запускает
`greedy`, печатает календарь и метрики, сохраняет `calendar.html`,
`schedule.ics` и `load_chart.png`.

Можно выбрать точный алгоритм:

```bash
python -m scheduler demo --algorithm exact --time-limit 30 --output output/
```

### 2.3. `benchmark` — замеры времени

```bash
python -m scheduler benchmark --sizes 10 20 30 40 50 --output output/
```

Опции: `--sizes` (список размеров), `--time-limit` (по умолчанию 30 с),
`--max-per-day` (по умолчанию 20), `--output`.

Команда:

1. генерирует детерминированные случайные назначения для каждого размера;
2. замеряет время `greedy` и `exact`;
3. сохраняет `output/benchmark_results.json`;
4. строит `output/complexity_chart.png`.

Если `exact` не уложился в лимит, в результатах фиксируется статус `timeout`,
а в поле `exact_max_load` записывается лучшее найденное значение (оно не хуже
жадного; `null` больше не возвращается).

### 2.4. Скрипты

```bash
# Оба алгоритма на demo_data.json, сравнение метрик
python scripts/run_demo.py --output output/

# Полный бенчмарк; копирует benchmark_results.json в корень репозитория
python scripts/benchmark.py --sizes 10 20 30 40 50 --output output/ --time-limit 30

# Графики по benchmark_results.json и demo_data.json
python scripts/make_plots.py --output output/
```

`run_demo.py` сохраняет:

- `calendar.html`, `schedule.ics`, `load_chart.png` — от `greedy`;
- `greedy_*` и `exact_*` — отдельные файлы для обоих алгоритмов;
- печатает сравнительную таблицу `max_load`, `avg_load`, `std_load`,
  `imbalance` и времени.

`make_plots.py` читает `benchmark_results.json` (по умолчанию из корня, затем
из `output/`), строит `complexity_chart.png`, а `load_chart.png` строит по
демо-данным.

## 3. Формат входного JSON

```json
{
  "prescriptions": [
    {
      "patient_id": "P001",
      "patient_name": "Иванов И.И.",
      "start": "2026-03-03",
      "interval_days": 2,
      "injection_count": 5,
      "tolerance": 1
    }
  ],
  "settings": {
    "max_per_day": 8,
    "week_start": "2026-03-02"
  }
}
```

Поля назначения:

| Поле | Тип | Обязательное | Ограничения |
|---|---|---|---|
| `patient_id` | строка | да | непустая |
| `patient_name` | строка | да | непустая |
| `start` или `start_date` | строка `YYYY-MM-DD` | да | дата первого укола |
| `interval_days` | целое | да | `>= 1` |
| `injection_count` | целое | да* | `>= 1` |
| `tolerance` | целое | нет (0) | `>= 0` |
| `end` или `end_date` | строка `YYYY-MM-DD` | нет | старый формат: если нет `injection_count`, считается `((end - start).days // interval_days) + 1` |

Дата окончания не вводится вручную:

```text
end_date = start_date + (injection_count - 1) * interval_days
```

При `interval_days == 1` допуск фактически равен 0: два укола одного пациента
в один день запрещены, а соседние уколы при интервале 1 идут подряд.

Поля `settings`:

| Поле | Тип | По умолчанию | Описание |
|---|---|---|---|
| `max_per_day` | целое | 8 | Необязательный ориентир высокой нагрузки для подсветки (не лимит и не запрет) |
| `week_start` | строка `YYYY-MM-DD` | понедельник первого укола | Начало календаря |

Если JSON некорректен, отсутствуют обязательные поля или значения имеют
неверный тип, библиотека выбрасывает `ValueError` с указанием номера
назначения и поля, а CLI печатает сообщение об ошибке и завершается с кодом 2.

## 4. Как открыть результаты

### `calendar.html`

Это автономный HTML-файл со встроенными CSS-стилями. Откройте его двойным
щелчком или командой:

```bash
python -m http.server 8000
# затем http://localhost:8000/output/calendar.html
```

В таблице:

- дни с нагрузкой больше ориентира `max_per_day` подсвечены как «выше
  ориентира» (это подсказка, а не ошибка);
- дни с нагрузкой ровно `max_per_day` выделены жёлтым;
- пустые дни — серым;
- в карточках сверху показаны период, число уколов, максимум, средняя,
  разброс (`std_load`) и ориентир нагрузки.

### `schedule.ics`

Файл iCalendar (RFC 5545) в UTF-8 с переводами строк CRLF. Каждый укол —
отдельное событие `VEVENT` на весь день (`DTSTART;VALUE=DATE`).

- **Google Calendar:** «Настройки» → «Импорт и экспорт» → «Импортировать» →
  выбрать `schedule.ics`.
- **Outlook:** «Файл» → «Открыть и экспорт» → «Импорт и экспорт» →
  «Импорт файла iCalendar (.ics)».
- **macOS Calendar:** двойной щелчок по файлу.

### `load_chart.png`

Столбчатая диаграмма нагрузки по датам. Оранжевые столбцы — дни с нагрузкой
выше ориентира; пунктир — средняя нагрузка, пунктирная линия — ориентир
`max_per_day`.

### `complexity_chart.png`

Два графика:

1. время работы `greedy` и `exact` от числа пациентов (лог-шкала Y);
2. `max_load` у `greedy` и `exact` от числа пациентов.

Точки `exact` со статусом `timeout` подписаны.

### `benchmark_results.json`

Список объектов с полями:

- `n_patients`, `n_injections`, `max_per_day` (ориентир);
- `greedy_time`, `exact_time` — время в секундах;
- `greedy_max_load`, `exact_max_load`;
- `greedy_feasible`, `greedy_conflicts` — диагностические поля (жёсткого
  лимита больше нет, `greedy_conflicts` всегда 0);
- `exact_status` — `ok` или `timeout`.

## 5. Тесты

```bash
pytest
```

Или без установки пакета:

```bash
PYTHONPATH=src pytest
```

Тесты покрывают модели, генератор, жадный и точный алгоритмы, метрики,
календарь, ICS, графики, CLI, бенчмарк, веб-интерфейс и API (`/api/today`,
`/api/schedule?on_date=...`, автоматический пересчёт после добавления,
фиксацию выполненных уколов и миграцию старой схемы SQLite).

## 6. Поведение алгоритмов

- **`tolerance = 0`:** укол ставится строго на идеальную дату. Если день
  загружен, укол всё равно ставится (менее загруженного дня в окне нет),
  конфликт не создаётся.
- **`tolerance > 0`:** жадный алгоритм выбирает день с минимальной нагрузкой
  в окне; при равенстве — ближайший к идеальной дате, затем более ранний.
  Уколы одного пациента не ставятся в один день; при необходимости окно
  расширяется до ближайшего свободного дня пациента.
- **`interval_days == 1`:** допуск фактически равен 0.
- **Точный алгоритм:** ищет минимум `max_load` без жёсткого лимита
  `max_per_day`; учитывает окна и запрет двух уколов одного пациента в один
  день. Всегда возвращает расписание; при тайм-ауте — лучшее найденное
  (не хуже жадного).
