"""Admin registrations for orders."""
from django.contrib import admin

from apps.orders.models import BrokerOrder, BrokerOrderEvent, BrokerOrderFill

admin.site.register(BrokerOrder)
admin.site.register(BrokerOrderFill)
admin.site.register(BrokerOrderEvent)
