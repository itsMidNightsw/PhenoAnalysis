
def quality_clean_data(
    input_file: str,
    polygon,
    mode: str,
    mask_flags: list,
    max_invalid_pct: float = 0,
    mask_outside_aoi: bool = True,
    output_file: str = None
):

    import xarray as xr
    import geopandas as gpd
    import numpy as np
    import rioxarray
    from rasterio.features import geometry_mask

    # Validate mode
    if mode not in ["image", "pixel"]:
        raise ValueError("mode must be 'image' or 'pixel'")

    # Validate mask flags
    valid_flags = ["cloud", "adjacent", "shadow", "snow"]

    if not isinstance(mask_flags, list) or not mask_flags:
        raise ValueError("mask_flags must be a non-empty list")

    if not all(flag in valid_flags for flag in mask_flags):
        raise ValueError(f"mask_flags must contain only {valid_flags}")

    if mode == "image" and not 0 <= max_invalid_pct <= 100:
        raise ValueError("max_invalid_pct must be between 0 and 100")

    # Load raw Dataset
    raw_data = xr.open_dataset(input_file, decode_coords="all")

    # Load user polygon
    if isinstance(polygon, (str, bytes)):
        roi = gpd.read_file(polygon)
    else:
        roi = polygon.copy()

    if roi.crs is None:
        raise ValueError("The input polygon must have a defined CRS")

    if roi.empty:
        raise ValueError("The input polygon is empty")

    # Reproject polygon if necessary
    hls_crs = raw_data.rio.crs

    if hls_crs is None:
        raise ValueError("The HLS Dataset has no defined CRS")

    if roi.crs != hls_crs:
        roi = roi.to_crs(hls_crs)

    # Rasterize polygon on HLS grid
    aoi_mask = geometry_mask(
        roi.geometry,
        out_shape=(raw_data.sizes["y"], raw_data.sizes["x"]),
        transform=raw_data.rio.transform(),
        invert=True,
        all_touched=False
    )

    aoi_mask = xr.DataArray(
        aoi_mask,
        dims=("y", "x"),
        coords={"y": raw_data.y, "x": raw_data.x}
    )

    # Check polygon coverage
    n_aoi_pixels = int(aoi_mask.sum().item())

    if n_aoi_pixels == 0:
        raise ValueError("The polygon does not overlap the HLS Dataset")

    # Decode Fmask bits
    fmask = raw_data["Fmask"]

    flags = {
        "cloud": ((fmask >> 1) & 1) == 1,
        "adjacent": ((fmask >> 2) & 1) == 1,
        "shadow": ((fmask >> 3) & 1) == 1,
        "snow": ((fmask >> 4) & 1) == 1
    }

    # Build invalid pixel mask
    bad = xr.zeros_like(fmask, dtype=bool)

    for flag in mask_flags:
        bad = bad | flags[flag]

    # Always exclude NoData pixels
    bad = bad | (fmask == 255)

    # Restrict invalid pixels to user polygon
    bad = bad & aoi_mask

    # Fmask diagnostic inside AOI
    # print("\nFmask values inside AOI:")
    #
    # for i, date in enumerate(raw_data.time.values):
    #     fmask_aoi = fmask.isel(time=i).where(aoi_mask)
    #
    #     values, counts = np.unique(
    #         fmask_aoi.values[~np.isnan(fmask_aoi.values)],
    #         return_counts=True
    #     )
    #
    #     print(f"\n{date}")

        # for value, count in zip(values, counts):
        #     print(f"Fmask {int(value):3d}: {count} pixels")

    # Pixel-wise cleaning
    if mode == "pixel":

        ds_clean = raw_data.copy()

        for band in ds_clean.data_vars:

            if band != "Fmask" and {"time", "y", "x"}.issubset(ds_clean[band].dims):

                ds_clean[band] = ds_clean[band].where(~bad)

                if mask_outside_aoi:
                    ds_clean[band] = ds_clean[band].where(aoi_mask)

    # Image-wise cleaning
    elif mode == "image":

        invalid_pct = (bad.sum(dim=["y", "x"]) / n_aoi_pixels) * 100
        keep = invalid_pct <= max_invalid_pct

        print("\nNombre d'acquisitions initiales:", raw_data.sizes["time"])
        print("Nombre d'acquisitions conservées:", keep.sum().item())

        ds_clean = raw_data.isel(time=keep)

        if mask_outside_aoi:
            for band in ds_clean.data_vars:
                if band != "Fmask" and {"time", "y", "x"}.issubset(ds_clean[band].dims):
                    ds_clean[band] = ds_clean[band].where(aoi_mask)


    # Save cleaned Dataset
    if output_file is not None:

        encoding = {
            band: {
                "zlib": True,
                "complevel": 4,
                "grid_mapping": "spatial_ref"
            }
            for band in ds_clean.data_vars
            if {"y", "x"}.issubset(ds_clean[band].dims)
        }

        ds_clean.to_netcdf(
            output_file,
            engine="netcdf4",
            encoding=encoding
        )

    return ds_clean