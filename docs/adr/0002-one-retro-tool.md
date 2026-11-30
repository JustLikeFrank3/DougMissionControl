# 0002: Douglas gets one `retro` tool, not thirty-one

## Decision

The brief suggests thirty-one tools (`retro_list_devices`,
`retro_get_job_status`, ...). Douglas is given one, `retro`, with a `do`
argument that names the operation, as `repo`, `memory` and `camera` are
built. Every suggested operation has a `do`:

| Suggested | `do` |
|---|---|
| `retro_get_capabilities` | `capabilities` |
| `retro_get_storage_status` | `storage` |
| `retro_list_devices`, `retro_get_device_details` | `devices`, `device` |
| `retro_list_machines` | `machines` |
| `retro_list_images`, `retro_get_image_details` | `images`, `image` |
| `retro_import_image` | `incoming`, `import` |
| `retro_request_acquisition` | `acquire` |
| `retro_inspect_image`, `retro_list_partitions` | `inspect` |
| `retro_list_jobs`, `retro_get_job_status`, `retro_cancel_job` | `jobs`, `job`, `cancel` |
| `retro_verify_archive_integrity` | `verify` |
| `retro_list_files`, `retro_recover_files`, `retro_get_file_details` | `files`, `recover`, `file` |
| `retro_search_archive` | `search` |
| `retro_convert_document` | `convert` (milestone 2) |
| (added since) | `compatibility`, `backup`, `export`; `unlock` (milestone 2); `keys`, `pointer` (milestone 4) |
| `retro_list_cartridge_readers`, `retro_request_cartridge_acquisition` | `readers`, `cartridge` (milestone 5) |
| `retro_list_games`, `retro_get_game_details`, `retro_list_game_saves`, `retro_backup_game_save` | `games`, `game`, `saves`, `save` (milestone 5) |
| `retro_list_emulators`, `retro_get_emulator_status`, `retro_start_emulator`, `retro_stop_emulator`, `retro_emulator_screenshot` | `emulators`, `emulator`, `start`, `stop`, `screenshot` (milestone 4) |

An operation whose milestone is not built is still in the list. Asked for,
it answers that this part of Retro Lab is not built yet and which
milestone brings it: a missing part, said to be one, and not "this machine
cannot do that".

## Why

The model is a local one, and this repository has measured how it picks
among tools: "left to pick a tool from all he is told, he picks the right
one six to nine times in ten" (`douglas-voice.py`, the workshop). Thirty
more tool descriptions are read with every turn and make every other
choice worse. One tool with a typed `do` costs one description.

The arguments are still typed: `do` is an enum, the rest are named and
checked by the service, which is the only place that can check them.

## Cost

The model server sees one schema for every operation, so an argument that
only one operation takes is described once for all. A pre-turn router for
the tool (as `repo` and the weather have) is left for milestone 7: it has
to be measured against the real model.
