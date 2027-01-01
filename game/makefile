HOST ?= 127.0.0.1
PORT ?= 34270

.DEFAULT_GOAL := help
.PHONY: help run textures recipes avatars inspect

help:
	@echo Usage:
	@echo   make run               Start local terrain lab at http://$(HOST):$(PORT)/
	@echo   make run PORT=8080     Override the listening port
	@echo   make textures          Regenerate seamless 512x512 PBR albedo and normal maps
	@echo   make recipes           Export all 65 Walk Path stop terrain recipes from buddha_map.db
	@echo   make avatars           Build sculpted and cloth-simulated avatars via Blender 5.2
	@echo   make inspect           Capture 8 biome views and 10 avatar close-ups via headless Chrome

run:
	@echo Serving terrain lab at http://$(HOST):$(PORT)/
	@python -m http.server $(PORT) --bind $(HOST)

textures:
	@python tools/gen_textures.py

recipes:
	@python tools/export_walk_path_terrain.py --run

avatars:
	@python tools/build_avatars.py --run

inspect:
	@python tools/inspect_views.py
