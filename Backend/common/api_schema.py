"""OpenAPI contracts for success_response and the two list paginator formats."""
from drf_spectacular.utils import extend_schema_serializer, inline_serializer
from rest_framework import serializers


def success(name, data=None, **properties):
    """Use existing DRF serializers where available, including nested results."""
    fields = {
        "success": serializers.BooleanField(),
        "request_id": serializers.CharField(allow_null=True),
        "message": serializers.CharField(required=False),
    }
    if properties:
        fields["data"] = inline_serializer(name=name + "Data", fields=properties)
    elif data is not None:
        fields["data"] = data
    return inline_serializer(name=name + "Response", fields=fields)


def page(serializer, *, cursor=False):
    fields = {
        "success": serializers.BooleanField(),
        "next": serializers.URLField(allow_null=True),
        "previous": serializers.URLField(allow_null=True),
        "results": serializer(many=True),
    }
    if not cursor:
        fields.update(count=serializers.IntegerField(), total_pages=serializers.IntegerField(),
                      current_page=serializers.IntegerField())
    return inline_serializer(name=serializer.__name__.removesuffix("Serializer") + "Page", fields=fields)


class PortfolioTotals(serializers.Serializer):
    connected_broker_count = serializers.IntegerField()
    holdings_count = serializers.IntegerField()
    positions_count = serializers.IntegerField()
    strategy_executions_count = serializers.IntegerField()
    invested_value = serializers.CharField()
    current_value = serializers.CharField()
    realized_pnl = serializers.CharField()
    unrealized_pnl = serializers.CharField()
    total_pnl = serializers.CharField()


PORTFOLIO_SUMMARY = success("PortfolioSummary", PortfolioTotals())


def staged_request(start, finish):
    """A shared URL has extra required fields only on the finish stage."""
    @extend_schema_serializer(component_name=finish.__name__ + "Authorization")
    class Authorization(finish):
        def get_fields(self):
            fields = super().get_fields()
            for name in fields.keys() - start().get_fields().keys():
                fields[name].required = False
                fields[name].help_text = "Required for finish only."
            return fields

    return Authorization
