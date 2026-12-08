"""Routers of the portal API; main.py mounts every one under /api."""
from . import (
                              alerts,
                              ask,
                              catalog,
                              customers,
                              metrics,
                              overview,
                              platform_info,
                              products,
                              questions,
                              reco,
                              reports,
                              status,
                              trends,
)

ROUTERS = [r.router for r in (status, overview, metrics, trends, customers, products, reco, platform_info, catalog,
                              questions, reports, alerts, ask)]
