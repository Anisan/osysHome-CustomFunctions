# MCP — CustomFunctions

Общие Python-функции (`def`) для методов объектов, задач Scheduler и `runCode` с **hot reload** после сохранения.

## Collections

| ID | binding_mode | writable | has_code | Описание |
|----|--------------|----------|----------|----------|
| `functions` | `none` | да | да | CustomFunction: модуль с `def` верхнего уровня |

### Фильтры list_entities

| collection | фильтр | описание |
|------------|--------|----------|
| `functions` | `query` | Поиск по name, description |
| `functions` | `active_only` | true — только активные |

### Поля entity (functions)

| поле | writable | описание |
|------|----------|----------|
| `name` | да | Уникальный идентификатор записи |
| `description` | да | Описание для hover/autocomplete |
| `code` | да | Python с `def` (экспорт в runtime) |
| `test_code` | да | Скрипт теста (вызовы функций) |
| `active` | да | Загружать ли в runtime |
| `order` | да | Порядок загрузки |
| `exported_symbols` | read-only | Экспортируемые имена |
| `has_error`, `compile_error` | read-only | Ошибки компиляции |
| `updated` | read-only | Время изменения |

## Операции

| operation | Описание |
|-----------|----------|
| `reload_all` | Перезагрузить все активные CustomFunction из БД |
| `run_test` | Запустить test_code (сохранённый или override) |
| `list_runtime_symbols` | Список имён, доступных в runtime методов |

## Промпты

| name | Назначение |
|------|------------|
| `osys_customfunctions_entity_authoring` | Создание payload для upsert по схеме коллекции |
| `osys_customfunctions_method_usage` | Как использовать CustomFunction в коде методов объектов |

## Ресурсы

| uri | Описание |
|-----|----------|
| `osys://plugin/CustomFunctions/method_usage/spec` | Полная спецификация использования в методах (markdown) |

## Примеры

### Список функций

```json
{
  "plugin": "CustomFunctions",
  "action": "list_entities",
  "args": {
    "collection": "functions",
    "active_only": true
  }
}
```

### Создать helper для Telegram

```json
{
  "plugin": "CustomFunctions",
  "action": "upsert_entity",
  "args": {
    "collection": "functions",
    "payload": {
      "name": "telegram_helpers",
      "description": "Отправка сообщений в Telegram",
      "code": "def send_telegram_message(chat_id, text):\n    callPluginFunction(\"TelegramBot\", \"send_message\", {\"chat_id\": chat_id, \"message\": text})",
      "test_code": "print(send_telegram_message(123, \"test\"))",
      "active": true,
      "order": 0
    }
  }
}
```

### Проверка кода перед сохранением

```json
{
  "plugin": "CustomFunctions",
  "action": "validate_entity_code",
  "args": {
    "collection": "functions",
    "code": "def clamp(value, low, high):\n    return max(low, min(high, value))"
  }
}
```

### Запуск теста

```json
{
  "plugin": "CustomFunctions",
  "action": "invoke",
  "args": {
    "operation": "run_test",
    "params": {
      "name": "telegram_helpers",
      "params": {"debug": true}
    }
  }
}
```

### Список символов в runtime

```json
{
  "plugin": "CustomFunctions",
  "action": "invoke",
  "args": {
    "operation": "list_runtime_symbols"
  }
}
```

## Важно

- В методах объектов вызывайте экспортированные функции **без префикса** имени CustomFunction.
- Имена с `_` не экспортируются.
- Каждое экспортируемое имя уникально среди **активных** CustomFunction.
- Неактивная функция сразу исчезает из runtime.
