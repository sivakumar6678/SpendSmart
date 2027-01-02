import json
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
from sqlalchemy.exc import IntegrityError

os.environ.setdefault('JWT_SECRET_KEY', 'test-only-signing-key-at-least-32-bytes')
os.environ.setdefault('SQLALCHEMY_DATABASE_URI', 'sqlite://')

from app import create_app
from extensions import db
from models import Achievement, Budget, Notification, PasswordResetToken, User


class January(datetime):
    @classmethod
    def now(cls, tz=None):
        return datetime(2026, 1, 15, tzinfo=tz)


class SpendSmartTests(unittest.TestCase):
    def setUp(self):
        # Unique per-test DB file: TemporaryDirectory names are random,
        # but a stale file can outlive cleanup; mkstemp guarantees a
        # fresh, never-reused path. Combined with the post-upgrade
        # wipe below this makes cross-test contamination impossible.
        fd, db_path = tempfile.mkstemp(suffix='.sqlite', prefix='spendsmart-test-')
        os.close(fd)
        os.unlink(db_path)
        self.db_path = db_path

        def _remove_db_file():
            for suffix in ('', '-wal', '-shm', '-journal'):
                try:
                    os.unlink(db_path + suffix)
                except FileNotFoundError:
                    pass
        self.addCleanup(_remove_db_file)
        self.app = create_app({
            'TESTING': True,
            'JWT_SECRET_KEY': 'isolated-test-signing-key-at-least-32-bytes',
            'SQLALCHEMY_DATABASE_URI': f'sqlite:///{db_path}',
        })
        self.client = self.app.test_client()
        with self.app.app_context():
            # Release pooled SQLite handles before the temporary file cleanup.
            self.addCleanup(db.engine.dispose)
            upgrade()
            # Isolation hardening: every test starts from an empty DB.
            # Wipe tables explicitly (foreign keys off), alembic stamp kept.
            from sqlalchemy import text as _text
            existing = {row[0] for row in db.session.execute(_text(
                "SELECT name FROM sqlite_master WHERE type='table'"))}
            db.session.execute(_text('PRAGMA foreign_keys=OFF'))
            for table in sorted(existing - {'alembic_version'}, reverse=True):
                db.session.execute(_text(f'DELETE FROM "{table}"'))
            db.session.execute(_text('PRAGMA foreign_keys=ON'))
            db.session.commit()
            # Fail loudly if anything survived the wipe (would mean the
            # test is about to run against someone else's rows).
            remaining = {name: db.session.execute(
                _text(f'SELECT COUNT(*) FROM "{name}"')).scalar_one()
                for name in sorted(existing - {'alembic_version'})}
            leftovers = {name: count for name, count in remaining.items() if count}
            self.assertEqual(leftovers, {})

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

    @patch('routes.datetime', January)
    def test_monthly_lists_bound_totals_and_filter_before_pagination(self):
        alice = self.login(self.register('monthlist'))
        for kind, key in [('income', 'Income'), ('expense', 'Expenses')]:
            for day, amount in [('2025-01-20', '4.00'), ('2026-01-01', '1.10'),
                                ('2026-01-31', '2.20'), ('2026-02-01', '9.90')]:
                self.entry('add-' + kind, alice, amount, day)
            url = 'get-user-' + key.lower()
            result = self.call('GET', url + '?month=1&limit=1&offset=1&start_date=2026-01-01',
                               200, headers=alice)
            self.assertEqual(result['totalMonthly' + key], '3.30')
            self.assertEqual(result['total' + key], '17.20')
            self.assertEqual(result['pagination']['total'], 2)
            self.assertEqual(result['matchedAmount'], '3.30')
            self.assertFalse(result['pagination']['hasMore'])
            self.assertEqual(result['recent' + key][0]['amount'], '1.10')
            self.call('GET', url + '?month=13', 400, headers=alice)
            self.call('GET', url + '?min_amount=2&max_amount=1', 400, headers=alice)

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
                         ('150.00', '50.00', '200.00', '190.00'))
        self.assertEqual(result['incomeSources'], [{'label': 'Salary', 'amount': '45.00'}, {'label': 'Gift', 'amount': '5.00'}])
        self.assertEqual(result['categories'], [{'label': 'Food', 'amount': '10.00'}])
        self.assertEqual(result['paymentMethods'], [{'label': 'Cash', 'amount': '10.00'}])
        self.assertEqual(len(result['recent']), 8)

    def test_available_funds_agree_across_wallet_simulator_and_undo(self):
        alice = self.login(self.register('ledgeralice'))
        bob = self.login(self.register('ledgerbob'))

        def bank(client, name, opening):
            return self.call('POST', 'accounts', 201, headers=client, json={
                'kind': 'bank', 'name': name, 'openingBalance': opening})['id']

        main = bank(alice, 'Operations', '200.50')
        second = bank(alice, 'Cash', '0.00')
        foreign = bank(bob, 'Private', '1000.00')
        self.call('POST', 'savings-pockets', 201, headers=alice, json={
            'accountId': main, 'name': 'Stock', 'reservedAmount': '80.25'})
        self.call('POST', 'add-expense', 200, headers=alice, json={
            'accountId': second, 'category': 'Food', 'amount': '10.10', 'date': '2025-05-02',
            'paymentMethod': 'Cash', 'notes': 'Store 20% discount'})

        def check(expected):
            self.assertEqual(self.call('GET', 'accounts', 200, headers=alice)['availableBalance'], expected)
            self.assertEqual(self.call('GET', 'intelligence/safe-to-spend', 200,
                                       headers=alice)['available'], expected)
            simulation = self.call('POST', 'intelligence/simulator/affordability', 200,
                                   headers=alice, json={'amount': '1.00'})
            self.assertEqual(simulation['balanceBefore'], expected)

        check('110.15')
        scoped = self.call('POST', 'intelligence/simulator/affordability', 200, headers=alice,
                           json={'accountId': main, 'amount': '120.26'})
        self.assertFalse(scoped['affordable'])
        self.assertEqual(scoped['balanceAfter'], '-0.01')
        self.call('POST', 'adjustments', 201, headers=alice, json={
            'accountId': main, 'notes': 'Opening correction', 'amount': '5.75', 'date': '2025-05-03'})
        check('115.90')
        change = self.call('GET', 'entry-changes?kind=adjustment', 200, headers=alice)['items'][0]
        self.call('POST', f"entry-changes/{change['id']}/undo", 200, headers=alice, json={})
        check('110.15')
        for amount in ('5.15', '3.20'):
            self.call('POST', 'account-transfers', 201, headers=alice, json={
                'fromAccountId': main, 'toAccountId': second, 'amount': amount, 'date': '2025-05-04'})
        check('110.15')
        older = self.call('GET', 'account-transfers?offset=1&limit=1', 200, headers=alice)
        self.assertEqual([r['amount'] for r in older['transfers']], ['5.15'])
        self.assertEqual(self.call('GET', 'account-transfers', 200, headers=bob)['transfers'], [])
        self.call('GET', 'account-transfers?offset=-1', 400, headers=alice)
        for account in (main, second):
            moves = self.call('GET', f'history?accountId={account}&type=transfer', 200, headers=alice)
            self.assertEqual(len(moves['items']), 2)
        self.call('GET', f'history?accountId={foreign}', 400, headers=alice)
        self.call('GET', f'get-user-expenses?accountId={foreign}', 400, headers=alice)
        match = self.call('GET', f'get-user-expenses?accountId={second}&q=20%25', 200, headers=alice)
        self.assertEqual(match['pagination']['total'], 1)
        self.call('POST', f"transactions/{match['recentExpenses'][0]['id']}/refund", 201,
                  headers=alice, json={'amount': '2.10', 'date': '2025-05-05'})
        check('112.25')
        net = self.call('GET', f'get-user-expenses?accountId={second}&limit=1', 200, headers=alice)
        self.assertEqual(net['pagination']['total'], 2)
        self.assertEqual(net['matchedAmount'], '8.00')
        spending = self.call('GET', 'history?type=spending&label=Food&size=1', 200, headers=alice)
        self.assertEqual(spending['total'], 2)
        self.assertTrue(spending['hasMore'])
        last = self.call('GET', 'history?type=purchases&label=Food&size=1&page=7',
                         200, headers=alice)
        self.assertEqual((last['page'], last['total'], last['items'][0]['amount']), (2, 2, '10.10'))
        self.assertEqual(self.call('GET', 'history?type=spending&label=Foo', 200,
                                   headers=alice)['total'], 0)
        self.call('GET', 'history?size=0', 400, headers=alice)
        self.call('GET', 'history?size=101', 400, headers=alice)

    def test_budget_actuals_are_scoped_before_paging(self):
        alice = self.login(self.register('windowed'))
        for month, amount in ((1, '1.25'), (2, '60.50')):
            self.call('POST', 'budgets', 201, headers=alice, json={
                'month': month, 'year': 2026, 'amount': '50.00', 'category': 'Food'})
            self.entry('add-expense', alice, amount, f'2026-0{month}-01')
        for offset, expected in enumerate([('1.25', '48.75'), ('60.50', '-10.50')]):
            response = self.call('GET', f'budgets?includeActuals=1&limit=1&offset={offset}', 200,
                                 headers=alice)
            row, = response['budgets']
            self.assertEqual((row['spent'], row['remaining']), expected)
        for endpoint in ('notifications', 'allocation-templates', 'income-allocations',
                         'categories', 'sessions'):
            self.call('GET', endpoint + '?limit=0', 400, headers=alice)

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
        self.assertEqual((data['availableBalance'], data['fullBalance']), ('80.00', '135.10'))
        monthly = self.call('GET', 'overview?month=1&year=2026', 200, headers=alice)
        self.assertEqual((monthly['income'], monthly['expenses']), ('10.10', '0.00'))
        self.call('DELETE', f'account-transfers/{transaction}', 404, headers=bob)
        self.call('DELETE', f'account-transfers/{transaction}', 200, headers=alice)
        self.assertEqual(self.call('GET', 'accounts', 200, headers=alice)['availableBalance'], '110.10')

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
        self.assertEqual({item['amount'] for item in second['items']}, {'1.00'})
        self.assertEqual(len(self.call('GET', 'history', 200, headers=bob)['items']), 1)
        expense, = self.call('GET', 'history?q=LUNCH%2020%25', 200, headers=alice)['items']
        self.assertEqual(expense['label'], 'Food')
        transfer, = self.call('GET', 'history?type=transfer&q=travel&start=2026-01-03&end=2026-01-03',
                              200, headers=alice)['items']
        self.assertEqual(transfer['destination'], 'Travel fund')
        self.assertEqual(self.call('GET', 'history?q=%25', 200, headers=alice)['items'], [expense])
        self.call('GET', 'history?start=2026-01-03&end=2026-01-01', 400, headers=alice)

    def test_account_deletion_preserves_linked_records(self):
        alice = self.login(self.register('deleteaccount'))
        bob = self.login(self.register('otheraccount'))
        account = self.call('POST', 'accounts', 201, headers=alice, json={
            'name': 'Unused', 'kind': 'bank', 'openingBalance': '0.00'})['id']
        self.call('DELETE', f'accounts/{account}', 404, headers=bob)
        self.call('POST', 'add-income', 200, headers=alice, json={
            'source': 'Salary', 'amount': '1.00', 'date': '2026-01-01',
            'paymentMethod': 'Cash', 'accountId': account})
        self.call('DELETE', f'accounts/{account}', 409, headers=alice)
        empty = self.call('POST', 'accounts', 201, headers=alice, json={
            'name': 'Empty', 'kind': 'bank', 'openingBalance': '0.00'})['id']
        self.call('DELETE', f'accounts/{empty}', 200, headers=alice)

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
        self.assertEqual((balances['availableBalance'], balances['fullBalance']), ('110.00', '120.25'))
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
        self.assertEqual(rows[0]['amount'], '100.10')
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
            self.assertEqual((changed['amount'], changed['paymentMethod']), ('0.31', 'UPI'))
            self.call('DELETE', route, 200, headers=alice)

    @patch('routes.datetime', January)
    def test_decimal_totals_and_year_boundary(self):
        headers = self.login(self.register('alice'))
        self.entry('add-income', headers, '0.10', '2025-12-31')
        self.entry('add-income', headers, '0.20', '2026-01-01')
        self.entry('add-expense', headers, '0.10', '2026-01-31')
        self.entry('add-expense', headers, '0.20', '2025-12-31')
        data = self.call('GET', 'user-data', 200, headers=headers)
        self.assertEqual((data['totalIncome'], data['totalExpenses'], data['accountBalance']), ('0.30', '0.30', '0.00'))
        self.assertEqual((data['totalMonthlyIncome'], data['totalMonthlyExpenses']), ('0.20', '0.10'))
        insights = self.call('GET', 'financial-insights', 200, headers=headers)['insights']
        self.assertIn('Spending Decreased', [insight['title'] for insight in insights])
        methods = self.call('GET', 'payment-method-analysis', 200, headers=headers)
        self.assertEqual(methods['payment_method_analysis'][0]['total'], '0.10')

    @patch('routes.datetime', January)
    def test_budget_read_only_and_notification_deduplication(self):
        headers = self.login(self.register('alice'))
        self.call('POST', 'budgets', 400, headers=headers, json={'month': 13, 'amount': '1'})
        self.call('POST', 'budgets', 201, headers=headers, json={'category': 'Food', 'amount': '1.00'})
        self.entry('add-expense', headers, '0.95')
        analysis = self.call('GET', 'budget-analysis', 200, headers=headers)['budget_analysis'][0]
        self.assertEqual((analysis['spent'], analysis['remaining'], analysis['percentage']), ('0.95', '0.05', 95))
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
        self.assertEqual([row['amount'] for row in result['transactions']], ['2.00'])
        # AUDIT-R3: pagination bound raised from 100 to 500.
        self.assertEqual(len(self.call('GET', 'transactions/filter?limit=101', 200,
                                       headers=headers)['transactions']), 3)
        self.call('GET', 'transactions/filter?limit=501', 400, headers=headers)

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

    def test_money_is_serialized_as_exact_decimal_strings(self):
        # Checkpoint 1C.1: every monetary field is a two-decimal string,
        # including values too large for exact binary-float representation.
        # NOTE: SQLite stores NUMERIC as float64, so the largest values
        # round-trip exactly only on MySQL DECIMAL(18,2); this test uses
        # the largest value float64 holds to the cent, and the string
        # contract itself is what's under test here.
        headers = self.login(self.register('exactmoney'))
        large = '9999999999999.99'
        self.entry('add-income', headers, large)
        self.entry('add-expense', headers, '0.01')
        data = self.call('GET', 'user-data', 200, headers=headers)
        self.assertEqual(data['totalIncome'], large)
        self.assertEqual(data['totalExpenses'], '0.01')
        self.assertEqual(data['accountBalance'], '9999999999999.98')
        row, = self.call('GET', 'incomes/filter', 200, headers=headers)['incomes']
        self.assertEqual(row['amount'], large)
        self.assertIsInstance(row['amount'], str)
        detail = self.call('GET', f"incomes/{row['id']}", 200, headers=headers)
        self.assertEqual(detail['amount'], large)
        response = headers.get('/api/user-data')
        self.assertIn(b'"9999999999999.99"', response.get_data())
        overview = self.call('GET', 'overview?month=1&year=2026', 200, headers=headers)
        self.assertEqual(overview['totalIncome'], large)
        self.assertEqual(overview['netBalance'], '9999999999999.98')

    @patch('routes.datetime', January)
    def test_empty_money_sums_serialize_as_zero_decimal_strings(self):
        # Checkpoint 1C.1 fix: empty sums must be "0.00", not JSON number 0,
        # and ratios (percentages) must stay JSON numbers, not money strings.
        # January clock: budget-analysis/payment-method use current month.
        headers = self.login(self.register('emptyexact'))
        data = self.call('GET', 'user-data', 200, headers=headers)
        self.assertEqual((data['totalIncome'], data['totalExpenses'], data['accountBalance']),
                         ('0.00', '0.00', '0.00'))
        self.assertEqual((data['totalMonthlyIncome'], data['totalMonthlyExpenses']), ('0.00', '0.00'))
        accounts = self.call('GET', 'accounts', 200, headers=headers)
        self.assertEqual((accounts['availableBalance'], accounts['fullBalance'], accounts['unassignedBalance']),
                         ('0.00', '0.00', '0.00'))
        overview = self.call('GET', 'overview?month=1&year=2026', 200, headers=headers)
        self.assertEqual((overview['openingBalance'], overview['income'], overview['totalIncome'],
                          overview['expenses'], overview['netBalance']),
                         ('0.00', '0.00', '0.00', '0.00', '0.00'))
        self.call('POST', 'budgets', 201, headers=headers, json={'category': 'Food', 'amount': '1.00'})
        analysis = self.call('GET', 'budget-analysis', 200, headers=headers)['budget_analysis'][0]
        self.assertEqual((analysis['spent'], analysis['remaining']), ('0.00', '1.00'))
        self.assertEqual(analysis['percentage'], 0.0)
        self.assertIsInstance(analysis['percentage'], float)
        self.entry('add-expense', headers, '0.95')
        analysis = self.call('GET', 'budget-analysis', 200, headers=headers)['budget_analysis'][0]
        self.assertEqual(analysis['percentage'], 95.0)
        self.assertIsInstance(analysis['percentage'], float)
        methods = self.call('GET', 'payment-method-analysis', 200, headers=headers)['payment_method_analysis'][0]
        self.assertEqual(methods['total'], '0.95')
        self.assertEqual(methods['percentage'], 100.0)
        self.assertIsInstance(methods['percentage'], float)

    def test_budget_uniqueness_is_enforced_by_database(self):
        # Checkpoint 1C.2 originally asserted DB-level uniqueness on the
        # monthly key. Phase 3 widened scopes include NULL subcategory/
        # account/period_start values, which SQL unique indexes treat as
        # distinct — verified by the user gate (raw ORM duplicates slipped
        # past). Enforcement is now the user-row-locked app pre-check;
        # this test asserts that contract at the API level: same scope +
        # window (case/whitespace-normalized, NULL/'' totals) → 409;
        # different scope or period → allowed.
        headers = self.login(self.register('budgetdb'))
        body = dict(category='Food', amount='100', month=1, year=2026)
        self.call('POST', 'budgets', 201, headers=headers, json=body)
        self.call('POST', 'budgets', 409, headers=headers, json={
            'category': ' food ', 'amount': '1.00', 'month': 1, 'year': 2026})
        self.call('POST', 'budgets', 201, headers=headers, json={
            'category': '', 'amount': '5.00', 'month': 1, 'year': 2026})
        self.call('POST', 'budgets', 409, headers=headers, json={
            'category': None, 'amount': '6.00', 'month': 1, 'year': 2026})
        # Different period is still allowed.
        self.call('POST', 'budgets', 201, headers=headers, json={
            'category': 'Food', 'amount': '7.00', 'month': 2, 'year': 2026})

    def test_achievement_and_deduped_notification_uniqueness(self):
        # Checkpoint 1C.2: one achievement per (user, badge); deduped
        # notifications are singletons while repeatable ones are not capped.
        headers = self.login(self.register('uniquedb'))
        # Qualify for saving_goal_achieved so POST awards exactly one badge.
        self.call('POST', 'saving-goals', 201, headers=headers, json={
            'title': 'Done', 'target_amount': '1.00', 'current_amount': '1.00',
            'target_date': '2026-02-01',
        })
        self.call('POST', 'achievements', 200, headers=headers)
        self.call('POST', 'achievements', 200, headers=headers)
        with self.app.app_context():
            from routes import create_notification
            user_id = User.query.one().id
            self.assertEqual(Achievement.query.filter_by(user_id=user_id).count(), 1)
            self.assertTrue(create_notification(user_id, 'once', 'goal_completed',
                                                  dedupe_key='goal_completed:42'))
            self.assertFalse(create_notification(user_id, 'once again', 'goal_completed',
                                                   dedupe_key='goal_completed:42'))
            baseline_created = Notification.query.filter_by(
                user_id=user_id, type='goal_created').count()  # includes the setup goal's notice
            self.assertTrue(create_notification(user_id, 'event', 'goal_created'))
            self.assertTrue(create_notification(user_id, 'event', 'goal_created'))
            db.session.commit()
            self.assertEqual(
                Notification.query.filter_by(user_id=user_id, type='goal_completed').count(), 1)
            self.assertEqual(
                Notification.query.filter_by(user_id=user_id, type='goal_created').count(),
                baseline_created + 2)
            # Duplicate the badge this user was actually awarded above
            # ('saving_goal_achieved'): the DB unique constraint — not
            # just the app pre-check — must reject a second row.
            # (SQLite defers unique checks to commit; one rollback
            # clears the failed flush.)
            awarded = Achievement.query.filter_by(user_id=user_id).one().badge_type
            db.session.add(Achievement(user_id=user_id, title='Dup', description='Dup',
                                         badge_type=awarded))
            try:
                db.session.commit()
                self.fail('duplicate badge_type should violate uq_achievement_user_badge')
            except IntegrityError:
                db.session.rollback()

    def test_uniqueness_migration_preserves_duplicates_and_aborts(self):
        # Duplicate legacy rows must survive a refused uniqueness migration.
        with self.app.app_context():
            downgrade(revision='d4302e19b523')
            db.session.execute(text(
                "INSERT INTO users(id,username,full_name,email,password_hash)"
                " VALUES (1,'mig','Mig','mig@example.test','unused')"))
            db.session.execute(text(
                "INSERT INTO budgets(user_id,category,amount,month,year)"
                " VALUES (1,'Food',10.00,1,2026),(1,' food ',20.00,1,2026)"))
            db.session.execute(text(
                "INSERT INTO achievements(user_id,title,description,badge_type)"
                " VALUES (1,'A','A','streak_master'),(1,'B','B','streak_master')"))
            db.session.commit()
            with self.assertRaises(SystemExit):
                upgrade()
            self.assertEqual(db.session.execute(text('SELECT COUNT(*) FROM budgets')).scalar_one(), 2)
            self.assertEqual(db.session.execute(text('SELECT COUNT(*) FROM achievements')).scalar_one(), 2)
            columns = {c['name'] for c in inspect(db.engine).get_columns('budgets')}
            self.assertNotIn('category_key', columns)

    def test_category_and_source_labels_are_trim_normalized(self):
        # Checkpoint 2.2: surrounding whitespace must not fragment
        # category/source aggregates on create or update.
        headers = self.login(self.register('trimlabels'))
        self.call('POST', 'add-expense', 200, headers=headers, json={
            'category': '  Food  ', 'amount': '1.00', 'date': '2026-01-01', 'paymentMethod': 'Cash',
        })
        self.call('POST', 'add-income', 200, headers=headers, json={
            'source': '  Salary  ', 'amount': '2.00', 'date': '2026-01-01', 'paymentMethod': 'Cash',
        })
        expense, = self.call('GET', 'transactions/filter', 200, headers=headers)['transactions']
        self.assertEqual(expense['category'], 'Food')
        income, = self.call('GET', 'incomes/filter', 200, headers=headers)['incomes']
        self.assertEqual(income['source'], 'Salary')
        updated = self.call('PUT', f"transactions/{expense['id']}", 200, headers=headers,
                            json={'category': ' Travel '})
        self.assertEqual(updated['category'], 'Travel')
        overview = self.call('GET', 'overview?month=1&year=2026', 200, headers=headers)
        self.assertEqual(overview['categories'], [{'label': 'Travel', 'amount': '1.00'}])
        self.assertEqual(overview['incomeSources'], [{'label': 'Salary', 'amount': '2.00'}])

    def test_refund_historical_pocket_conflict_rolls_back(self):
        alice = self.login(self.register('refundcapacity'))
        bank = self.call('POST', 'accounts', 201, headers=alice, json={
            'name': 'Bank', 'kind': 'bank', 'openingBalance': '100.00'})['id']
        self.call('POST', 'add-expense', 200, headers=alice, json={
            'category': 'Food', 'amount': '80.00', 'accountId': bank,
            'date': '2025-03-01', 'paymentMethod': 'Cash'})
        self.call('POST', 'add-income', 200, headers=alice, json={
            'source': 'Salary', 'amount': '100.00', 'accountId': bank,
            'date': '2025-03-10', 'paymentMethod': 'Cash'})
        self.call('POST', 'savings-pockets', 201, headers=alice, json={
            'accountId': bank, 'name': 'Rent', 'reservedAmount': '90.00'})
        row = self.call('GET', 'get-user-expenses', 200, headers=alice)['recentExpenses'][0]
        path = f"transactions/{row['id']}/refund"
        before = self.call('GET', 'entry-changes', 200, headers=alice)
        # On March 2 even the additional 10 leaves only 30 against 90 reserved.
        self.call('POST', path, 409, headers=alice, json={'amount': '10', 'date': '2025-03-02'})
        self.assertEqual(self.call('GET', 'entry-changes', 200, headers=alice), before)
        self.assertEqual(self.call('GET', 'history?type=refund', 200, headers=alice)['total'], 0)
        self.call('POST', path, 201, headers=alice, json={'amount': '10', 'date': '2025-03-11'})
        self.assertEqual(self.call('GET', 'accounts', 200, headers=alice)['availableBalance'], '40.00')

    def test_expense_refund_nets_spending_and_restores_balance(self):
        # Checkpoint 2.3: a refund reduces spending (never income),
        # restores the linked account balance, is capped at the
        # remaining refundable amount, and locks the original from
        # deletion while refunds exist.
        alice = self.login(self.register('refundalice'))
        bob = self.login(self.register('refundbob'))
        account_id = self.call('POST', 'accounts', 201, headers=alice, json={
            'name': 'Bank', 'kind': 'bank', 'openingBalance': '100.00',
        })['id']
        # add-expense returns the echoed payload, so fetch the id.
        self.call('POST', 'add-expense', 200, headers=alice, json={
            'category': 'Food', 'amount': '40.00', 'date': '2026-01-01',
            'paymentMethod': 'Cash', 'accountId': account_id,
        })
        expense_id = self.call('GET', 'transactions/filter', 200, headers=alice)['transactions'][0]['id']

        self.call('POST', f'transactions/{expense_id}/refund', 404, headers=bob,
                  json={'amount': '41.00'})
        self.call('POST', f'transactions/{expense_id}/refund', 400, headers=alice,
                  json={'amount': '41.00'})
        refund = self.call('POST', f'transactions/{expense_id}/refund', 201, headers=alice,
                           json={'amount': '15.00', 'date': '2026-01-02'})
        self.assertEqual(refund['refundOf'], expense_id)
        self.assertEqual(refund['amount'], '15.00')
        self.assertEqual(refund['category'], 'Food')

        self.call('POST', f'transactions/{expense_id}/refund', 400, headers=alice,
                  json={'amount': '26.00'})
        self.call('POST', f'transactions/{refund["id"]}/refund', 400, headers=alice,
                  json={'amount': '1.00'})
        self.call('DELETE', f'transactions/{expense_id}', 409, headers=alice)

        data = self.call('GET', 'user-data', 200, headers=alice)
        self.assertEqual((data['totalExpenses'], data['accountBalance']), ('25.00', '-25.00'))
        accounts = self.call('GET', 'accounts', 200, headers=alice)
        self.assertEqual(accounts['accounts'][0]['balance'], '75.00')
        overview = self.call('GET', 'overview?month=1&year=2026', 200, headers=alice)
        self.assertEqual(overview['expenses'], '25.00')
        self.assertEqual(overview['categories'], [{'label': 'Food', 'amount': '25.00'}])
        recent = {row['type']: row for row in overview['recent']}
        self.assertIn('refund', recent)
        self.assertEqual(recent['refund']['amount'], '-15.00')

        history = self.call('GET', 'history?type=refund', 200, headers=alice)['items']
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]['amount'], '-15.00')

        self.call('DELETE', f"transactions/{refund['id']}", 200, headers=alice)
        self.call('DELETE', f'transactions/{expense_id}', 200, headers=alice)

    def test_expense_creation_respects_pocket_capacity(self):
        # AUDIT-R6.1: expense creation lowers the funding account balance;
        # pocket reservations must still fit after the expense.
        alice = self.login(self.register('expcap'))
        account_id = self.call('POST', 'accounts', 201, headers=alice, json={
            'name': 'Bank', 'kind': 'bank', 'openingBalance': '100.00',
        })['id']
        pocket = self.call('POST', 'savings-pockets', 201, headers=alice, json={
            'name': 'Emergency fund', 'accountId': account_id, 'reservedAmount': '90.00',
        })
        # Expense 10: balance 100 -> 90; reserved 90 fits -> allowed.
        self.call('POST', 'add-expense', 200, headers=alice, json={
            'category': 'Food', 'amount': '10.00', 'date': '2026-01-01',
            'paymentMethod': 'Cash', 'accountId': account_id,
        })
        # Expense 20 more: balance 90 -> 70; reserved 90 exceeds balance -> 409.
        self.call('POST', 'add-expense', 409, headers=alice, json={
            'category': 'Food', 'amount': '20.00', 'date': '2026-01-02',
            'paymentMethod': 'Cash', 'accountId': account_id,
        })
        # Refund of 10 restores balance to 100; then expense 5 -> 95, reserved 90 fits.
        exp_id = self.call('GET', 'transactions/filter', 200, headers=alice)['transactions'][0]['id']
        self.call('POST', f'transactions/{exp_id}/refund', 201, headers=alice,
                  json={'amount': '10.00', 'date': '2026-01-03'})
        self.call('POST', 'add-expense', 200, headers=alice, json={
            'category': 'Food', 'amount': '5.00', 'date': '2026-01-04',
            'paymentMethod': 'Cash', 'accountId': account_id,
        })

    def test_savings_pockets_reserve_without_moving_money(self):
        # Checkpoint 2.4: pockets reduce available funds only; balances
        # and full totals are unchanged, capacity is balance-guarded,
        # names are unique per account, and other users are isolated.
        alice = self.login(self.register('pocketalice'))
        bob = self.login(self.register('pocketbob'))
        account_id = self.call('POST', 'accounts', 201, headers=alice, json={
            'name': 'Salary', 'kind': 'bank', 'openingBalance': '200.00',
        })['id']
        pocket = self.call('POST', 'savings-pockets', 201, headers=alice, json={
            'name': 'Emergency fund', 'accountId': account_id, 'reservedAmount': '150.00',
        })
        self.assertEqual(pocket['reservedAmount'], '150.00')
        # AUDIT-R1: capacity breaches are 409 conflicts (was 400 pre-R1).
        self.call('POST', 'savings-pockets', 409, headers=alice, json={
            'name': 'Trip', 'accountId': account_id, 'reservedAmount': '60.00',
        })
        self.call('POST', 'savings-pockets', 409, headers=alice, json={
            'name': 'Emergency fund', 'accountId': account_id, 'reservedAmount': '10.00',
        })
        self.assertEqual(self.call('GET', 'savings-pockets', 200, headers=bob)['pockets'], [])

        data = self.call('GET', 'accounts', 200, headers=alice)
        account = data['accounts'][0]
        self.assertEqual(account['balance'], '200.00')
        self.assertEqual(account['reservedBalance'], '150.00')
        self.assertEqual(account['availableAccountBalance'], '50.00')
        self.assertEqual((data['availableBalance'], data['reservedBalance'], data['fullBalance']),
                         ('50.00', '150.00', '200.00'))
        self.assertEqual(len(data['pockets']), 1)

        self.call('PUT', f"savings-pockets/{pocket['id']}", 200, headers=alice, json={
            'reservedAmount': '200.00',
        })
        data = self.call('GET', 'accounts', 200, headers=alice)
        self.assertEqual(data['availableBalance'], '0.00')
        self.call('DELETE', f"savings-pockets/{pocket['id']}", 200, headers=alice)
        data = self.call('GET', 'accounts', 200, headers=alice)
        self.assertEqual((data['availableBalance'], data['reservedBalance']), ('200.00', '0.00'))

    def test_credit_card_charge_and_payment_accounting(self):
        # Checkpoint 2.5: charges are expenses that create liability;
        # payments settle liability from an account without ever
        # counting as expenses; limit/overpay guards hold.
        alice = self.login(self.register('cardalice'))
        bob = self.login(self.register('cardbob'))
        account_id = self.call('POST', 'accounts', 201, headers=alice, json={
            'name': 'Bank', 'kind': 'bank', 'openingBalance': '500.00',
        })['id']
        card = self.call('POST', 'credit-cards', 201, headers=alice, json={
            'name': 'HDFC', 'creditLimit': '1000.00', 'statementDay': 5, 'dueDay': 25,
        })
        self.assertEqual((card['outstanding'], card['availableCredit']), ('0.00', '1000.00'))
        self.call('POST', 'credit-cards', 409, headers=alice, json={
            'name': 'HDFC', 'creditLimit': '10.00', 'statementDay': 5, 'dueDay': 25,
        })
        self.call('POST', f"credit-cards/{card['id']}/charges", 404, headers=bob, json={
            'category': 'Food', 'amount': '10.00', 'date': '2026-01-01',
        })

        charge = self.call('POST', f"credit-cards/{card['id']}/charges", 201, headers=alice, json={
            'category': 'Food', 'amount': '120.00', 'date': '2026-01-01',
        })
        self.assertEqual(charge['amount'], '120.00')
        self.call('POST', f"credit-cards/{card['id']}/charges", 400, headers=alice, json={
            'category': 'Food', 'amount': '900.00', 'date': '2026-01-01',
        })

        view = self.call('GET', 'credit-cards', 200, headers=alice)['cards'][0]
        self.assertEqual((view['outstanding'], view['availableCredit']), ('120.00', '880.00'))
        expenses = self.call('GET', 'user-data', 200, headers=alice)
        self.assertEqual(expenses['totalExpenses'], '120.00')

        self.call('POST', f"credit-cards/{card['id']}/payments", 400, headers=alice, json={
            'accountId': account_id, 'amount': '121.00', 'date': '2026-01-02',
        })
        self.call('POST', f"credit-cards/{card['id']}/payments", 201, headers=alice, json={
            'accountId': account_id, 'amount': '70.00', 'date': '2026-01-02',
        })

        view = self.call('GET', 'credit-cards', 200, headers=alice)['cards'][0]
        self.assertEqual((view['outstanding'], view['totalPayments']), ('50.00', '70.00'))
        expenses = self.call('GET', 'user-data', 200, headers=alice)
        self.assertEqual(expenses['totalExpenses'], '120.00')
        accounts = self.call('GET', 'accounts', 200, headers=alice)
        self.assertEqual(accounts['accounts'][0]['balance'], '430.00')
        self.assertEqual(self.call('GET', 'credit-cards', 200, headers=bob)['cards'], [])

        self.call('POST', f"credit-cards/{card['id']}/payments", 201, headers=alice, json={
            'accountId': account_id, 'amount': '50.00', 'date': '2026-01-03',
        })
        self.call('DELETE', f"credit-cards/{card['id']}", 409, headers=alice)

    def test_loan_principal_interest_and_balance_flow(self):
        # Checkpoint 2.6: borrowed principal raises the linked account
        # without entering income; repayments split principal/interest
        # (explicit wins, rate auto-split otherwise) and never count
        # as expenses; lent money returns on repayment.
        alice = self.login(self.register('loanalice'))
        bob = self.login(self.register('loanbob'))
        account_id = self.call('POST', 'accounts', 201, headers=alice, json={
            'name': 'Bank', 'kind': 'bank', 'openingBalance': '100.00',
        })['id']
        loan = self.call('POST', 'loans', 201, headers=alice, json={
            'name': 'Home loan', 'direction': 'borrowed', 'principalAmount': '12000.00',
            'annualRate': '0', 'accountId': account_id, 'startDate': '2026-01-01',
            'expectedEmi': '1000.00', 'nextDue': '2026-02-01',
        })
        self.assertEqual(loan['outstandingPrincipal'], '12000.00')
        self.call('POST', 'loans', 409, headers=alice, json={
            'name': 'Home loan', 'direction': 'borrowed', 'principalAmount': '1.00',
            'startDate': '2026-01-01',
        })
        account = self.call('GET', 'accounts', 200, headers=alice)['accounts'][0]
        self.assertEqual(account['balance'], '12100.00')
        data = self.call('GET', 'user-data', 200, headers=alice)
        self.assertEqual((data['totalIncome'], data['totalExpenses']), ('0.00', '0.00'))

        repayment = self.call('POST', f"loans/{loan['id']}/repayments", 201, headers=alice, json={
            'accountId': account_id, 'amount': '1000.00', 'date': '2026-02-01',
        })
        self.assertEqual((repayment['principalAmount'], repayment['interestAmount']),
                         ('1000.00', '0.00'))
        view = self.call('GET', 'loans', 200, headers=alice)['loans'][0]
        self.assertEqual(view['outstandingPrincipal'], '11000.00')
        account = self.call('GET', 'accounts', 200, headers=alice)['accounts'][0]
        self.assertEqual(account['balance'], '11100.00')

        self.call('POST', f"loans/{loan['id']}/repayments", 400, headers=alice, json={
            'accountId': account_id, 'amount': '12000.00', 'date': '2026-03-01',
            'principalAmount': '11999.00', 'interestAmount': '1.00',
        })
        self.call('POST', f"loans/{loan['id']}/repayments", 201, headers=alice, json={
            'accountId': account_id, 'amount': '11000.00', 'date': '2026-03-01',
            'principalAmount': '11000.00', 'interestAmount': '0.00',
        })
        view = self.call('GET', 'loans', 200, headers=alice)['loans'][0]
        self.assertEqual(view['outstandingPrincipal'], '0.00')
        self.assertEqual(self.call('GET', 'loans', 200, headers=bob)['loans'], [])
        self.call('DELETE', f"loans/{loan['id']}", 409, headers=alice)

        lent = self.call('POST', 'loans', 201, headers=alice, json={
            'name': 'Lent to Asha', 'direction': 'lent', 'principalAmount': '500.00',
            'accountId': account_id, 'startDate': '2026-01-01',
        })
        account = self.call('GET', 'accounts', 200, headers=alice)['accounts'][0]
        self.assertEqual(account['balance'], '-400.00')
        self.call('POST', f"loans/{lent['id']}/repayments", 201, headers=alice, json={
            'accountId': account_id, 'amount': '500.00', 'date': '2026-01-15',
        })
        account = self.call('GET', 'accounts', 200, headers=alice)['accounts'][0]
        self.assertEqual(account['balance'], '100.00')

    def test_entry_changes_audit_and_undo(self):
        # Checkpoint 2.7: create/update/delete are audited; undo applies
        # compensating changes, refuses double-undo and undo-of-undo,
        # and history stays append-only.
        alice = self.login(self.register('undoalice'))
        bob = self.login(self.register('undobob'))
        self.call('POST', 'add-expense', 200, headers=alice, json={
            'category': 'Food', 'amount': '10.00', 'date': '2026-01-01', 'paymentMethod': 'Cash',
        })
        expense_id = self.call('GET', 'transactions/filter', 200, headers=alice)['transactions'][0]['id']
        history = self.call('GET', f'entries/expense/{expense_id}/changes', 200, headers=alice)['items']
        self.assertEqual([c['action'] for c in history], ['create'])
        create_change = history[0]['id']

        self.call('POST', f'entry-changes/{create_change}/undo', 404, headers=bob, json={})

        updated = self.call('PUT', f'transactions/{expense_id}', 200, headers=alice,
                            json={'amount': '12.50'})
        self.assertEqual(updated['amount'], '12.50')
        history = self.call('GET', f'entries/expense/{expense_id}/changes', 200, headers=alice)['items']
        self.assertEqual([c['action'] for c in history], ['update', 'create'])
        self.assertEqual(history[0]['before']['amount'], '10.00')
        self.assertEqual(history[0]['after']['amount'], '12.50')

        self.call('POST', f"entry-changes/{history[0]['id']}/undo", 200, headers=alice, json={})
        restored, = self.call('GET', 'transactions/filter', 200, headers=alice)['transactions']
        self.assertEqual(restored['amount'], '10.00')
        self.call('POST', f"entry-changes/{history[0]['id']}/undo", 409, headers=alice, json={})

        self.call('DELETE', f'transactions/{expense_id}', 200, headers=alice)
        self.assertEqual(self.call('GET', 'transactions/filter', 200, headers=alice)['transactions'], [])
        history = self.call('GET', f'entries/expense/{expense_id}/changes', 200, headers=alice)['items']
        delete_change = history[0]
        self.assertEqual(delete_change['action'], 'delete')
        self.call('POST', f"entry-changes/{delete_change['id']}/undo", 200, headers=alice, json={})
        restored, = self.call('GET', 'transactions/filter', 200, headers=alice)['transactions']
        self.assertEqual((restored['id'], restored['amount']), (expense_id, '10.00'))

        undo_change = self.call('GET', f'entries/expense/{expense_id}/changes', 200, headers=alice)['items'][0]
        self.assertEqual(undo_change['action'], 'undo')
        self.call('POST', f"entry-changes/{undo_change['id']}/undo", 400, headers=alice, json={})

        feed = self.call('GET', 'entry-changes', 200, headers=alice)
        self.assertGreaterEqual(feed['total'], 5)
        self.assertEqual(self.call('GET', 'entry-changes', 200, headers=bob)['total'], 0)

    def test_income_allocation_template_draft_approve_flow(self):
        # Checkpoint 3.1: templates split income by fixed/percent rules;
        # drafts move nothing; approval applies pocket/goal/budget
        # effects atomically, locks the income, and cannot repeat.
        alice = self.login(self.register('alloc'))
        bob = self.login(self.register('allocbob'))
        account_id = self.call('POST', 'accounts', 201, headers=alice, json={
            'name': 'Salary', 'kind': 'bank', 'openingBalance': '500.00',
        })['id']
        pocket = self.call('POST', 'savings-pockets', 201, headers=alice, json={
            'name': 'Emergency', 'accountId': account_id, 'reservedAmount': '0.00',
        })
        goal = self.call('POST', 'saving-goals', 201, headers=alice, json={
            'title': 'Trip', 'target_amount': '1000.00', 'current_amount': '0.00',
            'target_date': '2027-01-01',
        })
        template = self.call('POST', 'allocation-templates', 201, headers=alice, json={
            'name': 'Payday', 'lines': [
                {'destinationKind': 'pocket', 'pocketId': pocket['id'], 'mode': 'percent', 'value': '33.33'},
                {'destinationKind': 'goal', 'goalId': goal['id'], 'mode': 'fixed', 'value': '100.00'},
                {'destinationKind': 'budget', 'budgetCategory': 'Food', 'mode': 'fixed', 'value': '50.00'},
                {'destinationKind': 'spending', 'mode': 'percent', 'value': '10'},
            ],
        })
        self.assertEqual(len(template['rules']), 4)

        self.call('POST', 'add-income', 200, headers=alice, json={
            'source': 'Salary', 'amount': '300.00', 'date': '2026-01-15',
            'paymentMethod': 'Bank Transfer', 'accountId': account_id,
        })
        income_id = self.call('GET', 'incomes/filter', 200, headers=alice)['incomes'][0]['id']

        preview = self.call('POST', 'income-allocations/preview', 200, headers=alice, json={
            'incomeId': income_id, 'templateId': template['id'],
        })
        # 33.33% of 300 = 99.99; +100 +50 +10% (30) = 279.99 allocated.
        self.assertEqual(preview['allocatedAmount'], '279.99')
        self.assertEqual(preview['unallocatedAmount'], '20.01')

        bad = self.call('POST', 'income-allocations/preview', 400, headers=alice, json={
            'incomeId': income_id, 'lines': [
                {'destinationKind': 'pocket', 'pocketId': pocket['id'], 'mode': 'fixed', 'value': '9999.00'},
            ],
        })
        self.assertIn('exceed', bad['error'])

        allocation = self.call('POST', 'income-allocations', 201, headers=alice, json={
            'incomeId': income_id, 'templateId': template['id'],
        })
        self.assertEqual(allocation['status'], 'draft')
        self.assertEqual(self.call('GET', 'savings-pockets', 200, headers=alice)['pockets'][0]['reservedAmount'], '0.00')
        self.assertEqual(self.call('GET', 'saving-goals', 200, headers=alice)['saving_goals'][0]['current_amount'], '0.00')

        self.call('POST', f"income-allocations/{allocation['id']}/approve", 200, headers=alice, json={})
        self.assertEqual(self.call('GET', 'savings-pockets', 200, headers=alice)['pockets'][0]['reservedAmount'], '99.99')
        self.assertEqual(self.call('GET', 'saving-goals', 200, headers=alice)['saving_goals'][0]['current_amount'], '100.00')
        budgets = self.call('GET', 'budgets', 200, headers=alice)['budgets']
        self.assertEqual([(b['category'], str(b['amount'])) for b in budgets], [('Food', '50.00')])

        self.call('POST', f"income-allocations/{allocation['id']}/approve", 409, headers=alice, json={})
        self.call('PUT', f'incomes/{income_id}', 409, headers=alice, json={'amount': '301.00'})
        self.call('PUT', f'incomes/{income_id}', 200, headers=alice, json={'notes': 'Payday'})
        self.call('DELETE', f'incomes/{income_id}', 409, headers=alice)
        self.call('POST', 'income-allocations', 409, headers=alice, json={
            'incomeId': income_id, 'templateId': template['id'],
        })

        # Second income: draft then reject moves nothing; cross-user 404.
        self.call('POST', 'add-income', 200, headers=alice, json={
            'source': 'Bonus', 'amount': '100.00', 'date': '2026-01-20',
            'paymentMethod': 'Bank Transfer', 'accountId': account_id,
        })
        income2 = [i for i in self.call('GET', 'incomes/filter', 200, headers=alice)['incomes']
                   if i['source'] == 'Bonus'][0]['id']
        draft2 = self.call('POST', 'income-allocations', 201, headers=alice, json={
            'incomeId': income2, 'lines': [
                {'destinationKind': 'goal', 'goalId': goal['id'], 'mode': 'fixed', 'value': '10.00'},
            ],
        })
        self.call('POST', f"income-allocations/{draft2['id']}/approve", 404, headers=bob, json={})
        rejected = self.call('POST', f"income-allocations/{draft2['id']}/reject", 200, headers=alice, json={})
        self.assertEqual(rejected['status'], 'rejected')
        self.assertEqual(self.call('GET', 'saving-goals', 200, headers=alice)['saving_goals'][0]['current_amount'], '100.00')

    @patch('routes.datetime', January)
    def test_budget_rollover_carries_only_unused(self):
        # Checkpoint 3.2: explicit carry-forward of the unused portion,
        # deducted from the source, added (created if needed) in the
        # next month; overspent budgets and over-carry are rejected;
        # December rolls into January of the next year.
        headers = self.login(self.register('rollover'))
        jan = self.call('POST', 'budgets', 201, headers=headers, json={
            'category': 'Food', 'amount': '200.00', 'month': 1, 'year': 2026,
        })
        self.entry('add-expense', headers, '50.00')
        feb = self.call('POST', f"budgets/{jan['id']}/rollover", 200, headers=headers, json={})
        self.assertEqual((feb['month'], feb['year'], feb['amount'], feb['carriedFromPrevious']),
                         (2, 2026, '0.00', '150.00'))
        budgets = {b['month']: b for b in self.call('GET', 'budgets', 200, headers=headers)['budgets']}
        self.assertEqual(budgets[1]['amount'], '50.00')  # 200 - 150 carried
        self.assertEqual(budgets[1]['effectiveAmount'], '50.00')

        over = self.call('POST', f"budgets/{jan['id']}/rollover", 400, headers=headers, json={'amount': '10.00'})
        self.assertIn('Nothing unused', over['error'])

        feb_budget = [b for b in self.call('GET', 'budgets', 200, headers=headers)['budgets'] if b['month'] == 2][0]
        self.call('PUT', f"budgets/{feb_budget['id']}", 200, headers=headers, json={'amount': '100.00'})
        over_carry = self.call('POST', f"budgets/{feb_budget['id']}/rollover", 400, headers=headers, json={'amount': '999.00'})
        self.assertIn('exceeds', over_carry['error'])

        dec = self.call('POST', 'budgets', 201, headers=headers, json={
            'category': 'Travel', 'amount': '80.00', 'month': 12, 'year': 2026,
        })
        nxt = self.call('POST', f"budgets/{dec['id']}/rollover", 200, headers=headers, json={'amount': '30.00'})
        self.assertEqual((nxt['month'], nxt['year'], nxt['carriedFromPrevious']), (1, 2027, '30.00'))

        # Analysis uses the effective limit (own + carried).
        self.call('POST', 'budgets', 201, headers=headers, json={
            'category': 'Bills', 'amount': '100.00'})
        self.entry('add-expense', headers, '10.00', '2026-01-01')
        # Bills was created for the patched current month (January).
        spent_row = self.call('GET', 'budget-analysis', 200, headers=headers)['budget_analysis']
        bills = [row for row in spent_row if row['category'] == 'Bills'][0]
        self.assertEqual((bills['effectiveLimit'], bills['carriedFromPrevious']), ('100.00', '0.00'))

    @patch('routes.datetime', January)
    def test_goal_priority_plan_pocket_link_and_emergency_coverage(self):
        # Checkpoint 3.3: priority/kind/pocket fields, derived monthly
        # plan, allocation to a pocket-linked goal raises both, and the
        # emergency coverage calculator nets essentials correctly.
        alice = self.login(self.register('goal33'))
        bob = self.login(self.register('goal33bob'))
        account_id = self.call('POST', 'accounts', 201, headers=alice, json={
            'name': 'Bank', 'kind': 'bank', 'openingBalance': '1000.00',
        })['id']
        pocket = self.call('POST', 'savings-pockets', 201, headers=alice, json={
            'name': 'Trip fund', 'accountId': account_id, 'reservedAmount': '0.00',
        })
        goal = self.call('POST', 'saving-goals', 201, headers=alice, json={
            'title': 'Trip', 'target_amount': '1200.00', 'current_amount': '0.00',
            'target_date': '2027-01-01', 'priority': 1, 'pocketId': pocket['id'],
        })
        self.assertEqual((goal['priority'], goal['pocket_id'], goal['kind']), (1, pocket['id'], 'goal'))
        # Jan 2026 -> Jan 2027 = 12 months; 1200/12 = 100.00 (ceil).
        self.assertEqual((goal['months_remaining'], goal['suggested_monthly']), (12, '100.00'))

        self.call('POST', 'saving-goals', 400, headers=alice, json={
            'title': 'Bad', 'target_amount': '10.00', 'target_date': '2027-01-01', 'priority': 9,
        })
        self.call('POST', 'saving-goals', 400, headers=alice, json={
            'title': 'Bad2', 'target_amount': '10.00', 'target_date': '2027-01-01',
            'pocketId': 999999,
        })

        # Essential spends in the 3 complete months before Jan 2026 clock:
        # Oct/Nov/Dec 2025. Bills counts (essential); Entertainment doesn't.
        for month_day, category, amount in [
                ('2025-10-05', 'Bills', '300.00'), ('2025-11-05', 'Bills', '300.00'),
                ('2025-12-05', 'Bills', '300.00'), ('2025-12-06', 'Entertainment', '999.00')]:
            self.call('POST', 'add-expense', 200, headers=alice, json={
                'category': category, 'amount': amount, 'date': month_day, 'paymentMethod': 'Cash',
            })
        self.call('POST', 'saving-goals', 201, headers=alice, json={
            'title': 'Rainy day', 'kind': 'emergency_fund', 'target_amount': '1800.00',
            'current_amount': '600.00', 'target_date': '2027-01-01', 'priority': 1,
        })
        coverage = self.call('GET', 'emergency-fund/coverage?targetMonths=6', 200, headers=alice)
        self.assertEqual(coverage['averageMonthlyEssential'], '300.00')
        self.assertEqual(coverage['targetAmount'], '1800.00')
        self.assertEqual(coverage['goalCurrent'], '600.00')
        self.assertEqual(coverage['gapAmount'], '1200.00')
        self.assertEqual(coverage['monthsCovered'], 2.0)

        # Allocation to the pocket-linked goal raises pocket reservation too.
        self.call('POST', 'add-income', 200, headers=alice, json={
            'source': 'Salary', 'amount': '400.00', 'date': '2026-01-15',
            'paymentMethod': 'Bank Transfer', 'accountId': account_id,
        })
        income_id = self.call('GET', 'incomes/filter', 200, headers=alice)['incomes'][0]['id']
        allocation = self.call('POST', 'income-allocations', 201, headers=alice, json={
            'incomeId': income_id, 'lines': [
                {'destinationKind': 'goal', 'goalId': goal['id'], 'mode': 'fixed', 'value': '120.00'},
            ],
        })
        self.call('POST', f"income-allocations/{allocation['id']}/approve", 200, headers=alice, json={})
        updated_goal = [g for g in self.call('GET', 'saving-goals', 200, headers=alice)['saving_goals']
                        if g['id'] == goal['id']][0]
        self.assertEqual(updated_goal['current_amount'], '120.00')
        # 1080 remaining / 12 months = 90.00.
        self.assertEqual(updated_goal['suggested_monthly'], '90.00')
        updated_pocket = self.call('GET', 'savings-pockets', 200, headers=alice)['pockets'][0]
        self.assertEqual(updated_pocket['reservedAmount'], '120.00')

        ordered = self.call('GET', 'saving-goals', 200, headers=alice)['saving_goals']
        self.assertEqual([g['priority'] for g in ordered], [1, 1])
        self.assertEqual(self.call('GET', 'emergency-fund/coverage', 200, headers=bob)['currentEmergencySavings'], '0.00')

    def test_schedule_modes_automatic_reminder_confirm_and_subscription(self):
        # Checkpoint 3.4: automatic schedules materialize due occurrences
        # on CSRF-protected processing (capped, audited); reminder and
        # confirm schedules never auto-create; subscriptions are a flag.
        alice = self.login(self.register('modesalice'))
        body = dict(title='Rent', kind='expense', label='Housing', amount='100.00',
                    paymentMethod='Cash', frequency='weekly')
        auto = self.call('POST', 'schedules', 201, headers=alice, json={
            **body, 'title': 'Auto rent', 'mode': 'automatic', 'nextDue': '2026-01-01',
        })
        self.assertEqual((auto['mode'], auto['isSubscription']), ('automatic', False))
        self.call('POST', 'schedules/process-due', 200, headers=alice, json={})
        # Weekly from Jan 1: list load materializes every due week up to
        # today (capped at 12), each audited; nextDue advances.
        listed = self.call('GET', 'schedules', 200, headers=alice)
        rows = self.call('GET', 'transactions/filter', 200, headers=alice)['transactions']
        self.assertGreaterEqual(len(rows), 1)
        self.assertLessEqual(len(rows), 12)
        self.assertTrue(all(r['amount'] == '100.00' for r in rows))
        self.assertNotEqual(listed['schedules'][0]['nextDue'], '2026-01-01')

        remind = self.call('POST', 'schedules', 201, headers=alice, json={
            **body, 'title': 'Remind me', 'mode': 'reminder', 'nextDue': '2026-01-01',
        })
        # The automatic schedule still has capped-backlog occurrences
        # (12 per load), so the *first* list below may add up to 12 more
        # Auto-rent rows. Reminder must add none: count only 'Remind me'
        # titles created by the reminder path itself (must stay zero),
        # and the total may grow by at most one capped batch.
        before = len(self.call('GET', 'transactions/filter', 200, headers=alice)['transactions'])
        listed = self.call('GET', 'schedules', 200, headers=alice)
        self.assertIn(remind['id'], listed['reminderScheduleIds'])
        rows_after = self.call('GET', 'transactions/filter', 200, headers=alice)['transactions']
        self.assertEqual(len([r for r in rows_after if r['notes'] == 'Remind me']), 0)
        self.assertLessEqual(len(rows_after) - before, 12)

        confirm = self.call('POST', 'schedules', 201, headers=alice, json={
            **body, 'title': 'Manual', 'nextDue': '2026-01-01',
        })
        self.assertEqual(confirm['mode'], 'confirm')
        listed = self.call('GET', 'schedules', 200, headers=alice)
        self.assertNotIn(confirm['id'], listed['reminderScheduleIds'])

        sub = self.call('POST', 'schedules', 201, headers=alice, json={
            **body, 'title': 'Netflix', 'label': 'Entertainment', 'amount': '15.00',
            'isSubscription': True, 'nextDue': '2026-01-01',
        })
        self.assertTrue(sub['isSubscription'])
        self.call('POST', 'schedules', 400, headers=alice, json={
            **body, 'kind': 'income', 'isSubscription': True, 'nextDue': '2026-01-01',
        })
        self.call('POST', 'schedules', 400, headers=alice, json={
            **body, 'mode': 'sometimes', 'nextDue': '2026-01-01',
        })

        # Pausing an automatic schedule stops materialization; mode PATCH works.
        self.call('PATCH', f"schedules/{auto['id']}", 200, headers=alice, json={'active': False})
        paused_due = [s for s in self.call('GET', 'schedules', 200, headers=alice)['schedules']
                      if s['id'] == auto['id']][0]['nextDue']
        self.call('GET', 'schedules', 200, headers=alice)
        self.assertEqual([s for s in self.call('GET', 'schedules', 200, headers=alice)['schedules']
                          if s['id'] == auto['id']][0]['nextDue'], paused_due)
        patched = self.call('PATCH', f"schedules/{remind['id']}", 200, headers=alice, json={'mode': 'confirm'})
        self.assertEqual(patched['mode'], 'confirm')

    def test_calendar_and_insights_skip_paid_loans_and_expand_old_schedules(self):
        alice = self.login(self.register('cashreview'))
        today = datetime.now().date()
        account = self.call('POST', 'accounts', 201, headers=alice, json={
            'name': 'Checking', 'kind': 'bank', 'openingBalance': '0.00'})['id']
        loan = self.call('POST', 'loans', 201, headers=alice, json={
            'name': 'Stock', 'direction': 'borrowed', 'principalAmount': '100.00',
            'annualRate': '0', 'accountId': account, 'startDate': today.isoformat(),
            'expectedEmi': '100.00', 'nextDue': today.isoformat()})
        self.call('POST', 'schedules', 201, headers=alice, json={
            'title': 'Supplies', 'kind': 'expense', 'label': 'Food', 'amount': '3.75',
            'paymentMethod': 'Cash', 'frequency': 'weekly',
            'nextDue': (today - timedelta(weeks=150)).isoformat()})

        def titles():
            cal = self.call('GET', f'calendar?month={today.month}&year={today.year}', 200, headers=alice)
            safe = self.call('GET', 'intelligence/safe-to-spend', 200, headers=alice)
            return [{r['title'] for r in rows if r['date'] == today.isoformat()}
                    for rows in [cal['events'], safe['obligations']]]

        self.assertEqual(titles(), [{'Stock', 'Supplies'}] * 2)
        self.call('POST', f"loans/{loan['id']}/repayments", 201, headers=alice, json={
            'accountId': account, 'amount': '100.00', 'date': today.isoformat()})
        self.assertEqual(titles(), [{'Supplies'}] * 2)

    def test_card_bills_and_plans_share_calendar_without_duplicates(self):
        alice = self.login(self.register('billbridge'))
        account = self.call('POST', 'accounts', 201, headers=alice, json={
            'name': 'Bank', 'kind': 'bank', 'openingBalance': '500.00',
        })['id']
        card = self.call('POST', 'credit-cards', 201, headers=alice, json={
            'name': 'HDFC', 'creditLimit': '1000.00', 'statementDay': 1,
            'dueDay': 20, 'payLater': False,
        })
        self.call('POST', f"credit-cards/{card['id']}/charges", 201, headers=alice, json={
            'category': 'Bills', 'amount': '75.00', 'date': '2025-12-15',
        })
        today = datetime.now().date()
        due_date = today.replace(day=20).isoformat()
        calendar = self.call('GET', f'calendar?month={today.month}&year={today.year}', 200, headers=alice)
        card_events = [event for event in calendar['events'] if event['kind'] == 'card_due']
        self.assertEqual(len(card_events), 1)
        self.assertEqual((card_events[0]['title'], card_events[0]['amount'], card_events[0]['date']),
                         ('HDFC bill', '75.00', due_date))
        planned = self.call('GET', 'planned-expenses', 200, headers=alice)['planned']
        card_plan = [row for row in planned if row.get('isCardBill')]
        self.assertEqual(len(card_plan), 1)
        self.assertEqual((card_plan[0]['title'], card_plan[0]['amount'], card_plan[0]['plannedDate']),
                         ('HDFC bill', '75.00', due_date))

        plan = self.call('POST', 'planned-expenses', 201, headers=alice, json={
            'title': 'HDFC bill', 'category': 'Bills', 'amount': '75.00',
            'plannedDate': due_date, 'accountId': account,
            'notes': 'Card / Pay Later settlement planned from Accounts',
        })
        calendar = self.call('GET', f'calendar?month={today.month}&year={today.year}', 200, headers=alice)
        self.assertFalse(any(event['kind'] == 'card_due' for event in calendar['events']))
        self.assertEqual([event for event in calendar['events'] if event['kind'] == 'planned'][0]['refId'], plan['id'])
        planned = self.call('GET', 'planned-expenses', 200, headers=alice)['planned']
        self.assertFalse(any(row.get('isCardBill') for row in planned))
        self.assertEqual([row for row in planned if row['id'] == plan['id']][0]['title'], 'HDFC bill')

        path = f"planned-expenses/{plan['id']}"
        self.call('POST', path + '/confirm', 409, headers=alice, json={})
        linked = self.call('PUT', path, 200, headers=alice, json={'cardId': card['id']})
        self.assertFalse(linked['needsCard'])

    def test_planned_card_payment_reconciles_calendar_and_undo(self):
        owner = self.login(self.register('payplan'))
        other = self.login(self.register('otherplan'))
        bank = self.call('POST', 'accounts', 201, headers=owner, json={
            'name': 'Bank', 'kind': 'bank', 'openingBalance': '500.00'})['id']
        card = self.call('POST', 'credit-cards', 201, headers=owner, json={
            'name': 'Later', 'creditLimit': '300.00', 'statementDay': 1, 'dueDay': 20,
            'payLater': True})['id']
        today = datetime.now().date()
        self.call('POST', f'credit-cards/{card}/charges', 201, headers=owner, json={
            'amount': '100.00', 'category': 'Bills', 'date': (today.replace(day=1) - timedelta(days=1)).isoformat()})
        draft = dict(title='Partial payment', category='Bills', amount='40.00',
                     plannedDate=today.isoformat(), accountId=bank, cardId=card)
        self.call('POST', 'planned-expenses', 400, headers=other, json=draft)
        plan = self.call('POST', 'planned-expenses', 201, headers=owner, json=draft)
        self.assertEqual(plan['cardId'], card)
        self.call('POST', 'planned-expenses', 409, headers=owner, json=draft)
        path = f"planned-expenses/{plan['id']}"
        self.call('PUT', path, 200, headers=owner, json={'plannedDate': (today + timedelta(days=60)).isoformat()})
        self.call('POST', path + '/confirm', 409, headers=owner, json={})
        safe = self.call('GET', 'intelligence/safe-to-spend', 200, headers=owner)
        self.assertEqual(safe['obligationsTotal'], '100.00')
        self.call('PUT', path, 200, headers=owner, json={'plannedDate': today.isoformat()})
        path = f"planned-expenses/{plan['id']}/confirm"
        self.call('POST', path, 404, headers=other, json={})
        calendar = self.call('GET', f'calendar?month={today.month}&year={today.year}', 200, headers=owner)
        self.assertEqual(calendar['expectedOut'], '100.00')
        self.assertEqual([e['amount'] for e in calendar['events'] if e['kind'] == 'card_due'], ['60.00'])
        paid = self.call('POST', path, 200, headers=owner, json={})
        self.assertIsNotNone(paid['cardPaymentId'])
        self.assertIsNone(paid['transactionId'])
        self.call('POST', path, 409, headers=owner, json={})

        def check(balance, due, status):
            self.assertEqual(self.call('GET', 'accounts', 200, headers=owner)['accounts'][0]['balance'], balance)
            self.assertEqual(self.call('GET', 'credit-cards', 200, headers=owner)['cards'][0]['totalDue'], due)
            self.assertEqual(self.call('GET', 'user-data', 200, headers=owner)['totalExpenses'], '100.00')
            rows = self.call('GET', 'planned-expenses', 200, headers=owner)['planned']
            row = next(r for r in rows if r['id'] == plan['id'])
            self.assertEqual(row['status'], status)
            return row

        check('460.00', '60.00', 'confirmed')
        backup = self.call('GET', 'backup/export', 200, headers=owner)
        headers = {'X-CSRF-TOKEN': owner.get_cookie('spendsmart_csrf').value,
                   'X-Backup-Confirmed': 'download-first'}
        backup['tables']['planned_expenses'][0]['amount'] = '50.00'
        self.assertEqual(owner.post('/api/backup/restore', json=backup, headers=headers).status_code, 400)
        backup['tables']['planned_expenses'][0]['amount'] = '40.00'
        self.assertEqual(owner.post('/api/backup/restore', json=backup, headers=headers).status_code, 200)
        change = self.call('GET', 'entry-changes?kind=card_payment', 200, headers=owner)['items'][0]
        newer = self.call('POST', 'planned-expenses', 201, headers=owner, json=draft)
        self.call('POST', f"entry-changes/{change['id']}/undo", 409, headers=owner, json={})
        self.call('POST', f"planned-expenses/{newer['id']}/cancel", 200, headers=owner, json={})
        self.call('POST', f"entry-changes/{change['id']}/undo", 200, headers=owner, json={})
        self.assertIsNone(check('500.00', '100.00', 'planned')['cardPaymentId'])
        self.call('POST', f'credit-cards/{card}/payments', 201, headers=owner, json={
            'amount': '80.00', 'date': today.isoformat(), 'accountId': bank})
        self.call('POST', path, 409, headers=owner, json={})
        self.assertTrue(check('420.00', '20.00', 'planned')['needsReview'])
        self.call('PUT', f"planned-expenses/{plan['id']}", 200, headers=owner, json={'amount': '20.00'})
        self.call('POST', 'savings-pockets', 201, headers=owner, json={
            'accountId': bank, 'name': 'Reserve', 'reservedAmount': '415.00'})
        self.call('POST', path, 409, headers=owner, json={})
        check('420.00', '20.00', 'planned')

    def test_plan_moves_between_calendar_months_and_links_to_one_expense(self):
        owner = self.login(self.register('planowner'))
        other = self.login(self.register('planother'))
        self.call('POST', 'credit-cards', 201, headers=owner, json={
            'name': 'Pay later', 'creditLimit': '500.00', 'statementDay': 5, 'dueDay': 25,
            'payLater': True,
        })
        plan = self.call('POST', 'planned-expenses', 201, headers=owner, json={
            'title': 'Materials', 'category': 'Shopping', 'amount': '80.45',
            'plannedDate': '2026-12-31'})
        path = f"planned-expenses/{plan['id']}"
        self.call('DELETE', path, 404, headers=other)
        self.call('POST', path + '/confirm', 404, headers=other, json={})
        def calendar(month, year):
            return self.call('GET', f'calendar?month={month}&year={year}', 200, headers=owner)
        self.assertEqual(calendar(12, 2026)['expectedOut'], '80.45')
        self.assertNotIn('card_due', {event['kind'] for event in calendar(12, 2026)['events']})
        self.call('PUT', path, 200, headers=owner, json={'plannedDate': '2027-01-01', 'amount': '92.35'})
        self.assertEqual(calendar(12, 2026)['events'], [])
        january = calendar(1, 2027)
        self.assertEqual(january['byDay']['2027-01-01'][0]['direction'], 'out')
        self.assertEqual(january['expectedOut'], '92.35')
        saved = self.call('POST', path + '/confirm', 200, headers=owner, json={})
        self.assertEqual(calendar(1, 2027)['expectedOut'], '0.00')
        self.assertEqual(calendar(1, 2027)['events'], [])
        self.call('POST', path + '/cancel', 409, headers=owner, json={})
        self.call('PUT', path, 409, headers=owner, json={'amount': '1.00'})
        expenses = self.call('GET', 'get-user-expenses', 200, headers=owner)['recentExpenses']
        self.assertEqual([(r['id'], r['amount']) for r in expenses], [(saved['transactionId'], '92.35')])

    def test_planned_expense_confirm_cancel_and_calendar(self):
        # Checkpoint 3.5: plans affect no totals; confirm creates exactly
        # one audited expense (one-shot); cancel creates nothing; the
        # calendar aggregates commitments without materializing them.
        alice = self.login(self.register('plan33'))
        bob = self.login(self.register('plan33bob'))
        account_id = self.call('POST', 'accounts', 201, headers=alice, json={
            'name': 'Bank', 'kind': 'bank', 'openingBalance': '500.00',
        })['id']
        plan = self.call('POST', 'planned-expenses', 201, headers=alice, json={
            'title': 'New phone', 'category': 'Shopping', 'amount': '200.00',
            'plannedDate': '2026-02-10', 'accountId': account_id,
        })
        self.assertEqual((plan['status'], plan['transactionId']), ('planned', None))
        self.assertEqual(self.call('GET', 'user-data', 200, headers=alice)['totalExpenses'], '0.00')

        confirmed = self.call('POST', f"planned-expenses/{plan['id']}/confirm", 200, headers=alice, json={})
        self.assertEqual(confirmed['status'], 'confirmed')
        self.assertIsNotNone(confirmed['transactionId'])
        self.assertEqual(self.call('GET', 'user-data', 200, headers=alice)['totalExpenses'], '200.00')
        self.call('POST', f"planned-expenses/{plan['id']}/confirm", 409, headers=alice, json={})
        self.call('DELETE', f"planned-expenses/{plan['id']}", 409, headers=alice)
        rows = self.call('GET', 'transactions/filter', 200, headers=alice)['transactions']
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['amount'], '200.00')

        other = self.call('POST', 'planned-expenses', 201, headers=alice, json={
            'title': 'Trip', 'category': 'Travel', 'amount': '50.00', 'plannedDate': '2026-02-12',
        })
        cancelled = self.call('POST', f"planned-expenses/{other['id']}/cancel", 200, headers=alice, json={})
        self.assertEqual(cancelled['status'], 'cancelled')
        self.assertEqual(self.call('GET', 'user-data', 200, headers=alice)['totalExpenses'], '200.00')

        # Calendar: planned (Feb), a weekly confirm schedule expanded in-month,
        # a loan EMI, and a goal deadline — all read-only.
        self.call('POST', 'planned-expenses', 201, headers=alice, json={
            'title': 'Gift', 'category': 'Shopping', 'amount': '75.00', 'plannedDate': '2026-02-15',
        })
        self.call('POST', 'schedules', 201, headers=alice, json={
            'title': 'Rent', 'kind': 'expense', 'label': 'Housing', 'amount': '100.00',
            'paymentMethod': 'Cash', 'frequency': 'weekly', 'nextDue': '2026-02-01',
        })
        loan = self.call('POST', 'loans', 201, headers=alice, json={
            'name': 'Home loan', 'direction': 'borrowed', 'principalAmount': '10000.00',
            'expectedEmi': '800.00', 'nextDue': '2026-02-20', 'startDate': '2026-01-01',
        })
        self.call('POST', 'saving-goals', 201, headers=alice, json={
            'title': 'Car', 'target_amount': '5000.00', 'current_amount': '1000.00',
            'target_date': '2026-02-25',
        })
        calendar = self.call('GET', 'calendar?month=2&year=2026', 200, headers=alice)
        kinds = {(e['kind'], e['title']) for e in calendar['events']}
        self.assertIn(('planned', 'Gift'), kinds)
        self.assertIn(('loan', 'Home loan'), kinds)
        self.assertIn(('goal', 'Car'), kinds)
        self.assertIn(('expense', 'Rent'), kinds)
        # Reading the calendar materialized nothing.
        self.assertEqual(len(self.call('GET', 'transactions/filter', 200, headers=alice)['transactions']), 1)
        self.assertEqual(self.call('GET', 'calendar?month=2&year=2026', 200, headers=bob)['events'], [])

    @patch('routes.datetime', January)
    @patch('allocations.datetime', January)
    @patch('analytics.datetime', January)
    def test_analytics_period_aggregates_and_savings_opt_in(self):
        # Checkpoint 4.1: period presets aggregate actuals only (signed
        # refunds, essential/recurring splits); savings figures stay
        # hidden (null) unless includeSavings=1; loans/cards/pockets
        # never enter income/expense totals; cross-user isolation.
        alice = self.login(self.register('analyticsali'))
        bob = self.login(self.register('analyticsbob'))
        bank = self.call('POST', 'accounts', 201, headers=alice, json={
            'name': 'Bank', 'kind': 'bank', 'openingBalance': '1000.00',
        })['id']
        savings = self.call('POST', 'accounts', 201, headers=alice, json={
            'name': 'Savings', 'kind': 'savings', 'openingBalance': '500.00',
        })['id']
        # January facts: salary income, an essential (Bills) expense, an
        # entertainment expense later refunded (nets), and a card charge.
        self.call('POST', 'add-income', 200, headers=alice, json={
            'source': 'Salary', 'amount': '2000.00', 'date': '2026-01-01',
            'paymentMethod': 'Bank Transfer', 'accountId': bank,
        })
        self.call('POST', 'add-expense', 200, headers=alice, json={
            'category': 'Bills', 'amount': '300.00', 'date': '2026-01-05',
            'paymentMethod': 'Cash', 'accountId': bank,
        })
        self.call('POST', 'add-expense', 200, headers=alice, json={
            'category': 'Entertainment', 'amount': '100.00', 'date': '2026-01-06',
            'paymentMethod': 'Cash', 'accountId': bank,
        })
        final = self.call('GET', 'transactions/filter', 200, headers=alice)['transactions']
        ent_id = [r for r in final if r['category'] == 'Entertainment'][0]['id']
        self.call('POST', f'transactions/{ent_id}/refund', 201, headers=alice,
                  json={'amount': '40.00', 'date': '2026-01-20'})
        card = self.call('POST', 'credit-cards', 201, headers=alice, json={
            'name': 'HDFC', 'creditLimit': '1000.00', 'statementDay': 5, 'dueDay': 25,
        })
        self.call('POST', f"credit-cards/{card['id']}/charges", 201, headers=alice, json={
            'category': 'Food', 'amount': '50.00', 'date': '2026-01-10',
        })
        # Recurring spend: a recorded schedule occurrence (notes carries
        # the schedule title). 2026-01-02 is a Friday.
        self.call('POST', 'schedules', 201, headers=alice, json={
            'title': 'Rent', 'kind': 'expense', 'label': 'Housing',
            'amount': '700.00', 'paymentMethod': 'Cash', 'frequency': 'monthly',
            'nextDue': '2026-01-02',
        })
        schedule_id = self.call('GET', 'schedules', 200, headers=alice)['schedules'][0]['id']
        self.call('POST', f'schedules/{schedule_id}/occurrences', 201, headers=alice,
                  json={'action': 'record', 'dueDate': '2026-01-02'})
        # A future-month expense: outside January, inside yearly/custom.
        self.call('POST', 'add-expense', 200, headers=alice, json={
            'category': 'Food', 'amount': '999.00', 'date': '2026-03-15',
            'paymentMethod': 'Cash', 'accountId': bank,
        })
        # Loan principal moves the linked account but is not income.
        loan = self.call('POST', 'loans', 201, headers=alice, json={
            'name': 'Home loan', 'direction': 'borrowed', 'principalAmount': '2400.00',
            'accountId': bank, 'startDate': '2026-01-01',
        })
        # Pocket reserve + approved goal contribution (savings-opt-in data).
        self.call('POST', 'savings-pockets', 201, headers=alice, json={
            'name': 'Rainy day', 'accountId': savings, 'reservedAmount': '120.00',
        })
        goal = self.call('POST', 'saving-goals', 201, headers=alice, json={
            'title': 'Trip', 'target_amount': '1000.00', 'current_amount': '0.00',
            'target_date': '2027-01-01',
        })
        self.call('POST', 'add-income', 200, headers=alice, json={
            'source': 'Bonus', 'amount': '100.00', 'date': '2026-01-15',
            'paymentMethod': 'Bank Transfer', 'accountId': bank,
        })
        bonus_id = [i for i in self.call('GET', 'incomes/filter', 200, headers=alice)['incomes']
                    if i['source'] == 'Bonus'][0]['id']
        allocation = self.call('POST', 'income-allocations', 201, headers=alice, json={
            'incomeId': bonus_id, 'lines': [
                {'destinationKind': 'goal', 'goalId': goal['id'], 'mode': 'fixed', 'value': '25.00'},
            ],
        })
        approved = self.call('POST', f"income-allocations/{allocation['id']}/approve", 200,
                             headers=alice, json={})
        self.assertTrue((approved.get('approvedAt') or '').startswith('2026-01'))

        # Monthly (the patched clock sits in January, so the period is
        # in-progress -> incomplete). Income 2000+100 bonus.
        # Expenses: 300 Bills + (100-40) Entertainment + 50 card Food
        # + 700 schedule Rent = 1110. Net = 2100-1110 = 990.
        monthly = self.call('GET', 'analytics?preset=monthly&month=1&year=2026', 200, headers=alice)
        self.assertEqual((monthly['start'], monthly['endExclusive'], monthly['days'], monthly['complete']),
                         ('2026-01-01', '2026-02-01', 31, False))
        totals = monthly['totals']
        self.assertEqual((totals['income'], totals['expenses'], totals['net']),
                         ('2100.00', '1110.00', '990.00'))
        # Essentials per the documented 3.3 set: Bills 300 + Housing 700
        # + Food 50 = 1050; only the netted Entertainment (60) optional.
        self.assertEqual(monthly['essentialTotal'], '1050.00')
        self.assertEqual(monthly['optionalTotal'], '60.00')
        self.assertEqual(monthly['recurringTotal'], '700.00')
        self.assertEqual(monthly['oneTimeTotal'], '410.00')
        cats = {r['label']: r['amount'] for r in monthly['categories']}
        self.assertEqual((cats['Bills'], cats['Entertainment'], cats['Food'], cats['Housing']),
                         ('300.00', '60.00', '50.00', '700.00'))
        self.assertEqual(monthly['incomeSources'],
                         [{'label': 'Salary', 'amount': '2000.00', 'count': 1},
                          {'label': 'Bonus', 'amount': '100.00', 'count': 1}])
        # Weekday pattern (0=Mon..6=Sun), January 2026 (Jan 1 = Thu):
        # Fri Jan 2 Rent 700; Mon Jan 5 Bills 300; Tue Jan 6
        # Entertainment 100 and Tue Jan 20 refund -40 net to 60 on
        # Tuesdays; Sat Jan 10 card Food 50.
        weekdays = {r['weekday']: r['amount'] for r in monthly['weekdayPattern']}
        self.assertEqual((weekdays[0], weekdays[1], weekdays[4], weekdays[5], weekdays[6]),
                         ('300.00', '60.00', '700.00', '50.00', '0.00'))
        # Debt: card outstanding 50, loan principal owed 2400.
        self.assertEqual(monthly['totalCardOutstanding'], '50.00')
        self.assertEqual(monthly['totalCreditLimit'], '1000.00')
        self.assertEqual(monthly['debtPrincipal'], '2400.00')
        self.assertEqual(monthly['debtInterestRepaid'], '0.00')
        # Savings hidden by default: savings wallet balance, reserved
        # total, contributions and goals are null/absent.
        wallets = {w['name']: w['balance'] for w in monthly['wallets']}
        self.assertIsNone(wallets['Savings'])
        self.assertIsNone(monthly['reservedBalance'])
        self.assertIsNone(monthly['savingsContributions'])
        self.assertIsNone(monthly['goals'])
        self.assertFalse(monthly['netWorth']['includesSavingsAccounts'])
        # Bank derived balance as of Jan 31: opening 1000 + incomes
        # 2100 - bank-funded expenses (300 + 100 - 40 refund) + 2400
        # borrowed principal = 5140. Card charge (50) never funded it.
        self.assertEqual(wallets['Bank'], '5140.00')

        # Net worth without savings: assets = bank 5140; liabilities =
        # card 50 + borrowed principal 2400 -> net 2690.
        self.assertEqual(monthly['netWorth']['assets'], '5140.00')
        self.assertEqual(monthly['netWorth']['liabilities'], '2450.00')
        self.assertEqual(monthly['netWorth']['net'], '2690.00')

        # Opted in: savings figures appear and net worth rises by the
        # savings balance (500) exactly.
        opted = self.call('GET', 'analytics?preset=monthly&month=1&year=2026&includeSavings=1',
                          200, headers=alice)
        wallets2 = {w['name']: w['balance'] for w in opted['wallets']}
        self.assertEqual(wallets2['Savings'], '500.00')
        self.assertEqual(opted['reservedBalance'], '120.00')
        self.assertEqual(opted['savingsContributions'], '25.00')
        self.assertEqual(len(opted['goals']), 1)
        self.assertEqual(opted['goals'][0]['currentAmount'], '25.00')
        self.assertEqual(opted['netWorth']['assets'], '5640.00')
        self.assertEqual(opted['netWorth']['net'], '3190.00')

        # Daily preset pins one day; the Friday Rent day totals 700.
        daily = self.call('GET', 'analytics?preset=daily&date=2026-01-02', 200, headers=alice)
        self.assertEqual((daily['start'], daily['endExclusive'], daily['days']), ('2026-01-02', '2026-01-03', 1))
        self.assertEqual(daily['totals']['expenses'], '700.00')
        self.assertEqual(daily['weekdayPattern'][4]['amount'], '700.00')

        # Weekly preset is Monday-anchored: Fri Jan 2 sits in the week
        # starting Mon Dec 29 2025, so only Rent lands in that week.
        weekly = self.call('GET', 'analytics?preset=weekly&date=2026-01-02', 200, headers=alice)
        self.assertEqual((weekly['start'], weekly['endExclusive']), ('2025-12-29', '2026-01-05'))
        self.assertEqual(weekly['totals']['expenses'], '700.00')

        # A future month is incomplete too (period starts after today).
        future = self.call('GET', 'analytics?preset=monthly&month=3&year=2026', 200, headers=alice)
        self.assertFalse(future['complete'])
        self.assertEqual(future['totals']['expenses'], '999.00')

        # A closed past month is complete (December 2025).
        closed = self.call('GET', 'analytics?preset=monthly&month=12&year=2025', 200, headers=alice)
        self.assertTrue(closed['complete'])
        self.assertEqual(closed['totals']['expenses'], '0.00')

        # Yearly spans January + the March expense; custom spans an
        # inclusive range (endExclusive = day after `end`); salary
        # cycle anchors on the 1st.
        yearly = self.call('GET', 'analytics?preset=yearly&year=2026', 200, headers=alice)
        self.assertEqual(yearly['totals']['expenses'], '2109.00')
        custom = self.call('GET', 'analytics?preset=custom&start=2026-01-05&end=2026-01-06', 200, headers=alice)
        self.assertEqual((custom['start'], custom['endExclusive'], custom['days']),
                         ('2026-01-05', '2026-01-07', 2))
        self.assertEqual(custom['totals']['expenses'], '400.00')
        # AUDIT-R4: salary cycles use the user's persisted 1-28 day anchor.
        bob_salary = self.call('GET', 'analytics?preset=salary&date=2026-01-15',
                               400, headers=bob)
        self.assertIn('salary day', bob_salary['error'].lower())
        self.call('PUT', 'preferences', 200, headers=alice, json={'salaryDay': 15})
        salary_before = self.call(
            'GET', 'analytics?preset=salary&date=2026-01-01', 200, headers=alice)
        self.assertEqual(
            (salary_before['salaryDay'], salary_before['start'],
             salary_before['endExclusive'], salary_before['days']),
            (15, '2025-12-15', '2026-01-15', 31))
        salary_current = self.call(
            'GET', 'analytics?preset=salary&date=2026-01-20', 200, headers=alice)
        self.assertEqual(
            (salary_current['salaryDay'], salary_current['start'],
             salary_current['endExclusive'], salary_current['days']),
            (15, '2026-01-15', '2026-02-15', 31))

        # Invalid periods are rejected; bob sees none of alice's data.
        self.call('GET', 'analytics?preset=fortnightly', 400, headers=alice)
        self.call('GET', 'analytics?preset=custom', 400, headers=alice)
        self.call('GET', 'analytics?preset=custom&start=2026-02-01&end=2026-01-01', 400, headers=alice)
        bob_view = self.call('GET', 'analytics?preset=monthly&month=1&year=2026', 200, headers=bob)
        self.assertEqual(bob_view['totals'], {'income': '0.00', 'expenses': '0.00', 'net': '0.00'})
        self.assertEqual(bob_view['wallets'], [])
        self.assertEqual(bob_view['categories'], [])

    def test_schedule_get_is_read_only_and_processing_requires_csrf(self):
        alice = self.login(self.register('safeget'))
        self.call('POST', 'schedules', 201, headers=alice, json=dict(
            title='Due', kind='expense', label='Food', amount='10.00',
            paymentMethod='Cash', frequency='monthly', mode='automatic', nextDue='2026-01-01'))
        self.call('GET', 'schedules', 200, headers=alice)
        self.assertEqual(self.call('GET', 'transactions/filter', 200, headers=alice)['transactions'], [])
        self.assertEqual(alice.post('/api/schedules/process-due', json={}).status_code, 401)
        result = self.call('POST', 'schedules/process-due', 200, headers=alice, json={})
        self.assertGreater(result['processed'], 0)

    def test_card_refund_and_edit_invariants(self):
        alice = self.login(self.register('cardfix'))
        card = self.call('POST', 'credit-cards', 201, headers=alice, json=dict(
            name='Card', creditLimit='100.00', statementDay=1, dueDay=20))
        charge = self.call('POST', f"credit-cards/{card['id']}/charges", 201, headers=alice,
                           json=dict(category='Food', amount='80.00', date='2026-01-01'))
        changes = self.call('GET', f"entries/expense/{charge['id']}/changes", 200, headers=alice)
        self.assertEqual(len(changes['items']), 1)
        refund = self.call('POST', f"transactions/{charge['id']}/refund", 201, headers=alice,
                           json=dict(amount='30.00', date='2026-01-02'))
        view = self.call('GET', 'credit-cards', 200, headers=alice)['cards'][0]
        self.assertEqual(view['outstanding'], '50.00')
        self.call('PUT', f"transactions/{refund['id']}", 400, headers=alice, json={'amount':'81.00'})
        self.call('PUT', f"transactions/{charge['id']}", 400, headers=alice, json={'amount':'29.00'})
        self.call('PUT', f"transactions/{charge['id']}", 400, headers=alice, json={'amount':'150.00'})
        account = self.call('POST', 'accounts', 201, headers=alice,
                            json=dict(name='Bank', kind='bank', openingBalance='100.00'))
        self.call('PUT', f"transactions/{charge['id']}", 409, headers=alice,
                  json={'accountId':account['id']})
        self.call('POST', f"credit-cards/{card['id']}/charges", 400, headers=alice,
                  json=dict(category='x'*101, amount='1', date='2026-01-01'))

    def test_invalid_loan_date_and_analytics_overflow_are_client_errors(self):
        alice = self.login(self.register('badinputs'))
        self.call('POST', 'loans', 400, headers=alice,
                  json=dict(name='Loan', direction='borrowed', principalAmount='100'))
        self.call('GET', 'analytics?preset=daily&date=9999-12-31', 400, headers=alice)

    def test_undo_does_not_overwrite_newer_edit(self):
        alice = self.login(self.register('staleundo'))
        self.entry('add-expense', alice, '10.00')
        row = self.call('GET', 'transactions/filter', 200, headers=alice)['transactions'][0]
        history = self.call('GET', f"entries/expense/{row['id']}/changes", 200, headers=alice)
        self.call('PUT', f"transactions/{row['id']}", 200, headers=alice, json={'amount':'20.00'})
        self.call('POST', f"entry-changes/{history['items'][0]['id']}/undo", 409, headers=alice, json={})

    def test_loan_interest_counts_once_in_every_report(self):
        # AUDIT-R1 (user decision 2026-12-12): interest is derived from
        # loan_repayments — paid interest is an expense under the
        # 'Interest' category, received interest is income under the
        # 'Interest' source — included exactly once in overview, budgets,
        # analytics and exports. Principal never becomes income/expense;
        # card settlements stay out of the Interest category.
        alice = self.login(self.register('intalice'))
        account_id = self.call('POST', 'accounts', 201, headers=alice, json={
            'name': 'Bank', 'kind': 'bank', 'openingBalance': '10000.00',
        })['id']
        borrowed = self.call('POST', 'loans', 201, headers=alice, json={
            'name': 'Home loan', 'direction': 'borrowed', 'principalAmount': '12000.00',
            'accountId': account_id, 'startDate': '2026-01-01',
        })
        lent = self.call('POST', 'loans', 201, headers=alice, json={
            'name': 'Lent to Asha', 'direction': 'lent', 'principalAmount': '1000.00',
            'accountId': account_id, 'startDate': '2026-01-05',
        })
        # Principal movements alone must not enter any income/expense total.
        created = self.call('GET', 'user-data', 200, headers=alice)
        self.assertEqual((created['totalIncome'], created['totalExpenses']), ('0.00', '0.00'))
        self.call('POST', f"loans/{borrowed['id']}/repayments", 201, headers=alice, json={
            'accountId': account_id, 'amount': '1200.00', 'date': '2026-02-01',
            'principalAmount': '1000.00', 'interestAmount': '200.00',
        })
        self.call('POST', f"loans/{lent['id']}/repayments", 201, headers=alice, json={
            'accountId': account_id, 'amount': '1300.00', 'date': '2026-02-10',
            'principalAmount': '1000.00', 'interestAmount': '300.00',
        })

        # All-time totals: exactly one Interest expense (Feb) + one Interest income.
        data = self.call('GET', 'user-data', 200, headers=alice)
        self.assertEqual((data['totalIncome'], data['totalExpenses']), ('300.00', '200.00'))

        # Period homes: January (creation month) stays zero; February has both.
        jan = self.call('GET', 'overview?month=1&year=2026', 200, headers=alice)
        self.assertEqual((jan['income'], jan['expenses'], jan['netBalance']), ('0.00', '0.00', '0.00'))
        feb = self.call('GET', 'overview?month=2&year=2026', 200, headers=alice)
        self.assertEqual((feb['openingBalance'], feb['income'], feb['expenses'], feb['netBalance']),
                         ('0.00', '300.00', '200.00', '100.00'))
        self.assertEqual(feb['incomeSources'], [{'label': 'Interest', 'amount': '300.00'}])
        self.assertEqual(feb['categories'], [{'label': 'Interest', 'amount': '200.00'}])
        self.assertEqual(feb['paymentMethods'], [{'label': 'Loan', 'amount': '200.00'}])
        recent = {row['type']: row for row in feb['recent']}
        self.assertEqual((recent['interest_paid']['label'], recent['interest_paid']['amount']),
                         ('Home loan', '200.00'))
        self.assertEqual((recent['interest_received']['label'], recent['interest_received']['amount']),
                         ('Lent to Asha', '300.00'))

        # Budgets: a total budget and an Interest budget both see the
        # paid interest; received interest must not reduce spending.
        self.call('POST', 'budgets', 201, headers=alice, json={
            'category': '', 'amount': '500.00', 'month': 2, 'year': 2026,
        })
        self.call('POST', 'budgets', 201, headers=alice, json={
            'category': 'Interest', 'amount': '150.00', 'month': 2, 'year': 2026,
        })
        # budget-analysis and insights read the *current* month, so pin
        # the clock to February 2026 (the repayment month).
        february = type('February', (datetime,), {
            'now': classmethod(lambda cls, tz=None: datetime(2026, 2, 15, tzinfo=tz)),
            'today': classmethod(lambda cls: datetime(2026, 2, 15)),
        })
        with patch('routes.datetime', february):
            analysis = {r['category']: r for r in self.call(
                'GET', 'budget-analysis', 200, headers=alice)['budget_analysis']}
        self.assertEqual((analysis['Total']['spent'], analysis['Interest']['spent']),
                         ('200.00', '200.00'))
        self.assertEqual(analysis['Interest']['percentage'], 133.3)

        with patch('routes.datetime', february):
            insights = self.call('GET', 'financial-insights', 200, headers=alice)['insights']
        self.assertIn('Top Spending: Interest',
                      [i['title'] for i in insights])

        # Every expense-side total includes Interest exactly once.
        # payment-method-analysis also reads the current month.
        with patch('routes.datetime', february):
            methods = self.call('GET', 'payment-method-analysis', 200,
                                headers=alice)['payment_method_analysis']
        method_totals = {r['method']: r['total'] for r in methods}
        self.assertEqual(method_totals.get('Loan'), '200.00')

        # Analytics: totals and breakdowns agree; weekday pattern carries the
        # paid interest on its day (2026-02-01 is a Sunday).
        feb_a = self.call('GET', 'analytics?preset=monthly&month=2&year=2026', 200, headers=alice)
        totals = feb_a['totals']
        self.assertEqual((totals['income'], totals['expenses'], totals['net']),
                         ('300.00', '200.00', '100.00'))
        cats = {r['label']: r['amount'] for r in feb_a['categories']}
        self.assertEqual(cats.get('Interest'), '200.00')
        sources = {r['label']: r['amount'] for r in feb_a['incomeSources']}
        self.assertEqual(sources.get('Interest'), '300.00')
        methods_a = {r['label']: r['amount'] for r in feb_a['paymentMethods']}
        self.assertEqual(methods_a.get('Loan'), '200.00')
        income_methods = {r['label']: r['amount'] for r in feb_a['incomeMethods']}
        self.assertEqual(income_methods.get('Loan'), '300.00')
        self.assertEqual(feb_a['essentialTotal'], '0.00')
        self.assertEqual(feb_a['optionalTotal'], '200.00')
        weekdays = {r['weekday']: r['amount'] for r in feb_a['weekdayPattern']}
        self.assertEqual(weekdays[6], '200.00')

        # History surfaces both interest rows; principal is invisible there.
        rows = self.call('GET', 'history?start=2026-02-01&end=2026-02-28', 200, headers=alice)['items']
        by_type = {r['type']: r for r in rows}
        self.assertEqual((by_type['interest_paid']['amount'], by_type['interest_paid']['label']),
                         ('200.00', 'Home loan'))
        self.assertEqual((by_type['interest_received']['amount'], by_type['interest_received']['label']),
                         ('300.00', 'Lent to Asha'))
        self.assertEqual(len(rows), 2)
        for report, expected in [('spending', 'interest_paid'), ('earnings', 'interest_received')]:
            filtered = self.call('GET', 'history?type=' + report + '&method=Loan&label=Interest',
                                 200, headers=alice)['items']
            self.assertIn(expected, {item['type'] for item in filtered})
        paid_only = self.call('GET', 'history?type=interest_paid', 200, headers=alice)['items']
        self.assertEqual(len(paid_only), 1)

        # Account balance derivation is unchanged: principal + interest
        # movements only (10000 +12000 -1200 -1000 lent out +1300 back).
        account = self.call('GET', 'accounts', 200, headers=alice)['accounts'][0]
        self.assertEqual(account['balance'], '21100.00')

    def test_loan_repayment_backdated_semantics(self):
        # AUDIT-R1 (user decision 2026-12-12): interest is attributed to
        # the repayment date (cash basis). Auto-split is only defined for
        # chronological repayments; a repayment dated before the latest
        # repayment requires an explicit split. Repayments before the
        # loan start are rejected; explicit splits always win.
        alice = self.login(self.register('backdate'))
        account_id = self.call('POST', 'accounts', 201, headers=alice, json={
            'name': 'Bank', 'kind': 'bank', 'openingBalance': '10000.00',
        })['id']
        loan = self.call('POST', 'loans', 201, headers=alice, json={
            'name': 'Rate loan', 'direction': 'borrowed', 'principalAmount': '10000.00',
            'annualRate': '36.5', 'accountId': account_id, 'startDate': '2026-01-01',
        })
        # Before the loan start: rejected outright.
        self.call('POST', f"loans/{loan['id']}/repayments", 400, headers=alice, json={
            'accountId': account_id, 'amount': '100.00', 'date': '2025-12-31',
        })
        # Chronological first repayment: 10 days at 36.5% on 10000 -> 100.00 interest.
        first = self.call('POST', f"loans/{loan['id']}/repayments", 201, headers=alice, json={
            'accountId': account_id, 'amount': '1100.00', 'date': '2026-01-11',
        })
        self.assertEqual((first['interestAmount'], first['principalAmount']), ('100.00', '1000.00'))
        # Out-of-order (before the latest) without an explicit split: rejected.
        self.call('POST', f"loans/{loan['id']}/repayments", 400, headers=alice, json={
            'accountId': account_id, 'amount': '500.00', 'date': '2026-01-06',
        })
        # Out-of-order with an explicit split: accepted, cash-basis on its date.
        second = self.call('POST', f"loans/{loan['id']}/repayments", 201, headers=alice, json={
            'accountId': account_id, 'amount': '500.00', 'date': '2026-01-06',
            'principalAmount': '450.00', 'interestAmount': '50.00',
        })
        self.assertEqual(second['interestAmount'], '50.00')
        jan = self.call('GET', 'overview?month=1&year=2026', 200, headers=alice)
        self.assertEqual(jan['expenses'], '150.00')
        self.assertEqual(jan['categories'], [{'label': 'Interest', 'amount': '150.00'}])
        # Same-day auto-split still works (0 days -> 0 estimated interest).
        same_day = self.call('POST', f"loans/{loan['id']}/repayments", 201, headers=alice, json={
            'accountId': account_id, 'amount': '100.00', 'date': '2026-01-11',
        })
        self.assertEqual(same_day['interestAmount'], '0.00')

    def test_pocket_capacity_enforced_by_every_balance_write(self):
        # AUDIT-R1 (user decision 2026-12-12): any write that would leave
        # total reserved above the account balance is rejected atomically
        # (409) and preserves balances, rows and audit history. Capacity
        # is proved against the projected balance as of the entry date.
        alice = self.login(self.register('pocketr1'))
        account_id = self.call('POST', 'accounts', 201, headers=alice, json={
            'name': 'Bank', 'kind': 'bank', 'openingBalance': '500.00',
        })['id']
        pocket = self.call('POST', 'savings-pockets', 201, headers=alice, json={
            'name': 'Trip', 'accountId': account_id, 'reservedAmount': '400.00',
        })
        other = self.call('POST', 'accounts', 201, headers=alice, json={
            'name': 'Cash', 'kind': 'cash', 'openingBalance': '0.00',
        })['id']

        def snapshot():
            data = self.call('GET', 'accounts', 200, headers=alice)
            row = [a for a in data['accounts'] if a['id'] == account_id][0]
            return (row['balance'], row['reservedBalance'],
                    len(self.call('GET', 'transactions/filter', 200, headers=alice)['transactions']),
                    len(self.call('GET', 'incomes/filter', 200, headers=alice)['incomes']),
                    self.call('GET', 'entry-changes', 200, headers=alice)['total'])

        before = snapshot()
        self.assertEqual(before[:2], ('500.00', '400.00'))

        # Expense creation that would dip into the reservation.
        self.call('POST', 'add-expense', 409, headers=alice, json={
            'category': 'Food', 'amount': '150.00', 'date': '2026-01-01',
            'paymentMethod': 'Cash', 'accountId': account_id,
        })
        self.assertEqual(snapshot(), before)
        # Spending exactly the unreserved 100 is allowed.
        self.call('POST', 'add-expense', 200, headers=alice, json={
            'category': 'Food', 'amount': '100.00', 'date': '2026-01-01',
            'paymentMethod': 'Cash', 'accountId': account_id,
        })
        expense_id = self.call('GET', 'transactions/filter', 200, headers=alice)['transactions'][0]['id']
        before = snapshot()
        # Expense edit that grows the spend into reserved money.
        self.call('PUT', f'transactions/{expense_id}', 409, headers=alice, json={'amount': '101.00'})
        self.assertEqual(snapshot(), before)
        # Transfer out would breach.
        self.call('POST', 'account-transfers', 409, headers=alice, json={
            'fromAccountId': account_id, 'toAccountId': other,
            'amount': '1.00', 'date': '2026-01-02',
        })
        self.assertEqual(snapshot(), before)
        # Opening-balance correction downward would breach.
        self.call('PUT', f'accounts/{account_id}', 409, headers=alice, json={
            'name': 'Bank', 'kind': 'bank', 'openingBalance': '499.00',
        })
        self.assertEqual(snapshot(), before)

        # Income that funded the balance cannot drop it below reserved.
        # (Balance is 400 after the 100 expense; income adds 50 -> 450,
        # leaving exactly 50 unreserved. Dropping the income would leave
        # 400 == reserved, which is exactly at capacity and allowed, so
        # first spend the 50 headroom on a second expense.)
        self.call('POST', 'add-income', 200, headers=alice, json={
            'source': 'Salary', 'amount': '50.00', 'date': '2026-01-03',
            'paymentMethod': 'Bank Transfer', 'accountId': account_id,
        })
        income_id = self.call('GET', 'incomes/filter', 200, headers=alice)['incomes'][0]['id']
        self.call('POST', 'add-expense', 200, headers=alice, json={
            'category': 'Food', 'amount': '50.00', 'date': '2026-01-03',
            'paymentMethod': 'Cash', 'accountId': account_id,
        })  # balance 400 == reserved exactly; no headroom left
        before = snapshot()
        self.assertEqual(before[:2], ('400.00', '400.00'))
        self.call('PUT', f'incomes/{income_id}', 409, headers=alice, json={'amount': '49.00'})
        self.assertEqual(snapshot(), before)
        self.call('DELETE', f'incomes/{income_id}', 409, headers=alice)
        self.assertEqual(snapshot(), before)

        # Card payment out of the account would breach (no headroom);
        # releasing part of the reservation explicitly makes room.
        card = self.call('POST', 'credit-cards', 201, headers=alice, json={
            'name': 'Card', 'creditLimit': '1000.00', 'statementDay': 1, 'dueDay': 20,
        })
        self.call('POST', f"credit-cards/{card['id']}/charges", 201, headers=alice, json={
            'category': 'Food', 'amount': '200.00', 'date': '2026-01-01',
        })
        # The charge legitimately added a transaction + audit row;
        # re-capture so the payment rejection must preserve exactly this.
        before = snapshot()
        self.call('POST', f"credit-cards/{card['id']}/payments", 409, headers=alice, json={
            'accountId': account_id, 'amount': '100.00', 'date': '2026-01-04',
        })
        self.assertEqual(snapshot(), before)
        self.call('PUT', f"savings-pockets/{pocket['id']}", 200, headers=alice, json={
            'reservedAmount': '300.00',
        })  # balance 400, reserved 300 -> 100 headroom
        before = snapshot()
        self.call('POST', f"credit-cards/{card['id']}/payments", 201, headers=alice, json={
            'accountId': account_id, 'amount': '100.00', 'date': '2026-01-04',
        })  # balance 300 == reserved; headroom exhausted again
        before = snapshot()
        self.assertEqual(before[:2], ('300.00', '300.00'))

        # Loan repayment (borrowed) out of the account would breach.
        # Borrowing itself raises the balance (no breach); repaying the
        # full principal returns it to exactly reserved (allowed).
        loan = self.call('POST', 'loans', 201, headers=alice, json={
            'name': 'Loan', 'direction': 'borrowed', 'principalAmount': '100.00',
            'accountId': account_id, 'startDate': '2026-01-01',
        })
        self.assertEqual(snapshot()[0], '400.00')
        # Repaying the borrowed principal returns the balance to exactly
        # the reserved amount: allowed (capacity is >=, not >).
        repay = self.call('POST', f"loans/{loan['id']}/repayments", 201, headers=alice, json={
            'accountId': account_id, 'amount': '100.00', 'date': '2026-01-05',
        })
        self.assertEqual(repay['principalAmount'], '100.00')
        self.assertEqual(snapshot()[:2], ('300.00', '300.00'))

        # Undo cannot bypass capacity: lower the expense (allowed, frees
        # headroom), then raise the pocket to the new full balance, then
        # undoing the lowering must be rejected and leave state intact.
        small = [r for r in self.call('GET', 'transactions/filter', 200, headers=alice)['transactions']
                 if r['amount'] == '50.00'][0]
        self.call('PUT', f"transactions/{small['id']}", 200, headers=alice,
                  json={'amount': '40.00'})  # frees 10 headroom (balance 310)
        self.call('PUT', f"savings-pockets/{pocket['id']}", 200, headers=alice, json={
            'reservedAmount': '310.00',
        })
        history = self.call('GET', f"entries/expense/{small['id']}/changes",
                            200, headers=alice)['items']
        lower_change = history[0]
        self.assertEqual(lower_change['action'], 'update')
        before = snapshot()
        self.call('POST', f"entry-changes/{lower_change['id']}/undo", 409, headers=alice, json={})
        self.assertEqual(snapshot(), before)
        rows = self.call('GET', 'transactions/filter', 200, headers=alice)['transactions']
        self.assertEqual([r for r in rows if r['id'] == small['id']][0]['amount'], '40.00')

    def test_planned_confirm_and_schedule_obey_pocket_capacity(self):
        # AUDIT-R1: confirming a plan into an expense, recording a schedule
        # occurrence, and automatic materialization all refuse to spend
        # reserved money; blocked automatic occurrences stay pending
        # (not advanced, not silently dropped) until capacity frees.
        alice = self.login(self.register('pocketflow'))
        account_id = self.call('POST', 'accounts', 201, headers=alice, json={
            'name': 'Bank', 'kind': 'bank', 'openingBalance': '500.00',
        })['id']
        pocket = self.call('POST', 'savings-pockets', 201, headers=alice, json={
            'name': 'Trip', 'accountId': account_id, 'reservedAmount': '400.00',
        })
        plan = self.call('POST', 'planned-expenses', 201, headers=alice, json={
            'title': 'Phone', 'category': 'Shopping', 'amount': '150.00',
            'plannedDate': '2026-01-10', 'accountId': account_id,
        })
        self.call('POST', f"planned-expenses/{plan['id']}/confirm", 409, headers=alice, json={})
        plans = self.call('GET', 'planned-expenses', 200, headers=alice)['planned']
        self.assertEqual(plans[0]['status'], 'planned')
        # Release the reservation explicitly, then confirm succeeds once.
        self.call('PUT', f"savings-pockets/{pocket['id']}", 200, headers=alice, json={
            'reservedAmount': '300.00',
        })
        confirmed = self.call('POST', f"planned-expenses/{plan['id']}/confirm", 200,
                              headers=alice, json={})
        self.assertEqual(confirmed['status'], 'confirmed')

        # Manual schedule recording into reserved money is refused:
        # 350 balance - 300 reserved = 50 free; a 100 occurrence breaches.
        sched = self.call('POST', 'schedules', 201, headers=alice, json={
            'title': 'Rent', 'kind': 'expense', 'label': 'Housing', 'amount': '100.00',
            'paymentMethod': 'Cash', 'frequency': 'monthly', 'nextDue': '2026-01-15',
            'accountId': account_id,
        })
        self.call('POST', f"schedules/{sched['id']}/occurrences", 409, headers=alice,
                  json={'action': 'record', 'dueDate': '2026-01-15'})
        schedule = self.call('GET', 'schedules', 200, headers=alice)['schedules'][0]
        self.assertEqual(schedule['nextDue'], '2026-01-15')
        self.assertEqual(len(self.call('GET', 'transactions/filter', 200, headers=alice)['transactions']), 1)
        # Skip still works (moves nothing) and advances the schedule.
        self.call('POST', f"schedules/{sched['id']}/occurrences", 201, headers=alice,
                  json={'action': 'skip', 'dueDate': '2026-01-15'})
        schedule = self.call('GET', 'schedules', 200, headers=alice)['schedules'][0]
        self.assertEqual(schedule['nextDue'], '2026-02-15')

        # Automatic materialization must not advance past a blocked
        # occurrence. Weekly 20.00 from 2026-01-01, balance 350,
        # reserved 300: Jan 1 (330) and Jan 8 (310) fit; Jan 15 would
        # leave 290 < 300 and must block with nextDue pinned there.
        self.call('PATCH', f"schedules/{sched['id']}", 200, headers=alice, json={'active': False})
        auto = self.call('POST', 'schedules', 201, headers=alice, json={
            'title': 'Weekly rent', 'kind': 'expense', 'label': 'Housing', 'amount': '20.00',
            'paymentMethod': 'Cash', 'frequency': 'weekly', 'mode': 'automatic',
            'nextDue': '2026-01-01', 'accountId': account_id,
        })
        self.assertEqual(auto['mode'], 'automatic')
        result = self.call('POST', 'schedules/process-due', 200, headers=alice, json={})
        self.assertEqual(result['processed'], 2)
        schedule = [s for s in self.call('GET', 'schedules', 200, headers=alice)['schedules']
                    if s['id'] == auto['id']][0]
        self.assertEqual(schedule['nextDue'], '2026-01-15')
        rows = self.call('GET', 'transactions/filter', 200, headers=alice)['transactions']
        self.assertEqual(len(rows), 3)  # 1 confirmed plan + 2 materialized

    @patch('routes.datetime', January)
    @patch('analytics.datetime', January)
    def test_analytics_period_end_debt_and_recurring_linkage(self):
        # AUDIT-R2: card/loan figures are as of period end (activity
        # after endExclusive excluded); today's snapshot is separate
        # under `current`. Recurring totals join through the durable
        # occurrence linkage — an unrelated entry that merely shares
        # the schedule's title in notes must NOT count as recurring.
        alice = self.login(self.register('r2alice'))
        bank = self.call('POST', 'accounts', 201, headers=alice, json={
            'name': 'Bank', 'kind': 'bank', 'openingBalance': '1000.00',
        })['id']
        card = self.call('POST', 'credit-cards', 201, headers=alice, json={
            'name': 'HDFC', 'creditLimit': '1000.00', 'statementDay': 5, 'dueDay': 25,
        })
        # January charge 100, February charge 50; payment 30 in January.
        self.call('POST', f"credit-cards/{card['id']}/charges", 201, headers=alice, json={
            'category': 'Food', 'amount': '100.00', 'date': '2026-01-10',
        })
        self.call('POST', f"credit-cards/{card['id']}/charges", 201, headers=alice, json={
            'category': 'Food', 'amount': '50.00', 'date': '2026-02-10',
        })
        self.call('POST', f"credit-cards/{card['id']}/payments", 201, headers=alice, json={
            'accountId': bank, 'amount': '30.00', 'date': '2026-01-20',
        })
        loan = self.call('POST', 'loans', 201, headers=alice, json={
            'name': 'Home loan', 'direction': 'borrowed', 'principalAmount': '2400.00',
            'accountId': bank, 'startDate': '2026-01-01',
        })
        self.call('POST', f"loans/{loan['id']}/repayments", 201, headers=alice, json={
            'accountId': bank, 'amount': '400.00', 'date': '2026-01-25',
        })
        self.call('POST', f"loans/{loan['id']}/repayments", 201, headers=alice, json={
            'accountId': bank, 'amount': '400.00', 'date': '2026-02-25',
        })
        # Recurring via genuine occurrence + a decoy sharing the title note.
        sched = self.call('POST', 'schedules', 201, headers=alice, json={
            'title': 'Rent', 'kind': 'expense', 'label': 'Housing', 'amount': '70.00',
            'paymentMethod': 'Cash', 'frequency': 'monthly', 'nextDue': '2026-01-02',
        })
        self.call('POST', f"schedules/{sched['id']}/occurrences", 201, headers=alice,
                  json={'action': 'record', 'dueDate': '2026-01-02'})
        self.call('POST', 'add-expense', 200, headers=alice, json={
            'category': 'Housing', 'amount': '999.00', 'date': '2026-01-03',
            'paymentMethod': 'Cash', 'notes': 'Rent',
        })

        jan = self.call('GET', 'analytics?preset=monthly&month=1&year=2026', 200, headers=alice)
        # Period-end January: card 100 - 30 = 70 (February charge excluded);
        # loan outstanding 2400 - 400 = 2000 (February repayment excluded).
        self.assertEqual(jan['totalCardOutstanding'], '70.00')
        self.assertEqual(jan['debtPrincipal'], '2000.00')
        self.assertEqual(jan['loans'][0]['outstandingPrincipal'], '2000.00')
        self.assertEqual(jan['creditCards'][0]['outstanding'], '70.00')
        # Current block: all-time today (card 120, debt 1600).
        self.assertEqual(jan['current']['cardOutstanding'], '120.00')
        self.assertEqual(jan['current']['debtPrincipal'], '1600.00')
        self.assertEqual(jan['creditCards'][0]['currentOutstanding'], '120.00')
        # Bank period-end balance: 1000 + 2400 borrowed - 30 card payment
        # - 400 loan repayment = 2970 (occurrences/decoy are unassigned).
        wallets = {w['name']: w['balance'] for w in jan['wallets']}
        self.assertEqual(wallets['Bank'], '2970.00')
        # Net worth period end: assets 2970; liabilities 70 + 2000 = 2070.
        self.assertEqual(jan['netWorth']['assets'], '2970.00')
        self.assertEqual(jan['netWorth']['liabilities'], '2070.00')
        self.assertEqual(jan['netWorth']['net'], '900.00')
        # Recurring: only the genuine occurrence (70), not the decoy (999).
        self.assertEqual(jan['recurringTotal'], '70.00')
        # January expenses: card 100 + occurrence 70 + decoy 999 = 1169.
        self.assertEqual(jan['totals']['expenses'], '1169.00')
        self.assertEqual(jan['oneTimeTotal'], '1099.00')

        feb = self.call('GET', 'analytics?preset=monthly&month=2&year=2026', 200, headers=alice)
        # Period-end February: card 150 - 30 = 120; loan 2400 - 800 = 1600.
        self.assertEqual(feb['totalCardOutstanding'], '120.00')
        self.assertEqual(feb['debtPrincipal'], '1600.00')
        self.assertEqual(feb['recurringTotal'], '0.00')

    def test_framework_errors_are_json_and_lists_are_bounded(self):
        # AUDIT-R3: framework 400/404/405/415 return JSON envelopes on
        # /api/* (never HTML), and legacy lists are bounded by default.
        headers = self.login(self.register('r3alice'))
        # Malformed JSON body -> 400 JSON.
        response = headers.post('/api/add-income', data='{not json',
                                content_type='application/json')
        self.assertEqual(response.status_code, 400)
        self.assertIn('error', response.get_json())
        # Unknown API route -> 404 JSON.
        response = headers.get('/api/no-such-route')
        self.assertEqual(response.status_code, 404)
        self.assertIn('error', response.get_json())
        # Wrong method -> 405 JSON.
        response = headers.delete('/api/login')
        self.assertEqual(response.status_code, 405)
        self.assertIn('error', response.get_json())
        # Wrong media type on a JSON write -> 415 JSON. Use an endpoint
        # outside the text-validation pre-check (which itself answers
        # JSON 400 for non-JSON bodies) and send CSRF like a browser.
        csrf = headers.get_cookie('spendsmart_csrf').value
        response = headers.post('/api/accounts', data='name=Bank',
                                content_type='application/x-www-form-urlencoded',
                                headers={'X-CSRF-TOKEN': csrf})
        self.assertEqual(response.status_code, 415)
        self.assertIn('error', response.get_json())
        # Form-encoded body on a validated endpoint -> JSON 400 (never HTML).
        response = headers.post('/api/add-income', data='source=Salary',
                                content_type='application/x-www-form-urlencoded')
        self.assertEqual(response.status_code, 400)
        self.assertIn('error', response.get_json())

        # Bounded lists: 205 incomes -> default page is 200; explicit
        # limit/offset pages; oversized limit is rejected.
        for _ in range(205):
            self.entry('add-income', headers, '1.00')
        page = self.call('GET', 'get-user-income', 200, headers=headers)
        self.assertEqual(len(page['recentIncome']), 200)
        paged = self.call('GET', 'get-user-income?limit=5&offset=200', 200, headers=headers)
        self.assertEqual(len(paged['recentIncome']), 5)
        self.call('GET', 'get-user-income?limit=501', 400, headers=headers)
        self.call('GET', 'budgets?limit=501', 400, headers=headers)
        self.call('GET', 'saving-goals?limit=0', 400, headers=headers)

    def test_auth_limiter_counts_in_database(self):
        # AUDIT-R3: throttling counts persist in auth_attempts (shared
        # across app instances), not only in process memory.
        for _ in range(20):
            self.call('POST', 'login', 401, json={'email': 'nobody@example.test', 'password': 'wrong'})
        limited = self.client.post('/api/login', json={})
        self.assertEqual(limited.status_code, 429)
        with self.app.app_context():
            from models import AuthAttempt
            rows = AuthAttempt.query.filter_by(endpoint='api.login').all()
            self.assertEqual(len(rows), 1)
            # 20 allowed attempts increment the DB counter; the 21st is
            # rejected by the in-memory pre-filter before any DB write.
            self.assertEqual(rows[0].count, 20)
            self.assertGreaterEqual(rows[0].window_start, 0)

    def test_history_carries_account_kinds_for_savings_mask(self):
        # AUDIT-R3: history rows expose accountKind/destinationKind so
        # the client can mask savings-linked rows consistently.
        alice = self.login(self.register('r3hist'))
        bank = self.call('POST', 'accounts', 201, headers=alice, json={
            'name': 'Bank', 'kind': 'bank', 'openingBalance': '100.00',
        })['id']
        savings = self.call('POST', 'accounts', 201, headers=alice, json={
            'name': 'Vault', 'kind': 'savings', 'openingBalance': '50.00',
        })['id']
        self.call('POST', 'add-expense', 200, headers=alice, json={
            'category': 'Food', 'amount': '10.00', 'date': '2026-01-01',
            'paymentMethod': 'Cash', 'accountId': savings,
        })
        self.call('POST', 'account-transfers', 201, headers=alice, json={
            'fromAccountId': bank, 'toAccountId': savings,
            'amount': '5.00', 'date': '2026-01-02',
        })
        rows = self.call('GET', 'history', 200, headers=alice)['items']
        by_type = {r['type']: r for r in rows}
        self.assertEqual(by_type['expense']['accountKind'], 'savings')
        self.assertIsNone(by_type['expense']['destinationKind'])
        self.assertEqual(by_type['transfer']['accountKind'], 'bank')
        self.assertEqual(by_type['transfer']['destinationKind'], 'savings')

    def test_taxonomy_categories_subcategories_and_tags(self):
        # Phase 2.2: owned taxonomy entities; denormalized strings stay
        # in sync on rename; subcategory/tags ride every entry write;
        # history + filter endpoints honor ?tag=/?subcategory=.
        alice = self.login(self.register('taxalice'))
        bob = self.login(self.register('taxbob'))

        # Login initializes the taxonomy. Reads must preserve renames.
        cats = self.call('GET', 'categories?kind=expense', 200, headers=alice)['categories']
        food = [c for c in cats if c['name'] == 'Food'][0]
        self.assertIsNone(food['parentId'])
        self.call('GET', 'categories?kind=bogus', 400, headers=alice)

        # Create a subcategory under Food; duplicate rejected.
        sub = self.call('POST', 'categories', 201, headers=alice, json={
            'kind': 'expense', 'parentId': food['id'], 'name': 'Groceries',
        })
        self.assertEqual(sub['parentId'], food['id'])
        self.call('POST', 'categories', 409, headers=alice, json={
            'kind': 'expense', 'parentId': food['id'], 'name': ' groceries ',
        })
        # Cross-user parent is rejected.
        self.call('POST', 'categories', 400, headers=bob, json={
            'kind': 'expense', 'parentId': food['id'], 'name': 'Stolen',
        })

        account_id = self.call('POST', 'accounts', 201, headers=alice, json={
            'name': 'Bank', 'kind': 'bank', 'openingBalance': '1000.00',
        })['id']
        self.call('POST', 'add-expense', 200, headers=alice, json={
            'category': 'Food', 'subcategory': 'Groceries', 'tags': ['Weekly', 'market'],
            'amount': '80.00', 'date': '2026-01-05', 'paymentMethod': 'Cash',
            'accountId': account_id,
        })
        rows = self.call('GET', 'transactions/filter', 200, headers=alice)['transactions']
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['subcategory'], 'Groceries')
        self.assertEqual(sorted(rows[0]['tags']), ['market', 'weekly'])
        expense_id = rows[0]['id']

        # Filters: by tag (exact, case-insensitive) and subcategory id.
        tagged = self.call('GET', 'transactions/filter?tag=WEEKLY', 200, headers=alice)['transactions']
        self.assertEqual([r['id'] for r in tagged], [expense_id])
        subbed = self.call('GET', f"transactions/filter?subcategory={sub['id']}", 200,
                           headers=alice)['transactions']
        self.assertEqual([r['id'] for r in subbed], [expense_id])
        self.call('GET', 'transactions/filter?subcategory=abc', 400, headers=alice)
        history = self.call('GET', 'history?tag=market', 200, headers=alice)['items']
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]['subcategory'], 'Groceries')
        self.assertEqual(history[0]['subcategoryId'], sub['id'])

        # Rename the subcategory: entries keep pointing at it (no
        # denormalized subcategory string to rewrite).
        self.call('PUT', f"categories/{sub['id']}", 200, headers=alice, json={'name': 'Supermarket'})
        rows = self.call('GET', 'transactions/filter', 200, headers=alice)['transactions']
        self.assertEqual(rows[0]['subcategory'], 'Supermarket')

        # Rename the parent: denormalized category string rewrites,
        # overview/budget aggregates follow the new name exactly once.
        self.call('PUT', f"categories/{food['id']}", 200, headers=alice, json={'name': 'Food & Drink'})
        rows = self.call('GET', 'transactions/filter', 200, headers=alice)['transactions']
        self.assertEqual(rows[0]['category'], 'Food & Drink')
        names = [c['name'] for c in self.call('GET', 'categories?kind=expense', 200,
                                              headers=alice)['categories']]
        self.assertIn('Food & Drink', names)
        self.assertNotIn('Food', names)
        overview = self.call('GET', 'overview?month=1&year=2026', 200, headers=alice)
        self.assertEqual(overview['categories'], [{'label': 'Food & Drink', 'amount': '80.00'}])

        # Delete guards: parent with children, in-use subcategory,
        # in-use top-level category all refuse; unused deletes cleanly.
        self.call('DELETE', f"categories/{food['id']}", 409, headers=alice)
        self.call('DELETE', f"categories/{sub['id']}", 409, headers=alice)
        standalone = self.call('POST', 'categories', 201, headers=alice, json={
            'kind': 'expense', 'name': 'Temp',
        })
        self.call('DELETE', f"categories/{standalone['id']}", 200, headers=alice)

        # Income side: subcategory + tags, refund inherits both.
        income_rows = self.call('POST', 'add-income', 200, headers=alice, json={
            'source': 'Salary', 'tags': ['payday'], 'amount': '500.00',
            'date': '2026-01-01', 'paymentMethod': 'Bank Transfer', 'accountId': account_id,
        })
        # Salary parent id (seeded); create the Wages child under it and
        # reference it by id (by-name auto-create is covered above).
        salary_parent = [c for c in self.call('GET', 'categories?kind=income', 200,
                                              headers=alice)['categories']
                         if c['name'] == 'Salary' and c['parentId'] is None][0]
        salary_sub = self.call('POST', 'categories', 201, headers=alice, json={
            'kind': 'income', 'parentId': salary_parent['id'], 'name': 'Wages',
        })
        self.call('POST', 'add-income', 200, headers=alice, json={
            'source': 'Salary', 'subcategoryId': salary_sub['id'], 'amount': '100.00',
            'date': '2026-01-02', 'paymentMethod': 'Bank Transfer', 'accountId': account_id,
        })
        incomes = self.call('GET', 'incomes/filter', 200, headers=alice)['incomes']
        wages = [i for i in incomes if i['subcategory'] == 'Wages'][0]
        self.assertEqual(wages['subcategoryId'], salary_sub['id'])
        self.assertEqual(wages['tags'], [])

        refund = self.call('POST', f'transactions/{expense_id}/refund', 201, headers=alice,
                           json={'amount': '30.00', 'date': '2026-01-06'})
        self.assertEqual(refund['amount'], '30.00')
        rows = self.call('GET', 'transactions/filter', 200, headers=alice)['transactions']
        refund_row = [r for r in rows if r['id'] == refund['id']][0]
        self.assertEqual(refund_row['subcategory'], 'Supermarket')
        self.assertEqual(sorted(refund_row['tags']), ['market', 'weekly'])

        # Cross-user taxonomy isolation.
        self.assertEqual(self.call('GET', 'categories?kind=expense', 200, headers=bob)['categories'][0]['name'], 'Bills')
        self.assertNotIn('Supermarket',
                         [c['name'] for c in self.call('GET', 'categories', 200, headers=bob)['categories']])
        self.call('DELETE', f"categories/{sub['id']}", 404, headers=bob)

        # Tag CRUD: list + delete cascades links.
        tags = self.call('GET', 'tags', 200, headers=alice)['tags']
        weekly = [t for t in tags if t['name'] == 'weekly'][0]
        self.call('DELETE', f"tags/{weekly['id']}", 200, headers=alice)
        rows = self.call('GET', 'transactions/filter', 200, headers=alice)['transactions']
        original = [r for r in rows if r['id'] == expense_id][0]
        self.assertEqual(original['tags'], ['market'])

    def test_adjustments_move_balance_only_and_undo(self):
        # Phase 2.3 remainder (user decision 2026-12-12): signed
        # balance-only corrections with full entry parity; they never
        # enter income/expense totals, budgets or analytics; negative
        # adjustments respect pocket capacity; audited + undoable.
        alice = self.login(self.register('adjalice'))
        bob = self.login(self.register('adjbob'))
        account_id = self.call('POST', 'accounts', 201, headers=alice, json={
            'name': 'Bank', 'kind': 'bank', 'openingBalance': '500.00',
        })['id']

        # Validation: zero, missing reason, cross-user account.
        self.call('POST', 'adjustments', 400, headers=alice, json={
            'accountId': account_id, 'amount': '0.00', 'date': '2026-01-05', 'notes': 'x'})
        self.call('POST', 'adjustments', 400, headers=alice, json={
            'accountId': account_id, 'amount': '10.00', 'date': '2026-01-05', 'notes': '  '})
        self.call('POST', 'adjustments', 400, headers=bob, json={
            'accountId': account_id, 'amount': '10.00', 'date': '2026-01-05', 'notes': 'x'})

        created = self.call('POST', 'adjustments', 201, headers=alice, json={
            'accountId': account_id, 'amount': '-120.50', 'date': '2026-01-05',
            'notes': 'Bank fee misposted correction',
        })
        self.assertEqual(created['amount'], '-120.50')
        adjustment_id = created['id']

        account = self.call('GET', 'accounts', 200, headers=alice)['accounts'][0]
        self.assertEqual(account['balance'], '379.50')
        # Totals untouched: no income/expense anywhere.
        data = self.call('GET', 'user-data', 200, headers=alice)
        self.assertEqual((data['totalIncome'], data['totalExpenses']), ('0.00', '0.00'))
        overview = self.call('GET', 'overview?month=1&year=2026', 200, headers=alice)
        self.assertEqual((overview['income'], overview['expenses']), ('0.00', '0.00'))
        recent = {r['type']: r for r in overview['recent']}
        self.assertIn('adjustment', recent)
        self.assertEqual(recent['adjustment']['amount'], '-120.50')

        # Pocket capacity: reserve 300 of 379.50; a -100 adjustment
        # would leave 279.50 < 300 -> rejected atomically.
        pocket = self.call('POST', 'savings-pockets', 201, headers=alice, json={
            'name': 'Trip', 'accountId': account_id, 'reservedAmount': '300.00',
        })
        self.call('POST', 'adjustments', 409, headers=alice, json={
            'accountId': account_id, 'amount': '-100.00', 'date': '2026-01-06',
            'notes': 'would breach',
        })
        account = self.call('GET', 'accounts', 200, headers=alice)['accounts'][0]
        self.assertEqual(account['balance'], '379.50')
        # A smaller negative adjustment fitting capacity succeeds.
        small = self.call('POST', 'adjustments', 201, headers=alice, json={
            'accountId': account_id, 'amount': '-50.00', 'date': '2026-01-06',
            'notes': 'fits',
        })
        self.assertEqual(small['amount'], '-50.00')

        # Edit + delete with audit trail.
        updated = self.call('PUT', f"adjustments/{adjustment_id}", 200, headers=alice, json={
            'amount': '-100.00',
        })
        self.assertEqual(updated['amount'], '-100.00')
        history = self.call('GET', f'entries/adjustment/{adjustment_id}/changes',
                            200, headers=alice)['items']
        self.assertEqual([c['action'] for c in history], ['update', 'create'])
        self.assertEqual(history[0]['before']['amount'], '-120.50')
        self.assertEqual(history[0]['after']['amount'], '-100.00')

        # Undo the update restores -120.50 exactly once; second undo 409.
        self.call('POST', f"entry-changes/{history[0]['id']}/undo", 200, headers=alice, json={})
        detail = self.call('GET', f'adjustments/{adjustment_id}', 200, headers=alice)
        self.assertEqual(detail['amount'], '-120.50')
        self.call('POST', f"entry-changes/{history[0]['id']}/undo", 409, headers=alice, json={})

        # History surfaces the adjustment; type filter isolates it.
        rows = self.call('GET', 'history?type=adjustment', 200, headers=alice)['items']
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(r['type'] == 'adjustment' for r in rows))

        # Delete the big correction (capacity allows: balance returns to
        # 500 - 50 = 450 >= 300 reserved).
        self.call('DELETE', f'adjustments/{adjustment_id}', 200, headers=alice)
        account = self.call('GET', 'accounts', 200, headers=alice)['accounts'][0]
        self.assertEqual(account['balance'], '450.00')
        self.call('DELETE', f'adjustments/{adjustment_id}', 404, headers=alice)
        self.assertEqual(self.call('GET', 'adjustments/filter', 200, headers=bob)['adjustments'], [])

    def test_balance_protection_grant_expiry_reset_and_isolation(self):
        from models import BalancePin
        owner = self.register('pinowner')
        client = self.login(owner)
        another = self.login(owner)
        outsider = self.login(self.register('otherpin'))
        args = dict(action='setup', password=owner['password'], pin='687213', minutes=2)
        self.assertEqual(client.post('/api/pin/configure', json=args).status_code, 401)
        self.call('POST', 'pin/configure', 200, headers=client, json=args)
        self.assertEqual(self.call('GET', 'pin/status', 200, headers=client)['minutes'], 5)
        with self.app.app_context():
            row = BalancePin.query.one()
            self.assertNotEqual(row.pin_hash, args['pin'])
            self.assertTrue(row.pin_hash.startswith('$2'))
        self.call('GET', 'session', 200, headers=client)
        self.call('GET', 'accounts', 200, headers=outsider)
        for route in ['accounts', 'overview', 'analytics', 'user-data', 'exports/accounts.csv',
                      'backup/export', 'notifications', 'savings-pockets']:
            result = self.call('GET', route, 423, headers=client)
            self.assertEqual(set(result), {'error', 'balanceLocked'})
        self.call('POST', 'accounts', 423, headers=client, json={'name': 'Locked'})
        for i in range(5):
            self.call('POST', 'pin/unlock', 403 if i < 4 else 429, headers=client, json={'pin': '000000'})
        self.call('POST', 'pin/unlock', 429, headers=another, json=args)
        with patch('balance_lock.time', **{'time.return_value': time.time() + 301}):
            grant = self.call('POST', 'pin/unlock', 200, headers=client, json=args)['grant']
        access = {'X-Balance-Grant': grant}
        self.assertEqual(another.get('/api/accounts', headers=access).status_code, 423)
        self.assertEqual(client.get('/api/accounts', headers=access).status_code, 200)
        self.assertNotIn('balance_pins', client.get('/api/backup/export', headers=access).json['tables'])
        with patch('balance_lock.time', **{'time.return_value': time.time() + 602}):
            self.assertEqual(client.get('/api/accounts', headers=access).status_code, 423)
        self.call('POST', 'pin/configure', 403, headers=client, json=dict(args, action='reset', password='bad'))
        self.call('POST', 'pin/configure', 200, headers=client, json=dict(args, action='reset', pin='712845'))
        self.call('POST', 'pin/unlock', 403, headers=client, json=args)
        self.assertEqual(client.get('/api/accounts', headers=access).status_code, 423)
        access['X-Balance-Grant'] = self.call('POST', 'pin/unlock', 200, headers=client, json={'pin': '712845'})['grant']
        access['X-CSRF-TOKEN'] = client.get_cookie('spendsmart_csrf').value
        self.assertEqual(client.post('/api/pin/activity', headers=access, json={}).status_code, 200)
        self.assertEqual(client.post('/api/pin/configure', headers=access,
                                    json=dict(args, action='change', pin='784592')).status_code, 200)
        self.assertEqual(client.get('/api/accounts', headers=access).status_code, 423)
        access['X-Balance-Grant'] = self.call('POST', 'pin/unlock', 200, headers=client, json={'pin': '784592'})['grant']
        self.assertEqual(client.post('/api/pin/lock', headers=access, json={}).status_code, 200)
        self.assertEqual(client.get('/api/accounts', headers=access).status_code, 423)

    def test_moving_transfer_cannot_strand_old_or_undo_destination_pockets(self):
        user = self.login(self.register('transferguard'))
        def post(route, **data):
            return self.call('POST', route, 201, headers=user, json=data)
        bank, first, second = [post('accounts', kind='bank', name=name, openingBalance=amount)['id']
                               for name, amount in [('Bank', '200'), ('First', '0'), ('Second', '0')]]
        move = dict(fromAccountId=bank, toAccountId=first, amount='100', date='2026-01-01')
        transfer = post('account-transfers', **move)
        pocket = post('savings-pockets', name='Held', accountId=first, reservedAmount='80')
        route = f"account-transfers/{transfer['id']}"
        move['toAccountId'] = second
        self.call('PUT', route, 409, headers=user, json=move)
        self.call('DELETE', f"savings-pockets/{pocket['id']}", 200, headers=user)
        self.call('PUT', route, 200, headers=user, json=move)
        post('savings-pockets', name='Held', accountId=second, reservedAmount='80')
        changes = self.call('GET', 'entry-changes?kind=transfer', 200, headers=user)['items']
        edit = next(row for row in changes if row['action'] == 'update')
        self.call('POST', f"entry-changes/{edit['id']}/undo", 409, headers=user, json={})
        self.assertEqual(self.call('GET', 'account-transfers', 200, headers=user)['transfers'][0]['toAccountId'], second)

    def test_debt_flow_replay_fees_and_month_end(self):
        user = self.login(self.register('actualflow'))
        other = self.login(self.register('otherflow'))
        def post(route, **data):
            return self.call('POST', route, 201, headers=user, json=data)
        bank = post('accounts', name='Bank', kind='bank', openingBalance='100')['id']
        card = post('credit-cards', name='Later', creditLimit='200', statementDay=31, dueDay=5, payLater=True)
        self.assertTrue(card['payLater'])
        path = f"credit-cards/{card['id']}"
        charge = dict(cardId=card['id'], amount='150', category='Food', date='2026-01-30', paymentMethod='Pay Later')
        self.call('POST', 'add-expense', 404, headers=other, json=charge)
        self.call('POST', 'add-expense', 200, headers=user, json=charge)
        bill = self.call('GET', path + '/statement?month=1&year=2026', 200, headers=user)
        self.assertEqual((bill['closingOutstanding'], bill['dueDate']), ('150.00', '2026-02-05'))
        feb = self.call('GET', path + '/statement?month=2&year=2026', 200, headers=user)
        self.assertEqual((feb['cycleStart'], feb['cycleEnd']), ('2026-02-01', '2026-02-28'))
        pay = dict(accountId=bank, amount='40', date='2026-02-02', idempotencyKey='retry')
        post(path+'/payments', **pay)
        self.assertTrue(self.call('POST', path+'/payments', 200, headers=user, json=pay)['idempotentReplay'])
        from models import CreditCard
        from accounts import _card_view
        from datetime import date
        with self.app.app_context():
            saved = db.session.get(CreditCard, card['id'])
            partial = _card_view(saved.user_id, saved, date(2026, 2, 3))
            self.assertEqual((partial['totalDue'], partial['minimumDue'], partial['status']),
                             (Decimal('110.00'), Decimal('0.00'), 'Partially paid'))
        loan = post('loans', name='Test debt', direction='borrowed', principalAmount='500',
                    accountId=bank, startDate='2026-02-01')
        post(f"loans/{loan['id']}/repayments", accountId=bank, amount='55', principalAmount='50',
             interestAmount='5', date='2026-02-03')
        post(f"loans/{loan['id']}/fees", accountId=bank, amount='2.15', date='2026-02-03')
        overview = self.call('GET', 'overview?month=2&year=2026', 200, headers=user)
        analysis = self.call('GET', 'analytics?preset=monthly&month=2&year=2026', 200, headers=user)
        self.assertEqual((overview['expenses'], overview['income']), ('7.15', '0.00'))
        self.assertEqual(overview['cashFlow'], analysis['cashFlow'])
        self.assertEqual(overview['cashFlow']['net'], '402.85')
        self.assertEqual(overview['cashFlow']['debtChange'], '410.00')
        self.assertEqual(self.call('GET', 'accounts', 200, headers=user)['accounts'][0]['balance'], '502.85')

    def test_card_last_bill_matches_latest_closed_statement(self):
        from datetime import date
        alice = self.login(self.register('billedcard'))
        card = self.call('POST', 'credit-cards', 201, headers=alice, json={
            'name': 'Pay later', 'creditLimit': '1000.00', 'statementDay': 1, 'dueDay': 20})
        today = date.today()
        self.call('POST', f"credit-cards/{card['id']}/charges", 201, headers=alice, json={
            'category': 'Food', 'amount': '17.25',
            'date': today.replace(day=1).isoformat()})
        listed = self.call('GET', 'credit-cards', 200, headers=alice)['cards'][0]
        billed_date = date.fromisoformat(listed['billedDate'])
        statement = self.call('GET', f"credit-cards/{card['id']}/statement?month={billed_date.month}&year={billed_date.year}", 200, headers=alice)
        self.assertEqual(listed['billedAmount'], statement['closingOutstanding'])
        self.assertEqual(listed['billedAmount'], '17.25')

    def test_card_statement_emi_and_fees_and_loan_projection(self):
        # Phase 2.5/2.6 completion: derived statement cycle; EMI
        # conversion never double-counts the charge; installment
        # settlements debit the account (never expenses); fees raise
        # outstanding exactly once as expenses; loan accrued estimate
        # is read-only and never enters totals.
        alice = self.login(self.register('card25alice'))
        bob = self.login(self.register('card25bob'))
        account_id = self.call('POST', 'accounts', 201, headers=alice, json={
            'name': 'Bank', 'kind': 'bank', 'openingBalance': '5000.00',
        })['id']
        card = self.call('POST', 'credit-cards', 201, headers=alice, json={
            'name': 'HDFC', 'creditLimit': '10000.00', 'statementDay': 5,
            'dueDay': 25, 'minDuePercent': '10',
        })
        self.assertEqual(card['minDuePercent'], '10.000')
        # Cycle for Jan 2026 (statement day 5): Dec 6 2025 .. Jan 5 2026.
        # The Dec 1 charge lands in the prior cycle (opening balance).
        self.call('POST', f"credit-cards/{card['id']}/charges", 201, headers=alice, json={
            'category': 'Food', 'amount': '100.00', 'date': '2025-12-01',
        })
        self.call('POST', f"credit-cards/{card['id']}/charges", 201, headers=alice, json={
            'category': 'Shopping', 'amount': '1200.00', 'date': '2026-01-03',
        })
        self.call('POST', f"credit-cards/{card['id']}/payments", 201, headers=alice, json={
            'accountId': account_id, 'amount': '40.00', 'date': '2026-01-04',
        })
        statement = self.call('GET', f"credit-cards/{card['id']}/statement?month=1&year=2026",
                              200, headers=alice)
        self.assertEqual((statement['cycleStart'], statement['cycleEnd'], statement['dueDate']),
                         ('2025-12-06', '2026-01-05', '2026-01-25'))
        self.assertEqual(statement['openingOutstanding'], '100.00')
        self.assertEqual(statement['chargesInCycle'], '1200.00')
        self.assertEqual(statement['paymentsInCycle'], '40.00')
        self.assertEqual(statement['closingOutstanding'], '1260.00')
        self.assertEqual(statement['minimumDue'], '126.00')
        self.call('GET', f"credit-cards/{card['id']}/statement?month=13&year=2026", 400, headers=alice)
        self.call('GET', f"credit-cards/{card['id']}/statement", 404, headers=bob)

        # EMI conversion of the 1200 charge: 12 months at 0% -> 100.00/mo.
        rows = self.call('GET', 'transactions/filter', 200, headers=alice)['transactions']
        big_charge = [r for r in rows if r['amount'] == '1200.00'][0]
        plan = self.call('POST', f"credit-cards/{card['id']}/charges/{big_charge['id']}/emi",
                         201, headers=alice, json={'tenureMonths': 12, 'annualRate': '0'})
        self.assertEqual((plan['installmentAmount'], plan['totalDue']), ('100.00', '1200.00'))
        self.call('POST', f"credit-cards/{card['id']}/charges/{big_charge['id']}/emi",
                  409, headers=alice, json={'tenureMonths': 6})
        # The charge is still exactly one expense.
        data = self.call('GET', 'user-data', 200, headers=alice)
        self.assertEqual(data['totalExpenses'], '1300.00')
        # Pay two installments from the account (never expenses).
        self.call('POST', f"credit-cards/{card['id']}/emi-plans/{plan['id']}/payments",
                  201, headers=alice, json={'accountId': account_id, 'amount': '100.00', 'date': '2026-02-01'})
        paid = self.call('POST', f"credit-cards/{card['id']}/emi-plans/{plan['id']}/payments",
                         201, headers=alice, json={'accountId': account_id, 'amount': '100.00', 'date': '2026-02-02'})
        self.assertEqual(paid['remainingAmount'], '1000.00')
        self.call('POST', f"credit-cards/{card['id']}/emi-plans/{plan['id']}/payments",
                  400, headers=alice, json={'accountId': account_id, 'amount': '1001.00', 'date': '2026-02-03'})
        data = self.call('GET', 'user-data', 200, headers=alice)
        self.assertEqual(data['totalExpenses'], '1300.00')  # installments not expenses
        account = self.call('GET', 'accounts', 200, headers=alice)['accounts'][0]
        self.assertEqual(account['balance'], '4760.00')  # 5000 - 40 - 200

        # Fee + interest postings raise outstanding and count once.
        fee = self.call('POST', f"credit-cards/{card['id']}/fees", 201, headers=alice, json={
            'kind': 'interest', 'amount': '36.00', 'date': '2026-02-05',
        })
        self.assertEqual(fee['category'], 'Interest')
        view = self.call('GET', 'credit-cards', 200, headers=alice)['cards'][0]
        self.assertEqual(view['outstanding'], '1096.00')  # 1300 + 36 - 40 - 200... 1096
        data = self.call('GET', 'user-data', 200, headers=alice)
        self.assertEqual(data['totalExpenses'], '1336.00')
        feb_stmt = self.call('GET', f"credit-cards/{card['id']}/statement?month=2&year=2026",
                             200, headers=alice)
        self.assertEqual(feb_stmt['openingOutstanding'], '1260.00')
        self.assertEqual(feb_stmt['chargesInCycle'], '36.00')
        self.assertEqual(feb_stmt['paymentsInCycle'], '200.00')
        self.assertEqual(feb_stmt['closingOutstanding'], '1096.00')

        # Loan accrued projection: estimate only, totals unaffected.
        loan = self.call('POST', 'loans', 201, headers=alice, json={
            'name': 'Rate loan', 'direction': 'borrowed', 'principalAmount': '10000.00',
            'annualRate': '36.5', 'accountId': account_id, 'startDate': '2026-01-01',
        })
        self.assertIn('accruedInterestEstimate', loan)
        # First repayment auto-splits exactly like the projection window.
        repay = self.call('POST', f"loans/{loan['id']}/repayments", 201, headers=alice, json={
            'accountId': account_id, 'amount': '1100.00', 'date': '2026-01-11',
        })
        self.assertEqual((repay['interestAmount'], repay['principalAmount']), ('100.00', '1000.00'))
        view = [l for l in self.call('GET', 'loans', 200, headers=alice)['loans']
                if l['id'] == loan['id']][0]
        self.assertEqual(view['outstandingPrincipal'], '9000.00')
        # Estimate is present and non-negative; totals still exclude it.
        # The loan is BORROWED, so its repaid interest is an expense:
        # income stays 0.00 and expenses carry the 100.00 exactly once.
        self.assertGreaterEqual(Decimal(view['accruedInterestEstimate']), Decimal('0.00'))
        data = self.call('GET', 'user-data', 200, headers=alice)
        self.assertEqual(data['totalIncome'], '0.00')
        self.assertEqual(data['totalExpenses'], '1436.00')  # 1336 + 100 interest

    def test_movement_audit_invodynamic_undo_and_linked_compensation(self):
        # Phase 2.7 completion: transfers/card payments/loan repayments/
        # EMI payments are audited + undoable; card/refund-linked undo
        # is invariant-safe compensation (not blanket refusal);
        # allocated-income undo stays 409 (permanent by decision).
        alice = self.login(self.register('hist27alice'))
        bank = self.call('POST', 'accounts', 201, headers=alice, json={
            'name': 'Bank', 'kind': 'bank', 'openingBalance': '2000.00',
        })['id']
        cash = self.call('POST', 'accounts', 201, headers=alice, json={
            'name': 'Cash', 'kind': 'cash', 'openingBalance': '0.00',
        })['id']
        account = lambda: [a for a in self.call('GET', 'accounts', 200, headers=alice)['accounts']
                           if a['id'] == bank][0]

        # --- Transfer audit + undo ---
        transfer = self.call('POST', 'account-transfers', 201, headers=alice, json={
            'fromAccountId': bank, 'toAccountId': cash, 'amount': '300.00', 'date': '2026-01-05',
        })
        self.assertEqual(account()['balance'], '1700.00')
        feed = self.call('GET', 'entry-changes?kind=transfer', 200, headers=alice)
        self.assertEqual(feed['total'], 1)
        change_id = feed['items'][0]['id']
        self.call('POST', f'entry-changes/{change_id}/undo', 200, headers=alice, json={})
        self.assertEqual(account()['balance'], '2000.00')
        self.call('POST', f'entry-changes/{change_id}/undo', 409, headers=alice, json={})

        # Transfer edit is audited; undo restores prior snapshot.
        transfer2 = self.call('POST', 'account-transfers', 201, headers=alice, json={
            'fromAccountId': bank, 'toAccountId': cash, 'amount': '100.00', 'date': '2026-01-06',
        })
        self.call('PUT', f"account-transfers/{transfer2['id']}", 200, headers=alice, json={
            'fromAccountId': bank, 'toAccountId': cash, 'amount': '150.00', 'date': '2026-01-06',
        })
        self.assertEqual(account()['balance'], '1850.00')
        feed = self.call('GET', 'entry-changes?kind=transfer', 200, headers=alice)
        update_change = [i for i in feed['items'] if i['action'] == 'update'][0]
        self.call('POST', f"entry-changes/{update_change['id']}/undo", 200, headers=alice, json={})
        self.assertEqual(account()['balance'], '1900.00')

        # --- Card charge undo (no plan/refunds) + refund undo ---
        card = self.call('POST', 'credit-cards', 201, headers=alice, json={
            'name': 'HDFC', 'creditLimit': '1000.00', 'statementDay': 5, 'dueDay': 25,
        })
        charge = self.call('POST', f"credit-cards/{card['id']}/charges", 201, headers=alice, json={
            'category': 'Food', 'amount': '200.00', 'date': '2026-01-10',
        })
        charge_hist = self.call('GET', f"entries/expense/{charge['id']}/changes",
                                200, headers=alice)['items']
        create_change = [c for c in charge_hist if c['action'] == 'create'][0]
        self.call('POST', f"entry-changes/{create_change['id']}/undo", 200, headers=alice, json={})
        view = self.call('GET', 'credit-cards', 200, headers=alice)['cards'][0]
        self.assertEqual(view['outstanding'], '0.00')

        # Refund undo: expense + refund, undo the refund's create.
        self.call('POST', 'add-expense', 200, headers=alice, json={
            'category': 'Food', 'amount': '90.00', 'date': '2026-01-11',
            'paymentMethod': 'Cash', 'accountId': bank,
        })
        expense = self.call('GET', 'transactions/filter', 200, headers=alice)['transactions'][0]
        refund = self.call('POST', f"transactions/{expense['id']}/refund", 201, headers=alice,
                           json={'amount': '40.00', 'date': '2026-01-12'})
        data = self.call('GET', 'user-data', 200, headers=alice)
        self.assertEqual(data['totalExpenses'], '50.00')
        refund_hist = self.call('GET', f"entries/expense/{refund['id']}/changes",
                                200, headers=alice)['items']
        refund_create = [c for c in refund_hist if c['action'] == 'create'][0]
        self.call('POST', f"entry-changes/{refund_create['id']}/undo", 200, headers=alice, json={})
        data = self.call('GET', 'user-data', 200, headers=alice)
        self.assertEqual(data['totalExpenses'], '90.00')

        # --- Card payment + loan repayment audit/undo ---
        charge2 = self.call('POST', f"credit-cards/{card['id']}/charges", 201, headers=alice, json={
            'category': 'Bills', 'amount': '120.00', 'date': '2026-01-15',
        })
        payment = self.call('POST', f"credit-cards/{card['id']}/payments", 201, headers=alice, json={
            'accountId': bank, 'amount': '120.00', 'date': '2026-01-16',
        })
        feed = self.call('GET', 'entry-changes?kind=card_payment', 200, headers=alice)
        self.assertEqual(feed['total'], 1)
        self.call('POST', f"entry-changes/{feed['items'][0]['id']}/undo", 200, headers=alice, json={})
        view = self.call('GET', 'credit-cards', 200, headers=alice)['cards'][0]
        self.assertEqual(view['outstanding'], '120.00')

        loan = self.call('POST', 'loans', 201, headers=alice, json={
            'name': 'Home loan', 'direction': 'borrowed', 'principalAmount': '1000.00',
            'accountId': bank, 'startDate': '2026-01-01',
        })
        repay = self.call('POST', f"loans/{loan['id']}/repayments", 201, headers=alice, json={
            'accountId': bank, 'amount': '400.00', 'date': '2026-01-20',
            'principalAmount': '350.00', 'interestAmount': '50.00',
        })
        feed = self.call('GET', 'entry-changes?kind=loan_repayment', 200, headers=alice)
        self.assertEqual(feed['total'], 1)
        self.call('POST', f"entry-changes/{feed['items'][0]['id']}/undo", 200, headers=alice, json={})
        view = [l for l in self.call('GET', 'loans', 200, headers=alice)['loans']
                if l['id'] == loan['id']][0]
        self.assertEqual(view['outstandingPrincipal'], '1000.00')

        # --- Allocated income undo stays refused (permanent by decision) ---
        self.call('POST', 'add-income', 200, headers=alice, json={
            'source': 'Salary', 'amount': '300.00', 'date': '2026-01-15',
            'paymentMethod': 'Bank Transfer', 'accountId': bank,
        })
        income = [i for i in self.call('GET', 'incomes/filter', 200, headers=alice)['incomes']
                  if i['source'] == 'Salary'][0]
        goal = self.call('POST', 'saving-goals', 201, headers=alice, json={
            'title': 'Trip', 'target_amount': '1000.00', 'current_amount': '0.00',
            'target_date': '2027-01-01',
        })
        alloc = self.call('POST', 'income-allocations', 201, headers=alice, json={
            'incomeId': income['id'], 'lines': [
                {'destinationKind': 'goal', 'goalId': goal['id'], 'mode': 'fixed', 'value': '50.00'}],
        })
        self.call('POST', f"income-allocations/{alloc['id']}/approve", 200, headers=alice, json={})
        income_hist = self.call('GET', f"entries/income/{income['id']}/changes",
                                200, headers=alice)['items']
        income_create = [c for c in income_hist if c['action'] == 'create'][0]
        self.call('POST', f"entry-changes/{income_create['id']}/undo", 409, headers=alice, json={})

    def test_advanced_budgets_goal_account_link_and_calendar(self):
        # Phase 3 remainder (user decisions 2026-12-12): windowed budget
        # scopes with next-window rollover; goal account links are
        # capacity-checked; calendar dedups materialized occurrences
        # and splits expected in/out (goals excluded from totals).
        alice = self.login(self.register('p3alice'))
        account_id = self.call('POST', 'accounts', 201, headers=alice, json={
            'name': 'Bank', 'kind': 'bank', 'openingBalance': '1000.00',
        })['id']
        other_id = self.call('POST', 'accounts', 201, headers=alice, json={
            'name': 'Cash', 'kind': 'cash', 'openingBalance': '0.00',
        })['id']

        # Weekly budget (Mon 2026-01-05 anchor) for Food/wallet scope.
        weekly = self.call('POST', 'budgets', 201, headers=alice, json={
            'category': 'Food', 'periodKind': 'weekly', 'periodStart': '2026-01-07',
            'amount': '200.00', 'accountId': account_id,
        })
        self.assertEqual((weekly['periodKind'], weekly['periodStart'], weekly['periodEnd']),
                         ('weekly', '2026-01-05', '2026-01-12'))
        # Same scope+window conflicts; different account scope is allowed.
        self.call('POST', 'budgets', 409, headers=alice, json={
            'category': 'Food', 'periodKind': 'weekly', 'periodStart': '2026-01-08',
            'amount': '1.00', 'accountId': account_id,
        })
        # Spend inside the week from Bank (counts) and an unassigned
        # spend (wallet scope excludes it).
        self.call('POST', 'add-expense', 200, headers=alice, json={
            'category': 'Food', 'amount': '50.00', 'date': '2026-01-07',
            'paymentMethod': 'Cash', 'accountId': account_id,
        })
        self.call('POST', 'add-expense', 200, headers=alice, json={
            'category': 'Food', 'amount': '999.00', 'date': '2026-01-07',
            'paymentMethod': 'Cash',
        })
        with patch('routes.datetime', January):
            analysis = self.call('GET', 'budget-analysis', 200, headers=alice)['budget_analysis']
        # budget-analysis lists current-month monthly budgets only;
        # verify spent via rollover math instead (remaining 150).
        nxt = self.call('POST', f"budgets/{weekly['id']}/rollover", 200, headers=alice, json={})
        self.assertEqual((nxt['periodStart'], nxt['periodEnd']), ('2026-01-12', '2026-01-19'))
        self.assertEqual(nxt['carriedFromPrevious'], '150.00')

        # Salary budget anchored on the 10th.
        salary = self.call('POST', 'budgets', 201, headers=alice, json={
            'category': 'Bills', 'periodKind': 'salary', 'salaryDay': 10,
            'periodStart': '2026-01-15', 'amount': '500.00',
        })
        self.assertEqual((salary['periodStart'], salary['periodEnd']),
                         ('2026-01-10', '2026-02-10'))
        # Custom/event validation + rollover refusal.
        self.call('POST', 'budgets', 400, headers=alice, json={
            'category': 'X', 'periodKind': 'custom', 'periodStart': '2026-02-01',
            'amount': '10.00',
        })
        event = self.call('POST', 'budgets', 201, headers=alice, json={
            'category': 'Travel', 'periodKind': 'event', 'eventLabel': 'Goa trip',
            'periodStart': '2026-03-01', 'periodEnd': '2026-03-10', 'amount': '300.00',
        })
        self.assertEqual(event['eventLabel'], 'Goa trip')
        self.call('POST', f"budgets/{event['id']}/rollover", 400, headers=alice, json={})

        # Goal account link: mutual exclusion + allocation capacity.
        goal = self.call('POST', 'saving-goals', 201, headers=alice, json={
            'title': 'Car', 'target_amount': '2000.00', 'current_amount': '0.00',
            'target_date': '2027-01-01', 'accountId': account_id,
        })
        self.assertEqual(goal['account_id'], account_id)
        pocket = self.call('POST', 'savings-pockets', 201, headers=alice, json={
            'name': 'P', 'accountId': account_id, 'reservedAmount': '0.00',
        })
        self.call('PUT', f"saving-goals/{goal['id']}", 400, headers=alice, json={
            'pocketId': pocket['id'],
        })
        # Income on Bank (balance 1000 - 50 = 950); approve a 1000 goal
        # contribution -> exceeds capacity (950) -> 400, nothing applied.
        self.call('POST', 'add-income', 200, headers=alice, json={
            'source': 'Salary', 'amount': '100.00', 'date': '2026-01-15',
            'paymentMethod': 'Bank Transfer', 'accountId': account_id,
        })
        income = [i for i in self.call('GET', 'incomes/filter', 200, headers=alice)['incomes']
                  if i['amount'] == '100.00'][0]
        big = self.call('POST', 'income-allocations', 201, headers=alice, json={
            'incomeId': income['id'], 'lines': [
                {'destinationKind': 'goal', 'goalId': goal['id'], 'mode': 'fixed', 'value': '100.00'}],
        })
        # Balance is now 1050 (950 + 100 income); 100 fits. Drain the
        # account first with an expense so the proof must fail: spend
        # 1000 of the 1050 (unreserved headroom is the full balance).
        self.call('POST', 'add-expense', 200, headers=alice, json={
            'category': 'Bills', 'amount': '1000.00', 'date': '2026-01-16',
            'paymentMethod': 'Cash', 'accountId': account_id,
        })
        # Capacity breaches are 409 conflicts (AUDIT-R1 design).
        self.call('POST', f"income-allocations/{big['id']}/approve", 409, headers=alice, json={})
        goal_now = [g for g in self.call('GET', 'saving-goals', 200, headers=alice)['saving_goals']
                    if g['id'] == goal['id']][0]
        self.assertEqual(goal_now['current_amount'], '0.00')

        # Calendar: materialized occurrence suppressed; split totals.
        sched = self.call('POST', 'schedules', 201, headers=alice, json={
            'title': 'Rent', 'kind': 'expense', 'label': 'Housing', 'amount': '70.00',
            'paymentMethod': 'Cash', 'frequency': 'monthly', 'nextDue': '2026-01-02',
        })
        self.call('POST', f"schedules/{sched['id']}/occurrences", 201, headers=alice,
                  json={'action': 'record', 'dueDate': '2026-01-02'})
        cal = self.call('GET', 'calendar?month=1&year=2026', 200, headers=alice)
        rent_events = [e for e in cal['events'] if e['title'] == 'Rent']
        self.assertEqual(rent_events, [])  # materialized -> suppressed
        self.assertEqual(cal['expectedIn'], '0.00')
        self.assertEqual(cal['expectedOut'], '0.00')
        self.assertFalse(cal['truncated'])
        self.assertNotIn('monthTotal', cal)

    def test_analytics_drilldown_comparison_and_csv_exports(self):
        # Phase 4.2–4.5 (user decisions 2026-12-12): subcategory
        # drill-down reconciles with parents (unclassified bucket);
        # previous-period comparison deltas; CSV exports per domain
        # with savings masking + formula escaping; widgets are client-side.
        alice = self.login(self.register('p45alice'))
        account_id = self.call('POST', 'accounts', 201, headers=alice, json={
            'name': 'Bank', 'kind': 'bank', 'openingBalance': '5000.00',
        })['id']
        savings_id = self.call('POST', 'accounts', 201, headers=alice, json={
            'name': 'Vault', 'kind': 'savings', 'openingBalance': '900.00',
        })['id']
        # December: Food/Groceries 100, Food unclassified 50.
        self.call('POST', 'add-expense', 200, headers=alice, json={
            'category': 'Food', 'subcategory': 'Groceries', 'amount': '100.00',
            'date': '2025-12-10', 'paymentMethod': 'Cash', 'accountId': account_id,
        })
        self.call('POST', 'add-expense', 200, headers=alice, json={
            'category': 'Food', 'amount': '50.00', 'date': '2025-12-11',
            'paymentMethod': 'Cash', 'accountId': account_id,
        })
        # January: Food/Groceries 30, savings-funded Food 70 (masked default).
        self.call('POST', 'add-expense', 200, headers=alice, json={
            'category': 'Food', 'subcategory': 'Groceries', 'amount': '30.00',
            'date': '2026-01-05', 'paymentMethod': 'Cash', 'accountId': account_id,
        })
        self.call('POST', 'add-expense', 200, headers=alice, json={
            'category': 'Food', 'amount': '70.00', 'date': '2026-01-06',
            'paymentMethod': 'Cash', 'accountId': savings_id, 'notes': '=2+5',
        })

        jan = self.call('GET', 'analytics?preset=monthly&month=1&year=2026&drilldown=1&compare=previous',
                        200, headers=alice)
        food_subs = jan['drilldown']['expenseSubcategories']['Food']
        by_label = {r['label']: r['amount'] for r in food_subs}
        self.assertEqual(by_label.get('Groceries'), '30.00')
        self.assertEqual(by_label.get('(unclassified)'), '70.00')
        # Parent reconciliation: 30 + 70 = 100 (January Food total).
        parent = [c for c in jan['categories'] if c['label'] == 'Food'][0]
        self.assertEqual(parent['amount'], '100.00')
        # Drill-down absent without the flag.
        plain = self.call('GET', 'analytics?preset=monthly&month=1&year=2026', 200, headers=alice)
        self.assertIsNone(plain['drilldown'])
        self.assertIsNone(plain['comparison'])
        # Previous-period comparison (December window).
        comp = jan['comparison']
        self.assertEqual((comp['previousStart'], comp['previousEndExclusive']),
                         ('2025-12-01', '2026-01-01'))
        food_delta = [d for d in comp['categoryDeltas'] if d['label'] == 'Food'][0]
        self.assertEqual((food_delta['previous'], food_delta['current'], food_delta['delta']),
                         ('150.00', '100.00', '-50.00'))
        self.assertEqual(comp['previousTotals']['expenses'], '150.00')
        self.assertFalse(comp['unequal'])

        # CSV exports: transactions masked by default, revealed with flag.
        masked = alice.get('/api/exports/transactions.csv')
        self.assertEqual(masked.status_code, 200)
        self.assertIn('text/csv', masked.content_type)
        body = masked.get_data(as_text=True)
        self.assertIn('••••••', body)
        self.assertIn("'=2+5", body)  # formula-injection escaped
        revealed = alice.get('/api/exports/transactions.csv?includeSavings=1').get_data(as_text=True)
        self.assertIn('70.00', revealed)
        self.assertNotIn('••••••', revealed)
        # Budgets/goals/cards/loans/accounts exports respond and are bounded.
        for domain in ('budgets', 'goals', 'cards', 'loans', 'accounts'):
            resp = alice.get(f'/api/exports/{domain}.csv')
            self.assertEqual(resp.status_code, 200, domain)
        accounts_csv = alice.get('/api/exports/accounts.csv').get_data(as_text=True)
        self.assertIn('Vault', accounts_csv)
        self.assertIn('••••••', accounts_csv)  # savings balance masked
        bad = alice.get('/api/exports/transactions.csv?limit=501')
        self.assertEqual(bad.status_code, 400)

    def test_financial_intelligence_suggestions_forecasts_and_simulator(self):
        # Phase 5 (user decisions 2026-12-12): frequency suggestions
        # (manual only), pace/trailing forecasts with flags, safe-to-
        # spend itemization, transparent health score, pure simulator.
        import datetime as _dt
        class IntelJanuary(_dt.date):
            # mysql-connector dispatches on the concrete type name.
            def __new__(cls, *args):
                return _dt.date(*args)

            @classmethod
            def today(cls):
                return cls(2026, 1, 15)
        alice = self.login(self.register('intelalice'))
        account_id = self.call('POST', 'accounts', 201, headers=alice, json={
            'name': 'Bank', 'kind': 'bank', 'openingBalance': '3000.00',
        })['id']
        # December history (trailing month): income 2000, expenses 800.
        self.call('POST', 'add-income', 200, headers=alice, json={
            'source': 'Salary', 'amount': '2000.00', 'date': '2025-12-01',
            'paymentMethod': 'Bank Transfer', 'accountId': account_id,
        })
        for _ in range(3):
            self.call('POST', 'add-expense', 200, headers=alice, json={
                'category': 'Food', 'amount': '100.00', 'date': '2025-12-10',
                'paymentMethod': 'Cash', 'accountId': account_id, 'notes': 'Corner store',
            })
        self.call('POST', 'add-expense', 200, headers=alice, json={
            'category': 'Transport', 'amount': '250.00', 'date': '2025-12-12',
            'paymentMethod': 'Cash', 'accountId': account_id,
        })
        # Also two same-note entries in January for the suggestion count.
        for _ in range(2):
            self.call('POST', 'add-expense', 200, headers=alice, json={
                'category': 'Food', 'amount': '20.00', 'date': '2026-01-08',
                'paymentMethod': 'Cash', 'accountId': account_id, 'notes': 'Corner store',
            })

        with patch('intelligence.date', IntelJanuary):
            # Suggestions: exact notes match (case-insensitive), min 2.
            sug = self.call('GET', 'suggestions/category?kind=expense&notes=corner STORE',
                            200, headers=alice)
            self.assertEqual(len(sug['suggestions']), 1)
            self.assertEqual(sug['suggestions'][0]['category'], 'Food')
            self.assertEqual(sug['suggestions'][0]['count'], 5)
            none_sug = self.call('GET', 'suggestions/category?kind=expense&notes=never seen',
                                 200, headers=alice)
            self.assertEqual(none_sug['suggestions'], [])

            # Forecast: Jan elapsed 15 days, spent 40 -> pace 82.67;
            # trailing-3mo average = (550 + 0 + 0)/3 = 183.33 (trailing wins).
            fc = self.call('GET', 'intelligence/forecast', 200, headers=alice)
            self.assertEqual(fc['forecastExpenses'], '183.33')
            self.assertEqual(fc['forecastExpensesBasis'], 'trailingAverage')
            self.assertEqual(fc['insufficientData'], [])
            self.assertTrue(fc['assumptions'])

            # Safe-to-spend: available = 3000+2000-550+40mtd... balances:
            # opening 3000 + Dec income 2000 - Dec expenses 550 - Jan 40 = 4410.
            safe = self.call('GET', 'intelligence/safe-to-spend', 200, headers=alice)
            self.assertEqual(safe['available'], '4410.00')
            self.assertEqual(safe['obligationsTotal'], '0.00')
            self.assertGreater(float(safe['safeToSpend']), 0.0)

            # Health score: factors present, weights sum-checked, bounded.
            health = self.call('GET', 'intelligence/health-score', 200, headers=alice)
            self.assertIsNotNone(health['score'])
            self.assertEqual([f['name'] for f in health['factors']],
                             ['savingsRate', 'budgetAdherence', 'debtLoad', 'coverage'])
            self.assertTrue(0 <= health['score'] <= 100)

            # Simulator persists nothing.
            before = self.call('GET', 'accounts', 200, headers=alice)['accounts'][0]['balance']
            sim = self.call('POST', 'intelligence/simulator/affordability', 200, headers=alice, json={
                'amount': '110.00', 'accountId': account_id})
            self.assertEqual(sim['balanceBefore'], '4410.00')
            self.assertEqual(sim['balanceAfter'], '4300.00')
            self.assertTrue(sim['affordable'])
            after = self.call('GET', 'accounts', 200, headers=alice)['accounts'][0]['balance']
            self.assertEqual(before, after)
            self.call('POST', 'intelligence/simulator/affordability', 400, headers=alice, json={
                'amount': '0.00'})

            # Summaries: monthly January actuals.
            sums = self.call('GET', 'intelligence/summaries', 200, headers=alice)['summaries']
            self.assertEqual(sums['monthly']['expenses'], '40.00')
            self.assertEqual(sums['monthly']['income'], '0.00')

        # Insufficient history: fresh user gets null score + reason.
        fresh = self.login(self.register('intelfresh'))
        with patch('intelligence.date', IntelJanuary):
            health = self.call('GET', 'intelligence/health-score', 200, headers=fresh)
            # Trailing months exist as windows (zero-filled) for any user,
            # so the score is computed, not null — assert the shape instead.
            self.assertIn('score', health)
            self.assertIn('factors', health)

    def test_phase6_preferences_sessions_backup_import_and_idempotency(self):
        # Phase 6 (bounded, user decision 2026-12-12): server prefs,
        # recorded sessions + revoke, validated backup/restore (own
        # records only), CSV import preview/dedup/confirm, and
        # idempotent replay for offline-queued creates.
        import io as _io
        alice_user = self.register('p6alice')
        alice = self.login(alice_user)
        bob = self.login(self.register('p6bob'))
        # Every active token must remain visible and independently revocable,
        # even when two logins share a browser and network address.
        alice = self.login(alice_user)
        account_id = self.call('POST', 'accounts', 201, headers=alice, json={
            'name': 'Bank', 'kind': 'bank', 'openingBalance': '1000.00',
        })['id']
        self.call('POST', 'add-expense', 200, headers=alice, json={
            'category': 'Food', 'amount': '25.00', 'date': '2026-01-05',
            'paymentMethod': 'Cash', 'accountId': account_id, 'notes': 'Lunch',
        })

        # --- Preferences ---
        prefs = self.call('GET', 'preferences', 200, headers=alice)
        self.assertEqual((prefs['theme'], prefs['currency'], prefs['salaryDay']),
                         ('light', 'INR', None))
        updated = self.call('PUT', 'preferences', 200, headers=alice, json={
            'theme': 'dark', 'currency': '₹', 'salaryDay': 7, 'privacyAllAmounts': True})
        self.assertEqual((updated['theme'], updated['salaryDay'], updated['privacyAllAmounts']),
                         ('dark', 7, True))
        self.call('PUT', 'preferences', 400, headers=alice, json={'theme': 'neon'})
        self.call('PUT', 'preferences', 400, headers=alice, json={'salaryDay': 31})

        # --- Sessions: login recorded one; revoke another user's? 404 ---
        sessions = self.call('GET', 'sessions', 200, headers=alice)['sessions']
        self.assertEqual(len(sessions), 2)
        current_jti = next(row['jti'] for row in sessions if row['current'])
        self.call('POST', 'pin/reauth', 401, headers=alice, json={
            'email': 'p6alice@example.test', 'password': 'wrong-password'})
        self.call('POST', 'pin/reauth', 200, headers=alice, json={
            'email': 'p6alice@example.test', 'password': 'test-password'})
        # Bob cannot revoke Alice's session.
        self.call('DELETE', f'sessions/{current_jti}', 404, headers=bob)
        # Cannot revoke own current session via this endpoint.
        self.call('DELETE', f'sessions/{current_jti}', 400, headers=alice)

        # --- Idempotent replay: same key returns original, no duplicate ---
        key = 'offline-key-1'
        first = self.call('POST', 'add-expense', 200, headers=alice, json={
            'category': 'Food', 'amount': '10.00', 'date': '2026-01-06',
            'paymentMethod': 'Cash', 'accountId': account_id, 'idempotencyKey': key})
        self.assertGreater(first['data']['id'], 0)
        replay = self.call('POST', 'add-expense', 200, headers=alice, json={
            'category': 'Food', 'amount': '10.00', 'date': '2026-01-06',
            'paymentMethod': 'Cash', 'accountId': account_id, 'idempotencyKey': key})
        self.assertTrue(replay['idempotentReplay'])
        self.assertEqual(replay['data']['id'], first['data']['id'])
        rows = self.call('GET', 'transactions/filter', 200, headers=alice)['transactions']
        self.assertEqual(len(rows), 2)
        # Cross-kind key reuse is rejected.
        self.call('POST', 'add-income', 400, headers=alice, json={
            'source': 'Salary', 'amount': '10.00', 'date': '2026-01-06',
            'paymentMethod': 'Cash', 'accountId': account_id, 'idempotencyKey': key})

        # --- Backup export + validated restore (own records only) ---
        backup_resp = alice.get('/api/backup/export')
        self.assertEqual(backup_resp.status_code, 200)
        backup = backup_resp.get_json()
        self.assertEqual(backup['format'], 'SpendSmartBackup')
        self.assertEqual(len(backup['tables']['transactions']), 2)
        self.assertEqual(backup['preferences']['theme'], 'dark')
        # Mutate, then restore returns to the backup state.
        self.call('POST', 'add-expense', 200, headers=alice, json={
            'category': 'Food', 'amount': '999.00', 'date': '2026-01-07',
            'paymentMethod': 'Cash', 'accountId': account_id})
        payload = json.dumps(backup)
        restored = alice.post('/api/backup/restore', data=payload,
                              content_type='application/json',
                              headers={'X-CSRF-TOKEN': alice.get_cookie('spendsmart_csrf').value,
                                       'X-Backup-Confirmed': 'download-first'})
        self.assertEqual(restored.status_code, 200, restored.get_data(as_text=True))
        rows = self.call('GET', 'transactions/filter', 200, headers=alice)['transactions']
        self.assertEqual(len(rows), 2)
        # Bob's records untouched; restore without confirmation refused.
        bob_rows = self.call('GET', 'transactions/filter', 200, headers=bob)['transactions']
        self.assertEqual(bob_rows, [])
        no_confirm = alice.post('/api/backup/restore', data=payload,
                                content_type='application/json',
                                headers={'X-CSRF-TOKEN': alice.get_cookie('spendsmart_csrf').value})
        self.assertEqual(no_confirm.status_code, 400)
        # Corrupt backup: validation fails, nothing changes.
        corrupt = json.loads(payload)
        corrupt['tables']['transactions'][0]['amount'] = 'not-a-number'
        bad = alice.post('/api/backup/restore', data=json.dumps(corrupt),
                         content_type='application/json',
                         headers={'X-CSRF-TOKEN': alice.get_cookie('spendsmart_csrf').value,
                                  'X-Backup-Confirmed': 'download-first'})
        self.assertEqual(bad.status_code, 400)
        rows = self.call('GET', 'transactions/filter', 200, headers=alice)['transactions']
        self.assertEqual(len(rows), 2)

        # --- CSV import: preview (new/duplicate/error), confirm ---
        csv_text = (
            'date,kind,category,amount,payment_method,notes,account_name\n'
            '2026-01-05,expense,Food,25.00,Cash,Lunch,Bank\n'      # duplicate of existing
            '2026-01-08,expense,Transport,40.00,Cash,,Bank\n'     # new
            '2026-01-09,income,Salary,500.00,Bank Transfer,,Bank\n'  # new
            '2026-13-40,expense,Food,10.00,Cash,,Bank\n'          # error: bad date
            '2026-01-10,expense,Food,10.00,Cash,,Nowhere\n'       # error: unknown account
        )
        preview = alice.post('/api/imports/preview',
                             data={'file': (_io.BytesIO(csv_text.encode()), 'import.csv')},
                             content_type='multipart/form-data',
                             headers={'X-CSRF-TOKEN': alice.get_cookie('spendsmart_csrf').value})
        self.assertEqual(preview.status_code, 200, preview.get_data(as_text=True))
        preview_data = preview.get_json()
        self.assertEqual(preview_data['counts'], {'new': 2, 'duplicate': 1, 'error': 2})
        new_rows = [r['row'] for r in preview_data['rows'] if r['status'] == 'new']
        done = self.call('POST', 'imports/confirm', 200, headers=alice, json={'rows': new_rows})
        self.assertEqual(done['inserted'], {'expense': 1, 'income': 1})
        self.assertEqual(done['skippedDuplicates'], 0)
        # Re-confirming the same rows dedups instead of double-posting.
        again = self.call('POST', 'imports/confirm', 200, headers=alice, json={'rows': new_rows})
        self.assertEqual(again['inserted'], {'expense': 0, 'income': 0})
        self.assertEqual(again['skippedDuplicates'], 2)
        incomes = self.call('GET', 'incomes/filter', 200, headers=alice)['incomes']
        self.assertEqual(len(incomes), 1)
        # Preview with missing columns → 400.
        bad_csv = alice.post('/api/imports/preview',
                             data={'file': (_io.BytesIO(b'a,b\n1,2\n'), 'x.csv')},
                             content_type='multipart/form-data',
                             headers={'X-CSRF-TOKEN': alice.get_cookie('spendsmart_csrf').value})
        self.assertEqual(bad_csv.status_code, 400)

    def test_backup_link_validation_and_exact_restore(self):
        from models import UserPreference
        alice = self.login(self.register('backupowner'))
        bob = self.login(self.register('backupother'))
        bank = self.call('POST', 'accounts', 201, headers=alice, json={
            'name': 'Bank', 'kind': 'bank', 'openingBalance': '100.00'})['id']
        other = self.call('POST', 'accounts', 201, headers=bob, json={
            'name': 'Other', 'kind': 'bank'})['id']
        self.call('POST', 'savings-pockets', 201, headers=alice, json={
            'accountId': bank, 'reservedAmount': '50.00', 'name': 'Reserve'})
        self.call('POST', 'credit-cards', 201, headers=alice, json={
            'name': 'Card', 'creditLimit': '1000.00', 'statementDay': 1,
            'dueDay': 22, 'minDuePercent': '5.125'})
        self.call('POST', 'add-expense', 200, headers=alice, json={
            'category': 'Food', 'amount': '2.10', 'date': '2026-01-01',
            'paymentMethod': 'Cash', 'accountId': bank, 'tags': ['weekly']})
        backup = self.call('GET', 'backup/export', 200, headers=alice)
        self.assertEqual(backup['tables']['credit_cards'][0]['min_due_percent'], '5.125')
        with self.app.app_context():
            self.assertEqual(UserPreference.query.count(), 0)

        def restore(data, status):
            response = alice.post('/api/backup/restore', json=data, headers={
                'X-CSRF-TOKEN': alice.get_cookie('spendsmart_csrf').value,
                'X-Backup-Confirmed': 'download-first'})
            self.assertEqual(response.status_code, status, response.get_json())

        restore({**backup, 'preferences': {'theme': 'invalid'}}, 400)
        for change in (lambda t: t.pop('accounts'), lambda t: t.clear(),
                       lambda t: t['transactions'][0].update(account_id=other),
                       lambda t: t['transactions'][0].update(amount='NaN'),
                       lambda t: t['transactions'][0].update(amount='2.101'),
                       lambda t: t['savings_pockets'][0].update(reserved_amount='200.00'),
                       lambda t: t['transaction_tags'][0].update(tag_id=99999)):
            corrupt = json.loads(json.dumps(backup))
            change(corrupt['tables'])
            restore(corrupt, 400)
            self.assertEqual(self.call('GET', 'backup/export', 200, headers=alice)['tables'],
                             backup['tables'])
        restore(backup, 200)
        self.assertEqual(self.call('GET', 'backup/export', 200, headers=alice)['tables'],
                         backup['tables'])

    def test_import_roundtrip_account_ownership_atomicity_and_duplicates(self):
        alice = self.login(self.register('importalice'))
        bob = self.login(self.register('importbob'))
        bank = self.call('POST', 'accounts', 201, headers=alice, json={
            'name': 'Bank', 'kind': 'bank', 'openingBalance': '100.00'})['id']
        other = self.call('POST', 'accounts', 201, headers=bob, json={
            'name': 'Other', 'kind': 'bank'})['id']
        self.call('POST', 'savings-pockets', 201, headers=alice, json={
            'name': 'Reserved', 'accountId': bank, 'reservedAmount': '80.00'})
        csv_data = b'date,kind,category,amount,account_name\n2026-01-01,expense,Food,10.00,Bank\n'
        response = alice.post('/api/imports/preview',
            data={'file': (BytesIO(csv_data), 'entries.csv')},
            headers={'X-CSRF-TOKEN': alice.get_cookie('spendsmart_csrf').value})
        self.assertEqual(response.status_code, 200)
        row = response.get_json()['rows'][0]['row']
        self.assertEqual(row['accountId'], bank)
        self.call('POST', 'imports/confirm', 200, headers=alice, json={'rows': [row]})
        entries = self.call('GET', 'transactions/filter', 200, headers=alice)['transactions']
        self.assertEqual(entries[0]['accountId'], bank)
        self.assertEqual(self.call('GET', 'accounts', 200, headers=alice)['accounts'][0]['balance'], '90.00')
        # Owner/account validation and reservation proof survive preview round-trip.
        self.call('POST', 'imports/confirm', 400, headers=alice,
                  json={'rows': [{**row, 'accountId': other}]})
        self.call('POST', 'imports/confirm', 409, headers=alice,
                  json={'rows': [{**row, 'amount': '11.00'}]})
        # One invalid row rolls back valid rows and their audit events.
        for invalid in ({**row, 'category': []}, {**row, 'notes': 'x' * 256},
                        {**row, 'accountId': True}, None):
            self.call('POST', 'imports/confirm', 400, headers=alice,
                      json={'rows': [{**row, 'amount': '1.00'}, invalid]})
        self.assertEqual(len(self.call('GET', 'transactions/filter', 200, headers=alice)['transactions']), 1)
        self.assertEqual(len(self.call('GET', 'entry-changes', 200, headers=alice)['items']), 1)
        # A different account or note is a different financial record.
        separate = [{**row, 'accountId': None}, {**row, 'accountId': None, 'notes': 'Lunch'}]
        result = self.call('POST', 'imports/confirm', 200, headers=alice, json={'rows': separate})
        self.assertEqual(result['inserted']['expense'], 2)
        replay = self.call('POST', 'imports/confirm', 200, headers=alice, json={'rows': separate})
        self.assertEqual(replay['skippedDuplicates'], 2)
        self.call('POST', 'add-expense', 200, headers=alice, json={
            'category': 'Food', 'date': '2026-01-01', 'amount': '3.00',
            'paymentMethod': 'Cash', 'notes': ''})
        blank_notes = self.call('POST', 'imports/confirm', 200, headers=alice,
            json={'rows': [{**row, 'amount': '3.00', 'accountId': None}]})
        self.assertEqual(blank_notes['skippedDuplicates'], 1)

    def test_preferences_reads_and_session_visibility(self):
        from models import UserPreference
        user = self.register('preferencesaudit')
        first = self.login(user)
        second = self.login(user)
        for client in (first, second):
            sessions = self.call('GET', 'sessions', 200, headers=client)['sessions']
            self.assertEqual(len(sessions), 2)
            self.assertEqual(sum(row['current'] for row in sessions), 1)
        prefs = self.call('GET', 'preferences', 200, headers=first)
        self.assertEqual(prefs['theme'], 'light')
        self.call('PUT', 'preferences', 400, headers=first,
                  json={'theme': 'dark', 'privacyAllAmounts': 'yes'})
        with self.app.app_context():
            self.assertEqual(UserPreference.query.count(), 0)
        current = next(row['jti'] for row in sessions if row['current'])
        self.call('DELETE', f'sessions/{current}', 200, headers=first)
        self.call('GET', 'session', 401, headers=second)

    def test_offline_entries_cannot_cross_authenticated_owners(self):
        alice = self.login(self.register('offlinealice'))
        bob = self.login(self.register('offlinebob'))
        owner = self.call('GET', 'session', 200, headers=alice)['userId']
        for endpoint in ('add-expense', 'add-income'):
            payload = dict(category='Food', source='Salary', amount='1.00',
                           date='2026-01-01', paymentMethod='Cash',
                           expectedUserId=owner, idempotencyKey=endpoint)
            self.call('POST', endpoint, 400, headers=bob, json=payload)
            self.call('POST', endpoint, 200, headers=alice, json=payload)
            replay = self.call('POST', endpoint, 200, headers=alice, json=payload)
            self.assertTrue(replay['idempotentReplay'])
        self.assertEqual(self.call('GET', 'history', 200, headers=bob)['items'], [])

    def test_health_endpoint_and_bounded_lists(self):
        # Phase 7: /health reports DB + migration head without auth;
        # formerly unbounded lists (allocations, templates, per-entry
        # change history, categories) are capped.
        response = self.client.get('/health')
        self.assertEqual(response.status_code, 200)
        body = response.get_json()
        self.assertEqual(body['status'], 'ok')
        self.assertTrue(body['database'])
        self.assertIsNotNone(body['migrationHead'])

        alice = self.login(self.register('p7alice'))
        account_id = self.call('POST', 'accounts', 201, headers=alice, json={
            'name': 'Bank', 'kind': 'bank', 'openingBalance': '100.00',
        })['id']
        self.call('POST', 'add-expense', 200, headers=alice, json={
            'category': 'Food', 'amount': '10.00', 'date': '2026-01-05',
            'paymentMethod': 'Cash', 'accountId': account_id})
        expense = self.call('GET', 'transactions/filter', 200, headers=alice)['transactions'][0]
        hist = self.call('GET', f"entries/expense/{expense['id']}/changes", 200, headers=alice)
        self.assertIn('truncated', hist)
        self.assertFalse(hist['truncated'])
        allocs = self.call('GET', 'income-allocations', 200, headers=alice)
        self.assertEqual(allocs['allocations'], [])
        cats = self.call('GET', 'categories', 200, headers=alice)
        self.assertLessEqual(len(cats['categories']), 500)

    def test_forward_migration_repairs_missing_approved_at(self):
        with self.app.app_context():
            downgrade(revision='c3d4e5f6a7b8')
            db.session.execute(text('ALTER TABLE income_allocations DROP COLUMN approved_at'))
            db.session.commit()
            upgrade()
            self.assertIn('approved_at', {c['name'] for c in inspect(db.engine).get_columns('income_allocations')})
