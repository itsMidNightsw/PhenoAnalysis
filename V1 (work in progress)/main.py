
# main will become treatment.py, an other main with user input parameters will be created


from functions.aoi import load_aoi
from functions.get_HLS_data import get_data
from functions.quality_clean_data import quality_clean_data
from functions.usr_mask_filter import apply_user_mask
from functions.compute_indices import compute_indices


# ============================================================
# 1. PARAMETERS
# ============================================================

# Area of interest
# polygon_path = "./data/input_test/RNN_limite_poly_l93.shp"
# crs = "EPSG:2154"

polygon_path1 = "../V1 (work in progress)/data/input_test/buffer_bary_simple_plots_aecm_mantet.geojson"

# Temporal period
start_date = "2022-05-01"
end_date = "2022-06-01"

# HLS parameters
indices = ["NDVI","NDVI_Narrow"]
source = "both"

# Output directory
output_dir = "./data/HLS/"

# ============================================================
# 2. LOAD AREA OF INTEREST
# ============================================================

roi, crs_roi, bbox = load_aoi(
    polygon_path1
)

# ============================================================
# 3. DOWNLOAD HLS DATA
# ============================================================
#
# get_data(
#     start_date=start_date,
#     end_date=end_date,
#     indices = indices,
#     source=source,
#     bbox=bbox,
#     crs=crs_roi,
#     output_dir=output_dir
# )

quality_clean_data(
    input_file="data/HLS/HLS_raw.nc",
    mode = "image",
    polygon=roi,
    mask_outside_aoi=True,
    mask_flags = ["cloud", "adjacent", "shadow", "snow"],
    max_invalid_pct = 50,
    output_file="data/HLS/HLS_qcleaned_i50.nc"
)

# apply_user_mask(
#     input_file="data/HLS/HLS_qcleaned_i0.nc",
#     mask_file="data/input_test/hetre_mask.tif",
#     invert_mask=False,
#     output_file="data/HLS/HLS_masked.nc"
# )

compute_indices(
    input_file="data/HLS/HLS_qcleaned_i50.nc",
    indices = indices,
    source = source,
    output_file="data/HLS/HLS_indices.nc",
)

