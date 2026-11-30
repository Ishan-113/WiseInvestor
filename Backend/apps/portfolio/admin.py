"""Admin registrations for portfolio models."""
from django.contrib import admin

from apps.portfolio.models import Holding, PortfolioSnapshot, Position, StrategyPnL

admin.site.register(Position)
admin.site.register(Holding)
admin.site.register(PortfolioSnapshot)
admin.site.register(StrategyPnL)
