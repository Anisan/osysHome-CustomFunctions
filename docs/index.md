# Custom Functions module

The **CustomFunctions** plugin manages reusable Python helpers that are injected into the runtime of object methods, Scheduler jobs, and `runCode` without restarting osysHome.

| | |
|---|---|
| **Admin UI** | [/admin/CustomFunctions](/admin/CustomFunctions) |
| **Category** | Core (system plugin) |
| **Database table** | `custom_functions` |

---

## Overview

A **CustomFunction** is a named record in the database that stores Python source code. When the record is **active** and compiles successfully, every top-level `def` in that code is exported into a shared namespace available everywhere user method code runs.

Call style is **flat** — use the function name directly:

```python
send_telegram_message(chat_id, "Alert")
```

not `telegram_helpers.send_telegram_message(...)`.

After you save in the admin UI, the in-memory registry reloads (**hot reload**). No `reload_object` and no full system restart are required.

---

## Where CustomFunctions run

| Context | Supported |
|---------|-----------|
| Object method code | Yes |
| Scheduler task code | Yes |
| Admin **Run code** (`/api/utils/run`) | Yes |
| CustomFunction **Test** tab | Yes (calls only; see below) |
| CustomFunction **Function code** tab | Defines `def` only; not executed as a script |

CustomFunction code uses the same execution environment as object methods: `getProperty`, `setProperty`, `callMethod`, `callPluginFunction`, `say`, `logger`, and other helpers from `build_module_environment()`.

---

## Admin interface

### Navigation

Open **Admin → Custom Functions** or go directly to `/admin/CustomFunctions`.

Use **Information** (book icon in the page header) for a short in-app help summary.

### Layout

| Area | Purpose |
|------|---------|
| **List (left)** | All CustomFunctions. Red badge = compile error. Gray **off** = inactive. |
| **Description** | Shown in editor hover/autocomplete for this CustomFunction. |
| **Order** | Load order when resolving symbol conflicts (lower value loads first). |
| **Active** | Inactive records are not injected into methods. |
| **Function code** | Python with `def` definitions. **Save function** validates and reloads the registry. |
| **Test** | Python 3 code that **calls** your functions. **Run test** saves function code first, then runs this tab. |
| **Delete** | Removes the record and unloads its symbols. |

### Function code vs Test tab

| Tab | Content | Example |
|-----|---------|---------|
| **Function code** | `def` definitions | `def send_telegram_message(chat_id, text): ...` |
| **Test** | Calls and checks | `print(send_telegram_message(123, "test"))` |

Rules for the test tab:

- Use **Python 3** syntax (`print(...)`, not `print ...`).
- Names in the test must match `def` names exactly.
- The test tab does not define new exported functions.

---

## Examples

### Telegram helper

**CustomFunction name:** `telegram_helpers`

**Function code:**

```python
def send_telegram_message(chat_id, text):
    callPluginFunction("TelegramBot", "send_message", {
        'chat_id': chat_id,
        'message': text,
    })
```

**Object method:**

```python
send_telegram_message(139809588, "Temperature is high")
```

**Test tab:**

```python
print(send_telegram_message(123456789, "test"))
```

### Simple math helper

**CustomFunction name:** `math_helpers`

**Function code:**

```python
def clamp(value, low, high):
    return max(low, min(high, value))
```

**Method:**

```python
level = clamp(getProperty("Sensor.level"), 0, 100)
setProperty("Display.level", level)
```

---

## Export rules

1. Only names created at the top level of the CustomFunction code are considered.
2. Names starting with `_` are ignored.
3. **Functions** are exported and wrapped for runtime error reporting.
4. Other values (constants, classes) may be exported depending on type; primary use is `def`.
5. Each exported function name must be **unique** across all **active** CustomFunctions.
6. If two active CustomFunctions export the same name, save/reload fails with a conflict error.

---

## Errors and debugging

### Compile-time (save / reload)

- Python **syntax errors** block save and show in the UI.
- **Symbol conflicts** between active CustomFunctions block reload.
- Failed CustomFunctions show a red badge in the list and an error message in the editor card.

### Runtime (object methods)

When code fails inside an exported function, logs and method results include:

- CustomFunction record name
- Python function name
- Line number (mapped to your source)

### Inactive functions

Turning **Active** off removes all symbols from that CustomFunction from the runtime namespace immediately after save.

---

## Code editor (Monaco / LSP)

If `SystemVar.code_editor` is set to `monaco`:

- **Autocomplete** in object method editors suggests active CustomFunction symbols.
- **Hover** shows signature `(a, b, …)` from the real `def`, plus the **Description** field and docstring.
- Signatures are taken from your source, not from generic `*args, **kwargs` wrappers.

After each save, LSP and IntelliSense caches refresh automatically.

For the ACE editor, `/api/utils/intelli-python` includes CustomFunction symbols; the list refreshes periodically while typing.

---

## Data model

Table: `custom_functions`

| Field | Type | Description |
|-------|------|-------------|
| `name` | string, unique | Record identifier (folder name in admin URL). |
| `description` | string | Human-readable summary for UI and hover. |
| `code` | text | Python source with `def` definitions. |
| `test_code` | text | Optional test script for the Test tab. |
| `active` | boolean | Whether symbols are loaded. |
| `order` | integer | Load order (ascending). |
| `updated` | datetime | Last change timestamp. |

Model: `app.core.models.CustomFunctions.CustomFunction`

---

## Architecture

```
┌─────────────────┐     save/delete      ┌──────────────────────┐
│ Admin UI        │ ───────────────────► │ custom_functions (DB)│
│ /admin/Custom…  │                      └──────────┬───────────┘
└─────────────────┘                                 │
                                                    │ load / reload
                                                    ▼
                                         ┌──────────────────────┐
                                         │ CustomFunctionRegistry│
                                         │ (in-memory bindings)  │
                                         └──────────┬───────────┘
                                                    │ get_bindings()
                                                    ▼
                                         ┌──────────────────────┐
                                         │ execute.py           │
                                         │ ObjectManager        │
                                         │ Scheduler / runCode  │
                                         └──────────────────────┘
```

Key components:

| Component | Path |
|-----------|------|
| Plugin UI | `plugins/CustomFunctions/` |
| Registry | `app/core/main/CustomFunctionRegistry.py` |
| Runtime injection | `app/core/lib/execute.py` |
| REST API | `app/api/custom_functions/endpoints.py` |
| Python helpers | `app/core/lib/object.py` |
| LSP / IntelliSense | `app/core/lsp_client.py`, `app/api/utils/endpoints.py` |

On application startup, `custom_function_registry.load_all()` runs after models are registered.

---

## HTTP API

Base URL: `/api/custom-functions`

Authentication: admin API key or logged-in admin session (same as other admin APIs).

### List

`GET /api/custom-functions/list`

Returns metadata, compile errors, and exported symbol names per record.

### Reload all

`POST /api/custom-functions/reload`

Reloads the entire registry from the database.

### Get one

`GET /api/custom-functions/<name>`

Returns full record including `code` and `test_code`.

### Create

`POST /api/custom-functions`

Body (JSON):

```json
{
  "name": "telegram_helpers",
  "description": "Telegram notifications",
  "code": "def send_telegram_message(chat_id, text):\n    ...",
  "test_code": "print(send_telegram_message(1, 'hi'))",
  "active": true,
  "order": 0
}
```

### Update

`PUT /api/custom-functions/<name>`

Same fields as create (partial update supported).

### Delete

`DELETE /api/custom-functions/<name>`

### Run test

`POST /api/custom-functions/<name>/test`

Body (optional):

```json
{
  "code": "print(my_func(1, 2))",
  "params": {"key": "value"}
}
```

`params` is exposed as variable `params` in the test script. If `code` is omitted, stored `test_code` is used.

---

## Python API

Module: `app.core.lib.object`

```python
from app.core.lib.object import (
    addCustomFunction,
    deleteCustomFunction,
    listCustomFunctions,
    runCustomFunctionTest,
)

# Create or update
addCustomFunction(
    "helpers",
    code="def foo(x):\n    return x * 2",
    description="Demo helper",
    test_code="print(foo(3))",
    active=True,
    order=0,
    update=True,
)

# List (includes has_error / error from registry)
listCustomFunctions()

# Run test script
output, success = runCustomFunctionTest("helpers")

# Delete
deleteCustomFunction("helpers")
```

`addCustomFunction` calls `custom_function_registry.reload(name)` after the database commit.

---

## Related documentation

- [Core concepts — CustomFunction](../../../docs/core-concepts.md) (short overview)
- [Plugin README](../README.md) (in-app Information modal source, English)
- [Plugin README (Russian)](../README.ru.md)
