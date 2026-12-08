"""Configuración de las pruebas.

Las pruebas usan una base de datos PostgreSQL SOLO para pruebas, indicada en
la variable TEST_DATABASE_URL (nunca la de producción): al empezar se borran
y se vuelven a crear todas las tablas de esa base.

    TEST_DATABASE_URL=postgresql://usuario:clave@localhost/voz_pruebas pytest
"""

import os

import pytest

URL = os.environ.get("TEST_DATABASE_URL")
if URL:
    os.environ["DATABASE_URL"] = URL
    os.environ.setdefault("SECRET_KEY", "clave-solo-para-pruebas")
    os.environ["RESEND_API_KEY"] = ""


def pytest_collection_modifyitems(config, items):
    if not URL:
        saltar = pytest.mark.skip(reason="Define TEST_DATABASE_URL con una base de datos de pruebas")
        for item in items:
            item.add_marker(saltar)
