"""CustomFunctions — shared user Python helpers for object methods."""

import ast

from flask import redirect, request, url_for

from app import safe_translate as _
from flask_login import current_user
from app.core.lib.object import runCustomFunctionTest
from app.core.main.BasePlugin import BasePlugin
from app.core.main.CustomFunctionRegistry import custom_function_registry
from app.core.models.CustomFunctions import CustomFunction
from app.database import session_scope, get_now_to_utc, row2dict


def _cf_to_dict(row: CustomFunction) -> dict:
    return row2dict(row)


class CustomFunctions(BasePlugin):
    def __init__(self, app):
        super().__init__(app, "CustomFunctions")
        self.title = "Custom Functions"
        self.description = "Reusable Python functions for object methods and automations"
        self.category = "System"
        self.system = True
        self.version = 4

    def initialization(self):
        # Registry is loaded in createApp(); no duplicate load_all here.
        pass

    def admin(self, request):
        op = request.args.get('op', '')
        name = request.args.get('name', '').strip()
        active_tab = request.args.get('tab', 'code')
        message = None
        message_type = 'info'
        test_output = None
        test_success = None

        if request.method == 'POST':
            action = request.form.get('action', '')
            name = (request.form.get('name') or name).strip()

            if action == 'create':
                new_name = (request.form.get('new_name') or '').strip()
                if not new_name:
                    message = _('Name is required.')
                    message_type = 'danger'
                else:
                    with session_scope() as session:
                        if session.query(CustomFunction).filter(CustomFunction.name == new_name).one_or_none():
                            message = _('CustomFunction "{name}" already exists.').format(name=new_name)
                            message_type = 'danger'
                        else:
                            row = CustomFunction()
                            row.name = new_name
                            row.description = request.form.get('description', '')
                            row.code = request.form.get('code', '') or ''
                            row.test_code = request.form.get('test_code', '') or ''
                            row.active = True
                            row.order = int(request.form.get('order', 0) or 0)
                            row.updated = get_now_to_utc()
                            session.add(row)
                            session.commit()
                    custom_function_registry.reload(new_name)
                    return redirect(url_for('CustomFunctions.module', name=new_name))

            elif action in ('save', 'test') and name:
                code = request.form.get('code', '') or ''
                test_code = request.form.get('test_code', '') or ''
                active = request.form.get('active') == 'on'
                active_tab = 'test' if action == 'test' else 'code'

                try:
                    ast.parse(code)
                except SyntaxError as ex:
                    message = _('Syntax error in function code: {error}').format(error=ex)
                    message_type = 'danger'
                else:
                    ok, err, bindings = custom_function_registry.validate_exported_symbols(
                        name, code, active=active
                    )
                    if not ok:
                        message = err
                        message_type = 'danger'
                    else:
                        with session_scope() as session:
                            row = session.query(CustomFunction).filter(CustomFunction.name == name).one_or_none()
                            if row:
                                row.description = request.form.get('description', '')
                                row.code = code
                                row.test_code = test_code
                                row.active = active
                                row.order = int(request.form.get('order', 0) or 0)
                                row.updated = get_now_to_utc()
                                session.commit()

                        if not custom_function_registry.reload(
                            name, precompiled=bindings if active else None
                        ):
                            errors = custom_function_registry.get_compile_errors()
                            message = errors.get(name, _('Reload failed.'))
                            message_type = 'danger'
                        elif action == 'save':
                            message = _('Saved and reloaded.')
                            message_type = 'success'
                        elif not test_code.strip():
                            message = _('Test code is empty.')
                            message_type = 'warning'
                        else:
                            username = getattr(current_user, "username", None)
                            if current_user.is_authenticated and username:
                                execution_source = f"WS:{username}"
                            else:
                                execution_source = f"CustomFunction.test:{name}"
                            test_output, test_success = runCustomFunctionTest(
                                name,
                                test_code=test_code,
                                params=None,
                                execution_source=execution_source,
                            )

            elif action == 'delete' and name:
                with session_scope() as session:
                    row = session.query(CustomFunction).filter(CustomFunction.name == name).one_or_none()
                    if row:
                        session.delete(row)
                        session.commit()
                custom_function_registry.reload(name)
                return redirect(url_for('CustomFunctions.module'))

        items = []
        selected = None
        with session_scope() as session:
            rows = session.query(CustomFunction).order_by(CustomFunction.order, CustomFunction.name).all()
            items = [_cf_to_dict(r) for r in rows]
            if name:
                row = session.query(CustomFunction).filter(CustomFunction.name == name).one_or_none()
                if row:
                    selected = _cf_to_dict(row)

        compile_errors = custom_function_registry.get_compile_errors()

        return self.render(
            'custom_functions.html',
            {
                'title': self.title,
                'items': items,
                'selected': selected,
                'selected_name': name,
                'active_tab': active_tab,
                'compile_errors': compile_errors,
                'message': message,
                'message_type': message_type,
                'test_output': test_output,
                'test_success': test_success,
            },
        )



    # --- MCP integration ---

    def mcp_capabilities(self):
        from plugins.CustomFunctions import mcp_support
        return mcp_support.mcp_capabilities()

    def mcp_config_schema(self):
        from plugins.CustomFunctions import mcp_support
        return mcp_support.mcp_config_schema()

    def mcp_entity_schema(self, collection: str):
        from plugins.CustomFunctions import mcp_support
        return mcp_support.mcp_entity_schema(collection)

    def mcp_list_entities(self, collection: str, query: str = None, limit: int = 100, active_only=None):
        from plugins.CustomFunctions import mcp_support
        return mcp_support.mcp_list_entities(collection, query=query, limit=limit, active_only=active_only)

    def mcp_get_entity(self, collection: str, entity_id):
        from plugins.CustomFunctions import mcp_support
        return mcp_support.mcp_get_entity(collection, entity_id)

    def mcp_upsert_entity(self, collection: str, payload: dict, entity_id=None):
        from plugins.CustomFunctions import mcp_support
        return mcp_support.mcp_upsert_entity(collection, payload, entity_id=entity_id)

    def mcp_delete_entity(self, collection: str, entity_id):
        from plugins.CustomFunctions import mcp_support
        return mcp_support.mcp_delete_entity(collection, entity_id)

    def mcp_validate_entity_code(self, collection: str, code: str):
        from plugins.CustomFunctions import mcp_support
        return mcp_support.mcp_validate_entity_code(collection, code)

    def mcp_run_entity_dry(self, collection: str, code: str, context: dict = None):
        from plugins.CustomFunctions import mcp_support
        return mcp_support.mcp_run_entity_dry(collection, code, context=context)

    def mcp_invoke(self, operation: str, params: dict = None):
        from plugins.CustomFunctions import mcp_support
        return mcp_support.mcp_invoke(operation, params or {})

    def mcp_entity_revision(self, collection: str, entity_id):
        from plugins.CustomFunctions import mcp_support
        return mcp_support.mcp_entity_revision(collection, entity_id)

    def mcp_validate_entity(self, collection: str, payload: dict, entity_id=None):
        from plugins.CustomFunctions import mcp_support
        return mcp_support.mcp_validate_entity(collection, payload, entity_id=entity_id)

    def mcp_tools(self):
        from plugins.CustomFunctions import mcp_support
        return mcp_support.mcp_descriptors()[0]

    def mcp_resources(self):
        from plugins.CustomFunctions import mcp_support
        return mcp_support.mcp_descriptors()[1]

    def mcp_prompts(self):
        from plugins.CustomFunctions import mcp_support
        return mcp_support.mcp_descriptors()[2]

    def mcp_read_resource(self, path: str):
        from plugins.CustomFunctions import mcp_support
        return mcp_support.mcp_read_resource(path)

    def mcp_get_prompt(self, name: str, arguments: dict = None):
        from plugins.CustomFunctions import mcp_support
        return mcp_support.mcp_get_prompt(name, arguments or {})
