# Модуль «Пользовательские функции» (CustomFunctions)

Плагин **CustomFunctions** управляет общими Python-функциями, которые подключаются к выполнению методов объектов, задач Scheduler и `runCode` без перезапуска osysHome.

| | |
|---|---|
| **Админка** | [/admin/CustomFunctions](/admin/CustomFunctions) |
| **Категория** | Core (системный модуль) |
| **Таблица БД** | `custom_functions` |

---

## Обзор

**CustomFunction** — запись в базе с Python-кодом. Если запись **активна** и успешно компилируется, каждый `def` верхнего уровня попадает в общее пространство имён для всего пользовательского кода.

Вызов **без префикса** имени модуля:

```python
send_telegram_message(chat_id, "Тревога")
```

а не `telegram_helpers.send_telegram_message(...)`.

После сохранения в админке реестр в памяти обновляется (**hot reload**). Не нужны `reload_object` и перезапуск системы.

---

## Где работают CustomFunction

| Контекст | Поддержка |
|----------|-----------|
| Код методов объектов | Да |
| Задачи Scheduler | Да |
| **Run code** в админке | Да |
| Вкладка **Тест** CustomFunction | Да (только вызовы) |
| Вкладка **Код функции** | Только `def`, не выполняется как скрипт |

Доступны те же helper'ы, что и в методах: `getProperty`, `setProperty`, `callMethod`, `callPluginFunction`, `say`, `logger` и др.

---

## Интерфейс админки

### Открытие

**Админка → Пользовательские функции** или `/admin/CustomFunctions`.

Кнопка **Информация** (книга в шапке) — краткая справка внутри интерфейса.

### Элементы экрана

| Область | Назначение |
|---------|------------|
| **Список (слева)** | Все CustomFunction. Красный значок — ошибка компиляции. **off** — неактивна. |
| **Description** | Описание для hover и подсказок редактора. |
| **Order** | Порядок загрузки при конфликте имён (меньше — раньше). |
| **Active** | Неактивные не попадают в методы. |
| **Код функции** | `def`. **Сохранить** — проверка и перезагрузка реестра. |
| **Тест** | Вызовы функций (Python 3). **Запустить тест** — сначала сохраняет код, затем выполняет вкладку. |
| **Delete** | Удаление записи и выгрузка символов. |

### Вкладки «Код функции» и «Тест»

| Вкладка | Содержимое | Пример |
|---------|------------|--------|
| **Код функции** | определения `def` | `def send_telegram_message(chat_id, text): ...` |
| **Тест** | вызовы | `print(send_telegram_message(123, "test"))` |

Правила для теста:

- Синтаксис **Python 3** (`print(...)`, не `print ...`).
- Имена в тесте совпадают с `def`.
- Новые экспортируемые функции во вкладке «Тест» не задаются.

---

## Примеры

### Отправка в Telegram

**Имя CustomFunction:** `telegram_helpers`

**Код функции:**

```python
def send_telegram_message(chat_id, text):
    callPluginFunction("TelegramBot", "send_message", {
        'chat_id': chat_id,
        'message': text,
    })
```

**Метод объекта:**

```python
send_telegram_message(139809588, "Температура высокая")
```

**Вкладка «Тест»:**

```python
print(send_telegram_message(123456789, "test"))
```

### Простой helper

**Имя:** `math_helpers`

**Код:**

```python
def clamp(value, low, high):
    return max(low, min(high, value))
```

**Метод:**

```python
level = clamp(getProperty("Sensor.level"), 0, 100)
setProperty("Display.level", level)
```

---

## Правила экспорта

1. Учитываются только имена верхнего уровня в коде CustomFunction.
2. Имена с `_` игнорируются.
3. Основной сценарий — **функции** (`def`).
4. Имя функции **уникально** среди всех **активных** CustomFunction.
5. При конфликте имён сохранение/перезагрузка завершается с ошибкой.

---

## Ошибки и отладка

### При сохранении

- Синтаксические ошибки Python блокируют сохранение.
- Конфликт имён между активными CustomFunction блокирует reload.
- Ошибка отображается в списке (значок) и в карточке редактора.

### При выполнении метода

В логе и ответе метода указываются:

- имя CustomFunction;
- имя Python-функции;
- номер строки в исходнике.

### Неактивная функция

После снятия **Active** символы этой CustomFunction сразу исчезают из runtime.

---

## Редактор кода (Monaco / LSP)

При `SystemVar.code_editor = monaco`:

- **Автодополнение** в методах объектов предлагает активные CustomFunction.
- **Hover** показывает сигнатуру `(a, b, …)` из вашего `def`, поле **Description** и docstring.
- Сигнатура берётся из исходного кода, а не из обёртки `*args, **kwargs`.

После сохранения кэши LSP и IntelliSense обновляются.

В редакторе ACE список символов подгружается через `/api/utils/intelli-python` с периодическим обновлением.

---

## Модель данных

Таблица: `custom_functions`

| Поле | Тип | Описание |
|------|-----|----------|
| `name` | string, unique | Идентификатор записи. |
| `description` | string | Описание для UI и hover. |
| `code` | text | Python с `def`. |
| `test_code` | text | Скрипт для вкладки «Тест». |
| `active` | boolean | Загружать ли символы. |
| `order` | integer | Порядок загрузки (по возрастанию). |
| `updated` | datetime | Время изменения. |

Модель: `app.core.models.CustomFunctions.CustomFunction`

---

## Архитектура

```
┌─────────────────┐     сохранение       ┌──────────────────────┐
│ Админка         │ ───────────────────► │ custom_functions (БД)│
│ /admin/Custom…  │                      └──────────┬───────────┘
└─────────────────┘                                 │
                                                    │ load / reload
                                                    ▼
                                         ┌──────────────────────┐
                                         │ CustomFunctionRegistry│
                                         │ (привязки в памяти)   │
                                         └──────────┬───────────┘
                                                    │ get_bindings()
                                                    ▼
                                         ┌──────────────────────┐
                                         │ execute.py           │
                                         │ ObjectManager        │
                                         │ Scheduler / runCode  │
                                         └──────────────────────┘
```

Компоненты:

| Компонент | Путь |
|-----------|------|
| UI плагина | `plugins/CustomFunctions/` |
| Реестр | `app/core/main/CustomFunctionRegistry.py` |
| Подключение в runtime | `app/core/lib/execute.py` |
| REST API | `app/api/custom_functions/endpoints.py` |
| Python API | `app/core/lib/object.py` |
| LSP / IntelliSense | `app/core/lsp_client.py`, `app/api/utils/endpoints.py` |

При старте приложения вызывается `custom_function_registry.load_all()`.

---

## HTTP API

Базовый URL: `/api/custom-functions`

Аутентификация: API-ключ администратора или сессия админки.

### Список

`GET /api/custom-functions/list`

Метаданные, ошибки компиляции, экспортируемые символы.

### Перезагрузка всех

`POST /api/custom-functions/reload`

### Одна запись

`GET /api/custom-functions/<name>`

Полный код и `test_code`.

### Создание

`POST /api/custom-functions`

```json
{
  "name": "telegram_helpers",
  "description": "Уведомления Telegram",
  "code": "def send_telegram_message(chat_id, text):\n    ...",
  "test_code": "print(send_telegram_message(1, 'hi'))",
  "active": true,
  "order": 0
}
```

### Обновление

`PUT /api/custom-functions/<name>`

### Удаление

`DELETE /api/custom-functions/<name>`

### Запуск теста

`POST /api/custom-functions/<name>/test`

```json
{
  "code": "print(my_func(1, 2))",
  "params": {"key": "value"}
}
```

`params` доступен в тесте как переменная `params`. Без `code` используется сохранённый `test_code`.

---

## Python API

Модуль: `app.core.lib.object`

```python
from app.core.lib.object import (
    addCustomFunction,
    deleteCustomFunction,
    listCustomFunctions,
    runCustomFunctionTest,
)

addCustomFunction(
    "helpers",
    code="def foo(x):\n    return x * 2",
    description="Пример",
    test_code="print(foo(3))",
    active=True,
    order=0,
    update=True,
)

listCustomFunctions()
output, success = runCustomFunctionTest("helpers")
deleteCustomFunction("helpers")
```

После изменения в БД вызывается `custom_function_registry.reload(name)`.

---

## См. также

- [Основные концепции — CustomFunction](../../../docs/core-concepts.ru.md) (кратко)
- [README плагина](../README.ru.md) (источник для «Информация» в админке)
- [README (English)](../README.md)
