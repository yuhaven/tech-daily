"""Update Chinese text in existing snapshots without changing collection times."""

import common
import translation
from generate_site import main as build


def main():
    for name, fields in (
        ("github_trending", ("description",)), ("ai_news", ("title", "snippet")),
        ("tools", ("title",)),
    ):
        path = common.DATA / (name + ".json")
        snapshot = common.read_json(path)
        groups = {key: value for key, value in snapshot.get("data", snapshot).items()
                  if key != "stale" and isinstance(value, list)}
        if not groups:
            continue
        for field in fields:
            translation.translate_groups(groups, groups, field, common.http_get)
        common.write_json(path, snapshot)
    build()


if __name__ == "__main__":
    main()
