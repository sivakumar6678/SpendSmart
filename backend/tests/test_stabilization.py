import os
import time
import tempfile
import unittest
from datetime import datetime, timedelta
from decimal import Decimal
from io import BytesIO
from base64 import b64decode
from pathlib import Path
from unittest.mock import patch

from flask_migrate import downgrade, upgrade
from sqlalchemy import inspect, text

os.environ.setdefault('JWT_SECRET_KEY', 'test-only-signing-key-at-least-32-bytes')
os.environ.setdefault('SQLALCHEMY_DATABASE_URI', 'sqlite://')

from app import create_app
from extensions import db
from models import Notification, PasswordResetToken, User


class January(datetime):
    @classmethod
    def now(cls, tz=None):
        return cls(2026, 1, 15, tzinfo=tz)


class SpendSmartTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        db_file = Path(self.directory.name) / 'test.sqlite'
        self.app = create_app({
            'TESTING': True,
            'JWT_SECRET_KEY': 'isolated-test-signing-key-at-least-32-bytes',
            'SQLALCHEMY_DATABASE_URI': f'sqlite:///{db_file}',
        })
        self.client = self.app.test_client()
        with self.app.app_context():
            upgrade()

    def call(self, method, endpoint, status, headers=None, **options):
        client = headers if headers is not None else self.client
        request_headers = {}
        if method in ('POST', 'PUT', 'PATCH', 'DELETE'):
            csrf = client.get_cookie('spendsmart_csrf')
            if csrf:
                request_headers['X-CSRF-TOKEN'] = csrf.value
        response = client.open('/api/' + endpoint, method=method, headers=request_headers, **options)
        self.assertEqual(response.status_code, status, response.get_data(as_text=True))
        return response.get_json()

    def register(self, name):
        user = dict(username=name, fullName='Test User', email=f'{name}@example.test', password='test-password')
        self.call('POST', 'signup', 201, json=user)
        return user

    def login(self, user):
        client = self.app.test_client()
        response = client.post('/api/login', json=user)
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        self.assertNotIn('token', response.get_json())
        self.assertIsNotNone(client.get_cookie('spendsmart_access', path='/api'))
        return client

    def entry(self, endpoint, headers, amount='0.10', date='2026-01-01'):
        self.call('POST', endpoint, 200, headers=headers, json={
            'source': 'Salary', 'category': 'Food', 'amount': amount,
            'date': date, 'paymentMethod': 'Cash',
        })

    def test_monthly_overview_includes_opening_balance_and_uses_full_period(self):
        headers = self.login(self.register('alice'))
        self.entry('add-income', headers, '180.00', '2025-12-31')
        self.entry('add-expense', headers, '30.00', '2025-12-31')
        for _ in range(10):
            self.entry('add-income', headers, '4.50', '2026-01-01')
            self.entry('add-expense', headers, '1.00', '2026-01-01')
        self.call('POST', 'add-income', 200, headers=headers, json={
            'source': 'Gift', 'amount': '5.00', 'date': '2026-01-02', 'paymentMethod': 'Cash',
        })
        other = self.login(self.register('other'))
        self.entry('add-income', other, '500.00', '2026-01-01')
        self.entry('add-expense', other, '200.00', '2026-01-01')
        result = self.call('GET', 'overview?month=1&year=2026', 200, headers=headers)
        self.assertEqual((result['openingBalance'], result['income'], result['totalIncome'], result['netBalance']),
                         (150, 50, 200, 190))
        self.assertEqual(result['incomeSources'], [{'label': 'Salary', 'amount': 45}, {'label': 'Gift', 'amount': 5}])
        self.assertEqual(result['categories'], [{'label': 'Food', 'amount': 10}])
        self.assertEqual(result['paymentMethods'], [{'label': 'Cash', 'amount': 10}])
        self.assertEqual(len(result['recent']), 8)

    def test_accounts_transfers_and_entry_details_are_scoped(self):
        alice = self.login(self.register('alice'))
        bob = self.login(self.register('bob'))

        def account(headers, name, kind, opening):
            return self.call('POST', 'accounts', 201, headers=headers,
                             json=dict(name=name, kind=kind, openingBalance=opening))['id']

        bank = account(alice, 'Bank', 'bank', '100.00')
        savings = account(alice, 'Savings', 'savings', '25.00')
        other = account(bob, 'Wallet', 'wallet', '30.00')
        entry = {'source': 'Salary', 'date': '2026-01-01', 'amount': '10.10',
                 'accountId': bank, 'paymentMethod': 'Bank Transfer'}
        self.call('POST', 'add-income', 400, headers=bob, json=entry)
        self.call('POST', 'add-income', 200, headers=alice, json=entry)
        row, = self.call('GET', 'incomes/filter', 200, headers=alice)['incomes']
        self.call('GET', f"incomes/{row['id']}", 404, headers=bob)
        self.assertEqual(self.call('GET', f"incomes/{row['id']}", 200, headers=alice)['accountId'], bank)
        transfer = {'fromAccountId': bank, 'toAccountId': savings, 'amount': '30.10', 'date': '2026-01-01'}
        self.call('POST', 'account-transfers', 400, headers=alice, json={**transfer, 'toAccountId': other})
        transaction = self.call('POST', 'account-transfers', 201, headers=alice, json=transfer)['id']
        data = self.call('GET', 'accounts', 200, headers=alice)
        self.assertEqual((data['availableBalance'], data['fullBalance']), (80, 135.10))
        monthly = self.call('GET', 'overview?month=1&year=2026', 200, headers=alice)
        self.assertEqual((monthly['income'], monthly['expenses']), (10.10, 0))
        self.call('DELETE', f'account-transfers/{transaction}', 404, headers=bob)
        self.call('DELETE', f'account-transfers/{transaction}', 200, headers=alice)
        self.assertEqual(self.call('GET', 'accounts', 200, headers=alice)['availableBalance'], 110.10)

    def test_combined_history_search_filters_and_pagination(self):
        alice = self.login(self.register('alice'))
        bob = self.login(self.register('bob'))
        for _ in range(26):
            self.entry('add-income', alice, '1.00', '2026-01-01')
        self.entry('add-income', bob, '999.00', '2026-01-01')
        self.call('POST', 'add-expense', 200, headers=alice, json={
            'category': 'Food', 'amount': '12.00', 'date': '2026-01-02',
            'paymentMethod': 'Cash', 'notes': 'Lunch 20% off',
        })
        source = self.call('POST', 'accounts', 201, headers=alice,
                           json={'name': 'Pocket', 'kind': 'cash'})['id']
        destination = self.call('POST', 'accounts', 201, headers=alice,
                                json={'name': 'Travel fund', 'kind': 'savings'})['id']
        self.call('POST', 'account-transfers', 201, headers=alice, json={
            'fromAccountId': source, 'toAccountId': destination, 'amount': '3.00', 'date': '2026-01-03',
        })
        first = self.call('GET', 'history', 200, headers=alice)
        second = self.call('GET', 'history?page=2', 200, headers=alice)
        self.assertTrue(first['hasMore'])
        self.assertFalse(second['hasMore'])
        self.assertEqual((len(first['items']), len(second['items'])), (25, 3))
        self.assertEqual([item['type'] for item in first['items'][:3]], ['transfer', 'expense', 'income'])
        self.assertEqual({item['amount'] for item in second['items']}, {1})
        self.assertEqual(len(self.call('GET', 'history', 200, headers=bob)['items']), 1)
        expense, = self.call('GET', 'history?q=LUNCH%2020%25', 200, headers=alice)['items']
        self.assertEqual(expense['label'], 'Food')
        transfer, = self.call('GET', 'history?type=transfer&q=travel&start=2026-01-03&end=2026-01-03',
                              200, headers=alice)['items']
        self.assertEqual(transfer['destination'], 'Travel fund')
        self.assertEqual(self.call('GET', 'history?q=%25', 200, headers=alice)['items'], [expense])
        self.call('GET', 'history?start=2026-01-03&end=2026-01-01', 400, headers=alice)

    def test_account_and_transfer_corrections(self):
        alice = self.login(self.register('alice'))
        bob = self.login(self.register('bob'))
        first = self.call('POST', 'accounts', 201, headers=alice,
                          json=dict(name='Cash', kind='cash', openingBalance='100'))['id']
        second = self.call('POST', 'accounts', 201, headers=alice,
                           json=dict(name='Savings', kind='savings', openingBalance='0'))['id']
        updated = dict(name='Bank', kind='bank', openingBalance='120.25')
        self.call('PUT', f'accounts/{first}', 404, headers=bob, json=updated)
        self.call('PUT', f'accounts/{first}', 200, headers=alice, json=updated)
        transfer = dict(fromAccountId=first, toAccountId=second, amount='20', date='2026-01-01')
        identifier = self.call('POST', 'account-transfers', 201, headers=alice, json=transfer)['id']
        self.call('PUT', f'account-transfers/{identifier}', 404, headers=bob, json=transfer)
        self.call('PUT', f'account-transfers/{identifier}', 400, headers=alice, json={**transfer, 'amount': '-1'})
        self.call('PUT', f'account-transfers/{identifier}', 200, headers=alice, json={**transfer, 'amount': '10.25'})
        balances = self.call('GET', 'accounts', 200, headers=alice)
        self.assertEqual((balances['availableBalance'], balances['fullBalance']), (110, 120.25))
        self.assertEqual(balances['accounts'][0]['name'], 'Bank')

    def test_recurring_entries_record_skip_pause_and_replay(self):
        from datetime import date
        from schedules import next_date
        self.assertEqual(next_date(date(2024, 1, 31), 'monthly', date(2024, 1, 31)), date(2024, 2, 29))
        self.assertEqual(next_date(date(2024, 2, 29), 'monthly', date(2024, 1, 31)), date(2024, 3, 31))
        self.assertEqual(next_date(date(2024, 2, 29), 'yearly', date(2024, 2, 29)), date(2025, 2, 28))
        alice = self.login(self.register('alice'))
        bob = self.login(self.register('bob'))
        item = self.call('POST', 'schedules', 201, headers=alice, json={
            'title': 'Rent', 'kind': 'expense', 'label': 'Housing', 'amount': '100.10',
            'paymentMethod': 'Cash', 'frequency': 'monthly', 'nextDue': '2024-01-31',
        })
        route = f"schedules/{item['id']}/occurrences"
        self.call('POST', route, 404, headers=bob, json={'action': 'record', 'dueDate': '2024-01-31'})
        self.call('POST', route, 201, headers=alice, json={'action': 'record', 'dueDate': '2024-01-31'})
        self.call('POST', route, 200, headers=alice, json={'action': 'record', 'dueDate': '2024-01-31'})
        rows = self.call('GET', 'transactions/filter', 200, headers=alice)['transactions']
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['amount'], 100.10)
        self.call('POST', route, 201, headers=alice, json={'action': 'skip', 'dueDate': '2024-02-29'})
        self.call('PATCH', f"schedules/{item['id']}", 200, headers=alice, json={'active': False})
        self.call('POST', route, 409, headers=alice, json={'action': 'record', 'dueDate': '2024-03-31'})
        self.call('PATCH', f"schedules/{item['id']}", 200, headers=alice, json={'active': True})
        schedule, = self.call('GET', 'schedules', 200, headers=alice)['schedules']
        self.assertEqual(schedule['nextDue'], '2024-03-31')

    def test_recurring_income_validation_and_future_guard(self):
        from models import Income
        alice = self.login(self.register('alice'))
        body = dict(title='Salary', kind='income', label='Work', amount='12.34',
                    paymentMethod='Cash', frequency='weekly', nextDue='2024-01-01')
        for changes in ({'amount': '-1'}, {'frequency': 'daily'}, {'nextDue': 'invalid'}, {'accountId': 999}):
            self.call('POST', 'schedules', 400, headers=alice, json={**body, **changes})
        item = self.call('POST', 'schedules', 201, headers=alice, json=body)
        self.call('POST', f"schedules/{item['id']}/occurrences", 201, headers=alice,
                  json={'action': 'record', 'dueDate': '2024-01-01'})
        with self.app.app_context():
            income, = Income.query.all()
            self.assertEqual(income.amount, Decimal('12.34'))
            self.assertEqual(income.source, 'Work')
        future = self.call('POST', 'schedules', 201, headers=alice, json={**body, 'nextDue': '9997-01-01'})
        self.call('POST', f"schedules/{future['id']}/occurrences", 409, headers=alice,
                  json={'action': 'record', 'dueDate': '9997-01-01'})

    def test_authentication_and_password_change(self):
        user = self.register('alice')
        headers = self.login(user)
        payload = dict(email=user['email'], newPassword='new-password', confirmNewPassword='new-password')
        self.call('GET', 'user-data', 401)
        self.call('POST', 'reset-password', 400, json=payload)
        self.call('POST', 'reset-password', 401, json={**payload, 'password': 'wrong'})
        self.call('POST', 'reset-password', 200, json={**payload, 'password': user['password']})
        self.call('GET', 'user-data', 401, headers=headers)
        self.call('POST', 'login', 401, json=user)
        self.call('GET', 'user-data', 200, headers=self.login({**user, 'password': 'new-password'}))

    def test_email_recovery_is_single_use_and_scoped(self):
        user = self.register('alice')
        bob = self.register('bob')
        headers = self.login(user)
        self.call('POST', 'password-recovery', 503, json={'email': user['email']})
        self.app.config.update(SMTP_HOST='smtp.example.test', SMTP_FROM='mail@example.test')
        with patch('routes.send_recovery_code') as send:
            known = self.call('POST', 'password-recovery', 202, json={'email': user['email']})
            unknown = self.call('POST', 'password-recovery', 202, json={'email': 'unknown@example.test'})
            self.assertEqual(known, unknown)
            send.assert_called_once()
            recipient, code = send.call_args.args
            self.assertEqual(recipient, user['email'])
        payload = dict(newPassword='email-password', confirmNewPassword='email-password', recoveryCode=code)
        self.call('POST', 'reset-password', 400, json={**payload, 'email': bob['email']})
        self.call('POST', 'reset-password', 200, json={**payload, 'email': user['email']})
        self.call('POST', 'reset-password', 400, json={**payload, 'email': user['email']})
        self.call('GET', 'user-data', 401, headers=headers)

    def test_logout_revokes_only_current_session(self):
        user = self.register('logout')
        first = self.login(user)
        second = self.login(user)
        old_cookie = first.get_cookie('spendsmart_access', path='/api').value
        self.call('POST', 'logout', 200, headers=first, json={})
        self.call('GET', 'user-data', 401, headers=first)
        first.set_cookie('spendsmart_access', old_cookie, path='/api')
        self.call('GET', 'user-data', 401, headers=first)
        self.call('GET', 'user-data', 200, headers=second)

    def test_profile_validation_is_atomic(self):
        alice = self.login(self.register('alice'))
        self.register('bob')
        for data in ({'fullName': ' '}, {'email': 'bad'}, {'gender': 'x' * 11}):
            self.call('POST', 'update-profile', 400, headers=alice, data=data)
        self.call('POST', 'update-profile', 409, headers=alice,
                  data={'fullName': 'Changed', 'email': 'bob@example.test'})
        current = self.call('GET', 'user-data', 200, headers=alice)
        self.assertEqual(current['fullName'], 'Test User')
        self.call('POST', 'update-profile', 200, headers=alice,
                  data={'fullName': 'Updated User', 'email': 'updated@example.test'})

    def test_duplicate_budget_create_and_edit(self):
        alice = self.login(self.register('alice'))
        bob = self.login(self.register('bob'))
        body = dict(category='Food', amount='100', month=1, year=2026)
        first = self.call('POST', 'budgets', 201, headers=alice, json=body)
        self.call('POST', 'budgets', 409, headers=alice, json={**body, 'category': ' food '})
        self.call('POST', 'budgets', 201, headers=bob, json=body)
        second = self.call('POST', 'budgets', 201, headers=alice, json={**body, 'category': 'Travel'})
        self.call('PUT', f"budgets/{second['id']}", 409, headers=alice, json={'category': 'Food'})
        self.call('PUT', f"budgets/{first['id']}", 200, headers=alice, json={'amount': '120'})
        categories = {row['category'] for row in self.call('GET', 'budgets', 200, headers=alice)['budgets']}
        self.assertEqual(categories, {'Food', 'Travel'})

    def test_auth_rate_limit(self):
        for _ in range(20):
            self.call('POST', 'login', 401, json={'email': 'unknown@example.test', 'password': 'wrong'})
        response = self.client.post('/api/login', json={})
        self.assertEqual(response.status_code, 429)
        self.assertEqual(response.headers['Retry-After'], '60')

    def test_transaction_crud_and_isolation(self):
        alice = self.login(self.register('alice'))
        bob = self.login(self.register('bob'))
        for endpoint, collection in [('add-income', 'incomes'), ('add-expense', 'transactions')]:
            self.entry(endpoint, alice)
            row, = self.call('GET', collection + '/filter', 200, headers=alice)[collection]
            route = f"{collection}/{row['id']}"
            self.assertEqual(self.call('GET', collection + '/filter', 200, headers=bob)[collection], [])
            self.call('PUT', route, 404, headers=bob, json={'amount': '10.00'})
            self.call('DELETE', route, 404, headers=bob)
            changed = self.call('PUT', route, 200, headers=alice, json={'amount': '0.31', 'paymentMethod': 'UPI'})
            self.assertEqual((changed['amount'], changed['paymentMethod']), (0.31, 'UPI'))
            self.call('DELETE', route, 200, headers=alice)

    @patch('routes.datetime', January)
    def test_decimal_totals_and_year_boundary(self):
        headers = self.login(self.register('alice'))
        self.entry('add-income', headers, '0.10', '2025-12-31')
        self.entry('add-income', headers, '0.20', '2026-01-01')
        self.entry('add-expense', headers, '0.10', '2026-01-31')
        self.entry('add-expense', headers, '0.20', '2025-12-31')
        data = self.call('GET', 'user-data', 200, headers=headers)
        self.assertEqual((data['totalIncome'], data['totalExpenses'], data['accountBalance']), (0.30, 0.30, 0))
        self.assertEqual((data['totalMonthlyIncome'], data['totalMonthlyExpenses']), (0.20, 0.10))
        insights = self.call('GET', 'financial-insights', 200, headers=headers)['insights']
        self.assertIn('Spending Decreased', [insight['title'] for insight in insights])
        methods = self.call('GET', 'payment-method-analysis', 200, headers=headers)
        self.assertEqual(methods['payment_method_analysis'][0]['total'], 0.10)

    @patch('routes.datetime', January)
    def test_budget_read_only_and_notification_deduplication(self):
        headers = self.login(self.register('alice'))
        self.call('POST', 'budgets', 400, headers=headers, json={'month': 13, 'amount': '1'})
        self.call('POST', 'budgets', 201, headers=headers, json={'category': 'Food', 'amount': '1.00'})
        self.entry('add-expense', headers, '0.95')
        analysis = self.call('GET', 'budget-analysis', 200, headers=headers)['budget_analysis'][0]
        self.assertEqual((analysis['spent'], analysis['remaining'], analysis['percentage']), (0.95, 0.05, 95))
        self.assertEqual(self.call('GET', 'notifications', 200, headers=headers)['unread_count'], 1)
        for _ in range(3):
            self.call('POST', 'budget-analysis', 200, headers=headers)
        self.assertEqual(self.call('GET', 'notifications', 200, headers=headers)['unread_count'], 2)

    def test_saving_goal_and_achievement(self):
        headers = self.login(self.register('alice'))
        goal = self.call('POST', 'saving-goals', 201, headers=headers, json={
            'title': 'Laptop', 'target_amount': '1.00', 'current_amount': '1.01', 'target_date': '2026-02-01',
        })
        self.assertTrue(goal['completed'])
        self.assertEqual(self.call('GET', 'achievements', 200, headers=headers)['achievements'], [])
        for _ in range(2):
            achievements = self.call('POST', 'achievements', 200, headers=headers)['achievements']
            self.assertEqual(len(achievements), 1)
        lowered = self.call('PUT', f"saving-goals/{goal['id']}", 200, headers=headers, json={'current_amount': '0.99'})
        self.assertFalse(lowered['completed'])

    def test_invalid_input(self):
        headers = self.login(self.register('alice'))
        for value in ['NaN', 'Infinity', '0.001', '-1', '0', True, 10**17]:
            self.call('POST', 'add-expense', 400, headers=headers, json={
                'category': 'Food', 'amount': value, 'date': '2026-01-01', 'paymentMethod': 'UPI',
            })
        self.call('GET', 'transactions/filter?start_date=bad', 400, headers=headers)
        self.call('POST', 'notifications/mark-read', 400, headers=headers, json={'notification_ids': False})

    def test_notifications_count_includes_older_rows(self):
        headers = self.login(self.register('alice'))
        with self.app.app_context():
            user = User.query.one()
            db.session.add_all(Notification(user_id=user.id, message=str(i)) for i in range(55))
            db.session.commit()
        data = self.call('GET', 'notifications', 200, headers=headers)
        self.assertEqual((len(data['notifications']), data['unread_count']), (50, 55))
        self.call('POST', 'notifications/mark-read', 200, headers=headers, json={'notification_ids': []})
        self.assertEqual(self.call('GET', 'notifications', 200, headers=headers)['unread_count'], 0)

    def test_cors_uses_allowlist(self):
        for origin, expected in [('http://localhost:5173', 'http://localhost:5173'), ('https://unknown.test', None)]:
            response = self.client.options('/api/login', headers={
                'Origin': origin, 'Access-Control-Request-Method': 'POST',
            })
            self.assertEqual(response.headers.get('Access-Control-Allow-Origin'), expected)
            self.assertEqual(response.headers.get('Access-Control-Allow-Credentials'), 'true' if expected else None)

    def test_financial_write_preflight_is_not_json_validated(self):
        for endpoint, method in [('add-income', 'POST'), ('add-expense', 'POST'),
                                 ('incomes/1', 'PUT'), ('transactions/1', 'PUT')]:
            response = self.client.options('/api/' + endpoint, headers={
                'Origin': 'http://localhost:5173',
                'Access-Control-Request-Method': method,
                'Access-Control-Request-Headers': 'authorization,content-type',
            })
            self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
            self.assertEqual(response.headers.get('Access-Control-Allow-Origin'), 'http://localhost:5173')

    def test_transaction_filters_paginate(self):
        headers = self.login(self.register('alice'))
        for amount in ('1.00', '2.00', '3.00'):
            self.entry('add-expense', headers, amount)
        result = self.call('GET', 'transactions/filter?limit=1&offset=1', 200, headers=headers)
        self.assertEqual([row['amount'] for row in result['transactions']], [2])
        self.call('GET', 'transactions/filter?limit=101', 400, headers=headers)

    def test_profile_upload_is_scoped_and_rejects_svg(self):
        headers = self.login(self.register('alice'))
        try:
            upload_dir = tempfile.TemporaryDirectory(dir=self.app.root_path)
            self.addCleanup(upload_dir.cleanup)
            self.app.config['UPLOAD_FOLDER'] = upload_dir.name
            self.call('POST', 'update-profile', 400, headers=headers,
                      data={'profileImage': (BytesIO(b'<svg/>'), 'avatar.svg')})
            png = b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jHRsAAAAASUVORK5CYII=')
            profile = self.call('POST', 'update-profile', 200, headers=headers,
                                data={'profileImage': (BytesIO(png), '../../avatar.png')})
            path = Path(self.app.root_path) / profile['profilePic']
            self.assertEqual(path.parent, Path(upload_dir.name))
            from PIL import Image
            with Image.open(path) as stored:
                self.assertEqual(stored.size, (1, 1))
                self.assertEqual(stored.format, 'PNG')
            self.call('POST', 'update-profile', 400, headers=headers,
                      data={'profileImage': (BytesIO(b'not an image'), 'fake.png')})
        finally:
            self.app.config['UPLOAD_FOLDER'] = 'static/uploads/'

    def test_migration_round_trip_preserves_cent_values(self):
        with self.app.app_context():
            downgrade(revision='6b1790d22f0b')
            db.session.execute(text("INSERT INTO users(id,username,full_name,email,password_hash) VALUES (1,'migration','Test','m@example.test','unused')"))
            db.session.execute(text("INSERT INTO incomes(user_id,source,amount,date,payment_method) VALUES (1,'Salary',1.25,'2026-01-01','Cash')"))
            db.session.commit()
            upgrade()
            self.assertEqual(Decimal(str(db.session.execute(text('SELECT amount FROM incomes')).scalar_one())), Decimal('1.25'))
            self.assertEqual(inspect(db.engine).get_columns('incomes')[3]['type'].scale, 2)

    def test_text_validation_rejects_invalid_shapes_and_preserves_record(self):
        headers = self.login(self.register('validation'))
        for source in ([], ' ', 'x' * 101):
            self.call('POST', 'add-income', 400, headers=headers,
                      json=dict(source=source, amount='1.25', date='2026-01-01'))
        self.entry('add-income', headers, '1.25')
        item = self.call('GET', 'incomes/filter', 200, headers=headers)['incomes'][0]
        self.call('PUT', f"incomes/{item['id']}", 400, headers=headers, json={'source': ''})
        self.call('PUT', f"incomes/{item['id']}", 400, headers=headers, json={'date': ''})
        unchanged = self.call('GET', f"incomes/{item['id']}", 200, headers=headers)
        self.assertEqual(unchanged['source'], 'Salary')

    def test_token_expiration_with_naive_database_timestamp(self):
        self.assertFalse(PasswordResetToken(expires_at=datetime(2000, 1, 1)).is_valid())
        self.assertTrue(PasswordResetToken(expires_at=datetime(2100, 1, 1)).is_valid())

    def test_cookie_session_flags_and_csrf(self):
        user = self.register('cookieuser')
        client = self.app.test_client()
        response = client.post('/api/login', json=user)
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('token', response.get_json())
        cookies = response.headers.getlist('Set-Cookie')
        access = next(value for value in cookies if value.startswith('spendsmart_access='))
        csrf = next(value for value in cookies if value.startswith('spendsmart_csrf='))
        self.assertIn('HttpOnly', access)
        self.assertIn('SameSite=Lax', access)
        self.assertIn('Path=/api', access)
        self.assertNotIn('HttpOnly', csrf)
        self.assertEqual(client.get('/api/session').status_code, 200)
        body = dict(source='Salary', amount='1.25', date='2026-01-01', paymentMethod='Cash')
        self.assertEqual(client.post('/api/add-income', json=body).status_code, 401)
        self.call('POST', 'add-income', 200, headers=client, json=body)
        row = self.call('GET', 'incomes/filter', 200, headers=client)['incomes'][0]
        self.assertEqual(client.put(f"/api/incomes/{row['id']}", json={'amount': '2.00'}).status_code, 401)
        self.assertEqual(client.delete(f"/api/incomes/{row['id']}").status_code, 401)
        self.call('POST', 'logout', 200, headers=client, json={})
        self.assertIsNone(client.get_cookie('spendsmart_access', path='/api'))
        self.assertEqual(client.get('/api/session').status_code, 401)
        self.app.config['JWT_COOKIE_SECURE'] = True
        secure = self.app.test_client().post('/api/login', json=user)
        secure_access = next(value for value in secure.headers.getlist('Set-Cookie') if value.startswith('spendsmart_access='))
        self.assertIn('Secure', secure_access)

    def test_expired_cookie_and_bearer_header_are_rejected(self):
        user = self.register('expiry')
        self.app.config['JWT_ACCESS_TOKEN_EXPIRES'] = timedelta(seconds=1)
        client = self.app.test_client()
        self.assertEqual(client.post('/api/login', json=user).status_code, 200)
        time.sleep(2)
        self.assertEqual(client.get('/api/session').status_code, 401)
        self.app.config['JWT_ACCESS_TOKEN_EXPIRES'] = timedelta(hours=1)
        from flask_jwt_extended import create_access_token
        with self.app.app_context():
            token = create_access_token(identity=str(User.query.one().id))
        self.assertEqual(self.client.get('/api/session', headers={'Authorization': 'Bearer ' + token}).status_code, 401)

    def test_cookie_sessions_keep_financial_users_separate(self):
        alice = self.login(self.register('owner'))
        bob = self.login(self.register('visitor'))
        self.entry('add-income', alice, '7.50')
        row = self.call('GET', 'incomes/filter', 200, headers=alice)['incomes'][0]
        self.assertEqual(self.call('GET', 'incomes/filter', 200, headers=bob)['incomes'], [])
        self.call('GET', f"incomes/{row['id']}", 404, headers=bob)
        self.call('PUT', f"incomes/{row['id']}", 404, headers=bob, json={'amount': '99.00'})
        self.call('DELETE', f"incomes/{row['id']}", 404, headers=bob)
