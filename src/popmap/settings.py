"""Cache and config locations, and the constants the pipeline shares."""

from pathlib import Path

import platformdirs

CACHE_DIR = Path(platformdirs.user_cache_dir("popmap"))
STYLES_DIR = Path(platformdirs.user_config_dir("popmap")) / "styles"

# Sent in the User-Agent so data services can identify and contact the project.
PROJECT_URL = "https://github.com/carlosfsan82/popmap"

# Canvas, as (width, height) in pixels.
PORTRAIT_SIZE = (3600, 4500)
LANDSCAPE_SIZE = (4500, 3600)
LANDSCAPE_RATIO = 1.2  # auto picks landscape when projected width > 1.2 x height
PREVIEW_DIVISOR = 4

# Layout.
MARGIN_FRACTION = 0.05  # of the short edge, on each side
TITLE_BAND_FRACTION = 0.10  # of the canvas height

# Projection.
UTM_MAX_SPAN_DEG = 6.0  # narrower regions use UTM, wider ones Lambert azimuthal equal-area

# Part Rule.
PART_GAP_M = 300_000.0  # Parts closer than this join one Cluster
PART_MIN_SHARE = 0.10  # keep Clusters holding at least this share of the population

# Rasterizing.
HEX_VISIBLE_PX = 8.0  # warn when a hexagon is at least this many pixels wide

# Memory estimate, checked twice:
#   before reading:  peak_bytes = rows * BYTES_PER_ROW + W * H * BYTES_PER_PIXEL
#   footprint case, before reading outlines:  peak_bytes = kept rows * FOOTPRINT_BYTES_PER_ROW
# Measured peak RSS after task 1.17 (macOS /usr/bin/time -l, .venv/bin/popmap, warm cache):
#   BRA  2,259,253 rows  3600x4800 aggregate  1.72 GB   preview 900x1200  1.13 GB
#   USA  4,202,467 rows  4800x3600 aggregate  2.34 GB   preview 1200x900  1.48 GB
#   IND  2,783,632 rows  3600x4800 aggregate  2.17 GB
#   RUS    976,906 rows  4800x3600 aggregate  1.45 GB
#   FRA    605,503 rows  3600x4800 footprint  2.17 GB   1800x2400 footprint  2.17 GB
# Aggregate fit: per pixel = (full - preview) / 16.2M px = 36.5 (BRA), 53.1 (USA) bytes.
#   per row = (preview - pixels) / rows = 483 (BRA), 338 (USA) bytes, including the
#   ~150 MB interpreter baseline, since the formula has no constant.
# Footprint: the peak does not depend on the canvas; 2.17 GB / 605,456 kept rows = 3,591 bytes.
# Constants are the larger fit plus 25%.
BYTES_PER_ROW = 605
BYTES_PER_PIXEL = 67
FOOTPRINT_BYTES_PER_ROW = 4500
MEMORY_BUDGET_BYTES = 8 * 10**9

# Bump when gridding code changes so cached grids are rebuilt.
GRID_FORMAT_VERSION = 2
