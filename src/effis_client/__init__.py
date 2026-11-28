"""Client for the public EFFIS services: burnt-area perimeters and official FWI rasters."""

from importlib.metadata import version

from effis_client.bulk import BULK_DATE_FIELDS, filter_features, read_shapefile_zip
from effis_client.errors import EffisError
from effis_client.fwi import (
    COMPONENTS,
    WMS_URL,
    Component,
    check_tiff,
    fetch_fwi,
    fwi_chain,
    fwi_params,
    sample_fwi,
)
from effis_client.perimeters import (
    DEFAULT_MAX_FEATURES,
    LAYER,
    WFS_URL,
    PerimeterAttributes,
    Perimeters,
    feature_date,
    fetch_perimeters,
    parse_perimeters,
    perimeter_attributes,
    perimeters_params,
)

__version__ = version("effis-client")

__all__ = [
    "BULK_DATE_FIELDS",
    "COMPONENTS",
    "DEFAULT_MAX_FEATURES",
    "LAYER",
    "WFS_URL",
    "WMS_URL",
    "Component",
    "EffisError",
    "PerimeterAttributes",
    "Perimeters",
    "__version__",
    "check_tiff",
    "feature_date",
    "fetch_fwi",
    "fetch_perimeters",
    "filter_features",
    "fwi_chain",
    "fwi_params",
    "parse_perimeters",
    "perimeter_attributes",
    "perimeters_params",
    "read_shapefile_zip",
    "sample_fwi",
]
