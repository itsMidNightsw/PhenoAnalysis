HLSS30_BANDS = {
    "A": "B01",
    "B": "B02",
    "G": "B03",
    "N": "B08",
    "N2": "B8A",
    "R": "B04",
    "RE1": "B05",
    "RE2": "B06",
    "RE3": "B07",
    "S1": "B11",
    "S2": "B12",
    "WV": "B09"
}

HLSL30_BANDS = {
    "A": "B01",
    "B": "B02",
    "G": "B03",
    "N2": "B05",
    "R": "B04",
    "S1": "B06",
    "S2": "B07"
}

CUSTOM_INDICES = {
    "NDVI_Narrow": {
        "formula": "(N2-R)/(N2+R)",
        "bands": ["N2", "R"]
    }
}

def get_req_bands(indices: list, source: str):
    import spyndex

    # Check requested indices
    if any(ind not in spyndex.indices and ind not in CUSTOM_INDICES for ind in indices):
        raise ValueError(
            f"Available indices are {list(spyndex.indices.keys())} or {list(CUSTOM_INDICES)}"
        )

    # Retrieve required Spyndex bands
    bands = []
    for ind in indices:
        if ind in spyndex.indices:
            bands.append(spyndex.indices[ind].bands)
        elif ind in CUSTOM_INDICES:
            bands.append(CUSTOM_INDICES[ind]["bands"])

    bands = list(dict.fromkeys(
        band for sublist in bands for band in sublist
    ))

    # Select HLS band mappings
    if source == "both":
        band_mapping = {
            "HLSS30_2.0": HLSS30_BANDS,
            "HLSL30_2.0": HLSL30_BANDS
        }
    elif source == "S":
        band_mapping = {"HLSS30_2.0": HLSS30_BANDS}
    elif source == "L":
        band_mapping = {"HLSL30_2.0": HLSL30_BANDS}
    else:
        raise ValueError("source must be 'S', 'L' or 'both'")

    # Convert Spyndex bands into HLS bands
    hls_bands = {}

    for collection, mapping in band_mapping.items():
        hls_bands[collection] = list(dict.fromkeys(
            mapping[band]
            for band in bands
            if band in mapping
        ))

    return hls_bands