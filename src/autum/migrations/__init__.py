from pathlib import Path
from typing import Any, List, Optional, Union

FRAMEWORK_MIGRATIONS_DIR = Path(__file__).resolve().parent / "versions"


def get_version_locations(
    app_versions_dir: Optional[Union[str, Path]] = None,
) -> List[str]:
    """Return Alembic version_locations combining framework and app migrations.

    Framework migrations are listed first; if ``app_versions_dir`` is provided,
    it is appended so application migrations can depend on framework revisions
    without filename collisions.
    """
    locations: List[str] = [str(FRAMEWORK_MIGRATIONS_DIR)]
    if app_versions_dir is not None:
        app_path = Path(app_versions_dir)
        if str(app_path) not in locations:
            locations.append(str(app_path))
    return locations


def configure_alembic_version_locations(
    alembic_config: Any,
    app_versions_dir: Optional[Union[str, Path]] = None,
) -> List[str]:
    """Set ``version_locations`` on an Alembic Config object."""
    locations = get_version_locations(app_versions_dir=app_versions_dir)
    alembic_config.set_main_option("version_locations", " ".join(locations))
    return locations


__all__ = [
    "FRAMEWORK_MIGRATIONS_DIR",
    "configure_alembic_version_locations",
    "get_version_locations",
]
