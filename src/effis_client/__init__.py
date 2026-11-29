"""Client for the public EFFIS services: burnt-area perimeters and official FWI rasters."""

from importlib.metadata import version

from effis_client.bulk import BULK_DATE_FIELDS, filter_features, read_shapefile_zip
from effis_client.check import check_text, numbers
from effis_client.danger import DANGER_CLASSES, DangerClass, danger_class
from effis_client.errors import EffisError, explain_error
from effis_client.facts import ANSWER_RULES, Facts, bbox_from
from effis_client.fwi import (
    COMPONENTS,
    FIRST_DAY,
    OUTLOOK_DAYS,
    WMS_URL,
    Component,
    check_tiff,
    fetch_fwi,
    fwi_chain,
    fwi_params,
    outlook_days,
    sample_fwi,
)
from effis_client.perimeters import (
    DEFAULT_MAX_FEATURES,
    EFFIS_WFS_URL,
    LAND_COVER_FIELDS,
    LAYER,
    MODIS_FIRST_YEAR,
    MODIS_LAYER,
    WFS_URL,
    PerimeterAttributes,
    Perimeters,
    YearTotal,
    burnt_by_year,
    feature_date,
    fetch_perimeters,
    fetch_where,
    in_municipality,
    parse_perimeters,
    perimeter_attributes,
    perimeters_params,
    where_params,
)
from effis_client.trust import PARTIAL_UNDER_HA, Trust, trust

__version__ = version("effis-client")

__all__ = [
    "ANSWER_RULES",
    "BULK_DATE_FIELDS",
    "COMPONENTS",
    "DANGER_CLASSES",
    "DEFAULT_MAX_FEATURES",
    "EFFIS_WFS_URL",
    "FIRST_DAY",
    "LAND_COVER_FIELDS",
    "LAYER",
    "MODIS_FIRST_YEAR",
    "MODIS_LAYER",
    "OUTLOOK_DAYS",
    "PARTIAL_UNDER_HA",
    "WFS_URL",
    "WMS_URL",
    "Component",
    "DangerClass",
    "EffisError",
    "Facts",
    "PerimeterAttributes",
    "Perimeters",
    "Trust",
    "YearTotal",
    "__version__",
    "bbox_from",
    "burnt_by_year",
    "check_text",
    "check_tiff",
    "danger_class",
    "explain_error",
    "feature_date",
    "fetch_fwi",
    "fetch_perimeters",
    "fetch_where",
    "filter_features",
    "fwi_chain",
    "fwi_params",
    "in_municipality",
    "numbers",
    "outlook_days",
    "parse_perimeters",
    "perimeter_attributes",
    "perimeters_params",
    "read_shapefile_zip",
    "sample_fwi",
    "trust",
    "where_params",
]
