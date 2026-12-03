
def get_data(
    start_date: str,
    end_date: str,
    indices: list[str],
    source: str,
    bbox: list,
    crs: str,
    output_dir: str
):

    import os
    import time
    from pathlib import Path

    import numpy as np
    import xarray as xr
    import pandas as pd
    import rasterio
    from rasterio.mask import mask
    from rasterio.warp import transform_bounds, transform_geom
    import rioxarray as rio

    from shapely.geometry import box, mapping
    from pystac_client import Client
    from functions.get_req_bands import get_req_bands

    # ============================================================
    # 1. PARAMETERS
    # ============================================================

    # Area of interest: [xmin, ymin, xmax, ymax]
    BBOX = bbox

    # CRS of the input bounding box
    BBOX_CRS = crs

    # Bands to download
    bands = get_req_bands(indices, source)

    # Temporal period
    START_DATE = start_date
    END_DATE = end_date

    if source == "both":
        COLLECTIONS = ["HLSS30_2.0", "HLSL30_2.0"]
    elif source == "S":
        COLLECTIONS = ["HLSS30_2.0"]
    elif source == "L":
        COLLECTIONS = ["HLSL30_2.0"]
    else:
        raise ValueError("source must be 'S', 'L' or 'both'")



    # Output directory
    OUTPUT_DIR = Path(output_dir)

    # All available TIFF assets will be downloaded
    # (spectral bands, Fmask and viewing angle bands)

    # ============================================================
    # 2. INITIALIZATION
    # ============================================================

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    # Create the bounding box geometry
    roi = box(*BBOX)

    # Transform bounding box to WGS84 for the STAC query
    bbox_wgs84 = transform_bounds(
        BBOX_CRS,
        "EPSG:4326",
        *BBOX,
        densify_pts=21
    )

    # NASA CMR-STAC endpoint
    catalog = Client.open(
        "https://cmr.earthdata.nasa.gov/stac/LPCLOUD/"
    )


    # ============================================================
    # 3. SEARCH HLS DATA
    # ============================================================

    print("Searching HLS observations...")

    search = catalog.search(
        collections=COLLECTIONS,
        bbox=bbox_wgs84,
        datetime=f"{START_DATE}/{END_DATE}"
    )

    # Retrieve all matching scenes
    items = list(search.items())

    print(f"{len(items)} scenes found before filtering.")

    # Identify the first tile
    if not items:
        raise ValueError("No HLS scenes found for this AOI and period.")

    first_tile = items[0].id.split(".")[2]

    print(f"Selected tile: {first_tile}")

    # Keep only scenes from this tile
    items = [
        item for item in items
        if f".{first_tile}." in item.id
    ]


    # Identify dates with Sentinel-2 acquisitions
    dates_sentinel = {
        item.datetime.date()
        for item in items
        if item.collection_id == "HLSS30_2.0"
    }

    # Remove Landsat acquisitions when Sentinel-2 exists on the same day
    items = [
        item for item in items
        if (
                item.collection_id == "HLSS30_2.0"
                or item.datetime.date() not in dates_sentinel
        )
    ]

    # Sort chronologically
    items.sort(key=lambda item: item.datetime)

    print(f"{len(items)} scenes retained for tile {first_tile}.")

    # ============================================================
    # 4. GDAL AUTHENTICATION CONFIGURATION
    # ============================================================

    # Earthdata authentication through ~/.netrc
    cookie_file = os.path.expanduser("~/cookies.txt")

    gdal_options = {
        "GDAL_HTTP_NETRC": "YES",
        "GDAL_HTTP_COOKIEFILE": cookie_file,
        "GDAL_HTTP_COOKIEJAR": cookie_file,
        "GDAL_DISABLE_READDIR_ON_OPEN": "YES",
        "CPL_VSIL_CURL_ALLOWED_EXTENSIONS": "TIF"
    }

    # ============================================================
    # 5. DOWNLOAD AND CROP HLS DATA
    # ============================================================

    download_log = []

    with rasterio.Env(**gdal_options):

        for i, item in enumerate(items, start=1):

            acquisition_date = item.datetime.strftime("%Y-%m-%d")

            print(f"\nScene {i}/{len(items)}: {item.id}")

            collection_dir = OUTPUT_DIR / item.collection_id
            collection_dir.mkdir(exist_ok=True)

            # Select required bands
            selected_bands = bands[item.collection_id] + ["Fmask"]

            for band_name, asset in item.assets.items():

                # Keep only selected bands
                if band_name not in selected_bands:
                    continue

                href = asset.href

                filename = Path(href.split("?")[0]).name
                output_path = collection_dir / filename

                if output_path.exists():
                    print(f"  Already exists: {filename}")
                    continue

                for attempt in range(3):

                    try:
                        with rasterio.open(href) as src:

                            roi_projected = transform_geom(
                                BBOX_CRS,
                                src.crs,
                                mapping(roi)
                            )

                            out_image, out_transform = mask(
                                src,
                                [roi_projected],
                                crop=True
                            )

                            out_meta = src.meta.copy()

                            out_meta.update({
                                "driver": "GTiff",
                                "height": out_image.shape[1],
                                "width": out_image.shape[2],
                                "transform": out_transform,
                                "compress": "deflate",
                                "tiled": False
                            })

                            with rasterio.open(output_path, "w", **out_meta) as dst:
                                dst.write(out_image)
                                dst.update_tags(
                                    acquisition_date=acquisition_date,
                                    collection=item.collection_id,
                                    band=band_name,
                                    item_id=item.id
                                )

                        print(f"  Downloaded: {filename}")
                        download_log.append({
                            "date": acquisition_date,
                            "collection": item.collection_id,
                            "item_id": item.id,
                            "band": band_name,
                            "filename": str(output_path)
                        })

                        break

                    except Exception as error:

                        if attempt < 2:
                            wait_time = 30 * (attempt + 1)
                            print(f"  Waiting {wait_time}s before retry...")
                            time.sleep(wait_time)
                        else:
                            print(f"  ERROR {filename} after 3 attempts: {error}")

    df = pd.DataFrame(download_log)

    df.to_csv(
        OUTPUT_DIR / "download_log.csv",
        index=False
    )

    print("\n====================================")
    print("DOWNLOAD COMPLETED")
    print("====================================")

    print(f"Scenes found: {len(items)}")
    print(f"Files downloaded: {len(df)}")
    print(f"Output directory: {OUTPUT_DIR.resolve()}")

    # ============================================================
    # 6. BUILD RAW XARRAY DATASET
    # ============================================================

    print("\nBuilding raw HLS Dataset...")

    datasets = []

    for collection in COLLECTIONS:

        folder = OUTPUT_DIR / collection

        reference_file = next(folder.glob("*.tif"))

        with rasterio.open(reference_file) as src:
            crs = src.crs
            transform = src.transform

        if not folder.exists():
            continue

        # Read spatial information from a reference GeoTIFF
        reference_file = next(folder.glob("*.tif"))

        with rio.open_rasterio(reference_file) as reference:
            reference = reference.squeeze("band", drop=True)

            x_coords = reference.x.copy()
            y_coords = reference.y.copy()
            crs = reference.rio.crs
            transform = reference.rio.transform()


        # Group files by acquisition
        scenes = {}

        for filepath in folder.glob("*.tif"):

            with rasterio.open(filepath) as src:
                tags = src.tags()

            scene_id = tags["item_id"]

            if scene_id not in scenes:
                scenes[scene_id] = {
                    "date": tags["acquisition_date"],
                    "bands": {}
                }

            scenes[scene_id]["bands"][tags["band"]] = filepath

        if not scenes:
            continue

        # Sort acquisitions chronologically
        scenes = dict(sorted(
            scenes.items(),
            key=lambda item: item[1]["date"]
        ))

        # Load acquisitions
        data = {}

        for band in {
            band
            for scene in scenes.values()
            for band in scene["bands"]
        }:

            arrays = []
            dates = []

            for scene in scenes.values():

                filepath = scene["bands"].get(band)

                if filepath is None:
                    continue

                with rasterio.open(filepath) as src:
                    arrays.append(src.read(1))
                    dates.append(scene["date"])

            data[band] = xr.DataArray(
                np.stack(arrays),
                dims=("time", "y", "x"),
                coords={
                    "time": pd.to_datetime(dates),
                    "y": y_coords,
                    "x": x_coords
                }
            )

        ds_sensor = xr.Dataset(data)
        ds_sensor = ds_sensor.rio.set_spatial_dims(
            x_dim="x",
            y_dim="y"
        )
        ds_sensor = ds_sensor.rio.write_crs(crs)
        ds_sensor = ds_sensor.rio.write_transform(transform)
        ds_sensor = ds_sensor.rio.write_grid_mapping()

        # Identify sensor
        sensor = "S30" if collection == "HLSS30_2.0" else "L30"

        ds_sensor = ds_sensor.assign_coords(
            sensor=("time", [sensor] * ds_sensor.sizes["time"])
        )

        datasets.append(ds_sensor)

    # Separate sensors
    ds_s = next(
        (ds for ds in datasets if ds.sensor.values[0] == "S30"),
        None
    )

    ds_l = next(
        (ds for ds in datasets if ds.sensor.values[0] == "L30"),
        None
    )

    # Merge sensors
    ds = xr.concat(
        [d for d in [ds_s, ds_l] if d is not None],
        dim="time",
        join="override"
    ).sortby("time")

    # Remove L30 when S30 exists on the same date
    dates = pd.Index(ds.time.values)
    duplicated_dates = dates[dates.duplicated()].unique()

    keep = ~(
        ds.time.isin(duplicated_dates) &
        (ds.sensor == "L30")
    )

    ds = ds.sel(time=keep)

    # fix temporaire à la question du crs qui se perd
    ds = ds.rio.set_spatial_dims(x_dim="x", y_dim="y")
    ds = ds.rio.write_crs(crs)
    ds = ds.rio.write_transform(transform)

    # ============================================================
    # 7. SAVE NETCDF
    # ============================================================

    output_file = OUTPUT_DIR / "HLS_raw.nc"

    ds.to_netcdf(
        output_file,
        engine="netcdf4",
        encoding={
            band: {
                "zlib": True,
                "complevel": 4,
                "grid_mapping": "spatial_ref"
            }
            for band in ds.data_vars
        }
    )

    print("\nRaw Dataset created:")
    print(ds)
    print(f"Saved to: {output_file}")