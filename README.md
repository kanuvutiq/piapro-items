# piapro-items

The seeder half of a two-stage ArchiveTeam-style project for
[piapro.jp](https://piapro.jp/). [`piapro-grab`](https://github.com/snavorious/piapro-grab)'s
`pipeline.py` is stage two: it consumes `content:<id>` items a tracker hands it.
This is stage one.

## Discovery vector

piapro.jp exposes its four content sections (`music`, `illust`, `text`, `3dm`)
with numbered pagination (`GET /<kind>/?page=N`, 30 items/page) and returns
HTTP 404 past the real last page.

```
python3 piapro_items.py --kind all --survey
python3 piapro_items.py --kind all --out items.txt --state state.json --limit 5000
```

`--state` tracks `newest_seen_id` per kind so incremental runs only emit newly
uploaded `content:<id>` items once a full sweep has completed.

## Tests

```
python3 -m pytest -q
```
