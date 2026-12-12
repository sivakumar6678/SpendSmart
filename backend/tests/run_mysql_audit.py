"""Opt-in runner. SPENDSMART_TEST_DATABASE_URI must name a fresh spendsmart_audit_* schema."""
import os
import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from flask_migrate import upgrade
from test_stabilization import SpendSmartTests
from app import create_app
from extensions import db


def main():
    url = make_url(os.environ['SPENDSMART_TEST_DATABASE_URI'])
    if url.get_backend_name() != 'mysql' or not (url.database or '').startswith('spendsmart_audit_'):
        raise RuntimeError('Only isolated spendsmart_audit_* MySQL schemas are allowed')
    probe = create_engine(url)
    if inspect(probe).get_table_names():
        raise RuntimeError('Use a new empty audit schema; existing data will not be erased')
    probe.dispose()
    app = create_app({'TESTING': True, 'JWT_SECRET_KEY': 'isolated-mysql-audit-key-at-least-32-bytes',
                      'SQLALCHEMY_DATABASE_URI': url})
    with app.app_context():
        upgrade(directory=str(Path(__file__).resolve().parents[1] / 'migrations'))
        print('MYSQL MIGRATION HEAD:', db.session.execute(text('SELECT version_num FROM alembic_version')).scalar())
        with db.engine.connect() as conn:
            diffs = compare_metadata(MigrationContext.configure(conn), db.metadata)
            print('MYSQL SCHEMA DIFFERENCES:', repr(diffs))
            if diffs:
                raise RuntimeError('Migrated schema differs from models; repair before regression certification')
        tables = inspect(db.engine).get_table_names()

    class MySQLTests(SpendSmartTests):
        def setUp(self):
            self.app = create_app({'TESTING': True, 'JWT_SECRET_KEY': 'isolated-mysql-audit-key-at-least-32-bytes',
                                   'SQLALCHEMY_DATABASE_URI': url})
            self.client = self.app.test_client()
            with app.app_context():
                with db.engine.begin() as conn:
                    conn.execute(text('SET FOREIGN_KEY_CHECKS=0'))
                    try:
                        for name in tables:
                            if name != 'alembic_version':
                                conn.execute(text(f'DELETE FROM `{name}`'))
                    finally:
                        conn.execute(text('SET FOREIGN_KEY_CHECKS=1'))

    excluded = {'test_migration_round_trip_preserves_cent_values',
                'test_uniqueness_migration_preserves_duplicates_and_aborts',
                'test_forward_migration_repairs_missing_approved_at'}
    suite = unittest.TestSuite(MySQLTests(n) for n in unittest.defaultTestLoader.getTestCaseNames(MySQLTests)
                               if n not in excluded)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    print('Excluded SQLite-specific migration tests:', ', '.join(sorted(excluded)))
    return 0 if result.wasSuccessful() else 1

if __name__ == '__main__':
    raise SystemExit(main())
