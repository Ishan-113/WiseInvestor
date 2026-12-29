from unittest.mock import MagicMock, patch
from django.db import OperationalError
from django.test import SimpleTestCase

from apps.executions import services
from apps.executions.models import TradeExecutionLeg


class PreflightFailureTests(SimpleTestCase):
    def test_mapping_failure_does_not_place_order(self):
        self.enterContext(patch("apps.organizations.risk_controls.require_entries_enabled"))
        leg = MagicMock()
        leg.execution_status = TradeExecutionLeg.LegExecutionStatus.PENDING
        leg.leg_number = 1
        execution = MagicMock()
        execution.execution_mode = "ASSISTED"
        # This fixture exercises a simulated preflight failure, not live dispatch.
        execution.user_broker_account.broker.broker_code = "MOCK"
        execution.user_broker_account.broker.connection_mode = "DEMO"
        execution.recommendation_snapshot = {}
        execution.legs.all.return_value = [leg]
        adapter = MagicMock()
        query = self.enterContext(patch.object(services.TradeExecution.objects, "select_related"))
        query.return_value.prefetch_related.return_value.filter.return_value.first.return_value = execution
        orders = self.enterContext(patch.object(services.BrokerOrder.objects, "filter"))
        orders.return_value.exists.return_value = False
        self.enterContext(patch.object(services.BrokerInstrument.objects, "filter", side_effect=OperationalError("missing table")))
        self.enterContext(patch.object(services.BrokerAdapterFactory, "get_adapter_for_account", return_value=adapter))
        self.enterContext(patch.object(services, "account_capabilities", return_value={"orders": True}))
        recompute = self.enterContext(patch.object(services, "_recompute_execution_status"))
        self.enterContext(patch.object(services, "_broadcast_order_event"))
        self.enterContext(patch("apps.analytics.services.recalculate_strategy_pnl"))
        services.process_assisted_execution_orders(1)
        self.assertEqual(leg.execution_status, TradeExecutionLeg.LegExecutionStatus.FAILED)
        self.assertEqual(leg.remarks, "missing table")
        leg.save.assert_called_once_with(update_fields=["execution_status", "remarks"])
        adapter.place_order.assert_not_called()
        recompute.assert_called_once_with(execution)