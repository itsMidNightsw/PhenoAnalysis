def apply_user_mask(
    input_file: str,
    mask_file: str = None,
    invert_mask: bool = False,
    output_file: str = None
):

    import xarray as xr
    import numpy as np
    import rioxarray
    from rasterio.enums import Resampling

    # Load Dataset
    ds = xr.open_dataset(input_file, decode_coords="all")

    # No user mask
    if mask_file is None:
        print("No user mask provided.")
        ds_clean = ds.copy()

    else:

        # Load user mask
        user_mask = rioxarray.open_rasterio(
            mask_file,
            masked=True
        )

        # Check number of bands
        if "band" in user_mask.dims:
            if user_mask.sizes["band"] != 1:
                raise ValueError("The user mask must contain only one band")

            user_mask = user_mask.squeeze("band", drop=True)

        # Check dimensions
        if set(user_mask.dims) != {"x", "y"}:
            raise ValueError("The user mask must have x and y dimensions")

        user_mask = user_mask.transpose("y", "x")

        # Check CRS
        if user_mask.rio.crs is None:
            raise ValueError("The user mask has no defined CRS")

        if ds.rio.crs is None:
            raise ValueError("The HLS Dataset has no defined CRS")

        # Check mask values
        values = user_mask.values

        print("Valeurs uniques du masque :")
        print(np.unique(values))

        valid_values = ~np.isnan(values)

        if np.isinf(values).any() or not np.isin(values[valid_values], [0, 1]).all():
            raise ValueError("The user mask must contain only 0, 1 or NaN")

        if np.isinf(values).any() or not np.isin(values[valid_values], [0, 1]).all():
            raise ValueError("The user mask must contain only 0, 1 or NaN")

        # Reproject mask if CRS does not match
        if user_mask.rio.crs != ds.rio.crs:

            initial_crs = user_mask.rio.crs
            final_crs = ds.rio.crs

            print(
                f"CRS was not matching. "
                f"User mask automatically reprojected "
                f"from {initial_crs} to {final_crs}."
            )

        # Match mask to HLS grid
        user_mask = user_mask.astype(np.float32).rio.reproject_match(
            ds,
            resampling=Resampling.nearest,
            nodata=np.nan
        )

        # Define valid pixels
        if invert_mask:
            valid_mask = user_mask == 0
        else:
            valid_mask = user_mask == 1

        # Apply user mask
        ds_clean = ds.copy()

        for band in ds_clean.data_vars:

            if {"y", "x"}.issubset(ds_clean[band].dims):
                ds_clean[band] = ds_clean[band].where(valid_mask)

    # Export filtered Dataset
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