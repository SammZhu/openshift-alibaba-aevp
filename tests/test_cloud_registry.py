"""Run against a temporary PostgreSQL schema, with no access to project tables."""
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
import cloud_registry as registry
from repository import Conflict


@unittest.skipUnless(os.getenv('PGHOST', '').startswith('/tmp/aevp-cloud-'), 'isolated local socket required')
class Registration(unittest.TestCase):
    def setUp(self):
        self.db = psycopg.connect(dbname='postgres', user='aevp')
        self.addCleanup(self.db.close)
        sql = Path(__file__).resolve().parents[1] / 'persistence/migrations/024.sql'
        self.db.execute(sql.read_text().replace('CREATE TABLE', 'CREATE TEMP TABLE'))
        self.db.execute('SET LOCAL search_path = pg_temp')
        self.slug = 'demo-wlc'
        self.rev = 0
        self.act('create', name='测试环境', region='cn-wulanchabu', cloud='public')

    def act(self, op, role='engineer', actor=None, **args):
        data = dict(op=op, rev=self.rev, slug=self.slug)
        data.update(args)
        registry.handle(self.db, role, actor or role, data, 'north')
        self.rev += 1

    def test_limits(self):
        self.assertRaises(PermissionError, self.act, 'issue', method='STS')
        self.assertRaises(Conflict, self.act, 'issue', 'reviewer', method='STS', secret='invalid')
        self.assertRaises(Conflict, self.act, 'sync')
        self.act('issue', 'reviewer', method='STS')
        self.assertRaises(Conflict, self.act, 'test', rev=1, fault='')
        for fault in ('DNS', 'STS 身份', 'VPC'):
            self.act('test', fault=fault)
            self.assertRaises(Conflict, self.act, 'sync')
            self.assertRaises(Conflict, self.act, 'submit')
        self.act('test', fault='')
        self.act('sync')
        self.act('submit')
        self.assertRaises(PermissionError, self.act, 'approve')
        self.assertRaises(Conflict, self.act, 'approve', 'reviewer', actor='engineer')
        with patch.object(registry.time, 'time', return_value=9999999999):
            self.assertRaises(Conflict, self.act, 'approve', 'reviewer')
        self.act('issue', 'reviewer', method='RAM Role')
        self.assertRaises(Conflict, self.act, 'approve', 'reviewer')
        self.act('revoke', 'reviewer')
        self.assertRaises(Conflict, self.act, 'test', fault='')

    def test_lifecycle(self):
        self.act('issue', 'reviewer', method='Secret Store')
        self.act('test', fault='')
        self.act('sync')
        self.act('submit')
        self.act('approve', 'reviewer')
        binding = dict(slug=self.slug, rev=self.rev)
        target = dict(slot='public-lab', region='cn-wulanchabu', executor='Local')
        wizard = dict(clusters=[target])
        registry.validate_binding(self.db, binding, wizard)
        target['executor'] = 'AAP'
        self.assertRaises(Conflict, registry.validate_binding, self.db, binding, wizard)
        target['executor'] = 'Local'
        self.act('pause', 'reviewer')
        self.assertRaises(Conflict, registry.validate_binding, self.db, binding, wizard)
        self.act('retire')
        self.act('remove', 'reviewer')
        self.assertRaises(Conflict, self.act, 'issue', 'reviewer', method='STS')
        row = registry.snapshot(self.db, 'engineer')['rows'][0]
        self.assertFalse(row['valid'])
        self.assertEqual(row['status'], 'removed')
        self.assertEqual(row['inventory']['ECS'], 24)
