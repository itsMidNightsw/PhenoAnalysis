

def load_aoi(polygon_path: str, input_crs: str = None):
    """
    Reads a polygon and returns the geopandas roi, roi crs, and the bounds.
    Please make sure that your input polygone has a CRS, or specify the input CRS with the 'input_crs' argument.
    """

    import geopandas as gpd

    roi = gpd.read_file(polygon_path)

    if roi.crs is None and input_crs is None:
        raise ValueError("Input polygon has no CRS, please define the CRS with the CRS argument ('EPSG:XXXX')")
    if roi.crs is None and input_crs is not None:
        roi = roi.set_crs(input_crs)
    if roi.empty :
        raise ValueError("Input file is empty")
    if not roi.is_valid.all():
        raise ValueError("Input file contains invalid geometries")

    crs_roi = roi.crs
    aoi = roi.total_bounds

    return roi, crs_roi, aoi

