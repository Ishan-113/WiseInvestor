"""Regression checks for the expendable, history-only performance read cache."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.test import SimpleTestCase
from .performance import storage, v55


class PerformanceReadCacheTests(SimpleTestCase):
    def rows(self):
        return [self.row('2025-01-02','fixture-1'), self.row('2025-01-03','fixture-2')]

    def row(self,day,trade_id,exit_price=103):
        return v55.normalized(trade_id=trade_id,day=day,symbol='FICTIONAL',
            entry_time='09:31:00',entry=100,stop=98,target=105,
            exit_time='10:31:00',exit_price=exit_price,qty=10,charges=3,
            net=(exit_price-100)*10-3,source='historical_simulation')

    def setUp(self):
        self.tmp=TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base=Path(self.tmp.name)/'backtest'
        self.strategy=v55.STRATEGY
        storage._BACKTEST_CACHE.clear()
        self.addCleanup(storage._BACKTEST_CACHE.clear)
        storage.write_backtest(self.base,self.strategy,self.rows(),starting_capital=100000)

    def test_packed_first_read_and_warm_range_are_exact_and_isolated(self):
        strict=storage._read_days_strict(self.base,self.strategy,'backtest')
        self.assertTrue((self.base/storage._PACK_NAME).is_file())
        with patch.object(storage,'_read_day',wraps=storage._read_day) as read,patch.object(storage,'_validate_pack',wraps=storage._validate_pack) as pack:
            first=storage.read_days(self.base,self.strategy,'backtest')
            self.assertEqual(first,strict)
            first[0]['running_total']=500
            first[0]['trades'][0]['net_pnl']=999999
            self.assertEqual(storage.read_days(self.base,self.strategy,'backtest'),strict)
            self.assertEqual(storage.read_days(self.base,self.strategy,'backtest','2025-01-03','2025-01-03'),strict[1:])
            self.assertEqual(read.call_count,0)
            self.assertEqual(pack.call_count,1)

    def test_daily_replace_and_add_remove_invalidate_cache(self):
        storage.read_days(self.base,self.strategy,'backtest')
        new=self.row('2025-01-02','corrected',exit_price=102)
        storage.write_day(self.base,self.strategy,'backtest','2025-01-02',[new])
        storage.write_day(self.base,self.strategy,'backtest','2025-01-03',[])
        extra=self.row('2025-01-04','added')
        storage.write_day(self.base,self.strategy,'backtest','2025-01-04',[extra])
        with patch.object(storage,'_read_day',wraps=storage._read_day) as read:
            actual=storage.read_days(self.base,self.strategy,'backtest')
            self.assertEqual(read.call_count,2)
        self.assertEqual([d['date'] for d in actual],['2025-01-02','2025-01-04'])
        self.assertEqual(actual[0]['trades'],[new])
        storage._BACKTEST_CACHE.clear()  # new backend process
        with patch.object(storage,'_read_day',wraps=storage._read_day) as read:
            self.assertEqual(storage.read_days(self.base,self.strategy,'backtest'),actual)
            self.assertEqual(read.call_count,0)

    def test_wrong_pack_checksum_falls_back_and_rebuilds(self):
        strict=storage._read_days_strict(self.base,self.strategy,'backtest')
        path=self.base/storage._PACK_NAME
        pack=json.loads(path.read_text(encoding='utf-8'))
        pack['docs'][0]['summary']['net_pnl']=123456
        storage.atomic_json(path,pack)
        with patch.object(storage,'_read_day',wraps=storage._read_day) as read:
            self.assertEqual(storage.read_days(self.base,self.strategy,'backtest'),strict)
            self.assertEqual(read.call_count,2)
        storage._BACKTEST_CACHE.clear()
        with patch.object(storage,'_read_day',wraps=storage._read_day) as read:
            self.assertEqual(storage.read_days(self.base,self.strategy,'backtest'),strict)
            self.assertEqual(read.call_count,0)

    def test_corrupt_authoritative_day_not_hidden_and_range_stays_scoped(self):
        good=storage.read_days(self.base,self.strategy,'backtest')[1]
        path=self.base/'daily'/'2025-01-02.json'
        doc=json.loads(path.read_text(encoding='utf-8'))
        doc['summary']['net_pnl']=99999
        storage.atomic_json(path,doc)
        self.assertEqual(storage.read_days(self.base,self.strategy,'backtest','2025-01-03','2025-01-03'),[good])
        with self.assertRaisesRegex(ValueError,'Daily summary mismatch'):
            storage.read_days(self.base,self.strategy,'backtest')

    def test_forward_remains_strict_uncached_and_scoped(self):
        for scope in ('one','two'):
            base=Path(self.tmp.name)/scope
            row=self.row('2025-01-02',scope)
            storage.write_day(base,self.strategy,'forward','2025-01-02',[row])
            with patch.object(storage,'_read_day',wraps=storage._read_day) as read:
                data=storage.read_days(base,self.strategy,'forward')
                self.assertEqual(data[0]['trades'],[row])
                self.assertEqual(storage.read_days(base,self.strategy,'forward'),data)
                self.assertEqual(read.call_count,2)
            self.assertFalse((base/storage._PACK_NAME).exists())

    def test_cache_write_failure_does_not_break_archive(self):
        base=Path(self.tmp.name)/'other'
        original=storage.atomic_json
        def fail_pack(path,doc):
            if path.name==storage._PACK_NAME:
                raise OSError('synthetic read-only cache')
            return original(path,doc)
        with patch.object(storage,'atomic_json',side_effect=fail_pack):
            self.assertEqual(storage.write_backtest(base,self.strategy,self.rows())['total_trades'],2)
            self.assertEqual(len(storage.read_days(base,self.strategy,'backtest')),2)
        self.assertTrue((base/'summary.json').is_file())
        self.assertFalse((base/storage._PACK_NAME).exists())
