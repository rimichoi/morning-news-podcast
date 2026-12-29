import json


def load(path, default):
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else default


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    # 쓰는 도중에 멈추면 다시 실행할 때 읽지 못한다
    part = path.with_suffix('.part')
    part.write_text(text, encoding='utf-8')
    part.replace(path)


def save(path, value):
    write(path, json.dumps(value, ensure_ascii=False, indent=1))
