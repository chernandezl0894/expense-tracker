from __future__ import annotations

import click

from app.categories.service import CategoryForm, CategoryService

DEFAULT_CATEGORIES = (
    "Alimentación",
    "Transporte",
    "Vivienda",
    "Servicios",
    "Ocio",
    "Salud",
    "Educación",
    "Salario",
    "Tarjetas",
)


def register_cli(app) -> None:
    @app.cli.command("seed-categories")
    def seed_categories() -> None:
        """Crea las categorías iniciales sin duplicar las existentes."""
        service = CategoryService()
        created = 0
        for name in DEFAULT_CATEGORIES:
            if service.repository.get_by_name(name) is None:
                service.create(CategoryForm(name=name))
                created += 1
        click.echo(f"categorías creadas: {created}")
