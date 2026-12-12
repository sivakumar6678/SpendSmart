from flask import jsonify, request


def register_validation(app):
    fields = {'source': (100, False), 'category': (100, False), 'title': (100, False),
              'paymentMethod': (50, False), 'payment_method': (50, False),
              'notes': (255, True), 'otherSource': (100, True)}
    endpoints = {'api.add_income', 'api.add_expense', 'api.update_income', 'api.update_transaction',
                 'accounts.charge_card', 'api.refund_transaction', 'api.add_budget', 'api.update_budget', 'api.add_saving_goal', 'api.update_saving_goal'}

    @app.before_request
    def validate_text_fields():
        if request.method not in {'POST', 'PUT', 'PATCH'} or request.endpoint not in endpoints:
            return
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify(error='Expected a JSON object'), 400
        for name, (limit, empty) in fields.items():
            if name not in data:
                continue
            value = data[name]
            allow_empty = empty or (name == 'category' and 'budget' in request.endpoint)
            # JSON null on a budget category means "total budget" (the
            # route normalizes it to ''); accept it like an empty string.
            if value is None and allow_empty:
                continue
            if not isinstance(value, str) or len(value) > limit or (not allow_empty and not value.strip()):
                return jsonify(error=f'Enter valid {name} text (maximum {limit} characters)'), 400
        for name in ('date', 'target_date'):
            if name in data and (not isinstance(data[name], str) or not data[name].strip()):
                return jsonify(error=f'Enter a valid {name}'), 400
