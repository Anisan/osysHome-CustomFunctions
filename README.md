# Custom Functions

Reusable Python helpers (`def …`) shared across all object methods, Scheduler tasks, and `runCode` — with **hot reload** after save (no system restart).

**Admin:** [Custom Functions](/admin/CustomFunctions)

**Full documentation:** [docs/index.md](docs/index.md) · [docs/index.ru.md](docs/index.ru.md)

## What is a CustomFunction?

A **CustomFunction** is a named block of Python code stored in the database. Every top-level function you define becomes available in method code under its **flat** name — call `send_telegram_message(…)`, not `telegram_helpers.send_telegram_message(…)`.

CustomFunctions are loaded into a global registry at startup and reloaded when you save or deactivate one.

## Admin interface

| Area | Description |
|------|-------------|
| **List (left)** | All CustomFunctions; red badge = compile error, gray **off** = inactive |
| **Function code** | Python `def` definitions; **Save function** validates syntax and reloads the registry |
| **Test** | Arbitrary Python that *calls* your functions (Python 3 syntax); **Run test** saves code first, then executes the test tab |
| **Active** | Inactive functions are not injected into methods |
| **Order** | Load order when symbol names could overlap (lower first) |

Open **Information** (book icon in the breadcrumb bar) on this page anytime for this help text.

## Usage in object methods

After save, functions are immediately available:

```python
# In any object method:
send_telegram_message(139809588, "Alert from bedroom")
```

### Example: Telegram helper

Create CustomFunction `telegram_helpers`:

```python
def send_telegram_message(chat_id, text):
    callPluginFunction("TelegramBot", "send_message", {
        'chat_id': chat_id,
        'message': text,
    })
```

The object method only calls:

```python
send_telegram_message(139809588, "Temperature is high")
```

### Test tab example

```python
print(send_telegram_message(123456789, "test"))
```

Use Python 3 (`print(...)`, not `print ...`). The function name in the test must match the `def` name exactly.

## Errors and debugging

- **Compile errors** (syntax, invalid code) appear on the list badge and in the editor card before save completes.
- **Symbol conflicts:** two active CustomFunctions cannot export the same function name; rename or deactivate one.
- **Runtime errors** in a method show the CustomFunction name, function name, and line when the failure happens inside exported code.
- Inactive CustomFunctions are removed from the runtime namespace immediately.

## Editor (Monaco / LSP)

The code editor autocomplete and hover for object methods include symbols from active CustomFunctions. After save, LSP caches refresh automatically.

## HTTP API

Base path: `/api/custom-functions` (admin API key or logged-in admin).

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/list` | List all CustomFunctions (metadata, errors, exported symbols) |
| `POST` | `/reload` | Reload entire registry from DB |
| `GET` | `/<name>` | Get one record (full code) |
| `POST` | `/` | Create (`name`, `code`, `test_code`, …) |
| `PUT` | `/<name>` | Update |
| `DELETE` | `/<name>` | Delete |
| `POST` | `/<name>/test` | Run test code (`code` override, optional `params`) |

## Python API (`app.core.lib.object`)

```python
from app.core.lib.object import (
    addCustomFunction,
    deleteCustomFunction,
    listCustomFunctions,
    runCustomFunctionTest,
)

addCustomFunction("helpers", code="def foo(): return 1", update=True)
listCustomFunctions()
runCustomFunctionTest("helpers", test_code="print(foo())")
deleteCustomFunction("helpers")
```

## Rules

1. Only **functions** (and optional module-level constants) are exported; names starting with `_` are ignored.
2. Each exported name must be **unique** among active CustomFunctions.
3. CustomFunction code runs with the same helper environment as object methods (`getProperty`, `setProperty`, `callPluginFunction`, etc.).
4. Use **Python 3** in tests and methods.
