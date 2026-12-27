"""Public article classification, independent of reader state and AI availability."""
import re


_MAX_ENTITIES = 8
_ENTITY_TOPICS = {
    "数据库": ("SQLite", "PostgreSQL", "MySQL", "Redis", "DuckDB"),
    "编程语言": ("Python", "Rust", "Swift", "TypeScript", "JavaScript"),
    "自托管": ("Docker", "Kubernetes", "群晖", "Nextcloud"),
    "移动开发": ("SwiftUI", "Android", "iOS", "Flutter"),
    "人工智能": ("OpenAI", "ChatGPT", "Claude", "DeepSeek", "Gemini"),
    "航天": ("NASA", "SpaceX", "天宫", "嫦娥", "神舟"),
    "天文": ("哈勃", "韦布望远镜", "火星", "木星"),
    "设计工具": ("Figma", "Blender", "Photoshop"),
    "摄影": ("佳能", "尼康", "富士相机", "徕卡"),
}
_ENTITY = {name.casefold(): (name, topic)
           for topic, names in _ENTITY_TOPICS.items() for name in names}
_MENTION = re.compile("|".join(
    rf"(?<![a-z0-9]){name}(?![a-z0-9])" if name.isascii() else name
    for name in _ENTITY
), re.I | re.ASCII)


def classify(title: str, body: str, tags: list[str]) -> dict:
    relations = {}
    for match in _MENTION.finditer(f"{title}\n{body[:4000]}"):
        entity, topic = _ENTITY[match[0].casefold()]
        relations[entity] = topic
        if len(relations) >= _MAX_ENTITIES:
            break
    for work in re.findall(r"《([^《》\n]{1,32})》", title or ""):
        if len(relations) >= _MAX_ENTITIES:
            break
        if work.strip():
            relations.setdefault(work.strip(), tags[0] if tags else "作品")
    return {
        "tags": list(dict.fromkeys([*tags, *relations.values()])),
        "entities": list(relations),
        "relations": [{"entity": name, "topic": topic} for name, topic in relations.items()],
    }
