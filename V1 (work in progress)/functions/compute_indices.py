def compute_indices(
    input_file: str,
    indices: list,
    source: str,
    output_file: str = None
):

    import xarray as xr
    import numpy as np
    import spyndex

    from functions.get_req_bands import (
        HLSS30_BANDS,
        HLSL30_BANDS,
        CUSTOM_INDICES
    )

    # Validate source
    if source not in ["S", "L", "both"]:
        raise ValueError("source must be 'S', 'L' or 'both'")

    # Validate indices
    if not isinstance(indices, list) or not indices:
        raise ValueError("indices must be a non-empty list")

    # Load Dataset
    ds = xr.open_dataset(input_file, decode_coords="all")

    if "sensor" not in ds.coords:
        raise ValueError("The Dataset must contain a sensor coordinate")

    # Select sensors
    sensors = {
        "S": ["S30"],
        "L": ["L30"],
        "both": ["S30", "L30"]
    }[source]

    # Band dictionaries
    band_mappings = {
        "S30": HLSS30_BANDS,
        "L30": HLSL30_BANDS
    }

    # Initialize output Dataset
    ds_indices = ds.copy()

    # Calculate each requested index
    for index in indices:

        print(f"\nCalculating {index}...")

        is_custom = index in CUSTOM_INDICES

        if not is_custom and index not in spyndex.indices:
            raise ValueError(f"Unknown spectral index: {index}")

        # Initialize index DataArray
        index_result = xr.full_like(
            ds["B04"],
            np.nan,
            dtype=np.float32
        )

        for sensor in sensors:

            # Select acquisitions from current sensor
            positions = np.where(ds.sensor.values == sensor)[0]

            if len(positions) == 0:
                continue

            subset = ds.isel(time=positions)

            mapping = band_mappings[sensor]

            # Custom index
            if is_custom:

                definition = CUSTOM_INDICES[index]
                parameters = {}

                for band in definition["bands"]:

                    if band not in mapping:
                        raise ValueError(
                            f"Band {band} is not available for {sensor}"
                        )

                    parameters[band] = subset[mapping[band]]

                result = eval(
                    definition["formula"],
                    {"__builtins__": {}},
                    parameters
                )

            # Spyndex index
            else:

                required_bands = spyndex.indices[index].bands
                parameters = {}
                missing_bands = []

                for band in required_bands:

                    if band not in mapping:
                        missing_bands.append(band)
                    else:
                        parameters[band] = subset[mapping[band]]

                # Skip acquisitions if required bands are missing
                if missing_bands:
                    print(
                        f"WARNING: {index} not calculated for {sensor} "
                        f"acquisitions. Missing bands: {missing_bands}"
                    )

                    continue

                result = spyndex.computeIndex(
                    index=index,
                    params=parameters
                )

            # Insert result into temporal DataArray
            index_result.loc[dict(time=subset.time)] = result

        # Add index to Dataset
        ds_indices[index] = index_result

    # Export Dataset
    if output_file is not None:

        encoding = {
            band: {
                "zlib": True,
                "complevel": 4,
                "grid_mapping": "spatial_ref"
            }
            for band in ds_indices.data_vars
            if {"y", "x"}.issubset(ds_indices[band].dims)
        }

        ds_indices.to_netcdf(
            output_file,
            engine="netcdf4",
            encoding=encoding
        )

    print("\nIndices successfully calculated.")

    return ds_indices