import sys
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
import tree_sitter_language_pack.api as api
print("cache_dir:", api.cache_dir())
print("downloaded:", api.downloaded_languages()[:10])
import os
print("exists:", os.path.isdir(api.cache_dir()))